from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, session, Response
from flask_login import login_required, current_user
from flask_wtf import FlaskForm
from wtforms import FloatField, IntegerField, StringField, SubmitField, SelectField
from wtforms.validators import DataRequired, InputRequired, NumberRange, Optional
from models.prediction import Prediction
from services.dosha_predictor import predict_dosha
import csv
import io
import joblib
import pandas as pd
import numpy as np
import os

prediction_bp = Blueprint('prediction', __name__)

# Load ML models
MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'training')

try:
    xgb_model = joblib.load(os.path.join(MODEL_PATH, 'best_stress_model_xgb.pkl'))
    scaler = joblib.load(os.path.join(MODEL_PATH, 'feature_scaler.pkl'))
    models_loaded = True
except:
    models_loaded = False
    print("Warning: ML models not found. Please ensure models are in training folder.")

# Label mapping (matches sklearn LabelEncoder alphabetical order in HumanStress.ipynb: High=0, Low=1, Medium=2)
STRESS_LABELS = {0: 'High', 1: 'Low', 2: 'Medium'}
STRESS_LABELS_REVERSE = {'High': 0, 'Low': 1, 'Medium': 2}

def time_to_hour(time_str):
    """Convert 24h ('HH:MM') or 12h ('HH:MM AM/PM') time string to decimal hours"""
    if isinstance(time_str, str):
        s = time_str.strip().upper()
        try:
            period = None
            if s.endswith('AM') or s.endswith('PM'):
                period = s[-2:]
                s = s[:-2].strip()
            h, m = map(int, s.split(":"))
            if period == 'AM' and h == 12:
                h = 0
            elif period == 'PM' and h != 12:
                h += 12
            return h + m / 60
        except Exception:
            return 0
    return float(time_str) if time_str else 0

def adjust_prediction_based_on_rules(input_data, predicted_stress):
    """
    Apply rule-based adjustments to the model's prediction for edge cases.
    Specifically handles cases where very low sleep quality and exercise frequency
    should indicate higher stress levels.
    """
    sleep_quality = input_data.get('Sleep_Quality', 5)
    exercise_freq = input_data.get('Exercise_Frequency', 3)
    sleep_duration = input_data.get('Sleep_Duration', 7)
    caffeine_intake = input_data.get('Caffeine_Intake', 2)
    screen_time = input_data.get('Screen_Time_Before_Bed', 60)
    night_interruptions = input_data.get('Night_Interruptions', 2)
    
    # Rule 1: If sleep quality is 0 AND exercise frequency is 0, 
    # this should indicate high stress regardless of other factors
    if sleep_quality == 0 and exercise_freq == 0:
        return 'High'
    
    # Rule 2: If sleep quality is very low (0-2) and multiple other negative factors,
    # upgrade prediction to at least Medium
    if sleep_quality <= 2:
        negative_factors = 0
        if exercise_freq <= 1: negative_factors += 1
        if sleep_duration < 6: negative_factors += 1
        if caffeine_intake >= 4: negative_factors += 1
        if screen_time >= 120: negative_factors += 1
        if night_interruptions >= 3: negative_factors += 1
        
        if negative_factors >= 2 and predicted_stress == 'Low':
            return 'Medium'
    
    # Rule 3: If exercise frequency is 0 and sleep quality is low,
    # upgrade from Low to Medium
    if exercise_freq == 0 and sleep_quality <= 3 and predicted_stress == 'Low':
        return 'Medium'
    
    return predicted_stress

def compute_improved_parameters(readable_data, stress_level):
    """Compute target parameter improvements (before, after, numeric delta, and percentage share)."""
    def _num(val, default=0.0):
        try:
            return float(val)
        except (TypeError, ValueError):
            return float(default)

    def _hour_to_str(h):
        total_mins = int(round((h % 24) * 60)) % (24 * 60)
        return f"{total_mins // 60:02d}:{total_mins % 60:02d}"

    def _fmt_num(v):
        return f"{int(round(v)):,}" if abs(v - round(v)) < 1e-6 else f"{v:.1f}"

    sleep_dur = max(0.0, _num(readable_data.get('sleep_duration'), 7.0))
    sleep_qual = max(0, int(round(_num(readable_data.get('sleep_quality'), 5))))
    night_int = max(0, int(round(_num(readable_data.get('night_interruptions'), 0))))
    caffeine = max(0, int(round(_num(readable_data.get('caffeine_intake'), 0))))
    exercise = max(0, int(round(_num(readable_data.get('exercise_frequency'), 0))))
    screen = max(0, int(round(_num(readable_data.get('screen_time'), 0))))
    steps = max(0, int(round(_num(readable_data.get('steps_per_day'), 0))))
    age = max(1, int(round(_num(readable_data.get('age'), 25))))

    bedtime_str = str(readable_data.get('bedtime') or '23:00')
    wakeup_str = str(readable_data.get('wakeup_time') or '07:00')
    bed_h = time_to_hour(bedtime_str)
    wake_h = time_to_hour(wakeup_str)

    target_sleep_dur = max(sleep_dur, 8.0 if stress_level == 'High' else 7.5)
    target_sleep_qual = max(sleep_qual, 9 if stress_level == 'High' else 8)
    target_night_int = 0 if night_int > 0 else night_int
    target_caffeine = min(caffeine, 1)
    target_exercise = max(exercise, 5 if stress_level in ('High', 'Medium') else 4)
    target_screen = min(screen, 30)
    target_steps = max(steps, 8000)

    # Ideal bedtime ~ 22:00 (handle late-night times past midnight 00:00-04:59)
    bed_adjusted = bed_h + 24.0 if bed_h < 6.0 else bed_h
    target_bed_h = 22.0 if bed_adjusted > 22.25 else bed_h
    bed_delta = (22.0 - bed_adjusted) if bed_adjusted > 22.25 else 0.0

    # Ideal wake-up ~ 06:00 if currently waking after 06:30
    target_wake_h = 6.0 if wake_h > 6.5 else wake_h
    wake_delta = (6.0 - wake_h) if wake_h > 6.5 else 0.0

    specs = [
        ('Sleep Duration', sleep_dur, target_sleep_dur, 24.0, 'hrs', '#2E7D32', False, None),
        ('Sleep Quality', sleep_qual, target_sleep_qual, 10.0, '/10', '#C9A227', False, None),
        ('Night Interruptions', night_int, target_night_int, 20.0, 'times', '#E07C4C', False, None),
        ('Bedtime', bed_h, target_bed_h, 24.0, 'hrs', '#5C6BC0', True, (bedtime_str, _hour_to_str(target_bed_h), bed_delta)),
        ('Wake-up Time', wake_h, target_wake_h, 24.0, 'hrs', '#26A69A', True, (wakeup_str, _hour_to_str(target_wake_h), wake_delta)),
        ('Caffeine Intake', caffeine, target_caffeine, 20.0, 'cups', '#8B4513', False, None),
        ('Exercise Frequency', exercise, target_exercise, 7.0, 'days/wk', '#4CAF50', False, None),
        ('Screen Time', screen, target_screen, 1000.0, 'min', '#722F37', False, None),
        ('Steps Per Day', steps, target_steps, 50000.0, 'steps', '#0288D1', False, None),
        ('Age', age, age, 120.0, 'yrs', '#8E24AA', False, None),
    ]

    rows = []
    for name, before_v, after_v, max_v, unit, color, is_time, time_info in specs:
        norm = min(max(after_v, 0.0) / max_v, 1.0)
        if is_time:
            b_str, a_str, d_hrs = time_info
            changed = abs(d_hrs) >= 0.05
            delta_str = f"{'+' if d_hrs > 0 else ''}{d_hrs:.1f} hrs" if changed else "Optimal"
            before_disp = b_str
            after_disp = f"{a_str} ({after_v:.1f}h)"
        else:
            diff = after_v - before_v
            changed = abs(diff) >= 1e-6
            delta_str = (
                f"{'+' if diff > 0 else '-'}{_fmt_num(abs(diff))} {unit}".strip()
                if changed else ("Fixed" if name == 'Age' else "Optimal")
            )
            before_disp = f"{_fmt_num(before_v)} {unit}".strip()
            after_disp = f"{_fmt_num(after_v)} {unit}".strip()

        rows.append({
            'name': name,
            'before': round(float(before_v), 2),
            'after': round(float(after_v), 2),
            'before_display': before_disp,
            'after_display': after_disp,
            'delta_display': delta_str,
            'changed': changed,
            'color': color,
            '_norm': norm
        })

    total_norm = sum(r['_norm'] for r in rows)
    for r in rows:
        r['percent'] = round((r['_norm'] / total_norm) * 100.0, 1) if total_norm > 0 else 0.0
        del r['_norm']

    changed_count = sum(1 for r in rows if r['changed'])
    return {
        'items': rows,
        'changed_count': changed_count,
        'target_stress': 'Low'
    }


def get_output_probabilities(raw_probs, raw_stress, final_stress):
    """Build percentage breakdown for Low/Medium/High stress consistent with final prediction."""
    probs = {STRESS_LABELS[i]: float(raw_probs[i]) * 100.0 for i in range(len(raw_probs)) if i in STRESS_LABELS}
    for lbl in ('Low', 'Medium', 'High'):
        probs.setdefault(lbl, 0.0)

    if final_stress != raw_stress and probs.get(final_stress, 0.0) <= max(probs.values()):
        target_share = 75.0 if final_stress == 'High' else 60.0
        target_share = max(target_share, probs.get(final_stress, 0.0))
        others = [lbl for lbl in ('Low', 'Medium', 'High') if lbl != final_stress]
        other_sum = sum(probs[lbl] for lbl in others)
        remaining = 100.0 - target_share
        probs[final_stress] = target_share
        for lbl in others:
            probs[lbl] = (probs[lbl] / other_sum * remaining) if other_sum > 0 else (remaining / len(others))

    rounded = {k: round(v, 1) for k, v in probs.items()}
    diff = round(100.0 - sum(rounded.values()), 1)
    rounded[final_stress] = round(rounded[final_stress] + diff, 1)
    return rounded


def _get_user_daily_logs_safe(user_id):
    """Fetch active cycle Daily Stress Tracker logs safely (returns [] if DB/cycle unavailable)."""
    try:
        from models.weekly_cycle import WeeklyCycleStore
        return WeeklyCycleStore.get_latest_daily_logs(user_id)
    except Exception:
        return []


class PredictionForm(FlaskForm):
    sleep_duration = FloatField('Sleep Duration (hours)', 
                                validators=[InputRequired(), NumberRange(min=0, max=24)])
    sleep_quality = IntegerField('Sleep Quality (0-10)', 
                                 validators=[InputRequired(), NumberRange(min=0, max=10)])
    caffeine_intake = IntegerField('Caffeine Intake (cups/day)', 
                                   validators=[InputRequired(), NumberRange(min=0, max=20)])
    exercise_frequency = IntegerField('Exercise Frequency (days/week)', 
                                      validators=[InputRequired(), NumberRange(min=0, max=7)])
    exercise_duration = IntegerField('Exercise Duration (min/day)',
                                     validators=[Optional(), NumberRange(min=0, max=300)],
                                     default=30)
    water_intake_liters = FloatField('Water Intake (Liters/day)',
                                     validators=[Optional(), NumberRange(min=0, max=10)],
                                     default=2.0)
    screen_time = IntegerField('Screen Time Before Bed (minutes)', 
                               validators=[InputRequired(), NumberRange(min=0)])
    age = IntegerField('Age', validators=[InputRequired(), NumberRange(min=10, max=120)])
    night_interruptions = IntegerField('Night Interruptions', 
                                       validators=[InputRequired(), NumberRange(min=0, max=20)])
    steps_per_day = IntegerField('Steps Per Day', 
                                 validators=[InputRequired(), NumberRange(min=0, max=50000)])
    bedtime = StringField('Bedtime (HH:MM)', validators=[DataRequired()])
    wakeup_time = StringField('Wake-up Time (HH:MM)', validators=[DataRequired()])
    diet_habits = SelectField(
        'Daily Food & Diet Pattern',
        choices=[
            ('Balanced Indian Sattvic', 'Balanced Indian Sattvic (Fresh, home-cooked)'),
            ('Mostly Balanced', 'Mostly Balanced'),
            ('Spicy / Fried / Caffeinated', 'Spicy / Fried / High-Caffeine'),
            ('Irregular / Skipped Meals', 'Irregular / Skipped / Fast Food'),
            ('Heavy / Sugary / Late Dinner', 'Heavy / Sugary / Late Dinner'),
        ],
        default='Balanced Indian Sattvic',
        validators=[Optional()]
    )
    food_diet_notes = StringField('Today\'s Meals / Food Items', validators=[Optional()])
    routine_consistency = SelectField(
        'Daily Routine & Sleep-Wake Consistency',
        choices=[
            ('Consistent Dinacharya', 'Consistent (Fixed meal & sleep timings)'),
            ('Mostly Consistent', 'Mostly Consistent'),
            ('Irregular Timings', 'Irregular / Late Nights & Skipped Meals'),
            ('Sedentary / Sluggish', 'Sedentary / Low Movement'),
        ],
        default='Mostly Consistent',
        validators=[Optional()]
    )
    health_status = SelectField(
        'Health, Digestion & Energy State',
        choices=[
            ('Normal / Steady', 'Normal / Steady Energy'),
            ('Restless / Bloating / Light Sleep', 'Restless / Anxious / Bloating'),
            ('Acidity / Heat / Irritable', 'Acidity / Body Heat / Irritable'),
            ('Fatigue / Heavy / Sluggish', 'Fatigue / Heaviness / Sluggishness'),
        ],
        default='Normal / Steady',
        validators=[Optional()]
    )
    dosha = SelectField(
        'Ayurvedic Dosha Constitution',
        choices=[
            ('Auto', 'Auto — Predict from Daily Stress Tracker & Habits'),
            ('Vata', 'Vata (Air & Space — anxious, light sleep)'),
            ('Pitta', 'Pitta (Fire & Water — irritable, intense)'),
            ('Kapha', 'Kapha (Earth & Water — sluggish, heavy)')
        ],
        default='Auto'
    )
    submit = SubmitField('Predict Stress Level')

@prediction_bp.route('/predict', methods=['GET', 'POST'])
@login_required
def predict():
    form = PredictionForm()
    if request.method == 'GET':
        req_dosha = (request.args.get('dosha') or '').strip()
        if req_dosha in ('Vata', 'Pitta', 'Kapha'):
            form.dosha.data = req_dosha
    prediction_result = None
    prediction_id = None
    prediction_probabilities = None
    improvement_plan = None
    dosha_result = None
    submitted_inputs = None
    rule_adjusted = False
    daily_logs = _get_user_daily_logs_safe(current_user.id)
    
    print(f"Form submitted: {request.method}, validate: {form.validate_on_submit()}")
    if request.method == 'POST' and form.validate_on_submit():
        print("Form validated")
        if not models_loaded:
            print("Models not loaded")
            flash('Prediction service is temporarily unavailable. Please try again later.', 'error')
            return render_template('prediction.html', form=form)
        
        print("Models loaded, preparing data")
        # Prepare input data
        input_data = {
            'Sleep_Duration': form.sleep_duration.data,
            'Sleep_Quality': form.sleep_quality.data,
            'Caffeine_Intake': form.caffeine_intake.data,
            'Exercise_Frequency': form.exercise_frequency.data,
            'Screen_Time_Before_Bed': form.screen_time.data,
            'Age': form.age.data,
            'Night_Interruptions': form.night_interruptions.data,
            'Steps_per_Day': form.steps_per_day.data,
            'Bedtime_Hour': time_to_hour(form.bedtime.data),
            'Wakeup_Hour': time_to_hour(form.wakeup_time.data)
        }
        
        print(f"Input data: {input_data}")
        # Create DataFrame for prediction
        df_input = pd.DataFrame([input_data])
        
        try:
            # Scale features
            input_scaled = scaler.transform(df_input)
            print("Scaled data")
            
            # Make prediction and probabilities
            prediction = xgb_model.predict(input_scaled)[0]
            raw_stress_level = STRESS_LABELS.get(prediction, 'Unknown')
            raw_probs = xgb_model.predict_proba(input_scaled)[0]
            
            # Apply rule-based adjustments for edge cases
            stress_level = adjust_prediction_based_on_rules(input_data, raw_stress_level)
            rule_adjusted = (stress_level != raw_stress_level)
            prediction_probabilities = get_output_probabilities(raw_probs, raw_stress_level, stress_level)
            print(f"Prediction: {prediction}, Stress level: {stress_level}, Probs: {prediction_probabilities}")
            
            # Store readable input data for history (including food diet, routine, health & Dosha)
            selected_dosha = form.dosha.data or 'Auto'
            readable_input = {
                'sleep_duration': form.sleep_duration.data,
                'sleep_quality': form.sleep_quality.data,
                'caffeine_intake': form.caffeine_intake.data,
                'exercise_frequency': form.exercise_frequency.data,
                'exercise_duration': form.exercise_duration.data if form.exercise_duration.data is not None else 30,
                'water_intake_liters': form.water_intake_liters.data if form.water_intake_liters.data is not None else 2.0,
                'screen_time': form.screen_time.data,
                'age': form.age.data,
                'night_interruptions': form.night_interruptions.data,
                'steps_per_day': form.steps_per_day.data,
                'bedtime': form.bedtime.data,
                'wakeup_time': form.wakeup_time.data,
                'diet_habits': form.diet_habits.data or 'Balanced Indian Sattvic',
                'food_diet_notes': (form.food_diet_notes.data or '').strip(),
                'routine_consistency': form.routine_consistency.data or 'Mostly Consistent',
                'health_status': form.health_status.data or 'Normal / Steady',
                'dosha_auto': selected_dosha == 'Auto',
            }

            # Predict Dosha using Daily Stress Tracker logs + current food/health/lifestyle inputs
            dosha_result = predict_dosha(readable_input, daily_logs)
            readable_input['predicted_dosha'] = dosha_result['dosha']
            readable_input['dosha_scores'] = dosha_result['scores']
            readable_input['dosha_reason'] = dosha_result['reason']
            readable_input['dosha_source'] = dosha_result['source']
            readable_input['dosha'] = dosha_result['dosha'] if selected_dosha == 'Auto' else selected_dosha
            
            # Save prediction to database
            saved_prediction = Prediction.create(
                user_id=current_user.id,
                input_data=readable_input,
                stress_level=stress_level
            )
            
            prediction_result = stress_level
            prediction_id = saved_prediction.id
            submitted_inputs = readable_input
            improvement_plan = compute_improved_parameters(readable_input, stress_level)
            
            flash(f'Predicted Stress: {stress_level} • Predicted Dosha: {readable_input["dosha"]}', 'success')
            print("Prediction successful")
        except Exception as e:
            print(f"Error: {str(e)}")
            flash(f'An error occurred during prediction: {str(e)}', 'error')
            return render_template('prediction.html', form=form, tracker_days_count=len(daily_logs))
    elif request.method == 'POST':
        print("Form not validated")
        print(f"Form errors: {form.errors}")
        flash('Form validation failed. Please check all required fields.', 'error')
    
    return render_template('prediction.html', form=form, 
                          prediction_result=prediction_result,
                          prediction_id=prediction_id,
                          prediction_probabilities=prediction_probabilities,
                          improvement_plan=improvement_plan,
                          dosha_result=dosha_result,
                          tracker_days_count=len(daily_logs),
                          submitted_inputs=submitted_inputs,
                          rule_adjusted=rule_adjusted)

def build_model_input(data):
    """Convert readable input dict into model feature dict."""
    return {
        'Sleep_Duration': float(data.get('sleep_duration', 0) or 0),
        'Sleep_Quality': int(data.get('sleep_quality', 0) or 0),
        'Caffeine_Intake': int(data.get('caffeine_intake', 0) or 0),
        'Exercise_Frequency': int(data.get('exercise_frequency', 0) or 0),
        'Screen_Time_Before_Bed': int(data.get('screen_time', 0) or 0),
        'Age': int(data.get('age', 0) or 0),
        'Night_Interruptions': int(data.get('night_interruptions', 0) or 0),
        'Steps_per_Day': int(data.get('steps_per_day', 0) or 0),
        'Bedtime_Hour': time_to_hour(data.get('bedtime', '00:00')),
        'Wakeup_Hour': time_to_hour(data.get('wakeup_time', '00:00'))
    }


def compute_probabilities_for_record(readable_data, final_stress):
    """Compute Low/Medium/High probabilities for a saved prediction record."""
    if not models_loaded:
        fallback = {'Low': 10.0, 'Medium': 10.0, 'High': 10.0}
        fallback[final_stress] = 80.0
        return fallback
    try:
        input_data = build_model_input(readable_data)
        df_input = pd.DataFrame([input_data])
        input_scaled = scaler.transform(df_input)
        raw_pred = xgb_model.predict(input_scaled)[0]
        raw_stress = STRESS_LABELS.get(raw_pred, 'Unknown')
        raw_probs = xgb_model.predict_proba(input_scaled)[0]
        return get_output_probabilities(raw_probs, raw_stress, final_stress)
    except Exception:
        fallback = {'Low': 10.0, 'Medium': 10.0, 'High': 10.0}
        fallback[final_stress] = 80.0
        return fallback


@prediction_bp.route('/history')
@login_required
def history():
    predictions = Prediction.get_user_predictions(current_user.id)
    stats = Prediction.get_user_stats(current_user.id)
    history_charts = []
    for pred in predictions:
        probs = compute_probabilities_for_record(pred.input_data, pred.stress_level)
        history_charts.append({
            'id': pred.id,
            'created_at': pred.created_at.strftime('%b %d, %Y %I:%M %p'),
            'stress_level': pred.stress_level,
            'input_data': pred.input_data,
            'probabilities': probs,
            'improvement_plan': compute_improved_parameters(pred.input_data, pred.stress_level)
        })
    return render_template('history.html', predictions=predictions, stats=stats, history_charts=history_charts)


@prediction_bp.route('/history/delete/<prediction_id>', methods=['POST'])
@login_required
def delete_prediction(prediction_id):
    if Prediction.delete_by_id(prediction_id, current_user.id):
        flash('Prediction deleted from your history.', 'success')
    else:
        flash('Prediction not found or could not be deleted.', 'error')
    return redirect(url_for('prediction.history'))


@prediction_bp.route('/history/export')
@login_required
def export_history():
    predictions = Prediction.get_user_predictions(current_user.id, limit=500)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        'Date', 'Stress Level', 'Dosha', 'Predicted Dosha', 'Sleep Duration (hrs)', 'Sleep Quality (0-10)',
        'Night Interruptions', 'Bedtime', 'Wake-up Time', 'Caffeine (cups)',
        'Exercise (days/wk)', 'Exercise (min/day)', 'Water (L/day)',
        'Food Diet', 'Food Notes', 'Daily Routine', 'Health Status',
        'Screen Time (min)', 'Steps/Day', 'Age'
    ])
    for p in predictions:
        d = p.input_data or {}
        writer.writerow([
            p.created_at.strftime('%Y-%m-%d %H:%M'),
            p.stress_level,
            d.get('dosha', 'Auto'),
            d.get('predicted_dosha', d.get('dosha', '')),
            d.get('sleep_duration', ''),
            d.get('sleep_quality', ''),
            d.get('night_interruptions', ''),
            d.get('bedtime', ''),
            d.get('wakeup_time', ''),
            d.get('caffeine_intake', ''),
            d.get('exercise_frequency', ''),
            d.get('exercise_duration', ''),
            d.get('water_intake_liters', ''),
            d.get('diet_habits', ''),
            d.get('food_diet_notes', ''),
            d.get('routine_consistency', ''),
            d.get('health_status', ''),
            d.get('screen_time', ''),
            d.get('steps_per_day', ''),
            d.get('age', '')
        ])
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=stress_prediction_history.csv'}
    )

@prediction_bp.route('/recommendations/<prediction_id>')
@login_required
def recommendations(prediction_id):
    prediction = Prediction.get_by_id(prediction_id)
    
    if not prediction or prediction.user_id != current_user.id:
        flash('Prediction not found.', 'error')
        return redirect(url_for('prediction.history'))
    
    # Mark as viewed
    Prediction.mark_recommendations_viewed(prediction_id)

    daily_logs = _get_user_daily_logs_safe(current_user.id)
    dosha_info = predict_dosha(prediction.input_data, daily_logs)
    if (prediction.input_data or {}).get('dosha') in ('Auto', '', None):
        prediction.input_data['dosha'] = dosha_info['dosha']
    
    # Get recommendations based on stress level
    recommendations = get_recommendations(prediction.stress_level, prediction.input_data)
    
    return render_template('recommendation.html', 
                          prediction=prediction, 
                          recommendations=recommendations,
                          dosha_info=dosha_info)


@prediction_bp.route('/recommendations/<prediction_id>/download')
@login_required
def download_report(prediction_id):
    prediction = Prediction.get_by_id(prediction_id)

    if not prediction or prediction.user_id != current_user.id:
        flash('Prediction not found.', 'error')
        return redirect(url_for('prediction.history'))

    selected_diet = request.args.get('diet', 'north_indian')
    if selected_diet not in ('north_indian', 'south_indian'):
        selected_diet = 'north_indian'

    daily_logs = _get_user_daily_logs_safe(current_user.id)
    dosha_info = predict_dosha(prediction.input_data, daily_logs)
    if (prediction.input_data or {}).get('dosha') in ('Auto', '', None):
        prediction.input_data['dosha'] = dosha_info['dosha']

    recs = get_recommendations(prediction.stress_level, prediction.input_data)
    improvement_plan = compute_improved_parameters(prediction.input_data, prediction.stress_level)
    probabilities = compute_probabilities_for_record(prediction.input_data, prediction.stress_level)
    user_name = getattr(current_user, 'full_name', '') or getattr(current_user, 'username', 'Wellness Member')

    html_report = render_template(
        'report_download.html',
        prediction=prediction,
        recommendations=recs,
        improvement_plan=improvement_plan,
        probabilities=probabilities,
        dosha_info=dosha_info,
        daily_logs=daily_logs,
        selected_diet=selected_diet,
        user_name=user_name
    )

    filename = f"ayurvedic_stress_report_{prediction.stress_level.lower()}_{prediction.created_at.strftime('%Y%m%d')}.html"
    return Response(
        html_report,
        mimetype='text/html',
        headers={'Content-Disposition': f'attachment; filename={filename}'}
    )

def get_recommendations(stress_level, input_data):
    """Generate measurable Ayurvedic recommendations, real products, recipes, yoga videos, and North/South Indian diets."""

    recommendations = {
        'ayurvedic_herbs': [],
        'lifestyle_changes': [],
        'yoga_practices': [],
        'dietary_tips': {'north_indian': [], 'south_indian': []},
        'meditation_techniques': [],
        'daily_routine': [],
        'personalized_tips': []
    }

    if stress_level == 'High':
        recommendations['ayurvedic_herbs'] = [
            {
                'name': 'Ashwagandha (Withania somnifera)',
                'description': 'Clinically studied adaptogen that helps lower serum cortisol (up to ~25–30% in 8 weeks) and eases chronic nervous exhaustion.',
                'dosage': '300 mg standardized extract (2×/day) OR 3 g (½ tsp) churna before sleep',
                'products': [
                    'Himalaya Ashvagandha General Wellness (60 Tablets, 250 mg)',
                    'Baidyanath Ashwagandha Churna (100 g)',
                    'Kottakkal Arya Vaidya Sala Ashwagandhadi Lehyam (500 g)'
                ],
                'recipe': 'Ashwagandha Haldi Moon Milk: Whisk 3 g (½ tsp) Ashwagandha churna + 1 g (¼ tsp) turmeric + 1 pinch (0.2 g) black pepper into 200 ml warm A2 milk. Simmer 3 min on low heat, stir in 5 g (1 tsp) organic jaggery, and drink 45 min before bed.',
                'icon': 'https://img.icons8.com/fluency/48/leaf.png'
            },
            {
                'name': 'Brahmi (Bacopa monnieri)',
                'description': 'Medhya Rasayana herb that calms overthinking, supports GABA signaling, and improves focus under high workload.',
                'dosage': '300 mg capsule twice daily OR 10 ml (2 tsp) swaras with 10 ml water after meals',
                'products': [
                    'Organic India Brahmi Capsules (60 Veg Caps, 350 mg)',
                    'Himalaya Brahmi Mind Wellness (60 Tablets, 250 mg)',
                    'Dabur Brahmi Vati (40 Tablets)'
                ],
                'recipe': 'Brahmi Warm Ghee Infusion: Stir 2 g (⅓ tsp) Brahmi powder into 5 g (1 tsp) melted cow ghee + 150 ml warm water or milk after breakfast and lunch.',
                'icon': 'https://img.icons8.com/fluency/48/spa-flower.png'
            },
            {
                'name': 'Jatamansi (Nardostachys jatamansi)',
                'description': 'Potent nervine sedative that slows racing thoughts, reduces night awakenings, and balances aggravated Vata dosha.',
                'dosage': '250–500 mg tablet OR 1.5 g (¼ tsp) churna 30 min before bedtime',
                'products': [
                    'Zandu Jatamansi Churna (100 g)',
                    'Baidyanath Brahmi Bati with Jatamansi',
                    'Kottakkal Manasamitra Vatakam (for physician-guided sleep support)'
                ],
                'recipe': 'Jatamansi Bedtime Decoction: Steep 1.5 g (¼ tsp) Jatamansi root powder + 2 crushed cardamom pods (0.5 g) in 150 ml boiled water for 5 min; strain and sip warm 30 min before bed.',
                'icon': 'https://img.icons8.com/fluency/48/potted-plant.png'
            },
            {
                'name': 'Shankhpushpi (Convolvulus pluricaulis)',
                'description': 'Cooling brain tonic that relieves mental fatigue, irritability, and stress-induced insomnia.',
                'dosage': '10–15 ml syrup (2–3 tsp) twice daily with 30 ml water OR 3 g powder with 5 g honey',
                'products': [
                    'Baidyanath Shankhpushpi Syrup (450 ml)',
                    'Dabur Shankhpushpi Syrup (450 ml)',
                    'Patanjali Divya Shankhpushpi Churna (100 g)'
                ],
                'recipe': 'Shankhpushpi Cooling Drink: Mix 15 ml (1 tbsp) Shankhpushpi syrup OR 3 g churna + 5 g (1 tsp) raw honey into 100 ml room-temperature water 20 min after lunch.',
                'icon': 'https://img.icons8.com/fluency/48/flower.png'
            }
        ]

        recommendations['lifestyle_changes'] = [
            {
                'title': 'Consistent Sleep Anchor (10:00 PM – 6:00 AM)',
                'description': 'Target 8.0 hrs (480 min) of sleep nightly. Keep bedroom temperature at 18–21°C and dim lights below 50 lux by 9:15 PM.',
                'icon': 'https://img.icons8.com/fluency/48/sleep.png'
            },
            {
                'title': 'Pre-Sleep Digital Cutoff (90–120 Min)',
                'description': 'Keep screen exposure under 30 min total in the final 2 hours before bed (blue-light filter on, brightness ≤ 25%).',
                'icon': 'https://img.icons8.com/fluency/48/no-mobile-devices.png'
            },
            {
                'title': 'Abhyanga (Warm Sesame Oil Massage)',
                'description': 'Warm 15–20 ml (1–1.5 tbsp) cold-pressed sesame oil to 38–40°C; massage scalp, shoulders, and soles for 15 min before a warm shower.',
                'icon': 'https://img.icons8.com/color/48/massage.png'
            },
            {
                'title': 'Grounding Nature Walk (30 Min / ~2,500 Steps)',
                'description': 'Spend 30 min outdoors in morning sunlight (between 6:30–8:30 AM) walking 2,500–3,000 steps to regulate cortisol.',
                'icon': 'https://img.icons8.com/fluency/48/forest.png'
            }
        ]

        recommendations['yoga_practices'] = [
            {
                'name': 'Shavasana (Corpse Pose)',
                'description': 'Deep restorative supine posture that switches on the parasympathetic nervous system and lowers heart rate by 5–10 bpm.',
                'duration': '15 min daily (1 continuous hold) • Breath: 4s inhale : 6s exhale',
                'video_id': 'eSeRjoolN2A',
                'video_title': 'Corpse Pose - Yoga With Adriene',
                'video_url': 'https://www.youtube.com/watch?v=eSeRjoolN2A',
                'icon': 'https://img.icons8.com/color/48/yoga.png'
            },
            {
                'name': 'Balasana (Child\'s Pose)',
                'description': 'Gentle forward fold with forehead supported on mat/bolster to release upper trapezius and lower-back tension.',
                'duration': '3 sets × 90 sec hold (5–8 min total) • 8–12 slow breaths per set',
                'video_id': '2MJGg-dUKh0',
                'video_title': 'Beginners Yoga: How to do Balasana - Child\'s Pose',
                'video_url': 'https://www.youtube.com/watch?v=2MJGg-dUKh0',
                'icon': 'https://img.icons8.com/fluency/48/stretching.png'
            },
            {
                'name': 'Viparita Karani (Legs Up the Wall)',
                'description': 'Mild inversion 10–15 cm from the wall with hips relaxed to drain leg fatigue and prepare the body for sleep.',
                'duration': '10–12 min once daily (30 min before sleep) • 1 continuous hold',
                'video_id': 'xmcDj4Bf--0',
                'video_title': 'How to do Legs Up the Wall - Viparita Karani',
                'video_url': 'https://www.youtube.com/watch?v=xmcDj4Bf--0',
                'icon': 'https://img.icons8.com/fluency/48/pilates.png'
            },
            {
                'name': 'Nadi Shodhana (Alternate Nostril Breathing)',
                'description': 'Balances left/right autonomic tone, clears mental restlessness, and reduces evening blood pressure.',
                'duration': '12 rounds × 2 sessions/day (10 min total) • 4s inhale : 6s exhale',
                'video_id': 'RUFzLVf5wL4',
                'video_title': 'Nadishodhana / Anuloma Viloma Pranayama Demo',
                'video_url': 'https://www.youtube.com/watch?v=RUFzLVf5wL4',
                'icon': 'https://img.icons8.com/fluency/48/meditation-guru.png'
            }
        ]

        recommendations['dietary_tips'] = {
            'north_indian': [
                {
                    'tip': 'Breakfast (8:00 AM)',
                    'foods': [
                        'Moong Dal Dalia: 60 g broken wheat + 30 g yellow moong dal cooked in 250 ml water',
                        'Cow Ghee & Cumin: ½ tsp (2.5 g) pure cow ghee + 1 pinch (0.3 g) roasted jeera',
                        'Soaked Almonds: 5 peeled almonds (~6 g), soaked overnight'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/breakfast.png'
                },
                {
                    'tip': 'Lunch (12:30 PM)',
                    'foods': [
                        'Whole-Wheat Phulkas: 2 soft rotis (60 g wheat atta) brushed with ½ tsp (2.5 g) ghee',
                        'Lauki Sabzi: 150 g cooked bottle gourd with mild turmeric & coriander',
                        'Yellow Moong Dal: 150 ml thin, lightly spiced dal',
                        'Jeera Chaas (Buttermilk): 100 ml room-temperature chaas with ¼ tsp roasted cumin'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/meal.png'
                },
                {
                    'tip': 'Evening Tea (4:30 PM)',
                    'foods': [
                        'Tulsi-Ajwain Kadha: 200 ml decoction (5 fresh tulsi leaves + ½ tsp / 2 g ajwain + 3 g grated ginger boiled in 250 ml water)',
                        'Caffeine Rule: 0 ml coffee or black tea after 12:00 PM'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/tea.png'
                },
                {
                    'tip': 'Dinner (7:00 PM) & Bedtime (9:15 PM)',
                    'foods': [
                        'Moong-Rice Khichdi (7:00 PM): 180 g warm khichdi (40 g rice + 40 g moong dal + 1 tsp / 5 g ghee)',
                        'Haldi-Nutmeg Milk (9:15 PM): 200 ml warm A2 milk + ¼ tsp (1 g) turmeric + 1 pinch (0.2 g) nutmeg'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/soup-plate.png'
                }
            ],
            'south_indian': [
                {
                    'tip': 'Breakfast (8:00 AM)',
                    'foods': [
                        'Steamed Idlis: 2 soft fermented idlis (~120 g) OR 250 ml warm Ragi Kanji (30 g ragi flour + ½ tsp ghee)',
                        'Mild Moong Sambar: 150 ml drumstick / bottle-gourd moong sambar (low chilli)',
                        'Soaked Almonds: 5 peeled almonds (~6 g)'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/breakfast.png'
                },
                {
                    'tip': 'Lunch (12:30 PM)',
                    'foods': [
                        'Hand-Pounded / Sona Masoori Rice: 120 g cooked rice',
                        'Jeera-Milagu Rasam: 150 ml warm cumin-black pepper rasam',
                        'Gourd Kootu: 150 g ash gourd / snake gourd moong kootu',
                        'Thayir Sadam (Curd Rice): 100 g tempered with curry leaves & ¼ tsp mustard'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/meal.png'
                },
                {
                    'tip': 'Evening Hydration (4:30 PM)',
                    'foods': [
                        'Sukku Malli Kaapi: 200 ml herbal brew (1 tsp / 3 g coriander seeds + ½ tsp / 1.5 g dry ginger boiled in 220 ml water)',
                        'OR Neer Mor: 200 ml spiced buttermilk (50 ml curd + 150 ml water + ¼ tsp roasted jeera)'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/tea.png'
                },
                {
                    'tip': 'Dinner (7:00 PM) & Bedtime (9:15 PM)',
                    'foods': [
                        'Light Ven Pongal / Rice Kanji (7:00 PM): 180 g pepper-cumin Pongal (1 tsp ghee) OR 250 ml vegetable rice kanji',
                        'Spiced Bedtime Milk (9:15 PM): 200 ml warm milk + ¼ tsp (1 g) turmeric + 1 crushed cardamom (0.3 g)'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/soup-plate.png'
                }
            ]
        }

        recommendations['meditation_techniques'] = [
            {
                'technique': 'Yoga Nidra (Guided Body Scan)',
                'description': 'Systematically rotate awareness across 31 body points while lying in Shavasana; 30 min equals ~2 hours of deep restorative rest.',
                'duration': '30 min once daily (evening or 4:00 PM reset)',
                'icon': 'https://img.icons8.com/fluency/48/spa.png'
            },
            {
                'technique': 'Trataka (Ghee-Lamp / Candle Gazing)',
                'description': 'Place flame at eye level 50 cm away; gaze steadily for 2–3 min without blinking, then rest eyes closed for 2 min. Repeat 3 cycles.',
                'duration': '12–15 min before bedtime (3 cycles)',
                'icon': 'https://img.icons8.com/fluency/48/fire-element.png'
            },
            {
                'technique': 'Om / So-Hum Mantra Japa',
                'description': 'Chant 27 or 54 slow repetitions (approx. 10 sec per chant: 2s "A", 3s "U", 5s "M") to quiet racing thoughts.',
                'duration': '15–20 min twice daily (54 chants)',
                'icon': 'https://img.icons8.com/fluency/48/lotus.png'
            }
        ]

        recommendations['daily_routine'] = [
            {'time': '5:45 AM', 'activity': 'Wake up (Brahma Muhurta) & drink 250 ml warm water', 'icon': 'https://img.icons8.com/fluency/48/sunrise.png'},
            {'time': '6:00 AM', 'activity': 'Oil pulling (10 ml sesame/coconut oil, 5 min) & tongue scraping', 'icon': 'https://img.icons8.com/fluency/48/tooth.png'},
            {'time': '6:20 AM', 'activity': '15 min Abhyanga + 25 min gentle Yoga & Nadi Shodhana (12 rounds)', 'icon': 'https://img.icons8.com/color/48/yoga.png'},
            {'time': '7:30 AM', 'activity': '250 ml warm water with 5 ml (1 tsp) lemon + 5 g honey', 'icon': 'https://img.icons8.com/fluency/48/citrus.png'},
            {'time': '8:00 AM', 'activity': 'Warm Indian breakfast (~350–400 kcal) + 300 mg Brahmi', 'icon': 'https://img.icons8.com/fluency/48/breakfast.png'},
            {'time': '12:30 PM', 'activity': 'Main balanced Indian lunch (largest meal, ~550 kcal)', 'icon': 'https://img.icons8.com/fluency/48/meal.png'},
            {'time': '4:30 PM', 'activity': '15 min walk (~1,500 steps) + 200 ml herbal kadha/neer mor', 'icon': 'https://img.icons8.com/fluency/48/walking.png'},
            {'time': '7:00 PM', 'activity': 'Light cooked dinner (~350 kcal), finish 3 hrs before sleep', 'icon': 'https://img.icons8.com/fluency/48/dinner.png'},
            {'time': '8:30 PM', 'activity': '15 min Trataka / Yoga Nidra + screens off (0 min screen)', 'icon': 'https://img.icons8.com/fluency/48/meditation-guru.png'},
            {'time': '9:15 PM', 'activity': '200 ml Ashwagandha Haldi Milk (3 g Ashwagandha)', 'icon': 'https://img.icons8.com/fluency/48/milk-bottle.png'},
            {'time': '10:00 PM', 'activity': 'Lights out for 8.0 hrs (480 min) uninterrupted sleep', 'icon': 'https://img.icons8.com/fluency/48/sleeping-in-bed.png'}
        ]

    elif stress_level == 'Medium':
        recommendations['ayurvedic_herbs'] = [
            {
                'name': 'Tulsi (Holy Basil / Ocimum sanctum)',
                'description': 'Everyday adaptogen that buffers afternoon cortisol spikes, supports respiratory immunity, and replaces extra caffeinated cups.',
                'dosage': '200 ml herbal infusion 2×/day (10:30 AM & 4:30 PM) OR 5 ml Tulsi drops/day',
                'products': [
                    'Organic India Tulsi Original Infusion (25 Tea Bags / 100 g)',
                    'Patanjali Divya Peya Herbal Tea (100 g)',
                    'Dabur Tulsi Drops (30 ml)'
                ],
                'recipe': 'Fresh Tulsi-Ginger Kadha: Simmer 6–8 fresh Tulsi leaves + 3 g (½ inch) crushed ginger + 2 crushed black peppercorns in 220 ml water for 4 min until 200 ml remains; strain and drink warm (no caffeine).',
                'icon': 'https://img.icons8.com/fluency/48/basil.png'
            },
            {
                'name': 'Ashwagandha (Withania somnifera)',
                'description': 'Restores steady daytime energy without jitters and deepens slow-wave sleep quality.',
                'dosage': '300 mg tablet/capsule once daily OR 2.5 g (½ tsp) churna at 9:15 PM',
                'products': [
                    'Himalaya Ashvagandha (60 Tablets)',
                    'Dabur Ashwagandha Churna (100 g)',
                    'Organic India Ashwagandha Capsules (60 Veg Caps, 400 mg)'
                ],
                'recipe': 'Cardamom Ashwagandha Milk: Whisk 2.5 g (½ tsp) Ashwagandha churna + 1 crushed green cardamom (0.3 g) into 200 ml warm milk; simmer 2 min and drink 45 min before sleep.',
                'icon': 'https://img.icons8.com/fluency/48/leaf.png'
            },
            {
                'name': 'Triphala (Amalaki, Bibhitaki, Haritaki)',
                'description': 'Gentle gut-brain axis cleanser that relieves stress-induced bloating, sluggish digestion, and morning heaviness.',
                'dosage': '3–5 g (1 tsp) churna OR 2 tablets (500 mg each) at bedtime',
                'products': [
                    'Dabur Triphala Churna (250 g)',
                    'Kottakkal Triphala Churna (100 g)',
                    'Baidyanath Triphala Tablets (120 Tabs)'
                ],
                'recipe': 'Triphala Warm Infusion: Stir 3 g (1 level tsp) Triphala churna into 150 ml warm water (45°C); let settle 2 min and drink 30 min before bed.',
                'icon': 'https://img.icons8.com/fluency/48/potted-plant.png'
            }
        ]

        recommendations['lifestyle_changes'] = [
            {
                'title': 'Structured Exercise (5 Days/Week × 35–45 Min)',
                'description': 'Combine 30 min brisk walking (5 km/h, ~3,500 steps) + 15 min yoga/stretching on 5 days/week to hit 8,000+ daily steps.',
                'icon': 'https://img.icons8.com/fluency/48/exercise.png'
            },
            {
                'title': 'Micro Breathing Resets (5 Min Every 2 Hours)',
                'description': 'Perform 10 slow breaths (4 sec inhale, 6 sec exhale = 1 min; repeat 5 min) at 11:00 AM, 2:00 PM, and 5:00 PM.',
                'icon': 'https://img.icons8.com/fluency/48/alarm-clock.png'
            },
            {
                'title': 'Post-Dinner Shatapavali Walk (20 Min / ~2,000 Steps)',
                'description': 'Walk gently indoors or outdoors for 15–20 min (1,500–2,000 steps) starting 15 min after dinner to aid digestion and sleep onset.',
                'icon': 'https://img.icons8.com/fluency/48/walking.png'
            }
        ]

        recommendations['yoga_practices'] = [
            {
                'name': 'Surya Namaskar (Sun Salutation)',
                'description': '12-posture rhythmic flow that builds cardiovascular stamina, opens stiff hips/shoulders, and lifts mood.',
                'duration': '6–10 rounds in morning (12–15 min total, ~90 sec/round)',
                'video_id': '2iCFDlaGL8w',
                'video_title': 'Surya Namaskar Step-by-Step Guide | The Yoga Institute',
                'video_url': 'https://www.youtube.com/watch?v=2iCFDlaGL8w',
                'icon': 'https://img.icons8.com/color/48/yoga.png'
            },
            {
                'name': 'Bhujangasana (Cobra Pose)',
                'description': 'Gentle thoracic backbend that reverses desk slouching, expands lung capacity, and relieves chest tightness.',
                'duration': '3 sets × 30 sec hold (5 min total) • 15 sec rest between sets',
                'video_id': 'lCrVGXareqY',
                'video_title': 'Bhujangasana (Cobra Pose) for Beginners',
                'video_url': 'https://www.youtube.com/watch?v=lCrVGXareqY',
                'icon': 'https://img.icons8.com/fluency/48/stretching.png'
            },
            {
                'name': 'Bhramari Pranayama (Humming Bee Breath)',
                'description': 'Soothing acoustic vibration stimulates the vagus nerve and lowers mental tension within minutes.',
                'duration': '9–12 rounds (6–10 min) • 4s inhale : 8–10s steady hum exhale',
                'video_id': 'jHAa1B0XctU',
                'video_title': 'Bee Breath | Bhramari Pranayama - Yoga With Adriene',
                'video_url': 'https://www.youtube.com/watch?v=jHAa1B0XctU',
                'icon': 'https://img.icons8.com/fluency/48/meditation-guru.png'
            }
        ]

        recommendations['dietary_tips'] = {
            'north_indian': [
                {
                    'tip': 'Breakfast (8:00 AM)',
                    'foods': [
                        'Vegetable Poha: 150 g Kanda-Matar Poha + 15 g roasted peanuts + ½ fresh lemon',
                        'OR Besan Chilla: 2 chillas (60 g besan + 50 g grated lauki/palak) cooked in 1 tsp (5 g) ghee',
                        'Morning Beverage: ≤ 1 cup (150 ml) chai/coffee before 12:00 PM'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/breakfast.png'
                },
                {
                    'tip': 'Lunch (12:30 PM • ~550 kcal)',
                    'foods': [
                        'Multigrain / Jowar Rotis: 2 rotis (60 g flour)',
                        'Steamed Rice: 100 g cooked jeera or plain rice',
                        'Toor / Moong Dal: 150 ml tempered with ½ tsp ghee & cumin',
                        'Seasonal Sabzi: 150 g bhindi, tori, or palak sabzi',
                        'Fresh Kachumber Salad: 100 g cucumber, carrot & tomato'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/meal.png'
                },
                {
                    'tip': 'Hydration & Caffeine Cap',
                    'foods': [
                        'Daily Water Target: 2,500 ml (2.5 L) warm or room-temperature water',
                        'Jeera-Saunf Infusion: Infuse 1,000 ml water with 1 tsp (3 g) cumin + 1 tsp (3 g) fennel',
                        'Caffeine Limit: Max 1 cup (150 ml) before 12:00 PM; 200 ml Tulsi-Ginger tea at 4:30 PM'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/water.png'
                },
                {
                    'tip': 'Dinner (7:30 PM)',
                    'foods': [
                        'Palak Moong Khichdi: 180 g cooked with 1 tsp (5 g) cow ghee',
                        'OR Light Roti & Sabzi: 2 small phulkas (50 g) + 150 g paneer-peas or ghiya sabzi',
                        'Warm Jeera Soup: 150 ml clear vegetable-cumin broth'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/dinner.png'
                }
            ],
            'south_indian': [
                {
                    'tip': 'Breakfast (8:00 AM)',
                    'foods': [
                        'Moong Dal Pesarattu: 2 crisp dosas (~140 g) OR 2 Ragi/Oats Idlis (120 g)',
                        'Coconut-Coriander Chutney: 30 g (2 tbsp) freshly ground chutney',
                        'Vegetable Sambar: 150 ml warm drumstick/carrot sambar'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/breakfast.png'
                },
                {
                    'tip': 'Lunch (12:30 PM • ~550 kcal)',
                    'foods': [
                        'Matta / Sona Masoori Rice: 150 g cooked rice',
                        'Paruppu / Sambar: 150 ml lentil sambar',
                        'Poriyal: 120 g steamed beans & carrot tossed with 1 tbsp (10 g) grated coconut',
                        'Rasam & Mor: 100 ml warm pepper rasam + 100 ml spiced buttermilk'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/meal.png'
                },
                {
                    'tip': 'Hydration & Caffeine Cap',
                    'foods': [
                        'Jeeragam Water: Sip 2,500 ml (2.5 L) boiled cumin water (1 tsp cumin per 1,000 ml)',
                        'Filter Coffee Cap: Max 1 small cup (120–150 ml) before 12:00 PM',
                        'Evening Herbal Drink (4:30 PM): 200 ml warm Tulsi or Sukku Malli tea'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/water.png'
                },
                {
                    'tip': 'Dinner (7:30 PM)',
                    'foods': [
                        'Ragi / Godhuma Dosas: 2 thin dosas (~130 g) with 120 ml light vegetable kurma/sambar',
                        'OR Godhuma Rava Upma: 180 g vegetable broken-wheat upma',
                        'Warm Rasam: 100 ml light tomato-cumin rasam'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/dinner.png'
                }
            ]
        }

        recommendations['meditation_techniques'] = [
            {
                'technique': 'Mindful Breath Counting (Anapana)',
                'description': 'Count each exhale from 1 to 10 without forcing the breath; restart at 1 if distracted.',
                'duration': '15 min daily (approx. 90–110 breaths)',
                'icon': 'https://img.icons8.com/fluency/48/meditation-guru.png'
            },
            {
                'technique': 'Progressive Body Scan (Foot to Crown)',
                'description': 'Spend 45–60 sec relaxing each of 12 major muscle groups sequentially before sleeping.',
                'duration': '12–15 min in bed before sleep',
                'icon': 'https://img.icons8.com/fluency/48/spa.png'
            }
        ]

        recommendations['daily_routine'] = [
            {'time': '6:00 AM', 'activity': 'Wake up & drink 250 ml warm jeera/plain water', 'icon': 'https://img.icons8.com/fluency/48/sunrise.png'},
            {'time': '6:30 AM', 'activity': 'Surya Namaskar (8 rounds, 15 min) + Bhramari (10 rounds)', 'icon': 'https://img.icons8.com/color/48/yoga.png'},
            {'time': '8:00 AM', 'activity': 'Balanced Indian breakfast (~350–400 kcal) + ≤1 cup tea/coffee', 'icon': 'https://img.icons8.com/fluency/48/breakfast.png'},
            {'time': '12:30 PM', 'activity': 'Wholesome Indian lunch (~550 kcal) + 10 min walk (~1,000 steps)', 'icon': 'https://img.icons8.com/fluency/48/meal.png'},
            {'time': '4:30 PM', 'activity': '200 ml Tulsi-Ginger kadha + 5 min breathing reset', 'icon': 'https://img.icons8.com/fluency/48/tea.png'},
            {'time': '5:30 PM', 'activity': '30–40 min brisk walk/workout (~3,500–4,000 steps)', 'icon': 'https://img.icons8.com/fluency/48/exercise.png'},
            {'time': '7:30 PM', 'activity': 'Light cooked dinner (~350 kcal) + 20 min post-dinner walk', 'icon': 'https://img.icons8.com/fluency/48/dinner.png'},
            {'time': '9:15 PM', 'activity': '200 ml Ashwagandha/Triphala + screens off (≤30 min evening screen)', 'icon': 'https://img.icons8.com/fluency/48/meditation-guru.png'},
            {'time': '10:00 PM', 'activity': 'Sleep for 7.5–8.0 hrs (450–480 min)', 'icon': 'https://img.icons8.com/fluency/48/sleeping-in-bed.png'}
        ]

    else:  # Low stress
        recommendations['ayurvedic_herbs'] = [
            {
                'name': 'Tulsi (Holy Basil) Daily Tonic',
                'description': 'Maintains healthy cortisol balance, sharpens focus, and supports immune resilience.',
                'dosage': '150–200 ml infusion 1–2×/day',
                'products': [
                    'Organic India Tulsi Green Tea / Original (25 Bags)',
                    'Dabur Tulsi Drops (30 ml — 3 drops in 200 ml water)'
                ],
                'recipe': 'Morning Tulsi-Mint Infusion: Steep 5 Tulsi leaves + 4 mint leaves + 1 g grated ginger in 200 ml hot water for 4 min; sip at 10:30 AM.',
                'icon': 'https://img.icons8.com/fluency/48/basil.png'
            },
            {
                'name': 'Amla (Indian Gooseberry / Amalaki)',
                'description': 'Potent Rasayana rich in Vitamin C (~600 mg/100 g) and polyphenols for sustained vitality and recovery.',
                'dosage': '15–20 ml fresh Amla juice OR 10 g (1 tsp) Chyawanprash daily',
                'products': [
                    'Patanjali Amla Swaras (500 ml)',
                    'Dabur Chyawanprash Awaleha (500 g)',
                    'Organic India Amalaki Capsules (60 Veg Caps, 500 mg)'
                ],
                'recipe': 'Morning Amla Shot: Dilute 20 ml (4 tsp) Amla juice in 100 ml lukewarm water with 1 pinch roasted cumin; drink 20 min before breakfast.',
                'icon': 'https://img.icons8.com/fluency/48/citrus.png'
            }
        ]

        recommendations['lifestyle_changes'] = [
            {
                'title': 'Protect Your Sleep Window (7.5–8.0 Hrs)',
                'description': 'Keep bedtime variance within ±30 min (target 10:00–10:30 PM) and wake-up within ±30 min (6:00–6:30 AM) all 7 days.',
                'icon': 'https://img.icons8.com/fluency/48/calendar.png'
            },
            {
                'title': 'Sustained Activity (8,000–10,000 Steps/Day)',
                'description': 'Maintain 4–5 workout sessions/week (30–45 min each) plus 8,000+ daily steps to keep stress hormones low.',
                'icon': 'https://img.icons8.com/fluency/48/exercise.png'
            },
            {
                'title': 'Weekly Digital Sabbath (2 Hrs Screen-Free)',
                'description': 'Keep pre-bed screen time ≤ 30 min daily and take one 2-hour screen-free outdoor block every weekend.',
                'icon': 'https://img.icons8.com/fluency/48/idea.png'
            }
        ]

        recommendations['yoga_practices'] = [
            {
                'name': 'Surya Namaskar (Vitality Flow)',
                'description': 'Keep your metabolic fire (Agni), spinal mobility, and mental clarity strong with daily sun salutations.',
                'duration': '8–12 rounds daily (15–20 min total)',
                'video_id': '2iCFDlaGL8w',
                'video_title': 'Surya Namaskar Step-by-Step Guide | The Yoga Institute',
                'video_url': 'https://www.youtube.com/watch?v=2iCFDlaGL8w',
                'icon': 'https://img.icons8.com/color/48/yoga.png'
            },
            {
                'name': 'Kapalabhati & Anulom Vilom Pranayama',
                'description': 'Energizing cleansing breaths (Kapalabhati) followed by balancing alternate-nostril breathing on an empty stomach.',
                'duration': '3 rounds × 30 strokes Kapalabhati (5 min) + 10 min Anulom Vilom',
                'video_id': '52TOhE94fEg',
                'video_title': 'How to do Kapalbhati: Step-by-Step Tutorial | Dr. Hansaji',
                'video_url': 'https://www.youtube.com/watch?v=52TOhE94fEg',
                'icon': 'https://img.icons8.com/fluency/48/meditation-guru.png'
            }
        ]

        recommendations['dietary_tips'] = {
            'north_indian': [
                {
                    'tip': 'Breakfast (8:00 AM)',
                    'foods': [
                        'Stuffed Methi / Gobi Paratha: 1–2 parathas (80 g whole-wheat atta + 50 g methi/gobhi) cooked with 1 tsp (5 g) ghee',
                        'Homemade Dahi: 100 g fresh curd + ½ tsp roasted jeera powder',
                        'Soaked Seeds/Nuts: 1 tsp (5 g) pumpkin seeds + 4 almonds'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/breakfast.png'
                },
                {
                    'tip': 'Lunch (12:30 PM • ~600 kcal)',
                    'foods': [
                        'Whole-Wheat Rotis: 2 rotis (60 g)',
                        'Steamed Rice: 100 g basmati or brown rice',
                        'Protein Dal / Curry: 150 ml Rajma, Chana, or Toor Dal',
                        'Seasonal Sabzi: 150 g cooked mixed vegetables',
                        'Salad & Chaas: 100 g fresh salad + 150 ml jeera chaas'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/meal.png'
                },
                {
                    'tip': 'Afternoon Snack (4:30 PM)',
                    'foods': [
                        'Roasted Makhana: 25 g foxnuts dry-roasted in ½ tsp (2.5 g) ghee + 1 pinch rock salt',
                        'Herbal Infusion: 200 ml warm Tulsi-Mint tea'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/salad.png'
                },
                {
                    'tip': 'Dinner (7:30 PM)',
                    'foods': [
                        'Moong Dal Chilla: 2 chillas (80 g) OR 150 g stir-fried palak paneer + 1 phulka (30 g)',
                        'Warm Shorba: 200 ml tomato-coriander soup'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/vegetarian-food.png'
                }
            ],
            'south_indian': [
                {
                    'tip': 'Breakfast (8:00 AM)',
                    'foods': [
                        'Appams / Idlis: 2–3 fermented rice-coconut appams (~140 g) OR 3 idlis (180 g)',
                        'Vegetable Stew / Sambar: 150 ml mild coconut-milk stew or sambar',
                        'Morning Amla Shot: 20 ml Amla juice in 100 ml water (pre-breakfast)'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/breakfast.png'
                },
                {
                    'tip': 'Lunch (12:30 PM • ~600 kcal)',
                    'foods': [
                        'Steamed Rice: 150 g Sona Masoori or Matta rice',
                        'Sambar / Kuzhambu: 150 ml warm lentil-vegetable sambar',
                        'Avial & Thoran: 120 g Avial (coconut-curd veggies) + 100 g Poriyal/Thoran',
                        'Rasam & Mor: 100 ml Rasam + 150 ml spiced buttermilk'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/meal.png'
                },
                {
                    'tip': 'Afternoon Snack (4:30 PM)',
                    'foods': [
                        'Chana / Green-Gram Sundal: 60 g steamed legumes tempered with curry leaves & 1 tbsp (10 g) grated coconut',
                        'Herbal Brew: 200 ml warm Sukku Malli (ginger-coriander) tea'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/salad.png'
                },
                {
                    'tip': 'Dinner (7:30 PM)',
                    'foods': [
                        'Adai / Ragi Dosas: 2 protein-rich dosas (~140 g)',
                        'Mint-Coriander Chutney: 40 g fresh chutney',
                        'Pepper Rasam: 150 ml warm milagu rasam'
                    ],
                    'icon': 'https://img.icons8.com/fluency/48/vegetarian-food.png'
                }
            ]
        }

        recommendations['meditation_techniques'] = [
            {
                'technique': 'Maintain Daily Awareness Practice',
                'description': 'Continue 15 min silent sitting meditation at the same morning hour to sustain parasympathetic tone.',
                'duration': '15 min daily (morning)',
                'icon': 'https://img.icons8.com/fluency/48/meditation-guru.png'
            },
            {
                'technique': 'Gratitude & Metta Reflection',
                'description': 'Write or reflect on 3 specific daily moments of gratitude before sleep for 10 min.',
                'duration': '10 min before bedtime (3 items)',
                'icon': 'https://img.icons8.com/fluency/48/like.png'
            }
        ]

        recommendations['daily_routine'] = [
            {'time': '6:00 AM', 'activity': 'Wake up + 250 ml warm water & 20 ml Amla shot', 'icon': 'https://img.icons8.com/fluency/48/sunrise.png'},
            {'time': '6:30 AM', 'activity': 'Surya Namaskar (10 rounds, 15 min) + 15 min Pranayama/Meditation', 'icon': 'https://img.icons8.com/color/48/yoga.png'},
            {'time': '8:00 AM', 'activity': 'Wholesome Indian breakfast (~400 kcal)', 'icon': 'https://img.icons8.com/fluency/48/breakfast.png'},
            {'time': '12:30 PM', 'activity': 'Balanced Sattvic Indian lunch (~600 kcal)', 'icon': 'https://img.icons8.com/fluency/48/meal.png'},
            {'time': '4:30 PM', 'activity': '200 ml Tulsi tea + light Indian snack (25–60 g)', 'icon': 'https://img.icons8.com/fluency/48/tea.png'},
            {'time': '6:00 PM', 'activity': '40 min brisk walk/exercise (hit 8,000+ daily steps)', 'icon': 'https://img.icons8.com/fluency/48/exercise.png'},
            {'time': '7:30 PM', 'activity': 'Light cooked dinner (~350–400 kcal)', 'icon': 'https://img.icons8.com/fluency/48/dinner.png'},
            {'time': '9:30 PM', 'activity': '10 min gratitude reflection & screens off', 'icon': 'https://img.icons8.com/fluency/48/meditation-guru.png'},
            {'time': '10:30 PM', 'activity': 'Restful sleep (7.5–8.0 hrs)', 'icon': 'https://img.icons8.com/fluency/48/sleeping-in-bed.png'}
        ]

    # Build Personalized Insights directly from parameters that need improvement (with exact numbers & measurements)
    plan = compute_improved_parameters(input_data, stress_level)
    improvement_guidance = {
        'Sleep Duration': (
            'Increase nightly sleep to {after} ({mins} min). Move lights-out 30 min earlier every 3 days and avoid naps > 20 min.',
            'https://img.icons8.com/fluency/48/sleep.png'
        ),
        'Sleep Quality': (
            'Raise sleep quality to {after}. Keep room at 18–21°C, dim lights below 50 lux 45 min pre-bed, and drink 200 ml warm spiced milk.',
            'https://img.icons8.com/fluency/48/sleeping-in-bed.png'
        ),
        'Night Interruptions': (
            'Reduce wake-ups to {after}. Stop fluids 90 min before bed (max 100 ml sips) and practice 10 min Nadi Shodhana.',
            'https://img.icons8.com/fluency/48/alarm-clock.png'
        ),
        'Bedtime': (
            'Shift bedtime earlier to {after} ({delta}). Start your screen-free wind-down at 9:15 PM.',
            'https://img.icons8.com/fluency/48/sleeping-in-bed.png'
        ),
        'Wake-up Time': (
            'Anchor wake-up at {after} ({delta}). Get 15 min outdoor sunlight within 30 min of waking + drink 250 ml warm water.',
            'https://img.icons8.com/fluency/48/sunrise.png'
        ),
        'Caffeine Intake': (
            'Cap caffeine at {after} (≤ 150–200 ml) before 12:00 PM; replace extra cups with 200 ml Tulsi or Jeera-Ginger kadha.',
            'https://img.icons8.com/fluency/48/coffee.png'
        ),
        'Exercise Frequency': (
            'Build up to {after} ({delta}) with 35–45 min brisk walking (5 km/h) or 8 rounds of Surya Namaskar.',
            'https://img.icons8.com/fluency/48/exercise.png'
        ),
        'Screen Time': (
            'Cut pre-bed screen use to ≤ {after} ({delta}). Keep the final 60–90 min before bed device-free or brightness ≤ 25%.',
            'https://img.icons8.com/fluency/48/smartphone-tablet.png'
        ),
        'Steps Per Day': (
            'Reach {after} ({delta}) by adding a 15-min post-lunch walk (~1,500 steps) + a 20-min post-dinner walk (~2,000 steps).',
            'https://img.icons8.com/fluency/48/walking.png'
        )
    }

    personalized_tips = []
    for item in plan['items']:
        if item['changed'] and item['name'] in improvement_guidance:
            tmpl, icon = improvement_guidance[item['name']]
            mins = int(round(item['after'] * 60)) if item['name'] == 'Sleep Duration' else 0
            personalized_tips.append({
                'category': item['name'],
                'current': item['before_display'],
                'target': item['after_display'],
                'delta': item['delta_display'],
                'tip': tmpl.format(after=item['after_display'], delta=item['delta_display'], mins=mins),
                'icon': icon
            })

    dosha = (input_data.get('dosha') or 'Auto').strip()
    dosha_guidance = {
        'Vata': (
            'Vata Pacifying Care',
            'Prioritize 15 ml warm sesame oil Abhyanga, cooked warm meals with 1 tsp ghee, and bedtime by 10:00 PM; avoid cold/raw salads at night.',
            'https://img.icons8.com/fluency/48/wind.png'
        ),
        'Pitta': (
            'Pitta Cooling Care',
            'Use 15 ml coconut oil scalp/foot massage, cooling Brahmi/Amla (20 ml), and avoid spicy/sour late dinners after 7:30 PM.',
            'https://img.icons8.com/fluency/48/fire-element.png'
        ),
        'Kapha': (
            'Kapha Energizing Care',
            'Do 10–12 brisk Surya Namaskar rounds before 7:30 AM, 200 ml warm ginger-tulsi kadha, and aim for 9,000+ daily steps.',
            'https://img.icons8.com/fluency/48/water-element.png'
        )
    }
    if dosha in dosha_guidance:
        cat, msg, icon = dosha_guidance[dosha]
        personalized_tips.append({
            'category': cat,
            'current': f'{dosha} Dosha',
            'target': 'Balanced Prakriti',
            'delta': 'Dosha Plan',
            'tip': msg,
            'icon': icon
        })

    if not personalized_tips:
        personalized_tips.append({
            'category': 'All Lifestyle Metrics Optimal',
            'current': f"{input_data.get('sleep_duration', 7.5)} hrs sleep • {input_data.get('steps_per_day', 8000):,} steps",
            'target': 'Maintain Current Targets',
            'delta': 'Optimal',
            'tip': 'Every tracked lifestyle parameter already meets target thresholds (≥ 7.5 hrs sleep, ≤ 30 min screen, ≤ 1 cup caffeine, ≥ 8,000 steps/day). Keep this consistency!',
            'icon': 'https://img.icons8.com/fluency/48/checkmark.png'
        })

    recommendations['personalized_tips'] = personalized_tips

    return recommendations

@prediction_bp.route('/api/quick-predict', methods=['POST'])
@login_required
def quick_predict():
    """API endpoint for quick predictions"""
    if not models_loaded:
        return jsonify({'error': 'Model not available'}), 500
    
    data = request.json
    
    try:
        input_data = {
            'Sleep_Duration': float(data['sleep_duration']),
            'Sleep_Quality': int(data['sleep_quality']),
            'Caffeine_Intake': int(data['caffeine_intake']),
            'Exercise_Frequency': int(data['exercise_frequency']),
            'Screen_Time_Before_Bed': int(data['screen_time']),
            'Age': int(data['age']),
            'Night_Interruptions': int(data['night_interruptions']),
            'Steps_per_Day': int(data['steps_per_day']),
            'Bedtime_Hour': time_to_hour(data['bedtime']),
            'Wakeup_Hour': time_to_hour(data['wakeup_time'])
        }
        
        df_input = pd.DataFrame([input_data])
        input_scaled = scaler.transform(df_input)
        raw_pred = xgb_model.predict(input_scaled)[0]
        raw_stress = STRESS_LABELS.get(raw_pred, 'Unknown')
        raw_probs = xgb_model.predict_proba(input_scaled)[0]

        # Apply rule-based adjustments for edge cases
        stress_level = adjust_prediction_based_on_rules(input_data, raw_stress)
        probabilities = get_output_probabilities(raw_probs, raw_stress, stress_level)

        daily_logs = _get_user_daily_logs_safe(current_user.id)
        dosha_info = predict_dosha({
            'sleep_duration': data.get('sleep_duration'),
            'sleep_quality': data.get('sleep_quality'),
            'caffeine_intake': data.get('caffeine_intake'),
            'exercise_frequency': data.get('exercise_frequency'),
            'exercise_duration': data.get('exercise_duration'),
            'water_intake_liters': data.get('water_intake_liters'),
            'screen_time': data.get('screen_time'),
            'night_interruptions': data.get('night_interruptions'),
            'steps_per_day': data.get('steps_per_day'),
            'bedtime': data.get('bedtime'),
            'wakeup_time': data.get('wakeup_time'),
            'diet_habits': data.get('diet_habits'),
            'food_diet_notes': data.get('food_diet_notes'),
            'routine_consistency': data.get('routine_consistency'),
            'health_status': data.get('health_status'),
        }, daily_logs)

        return jsonify({
            'stress_level': stress_level,
            'probabilities': probabilities,
            'dosha': dosha_info['dosha'],
            'dosha_scores': dosha_info['scores'],
            'dosha_reason': dosha_info['reason'],
            'rule_adjusted': stress_level != raw_stress,
            'message': f'Your predicted stress level is {stress_level}'
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 400
from datetime import datetime
from flask import Blueprint, flash, jsonify, redirect, render_template, request, Response, url_for
from flask_login import current_user, login_required
import pandas as pd

from models.weekly_cycle import WeeklyCycleStore
from routes.prediction import (
    STRESS_LABELS,
    adjust_prediction_based_on_rules,
    get_output_probabilities,
    models_loaded,
    scaler,
    time_to_hour,
    xgb_model,
)
from services.dosha_predictor import predict_dosha
from services.weekly_analytics import build_trackable_recommendations, compute_weekly_analytics
from services.weekly_pdf import generate_weekly_pdf


weekly_bp = Blueprint('weekly', __name__)


def _parse_assessment_form(form_data):
    """Extract and validate Day 1 / Day 7 assessment inputs."""
    sleep_duration = float(form_data.get('sleep_duration', ''))
    sleep_quality = int(form_data.get('sleep_quality', ''))
    caffeine_intake = int(form_data.get('caffeine_intake', ''))
    exercise_frequency = int(form_data.get('exercise_frequency', ''))
    exercise_duration = int(form_data.get('exercise_duration', 30))
    water_intake_liters = float(form_data.get('water_intake_liters', 2.0))
    screen_time = int(form_data.get('screen_time', ''))
    age = int(form_data.get('age', ''))
    night_interruptions = int(form_data.get('night_interruptions', ''))
    steps_per_day = int(form_data.get('steps_per_day', ''))
    bedtime = (form_data.get('bedtime') or '22:30').strip()
    wakeup_time = (form_data.get('wakeup_time') or '06:30').strip()
    dosha = (form_data.get('dosha') or 'Auto').strip()
    diet_habits = (form_data.get('diet_habits') or 'Balanced Indian Sattvic').strip()
    food_diet_notes = (form_data.get('food_diet_notes') or '').strip()
    routine_consistency = (form_data.get('routine_consistency') or 'Mostly Consistent').strip()
    health_status = (form_data.get('health_status') or 'Normal / Steady').strip()

    if not (0 <= sleep_duration <= 24):
        raise ValueError('Sleep duration must be between 0 and 24 hours.')
    if not (0 <= sleep_quality <= 10):
        raise ValueError('Sleep quality must be between 0 and 10.')
    if not (0 <= caffeine_intake <= 20):
        raise ValueError('Caffeine intake must be between 0 and 20 cups.')
    if not (0 <= exercise_frequency <= 7):
        raise ValueError('Exercise frequency must be between 0 and 7 days/week.')
    if not (0 <= exercise_duration <= 300):
        raise ValueError('Exercise duration must be between 0 and 300 minutes/day.')
    if not (0 <= water_intake_liters <= 10):
        raise ValueError('Water intake must be between 0 and 10 liters/day.')
    if screen_time < 0:
        raise ValueError('Screen time cannot be negative.')
    if not (10 <= age <= 120):
        raise ValueError('Age must be between 10 and 120.')
    if not (0 <= night_interruptions <= 20):
        raise ValueError('Night interruptions must be between 0 and 20.')
    if not (0 <= steps_per_day <= 50000):
        raise ValueError('Steps per day must be between 0 and 50,000.')

    model_input = {
        'Sleep_Duration': sleep_duration,
        'Sleep_Quality': sleep_quality,
        'Caffeine_Intake': caffeine_intake,
        'Exercise_Frequency': exercise_frequency,
        'Screen_Time_Before_Bed': screen_time,
        'Age': age,
        'Night_Interruptions': night_interruptions,
        'Steps_per_Day': steps_per_day,
        'Bedtime_Hour': time_to_hour(bedtime),
        'Wakeup_Hour': time_to_hour(wakeup_time),
    }

    readable_input = {
        'sleep_duration': sleep_duration,
        'sleep_quality': sleep_quality,
        'caffeine_intake': caffeine_intake,
        'exercise_frequency': exercise_frequency,
        'exercise_duration': exercise_duration,
        'water_intake_liters': water_intake_liters,
        'screen_time': screen_time,
        'age': age,
        'night_interruptions': night_interruptions,
        'steps_per_day': steps_per_day,
        'bedtime': bedtime,
        'wakeup_time': wakeup_time,
        'dosha': dosha,
        'diet_habits': diet_habits,
        'food_diet_notes': food_diet_notes,
        'routine_consistency': routine_consistency,
        'health_status': health_status,
    }
    return model_input, readable_input


def _predict_stress(model_input):
    """Run XGBoost model + rule adjustments for Day 1 / Day 7 assessment."""
    if not models_loaded:
        raise RuntimeError('ML prediction model is not loaded.')
    df_input = pd.DataFrame([model_input])
    input_scaled = scaler.transform(df_input)
    raw_pred = xgb_model.predict(input_scaled)[0]
    raw_stress = STRESS_LABELS.get(raw_pred, 'Medium')
    raw_probs = xgb_model.predict_proba(input_scaled)[0]
    final_stress = adjust_prediction_based_on_rules(model_input, raw_stress)
    probabilities = get_output_probabilities(raw_probs, raw_stress, final_stress)
    return final_stress, probabilities, (final_stress != raw_stress)


def build_weekly_context(user_id, cycle_id=None, start_new=False, requested_tab=None):
    """Build complete context for the Home Daily Stress Tracker & standalone /weekly view."""
    cycles = WeeklyCycleStore.get_user_cycles(user_id)
    bundle = None if start_new else WeeklyCycleStore.get_cycle_bundle(user_id, cycle_id=cycle_id)

    analytics = None
    day_slots = []
    default_day_number = 2
    logs_map = {}
    live_dosha = None

    if bundle:
        plan = bundle['plan']
        day1 = bundle.get('day1')
        day7 = bundle.get('day7')
        logs = bundle.get('daily_logs', [])
        logs_map = {int(l['day_number']): l for l in logs}
        day_dates = plan.get('day_dates', {})
        base_input = (day7 or day1 or {}).get('input_data', {})
        live_dosha = plan.get('dosha_prediction') or predict_dosha(base_input, logs)

        day_slots.append({
            'day': 1,
            'title': 'Day 1 Baseline',
            'date': day_dates.get('1', ''),
            'status': 'completed' if day1 else 'pending',
            'badge': day1['stress_level'] if day1 else 'Start',
        })
        for d in range(2, 7):
            log = logs_map.get(d)
            day_slots.append({
                'day': d,
                'title': f'Day {d} Log',
                'date': (log.get('log_date') if log else day_dates.get(str(d), '')),
                'status': 'completed' if log else 'missing',
                'badge': log['mood'] if log else 'Not Logged',
            })
        day_slots.append({
            'day': 7,
            'title': 'Day 7 Final',
            'date': (day7.get('assessment_date') if day7 else day_dates.get('7', '')),
            'status': 'completed' if day7 else ('ready' if day1 else 'locked'),
            'badge': day7['stress_level'] if day7 else 'Final Check',
        })

        for d in range(2, 7):
            if d not in logs_map:
                default_day_number = d
                break

        if day1 and day7:
            if bundle.get('weekly_report') and bundle['weekly_report'].get('analytics'):
                analytics = bundle['weekly_report']['analytics']
            else:
                analytics = compute_weekly_analytics(bundle)
                WeeklyCycleStore.save_weekly_report(
                    user_id, bundle['cycle_id'], day1['id'], day7['id'], analytics
                )

    if requested_tab in ('day1', 'daily', 'day7', 'analytics'):
        active_tab = requested_tab
    elif not bundle:
        active_tab = 'day1'
    elif analytics:
        active_tab = 'analytics'
    elif len(logs_map) >= 5:
        active_tab = 'day7'
    else:
        active_tab = 'daily'

    return {
        'weekly_cycles': cycles,
        'weekly_bundle': bundle,
        'weekly_analytics': analytics,
        'weekly_day_slots': day_slots,
        'weekly_logs_map': logs_map,
        'weekly_default_day': default_day_number,
        'weekly_active_tab': active_tab,
        'weekly_start_new': start_new,
        'weekly_dosha': live_dosha,
    }


def _redirect_target(tab=None, cycle_id=None):
    next_page = request.form.get('next_view') or 'home'
    params = {}
    if tab:
        params['tab'] = tab
    if cycle_id:
        params['cycle_id'] = cycle_id
    if next_page == 'weekly':
        return redirect(url_for('weekly.dashboard', **params))
    return redirect(url_for('main.home', **params) + '#daily-stress-tracker')


@weekly_bp.route('/weekly')
@login_required
def dashboard():
    cycle_id = request.args.get('cycle_id')
    start_new = request.args.get('new_cycle') == '1'
    tab = request.args.get('tab')
    ctx = build_weekly_context(current_user.id, cycle_id=cycle_id, start_new=start_new, requested_tab=tab)
    return render_template('weekly_dashboard.html', **ctx)


@weekly_bp.route('/weekly/day1', methods=['POST'])
@login_required
def submit_day1():
    try:
        model_input, readable_input = _parse_assessment_form(request.form)
        stress_level, probabilities, rule_adjusted = _predict_stress(model_input)
        dosha_result = predict_dosha(readable_input, [])
        readable_input['predicted_dosha'] = dosha_result['dosha']
        readable_input['dosha_scores'] = dosha_result['scores']
        readable_input['dosha_reason'] = dosha_result['reason']
        readable_input['dosha_prediction'] = dosha_result
        if readable_input.get('dosha') in ('Auto', '', None):
            readable_input['dosha'] = dosha_result['dosha']

        plan_items = build_trackable_recommendations(stress_level, readable_input)

        start_date_str = (request.form.get('start_date') or '').strip()
        start_date = None
        if start_date_str:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()

        created = WeeklyCycleStore.create_day1_cycle(
            user_id=current_user.id,
            input_data=readable_input,
            stress_level=stress_level,
            probabilities=probabilities,
            rule_adjusted=rule_adjusted,
            plan_items=plan_items,
            start_date=start_date,
        )
        WeeklyCycleStore.sync_dosha_across_records(current_user.id, created['cycle_id'], dosha_result)
        flash(
            f"Day 1 baseline saved! Stress Indicator: {stress_level} • Predicted Dosha: {dosha_result['dosha']}. "
            "Your Days 2–6 Daily Wellness Tracker is now open.",
            'success',
        )
        return _redirect_target(tab='daily', cycle_id=created['cycle_id'])
    except Exception as exc:
        flash(f"Could not save Day 1 assessment: {exc}", 'error')
        return _redirect_target(tab='day1')


@weekly_bp.route('/weekly/daily-log', methods=['POST'])
@login_required
def submit_daily_log():
    cycle_id = (request.form.get('cycle_id') or '').strip()
    try:
        day_number = int(request.form.get('day_number', 0))
        log_date = (request.form.get('log_date') or '').strip()
        if not log_date:
            raise ValueError('Please choose a valid log date.')

        bundle = WeeklyCycleStore.get_cycle_bundle(current_user.id, cycle_id=cycle_id)
        if not bundle:
            raise ValueError('No active 7-day cycle found. Complete Day 1 first.')

        plan_recs = bundle['plan'].get('recommendations', [])
        activity_statuses = {}
        for rec in plan_recs:
            val = request.form.get(f"activity_{rec['key']}")
            if val in ('completed', 'partial', 'not_completed'):
                activity_statuses[rec['key']] = val

        mood = (request.form.get('mood') or 'Neutral').strip()
        mood_score = int(request.form.get('mood_score', 3))
        if not (1 <= mood_score <= 5):
            raise ValueError('Mood score must be between 1 and 5.')

        sleep_duration = float(request.form.get('sleep_duration', 7.0))
        sleep_quality = int(request.form.get('sleep_quality', 5))
        exercise_duration = int(request.form.get('exercise_duration', 0))
        meditation_minutes = int(request.form.get('meditation_minutes', 0))
        yoga_minutes = int(request.form.get('yoga_minutes', 0))
        breathing_exercises = request.form.get('breathing_exercises') in ('yes', 'true', '1', 'on')
        breathing_minutes = int(request.form.get('breathing_minutes', 0) or 0)
        water_intake_liters = float(request.form.get('water_intake_liters', 2.0))
        diet_habits = (request.form.get('diet_habits') or 'Balanced Indian Sattvic').strip()
        food_notes = (request.form.get('food_notes') or '').strip()
        routine_status = (request.form.get('routine_status') or 'Followed Most').strip()
        health_status = (request.form.get('health_status') or 'Normal / Steady').strip()
        caffeine_cups = int(request.form.get('caffeine_cups', 0) or 0)
        screen_time = int(request.form.get('screen_time', 0))
        self_reported_stress = (request.form.get('self_reported_stress') or 'Medium').strip()
        notes = (request.form.get('notes') or '').strip()

        if not (0 <= sleep_duration <= 24) or not (0 <= sleep_quality <= 10):
            raise ValueError('Sleep duration (0–24h) or quality (0–10) out of range.')
        if exercise_duration < 0 or meditation_minutes < 0 or yoga_minutes < 0 or screen_time < 0 or water_intake_liters < 0:
            raise ValueError('Tracked activity durations, water intake, and screen time cannot be negative.')

        payload = {
            'sleep_duration': sleep_duration,
            'sleep_quality': sleep_quality,
            'exercise_duration': exercise_duration,
            'meditation_minutes': meditation_minutes,
            'yoga_minutes': yoga_minutes,
            'breathing_exercises': breathing_exercises,
            'breathing_minutes': breathing_minutes,
            'water_intake_liters': water_intake_liters,
            'diet_habits': diet_habits,
            'food_notes': food_notes,
            'routine_status': routine_status,
            'health_status': health_status,
            'caffeine_cups': caffeine_cups,
            'screen_time': screen_time,
            'mood': mood,
            'mood_score': mood_score,
            'self_reported_stress': self_reported_stress,
            'activity_statuses': activity_statuses,
            'notes': notes,
        }

        WeeklyCycleStore.upsert_daily_log(
            user_id=current_user.id,
            cycle_id=cycle_id,
            day_number=day_number,
            log_date=log_date,
            log_payload=payload,
        )
        updated_bundle = WeeklyCycleStore.get_cycle_bundle(current_user.id, cycle_id=cycle_id)
        dosha_result = predict_dosha(
            (updated_bundle.get('day1') or {}).get('input_data', {}),
            updated_bundle.get('daily_logs', []),
        )
        WeeklyCycleStore.sync_dosha_across_records(current_user.id, cycle_id, dosha_result)
        flash(
            f"Day {day_number} wellness log ({log_date}) saved! "
            f"Predicted Dosha updated everywhere to {dosha_result['dosha']} ({dosha_result['scores'][dosha_result['dosha']]}%).",
            'success',
        )
        return _redirect_target(tab='daily', cycle_id=cycle_id)
    except Exception as exc:
        flash(f"Could not save daily log: {exc}", 'error')
        return _redirect_target(tab='daily', cycle_id=cycle_id)


@weekly_bp.route('/weekly/day7', methods=['POST'])
@login_required
def submit_day7():
    cycle_id = (request.form.get('cycle_id') or '').strip()
    try:
        model_input, readable_input = _parse_assessment_form(request.form)
        stress_level, probabilities, rule_adjusted = _predict_stress(model_input)

        day7 = WeeklyCycleStore.save_day7_assessment(
            user_id=current_user.id,
            cycle_id=cycle_id,
            input_data=readable_input,
            stress_level=stress_level,
            probabilities=probabilities,
            rule_adjusted=rule_adjusted,
        )

        bundle = WeeklyCycleStore.get_cycle_bundle(current_user.id, cycle_id=cycle_id)
        dosha_result = predict_dosha(readable_input, (bundle or {}).get('daily_logs', []))
        WeeklyCycleStore.sync_dosha_across_records(current_user.id, cycle_id, dosha_result)
        bundle = WeeklyCycleStore.get_cycle_bundle(current_user.id, cycle_id=cycle_id)
        analytics = compute_weekly_analytics(bundle)
        WeeklyCycleStore.save_weekly_report(
            current_user.id, cycle_id, bundle['day1']['id'], day7['id'], analytics
        )

        flash(
            f"Day 7 Final Assessment saved ({stress_level} Stress • Predicted Dosha: {dosha_result['dosha']})! "
            "Your Weekly Comparative Analytics Dashboard & PDF Report are now unlocked.",
            'success',
        )
        return _redirect_target(tab='analytics', cycle_id=cycle_id)
    except Exception as exc:
        flash(f"Could not save Day 7 assessment: {exc}", 'error')
        return _redirect_target(tab='day7', cycle_id=cycle_id)


@weekly_bp.route('/weekly/analytics/<cycle_id>')
@login_required
def analytics_json(cycle_id):
    bundle = WeeklyCycleStore.get_cycle_bundle(current_user.id, cycle_id=cycle_id)
    if not bundle:
        return jsonify({'error': 'Cycle not found'}), 404
    if not bundle.get('day7'):
        return jsonify({'error': 'Weekly analytics unlock only after Day 7 final assessment is submitted.'}), 403
    analytics = compute_weekly_analytics(bundle)
    return jsonify(analytics)


@weekly_bp.route('/weekly/report/pdf')
@weekly_bp.route('/weekly/report/pdf/<cycle_id>')
@login_required
def download_weekly_pdf(cycle_id=None):
    bundle = WeeklyCycleStore.get_cycle_bundle(current_user.id, cycle_id=cycle_id)
    if not bundle or not bundle.get('day1') or not bundle.get('day7'):
        flash('Complete Day 1 and Day 7 assessments before downloading your Weekly PDF report.', 'warning')
        return redirect(url_for('main.home') + '#daily-stress-tracker')

    analytics = compute_weekly_analytics(bundle)
    WeeklyCycleStore.save_weekly_report(
        current_user.id, bundle['cycle_id'], bundle['day1']['id'], bundle['day7']['id'], analytics
    )
    user_name = getattr(current_user, 'full_name', '') or getattr(current_user, 'username', 'Wellness Member')
    pdf_bytes = generate_weekly_pdf(analytics, user_name)

    filename = f"weekly_wellness_report_{bundle['cycle_id']}.pdf"
    return Response(
        pdf_bytes,
        mimetype='application/pdf',
        headers={'Content-Disposition': f'attachment; filename={filename}'},
    )

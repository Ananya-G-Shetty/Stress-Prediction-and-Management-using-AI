"""
Dosha (Vata / Pitta / Kapha) prediction engine driven by Daily Stress Tracker logs
(food diet, daily routine, sleep, mood, hydration, exercise) and assessment inputs.
"""


DOSHA_PROFILES = {
    'Vata': {
        'element': 'Air & Space',
        'summary': 'Irregular meal/sleep timings, light or interrupted sleep, elevated mental restlessness or anxious mood, and lower hydration/grounding.',
        'care_tip': 'Warm, cooked, oily/ghee-rich meals at fixed times; 15 ml warm sesame oil Abhyanga; lights out by 10:00 PM.',
    },
    'Pitta': {
        'element': 'Fire & Water',
        'summary': 'Higher caffeine/spicy intake, intense screen exposure, driven or irritable mood patterns, and sharp mental heat.',
        'care_tip': 'Cooling foods (lauki, cucumber, coconut water, ghee); 15 ml coconut oil massage; avoid screens & spicy food late evening.',
    },
    'Kapha': {
        'element': 'Earth & Water',
        'summary': 'Heavy/sugary meals, longer sleep or daytime sluggishness, lower daily steps/exercise, and tired or low-energy mood.',
        'care_tip': 'Light, warm spiced meals (ginger, black pepper, millets); brisk morning Surya Namaskar (8–12 rounds) & 8,000+ steps.',
    },
}


def _f(val, default=None):
    if val is None or val == '':
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _parse_hour(val):
    if not val:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().upper()
    try:
        period = None
        if s.endswith('AM') or s.endswith('PM'):
            period = s[-2:]
            s = s[:-2].strip()
        h, m = map(int, s.split(':'))
        if period == 'AM' and h == 12:
            h = 0
        elif period == 'PM' and h != 12:
            h += 12
        return h + m / 60.0
    except Exception:
        return None


def predict_dosha(input_data=None, daily_logs=None):
    """
    Predict dominant Ayurvedic Dosha ('Vata', 'Pitta', 'Kapha') using:
      1. Daily Stress Tracker logs (Days 2-6 food diet, routine, sleep, mood, hydration, health)
      2. Current assessment / prediction lifestyle, food diet, and routine parameters.

    Returns dict: {
      'dosha': 'Vata'|'Pitta'|'Kapha',
      'scores': {'Vata': pct, 'Pitta': pct, 'Kapha': pct},
      'element': str,
      'reason': str,
      'source': 'Daily Stress Tracker + Lifestyle' | 'Lifestyle & Diet Inputs'
    }
    """
    data = input_data or {}
    logs = list(daily_logs or [])

    # Start with balanced baseline weights
    scores = {'Vata': 10.0, 'Pitta': 10.0, 'Kapha': 10.0}
    reasons = {'Vata': [], 'Pitta': [], 'Kapha': []}

    # --- 1. Score from current assessment / prediction inputs ---
    sd = _f(data.get('sleep_duration'))
    sq = _f(data.get('sleep_quality'))
    ni = _f(data.get('night_interruptions'))
    caf = _f(data.get('caffeine_intake'))
    ef = _f(data.get('exercise_frequency'))
    ed = _f(data.get('exercise_duration'))
    scr = _f(data.get('screen_time'))
    steps = _f(data.get('steps_per_day'))
    water = _f(data.get('water_intake_liters'))
    bed_h = _parse_hour(data.get('bedtime'))

    diet_habits = str(data.get('diet_habits') or '').lower()
    food_notes = str(data.get('food_diet_notes') or '').lower()
    routine_consistency = str(data.get('routine_consistency') or '').lower()
    health_status = str(data.get('health_status') or '').lower()

    if sd is not None:
        if sd < 6.0:
            scores['Vata'] += 18
            reasons['Vata'].append(f"short sleep ({sd}h)")
        elif sd > 8.5:
            scores['Kapha'] += 16
            reasons['Kapha'].append(f"extended sleep ({sd}h)")
        else:
            scores['Pitta'] += 6

    if ni is not None and ni >= 2:
        scores['Vata'] += 14 + min(ni * 2, 10)
        reasons['Vata'].append(f"{int(ni)} night awakenings")

    if sq is not None and sq <= 4:
        scores['Vata'] += 10
        scores['Pitta'] += 6

    if bed_h is not None:
        adj_bed = bed_h + 24.0 if bed_h < 6.0 else bed_h
        if adj_bed >= 23.5:
            scores['Vata'] += 12
            scores['Pitta'] += 8
            reasons['Vata'].append("late bedtime")

    if caf is not None:
        if caf >= 3:
            scores['Pitta'] += 18
            scores['Vata'] += 6
            reasons['Pitta'].append(f"{int(caf)} caffeine cups/day")
        elif caf == 0:
            scores['Kapha'] += 4

    if scr is not None and scr >= 90:
        scores['Pitta'] += 14
        scores['Vata'] += 8
        reasons['Pitta'].append(f"{int(scr)} min pre-bed screen time")

    if steps is not None and steps < 4500:
        scores['Kapha'] += 16
        reasons['Kapha'].append(f"low daily movement ({int(steps):,} steps)")
    elif steps is not None and steps >= 8000:
        scores['Pitta'] += 6

    if (ef is not None and ef <= 1) or (ed is not None and ed < 15):
        scores['Kapha'] += 14
        reasons['Kapha'].append("low exercise activity")

    if water is not None and water < 1.8:
        scores['Vata'] += 12
        reasons['Vata'].append(f"low hydration ({water}L)")

    # Food diet & health/routine signals from prediction form
    combined_diet = f"{diet_habits} {food_notes}"
    if any(k in combined_diet for k in ('skip', 'irregular', 'dry', 'fast', 'light', 'snack')):
        scores['Vata'] += 16
        reasons['Vata'].append("irregular/light meals")
    if any(k in combined_diet for k in ('spicy', 'fried', 'sour', 'coffee', 'tea', 'chili', 'hot')):
        scores['Pitta'] += 18
        reasons['Pitta'].append("spicy/stimulating food pattern")
    if any(k in combined_diet for k in ('heavy', 'sugar', 'sweet', 'dairy', 'rice', 'late')):
        scores['Kapha'] += 18
        reasons['Kapha'].append("heavy/sweet food pattern")
    if 'sattvic' in combined_diet or 'balanced' in combined_diet:
        scores['Vata'] += 3
        scores['Pitta'] += 3
        scores['Kapha'] += 3

    if 'irregular' in routine_consistency or 'skipped' in routine_consistency:
        scores['Vata'] += 14
        reasons['Vata'].append("irregular daily routine")
    elif 'sluggish' in routine_consistency or 'sedentary' in routine_consistency:
        scores['Kapha'] += 14

    if any(k in health_status for k in ('anxious', 'restless', 'gas', 'bloating', 'constipat', 'dry')):
        scores['Vata'] += 16
        reasons['Vata'].append("Vata-type restlessness/digestion")
    elif any(k in health_status for k in ('acidity', 'heat', 'irritab', 'headache', 'inflam')):
        scores['Pitta'] += 18
        reasons['Pitta'].append("Pitta-type heat/irritability")
    elif any(k in health_status for k in ('fatigue', 'letharg', 'heavy', 'sluggish', 'tired', 'sinus')):
        scores['Kapha'] += 18
        reasons['Kapha'].append("Kapha-type heaviness/fatigue")

    # --- 2. Score from Daily Stress Tracker logs (Days 2-6) ---
    if logs:
        weight_per_log = 1.4
        for log in logs:
            mood = str(log.get('mood') or '').lower()
            stress_rep = str(log.get('self_reported_stress') or '').lower()
            d_diet = str(log.get('diet_habits') or '').lower()
            d_food = str(log.get('food_notes') or '').lower()
            d_health = str(log.get('health_status') or '').lower()
            d_routine = str(log.get('routine_status') or '').lower()
            d_sleep = _f(log.get('sleep_duration'))
            d_water = _f(log.get('water_intake_liters'))
            d_ex = _f(log.get('exercise_duration'))
            d_caf = _f(log.get('caffeine_cups'))
            d_scr = _f(log.get('screen_time'))

            if mood in ('anxious', 'stressed'):
                scores['Vata'] += 12 * weight_per_log
                reasons['Vata'].append("anxious daily mood logs")
            elif mood in ('irritable',):
                scores['Pitta'] += 14 * weight_per_log
                reasons['Pitta'].append("irritable daily mood logs")
            elif mood in ('tired',):
                scores['Kapha'] += 14 * weight_per_log
                reasons['Kapha'].append("tired/sluggish daily mood logs")

            if d_sleep is not None:
                if d_sleep < 6.0:
                    scores['Vata'] += 10 * weight_per_log
                elif d_sleep > 8.5:
                    scores['Kapha'] += 10 * weight_per_log

            if d_water is not None and d_water < 1.8:
                scores['Vata'] += 8 * weight_per_log
            if d_ex is not None and d_ex < 15:
                scores['Kapha'] += 9 * weight_per_log
            if d_caf is not None and d_caf >= 3:
                scores['Pitta'] += 10 * weight_per_log
            if d_scr is not None and d_scr >= 90:
                scores['Pitta'] += 8 * weight_per_log

            d_food_all = f"{d_diet} {d_food}"
            if any(k in d_food_all for k in ('irregular', 'skip', 'dry', 'fast')):
                scores['Vata'] += 10 * weight_per_log
                reasons['Vata'].append("irregular meals in daily tracker")
            if any(k in d_food_all for k in ('spicy', 'fried', 'acid', 'coffee')):
                scores['Pitta'] += 12 * weight_per_log
                reasons['Pitta'].append("spicy/caffeinated diet in daily tracker")
            if any(k in d_food_all for k in ('heavy', 'sugar', 'sweet', 'oily')):
                scores['Kapha'] += 12 * weight_per_log
                reasons['Kapha'].append("heavy/sugary diet in daily tracker")

            if 'irregular' in d_routine or 'missed' in d_routine:
                scores['Vata'] += 8 * weight_per_log
            if 'acidity' in d_health or 'heat' in d_health:
                scores['Pitta'] += 10 * weight_per_log
            elif 'fatigue' in d_health or 'heavy' in d_health:
                scores['Kapha'] += 10 * weight_per_log
            elif 'restless' in d_health or 'bloating' in d_health:
                scores['Vata'] += 10 * weight_per_log

            if stress_rep == 'high':
                scores['Vata'] += 4 * weight_per_log
                scores['Pitta'] += 4 * weight_per_log

    total = sum(scores.values()) or 1.0
    pcts = {k: round((v / total) * 100.0, 1) for k, v in scores.items()}
    dominant = max(scores.keys(), key=lambda k: (scores[k], k == 'Vata'))
    diff = round(100.0 - sum(pcts.values()), 1)
    pcts[dominant] = round(pcts[dominant] + diff, 1)

    # Deduplicate top reasons cleanly
    unique_reasons = []
    for r in reasons[dominant]:
        if r not in unique_reasons:
            unique_reasons.append(r)

    profile = DOSHA_PROFILES[dominant]
    reason_text = (
        f"Predicted {dominant} dominance ({pcts[dominant]}%) driven by: " + ', '.join(unique_reasons[:4]) + "."
        if unique_reasons
        else f"Predicted {dominant} dominance ({pcts[dominant]}%) from your overall lifestyle and daily tracker pattern."
    )

    return {
        'dosha': dominant,
        'scores': pcts,
        'element': profile['element'],
        'summary': profile['summary'],
        'care_tip': profile['care_tip'],
        'reason': reason_text,
        'source': 'Daily Stress Tracker + Lifestyle' if logs else 'Lifestyle, Food & Routine Inputs',
        'tracker_days_used': len(logs),
    }

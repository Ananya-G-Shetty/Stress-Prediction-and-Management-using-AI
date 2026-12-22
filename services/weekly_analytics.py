from services.dosha_predictor import predict_dosha

STRESS_RANK = {'Low': 1, 'Medium': 2, 'High': 3}

MOOD_SCORE_MAP = {
    'Calm': 5,
    'Happy': 5,
    'Balanced': 4,
    'Neutral': 3,
    'Tired': 2,
    'Anxious': 2,
    'Stressed': 1,
    'Irritable': 1,
}

WELLNESS_DISCLAIMER = (
    "Wellness Indicator Notice: All stress predictions, analytics, and next-step suggestions "
    "are lifestyle wellness indicators generated from self-reported habits and machine learning "
    "patterns. They are not medical or psychiatric diagnoses and do not prove clinical causation."
)


def build_trackable_recommendations(stress_level, input_data):
    """
    Build structured daily recommended activities tailored to Day 1 assessment.
    Never marks any activity completed automatically; statuses are logged strictly by the user.
    """
    sleep_target = 8.0 if stress_level == 'High' else 7.5
    water_target = 2.5 if stress_level != 'High' else 2.8
    exercise_target = 35 if stress_level == 'High' else (40 if stress_level == 'Medium' else 30)
    meditation_target = 20 if stress_level == 'High' else 15
    yoga_target = 20 if stress_level in ('High', 'Medium') else 15
    screen_target = 30

    recs = [
        {
            'key': 'sleep_routine',
            'title': f'Restorative Sleep ({sleep_target} hrs & consistent bedtime)',
            'category': 'Sleep Hygiene',
            'target': f'{sleep_target} hrs/night',
        },
        {
            'key': 'yoga_session',
            'title': f'Yogasana Practice ({yoga_target} min daily)',
            'category': 'Yoga',
            'target': f'{yoga_target} min',
        },
        {
            'key': 'meditation_session',
            'title': f'Meditation / Mindfulness ({meditation_target} min)',
            'category': 'Meditation',
            'target': f'{meditation_target} min',
        },
        {
            'key': 'breathing_exercise',
            'title': 'Pranayama / Breathing Exercise (10–12 rounds)',
            'category': 'Breathing',
            'target': '10 min',
        },
        {
            'key': 'exercise_activity',
            'title': f'Physical Exercise / Brisk Walk ({exercise_target} min)',
            'category': 'Exercise',
            'target': f'{exercise_target} min',
        },
        {
            'key': 'hydration_goal',
            'title': f'Warm Water / Herbal Hydration ({water_target} L/day)',
            'category': 'Hydration',
            'target': f'{water_target} L',
        },
        {
            'key': 'sattvic_diet',
            'title': 'Balanced Indian Sattvic Meals & Caffeine Cap (≤1 cup)',
            'category': 'Diet & Ayurveda',
            'target': 'Balanced meals',
        },
        {
            'key': 'digital_detox',
            'title': f'Pre-Sleep Screen Limit (≤ {screen_target} min before bed)',
            'category': 'Digital Detox',
            'target': f'≤ {screen_target} min',
        },
    ]

    if float(input_data.get('caffeine_intake', 0) or 0) >= 3:
        recs[6]['title'] = 'Replace Extra Caffeine with Tulsi/Jeera Kadha (≤1 cup coffee)'
    if int(input_data.get('screen_time', 0) or 0) >= 120:
        recs[7]['title'] = 'Strict Screen Cutoff 60–90 Min Before Bed (≤30 min)'

    return recs


def _safe_float(val, default=None):
    if val is None or val == '':
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def compute_weekly_analytics(bundle):
    """
    Compute full 7-Day Comparative Analytics strictly from real MongoDB records in `bundle`.
    Missing days (Days 2-6 without a daily_log) are explicitly marked missing (`None` / `'missing'`),
    never replaced with 0 or completed.
    """
    if not bundle or not bundle.get('day1') or not bundle.get('day7'):
        return None

    day1 = bundle['day1']
    day7 = bundle['day7']
    plan = bundle['plan']
    raw_logs = bundle.get('daily_logs', [])
    logs_by_day = {int(l['day_number']): l for l in raw_logs if l.get('day_number')}
    recs = plan.get('recommendations', [])
    day_dates = plan.get('day_dates', {})

    # ---------------------------------------------------------
    # A. Initial vs Final Stress Level
    # ---------------------------------------------------------
    s1 = day1['stress_level']
    s7 = day7['stress_level']
    r1 = STRESS_RANK.get(s1, 2)
    r7 = STRESS_RANK.get(s7, 2)
    rank_diff = r1 - r7  # >0 means moved toward Low, 0 same, <0 moved toward High

    if rank_diff > 0:
        category_change = 'Improved'
        change_direction = 'improved'
        explanation = (
            f"Your predicted wellness stress indicator shifted from {s1} on Day 1 to {s7} on Day 7 "
            f"(an improvement of {rank_diff} category level{'s' if rank_diff > 1 else ''}). "
            "This reflects positive shifts across your Day 7 lifestyle inputs compared to your baseline. "
            "Note: This is a wellness indicator from lifestyle patterns, not a clinical diagnosis."
        )
    elif rank_diff == 0:
        category_change = 'Remained the Same'
        change_direction = 'unchanged'
        explanation = (
            f"Your predicted wellness stress indicator remained {s7} from Day 1 to Day 7. "
            "Even within the same category, examine the individual parameter changes and Daily Tracker "
            "consistency below to see where habits strengthened or still need support. "
            "Note: This is a wellness indicator, not a clinical assessment."
        )
    else:
        category_change = 'Increased'
        change_direction = 'increased'
        explanation = (
            f"Your predicted wellness stress indicator shifted from {s1} on Day 1 to {s7} on Day 7 "
            f"(an increase of {abs(rank_diff)} category level{'s' if abs(rank_diff) > 1 else ''}). "
            "Higher sleep disruption, screen exposure, reduced activity, or external stressors on Day 7 "
            "can raise the model's wellness stress indicator. This is not a medical diagnosis."
        )

    stress_comparison = {
        'day1_level': s1,
        'day7_level': s7,
        'day1_probabilities': day1.get('probabilities', {}),
        'day7_probabilities': day7.get('probabilities', {}),
        'day1_date': day1.get('assessment_date') or day_dates.get('1', ''),
        'day7_date': day7.get('assessment_date') or day_dates.get('7', ''),
        'category_change': category_change,
        'change_direction': change_direction,
        'rank_diff': rank_diff,
        'explanation': explanation,
    }

    # ---------------------------------------------------------
    # B. Lifestyle Parameter Comparison (Day 1 vs Day 7)
    # ---------------------------------------------------------
    d1_in = day1.get('input_data', {})
    d7_in = day7.get('input_data', {})

    param_specs = [
        ('sleep_duration', 'Sleep Duration', 'hrs', 'higher_better'),
        ('sleep_quality', 'Sleep Quality', '/10', 'higher_better'),
        ('exercise_duration', 'Exercise Duration', 'min/day', 'higher_better'),
        ('exercise_frequency', 'Exercise Frequency', 'days/wk', 'higher_better'),
        ('water_intake_liters', 'Water Intake', 'L/day', 'higher_better'),
        ('screen_time', 'Screen Time Before Bed', 'min', 'lower_better'),
        ('caffeine_intake', 'Caffeine Intake', 'cups/day', 'lower_better'),
        ('night_interruptions', 'Night Interruptions', 'times', 'lower_better'),
        ('steps_per_day', 'Daily Steps', 'steps', 'higher_better'),
    ]

    lifestyle_comparison = []
    for key, label, unit, direction in param_specs:
        v1 = _safe_float(d1_in.get(key))
        v7 = _safe_float(d7_in.get(key))
        if v1 is None and v7 is None:
            continue
        v1_val = v1 if v1 is not None else 0.0
        v7_val = v7 if v7 is not None else 0.0
        delta = round(v7_val - v1_val, 2)

        if abs(delta) < 1e-6:
            trend = 'same'
        elif (direction == 'higher_better' and delta > 0) or (direction == 'lower_better' and delta < 0):
            trend = 'improved'
        else:
            trend = 'worsened'

        fmt_v1 = f"{int(round(v1_val)):,}" if abs(v1_val - round(v1_val)) < 1e-6 else f"{v1_val:.1f}"
        fmt_v7 = f"{int(round(v7_val)):,}" if abs(v7_val - round(v7_val)) < 1e-6 else f"{v7_val:.1f}"
        sign = '+' if delta > 0 else ('-' if delta < 0 else '')
        fmt_abs = f"{int(round(abs(delta))):,}" if abs(abs(delta) - round(abs(delta))) < 1e-6 else f"{abs(delta):.1f}"
        delta_display = f"{sign}{fmt_abs} {unit}".strip() if abs(delta) >= 1e-6 else "No change"

        lifestyle_comparison.append({
            'key': key,
            'label': label,
            'unit': unit,
            'day1': round(v1_val, 2),
            'day7': round(v7_val, 2),
            'day1_display': f"{fmt_v1} {unit}",
            'day7_display': f"{fmt_v7} {unit}",
            'delta': delta,
            'delta_display': delta_display,
            'trend': trend,
            'direction': direction,
        })

    # Include Bedtime & Wake-up Time + Food/Routine/Health context
    time_comparison = [
        {
            'label': 'Bedtime',
            'day1_display': str(d1_in.get('bedtime') or '—'),
            'day7_display': str(d7_in.get('bedtime') or '—'),
        },
        {
            'label': 'Wake-up Time',
            'day1_display': str(d1_in.get('wakeup_time') or '—'),
            'day7_display': str(d7_in.get('wakeup_time') or '—'),
        },
        {
            'label': 'Daily Food & Diet',
            'day1_display': str(d1_in.get('diet_habits') or 'Not specified') + (f" ({d1_in.get('food_diet_notes')})" if d1_in.get('food_diet_notes') else ''),
            'day7_display': str(d7_in.get('diet_habits') or 'Not specified') + (f" ({d7_in.get('food_diet_notes')})" if d7_in.get('food_diet_notes') else ''),
        },
        {
            'label': 'Daily Routine',
            'day1_display': str(d1_in.get('routine_consistency') or 'Not specified'),
            'day7_display': str(d7_in.get('routine_consistency') or 'Not specified'),
        },
        {
            'label': 'Health & Digestion',
            'day1_display': str(d1_in.get('health_status') or 'Not specified'),
            'day7_display': str(d7_in.get('health_status') or 'Not specified'),
        },
    ]

    dosha_prediction = predict_dosha(d7_in or d1_in, raw_logs)

    # ---------------------------------------------------------
    # C. Daily Habit Completion Percentage (Days 2–6)
    # D. Sleep and Mood Trends (Days 2–6, missing stays None)
    # E. Recommendation Tracking
    # ---------------------------------------------------------
    daily_breakdown = []
    rec_stats = {
        r['key']: {
            'key': r['key'],
            'title': r['title'],
            'category': r['category'],
            'followed': 0,
            'partially_followed': 0,
            'not_followed': 0,
            'no_record': 0,
        }
        for r in recs
    }

    total_completed = 0
    total_partial = 0
    total_missed = 0
    total_unlogged = 0
    logged_completions = []

    sleep_durations = []
    sleep_qualities = []
    water_intakes = []
    screen_times = []
    exercise_mins = []
    meditation_mins = []
    yoga_mins = []
    mood_scores = []

    for day_num in range(2, 7):
        expected_date = day_dates.get(str(day_num), f'Day {day_num}')
        log = logs_by_day.get(day_num)
        if not log:
            # Missing day: explicitly keep None/missing, never 0 or completed
            for r in recs:
                rec_stats[r['key']]['no_record'] += 1
            total_unlogged += len(recs)
            daily_breakdown.append({
                'day_number': day_num,
                'label': f'Day {day_num}',
                'date': expected_date,
                'logged': False,
                'completion_pct': None,
                'completed_count': 0,
                'partial_count': 0,
                'missed_count': 0,
                'unlogged_count': len(recs),
                'sleep_duration': None,
                'sleep_quality': None,
                'exercise_duration': None,
                'meditation_minutes': None,
                'yoga_minutes': None,
                'breathing_exercises': None,
                'water_intake_liters': None,
                'diet_habits': None,
                'food_notes': None,
                'routine_status': None,
                'health_status': None,
                'screen_time': None,
                'mood': None,
                'mood_score': None,
                'self_reported_stress': None,
                'notes': '',
            })
            continue

        statuses = log.get('activity_statuses', {}) or {}
        d_comp = 0
        d_part = 0
        d_miss = 0
        d_unlog = 0

        for r in recs:
            st = statuses.get(r['key'])
            if st == 'completed':
                d_comp += 1
                rec_stats[r['key']]['followed'] += 1
            elif st == 'partial':
                d_part += 1
                rec_stats[r['key']]['partially_followed'] += 1
            elif st == 'not_completed':
                d_miss += 1
                rec_stats[r['key']]['not_followed'] += 1
            else:
                d_unlog += 1
                rec_stats[r['key']]['no_record'] += 1

        total_completed += d_comp
        total_partial += d_part
        total_missed += d_miss
        total_unlogged += d_unlog

        denom = len(recs) if recs else 1
        completion_pct = round(((d_comp + 0.5 * d_part) / denom) * 100.0, 1)
        logged_completions.append(completion_pct)

        sd = _safe_float(log.get('sleep_duration'))
        sq = _safe_float(log.get('sleep_quality'))
        ed = _safe_float(log.get('exercise_duration'))
        mm = _safe_float(log.get('meditation_minutes'))
        ym = _safe_float(log.get('yoga_minutes'))
        wi = _safe_float(log.get('water_intake_liters'))
        sc = _safe_float(log.get('screen_time'))
        ms = _safe_float(log.get('mood_score'))

        if sd is not None: sleep_durations.append(sd)
        if sq is not None: sleep_qualities.append(sq)
        if wi is not None: water_intakes.append(wi)
        if sc is not None: screen_times.append(sc)
        if ed is not None: exercise_mins.append(ed)
        if mm is not None: meditation_mins.append(mm)
        if ym is not None: yoga_mins.append(ym)
        if ms is not None: mood_scores.append(ms)

        daily_breakdown.append({
            'day_number': day_num,
            'label': f'Day {day_num}',
            'date': log.get('log_date') or expected_date,
            'logged': True,
            'completion_pct': completion_pct,
            'completed_count': d_comp,
            'partial_count': d_part,
            'missed_count': d_miss,
            'unlogged_count': d_unlog,
            'sleep_duration': sd,
            'sleep_quality': int(sq) if sq is not None else None,
            'exercise_duration': int(ed) if ed is not None else None,
            'meditation_minutes': int(mm) if mm is not None else None,
            'yoga_minutes': int(ym) if ym is not None else None,
            'breathing_exercises': bool(log.get('breathing_exercises')),
            'water_intake_liters': wi,
            'diet_habits': log.get('diet_habits') or 'Not specified',
            'food_notes': log.get('food_notes') or '',
            'routine_status': log.get('routine_status') or 'Not specified',
            'health_status': log.get('health_status') or 'Normal / Steady',
            'screen_time': int(sc) if sc is not None else None,
            'mood': log.get('mood') or 'Neutral',
            'mood_score': int(ms) if ms is not None else MOOD_SCORE_MAP.get(log.get('mood'), 3),
            'self_reported_stress': log.get('self_reported_stress') or 'Medium',
            'notes': log.get('notes', ''),
        })

    logged_days_count = len(logged_completions)
    missing_days_count = 5 - logged_days_count
    weekly_avg_completion = (
        round(sum(logged_completions) / logged_days_count, 1)
        if logged_days_count > 0 else None
    )

    # Adherence ranking across logged records
    rec_list = []
    for item in rec_stats.values():
        logged_slots = item['followed'] + item['partially_followed'] + item['not_followed']
        adherence_pct = (
            round(((item['followed'] + 0.5 * item['partially_followed']) / logged_slots) * 100.0, 1)
            if logged_slots > 0 else None
        )
        item['logged_slots'] = logged_slots
        item['adherence_pct'] = adherence_pct
        rec_list.append(item)

    with_logs = [r for r in rec_list if r['logged_slots'] > 0]
    most_consistent = sorted(with_logs, key=lambda x: (-x['adherence_pct'], -x['followed']))[:3]
    most_missed = sorted(
        [r for r in with_logs if (r['not_followed'] > 0 or r['partially_followed'] > 0)],
        key=lambda x: (x['adherence_pct'], -x['not_followed'])
    )[:3]

    total_slots = 5 * len(recs)
    logged_activity_slots = total_completed + total_partial + total_missed
    overall_adherence_pct = (
        round(((total_completed + 0.5 * total_partial) / logged_activity_slots) * 100.0, 1)
        if logged_activity_slots > 0 else None
    )

    # ---------------------------------------------------------
    # F. Overall Weekly Progress Summary
    # ---------------------------------------------------------
    avg_sleep = round(sum(sleep_durations) / len(sleep_durations), 2) if sleep_durations else None
    avg_sleep_quality = round(sum(sleep_qualities) / len(sleep_qualities), 1) if sleep_qualities else None
    avg_water = round(sum(water_intakes) / len(water_intakes), 2) if water_intakes else None
    avg_screen = round(sum(screen_times) / len(screen_times), 0) if screen_times else None
    avg_exercise = round(sum(exercise_mins) / len(exercise_mins), 0) if exercise_mins else None
    avg_mood = round(sum(mood_scores) / len(mood_scores), 1) if mood_scores else None

    overall_progress = {
        'logged_days_count': logged_days_count,
        'missing_days_count': missing_days_count,
        'total_tracking_days': 5,
        'weekly_avg_completion': weekly_avg_completion,
        'overall_adherence_pct': overall_adherence_pct,
        'total_activity_slots': total_slots,
        'completed_activities': total_completed,
        'partial_activities': total_partial,
        'missed_activities': total_missed,
        'unlogged_activities': total_unlogged,
        'avg_sleep_duration': avg_sleep,
        'avg_sleep_quality': avg_sleep_quality,
        'avg_water_liters': avg_water,
        'avg_screen_time': int(avg_screen) if avg_screen is not None else None,
        'avg_exercise_minutes': int(avg_exercise) if avg_exercise is not None else None,
        'avg_mood_score': avg_mood,
    }

    # ---------------------------------------------------------
    # G. Personalized Next Steps (non-diagnostic, non-causal)
    # ---------------------------------------------------------
    next_steps = []

    if missing_days_count > 0:
        next_steps.append({
            'focus': 'Daily Logging Consistency',
            'detail': (
                f"You logged {logged_days_count} out of 5 daily check-in days (Days 2–6), with "
                f"{missing_days_count} day{'s' if missing_days_count > 1 else ''} unrecorded. "
                "Setting a fixed 9:00 PM reminder can help capture a complete 5-day habit picture next cycle."
            ),
            'priority': 'high' if missing_days_count >= 3 else 'medium',
        })

    # Inspect Day 1 vs Day 7 parameter changes
    by_key = {p['key']: p for p in lifestyle_comparison}
    sleep_cmp = by_key.get('sleep_duration')
    if sleep_cmp and (sleep_cmp['day7'] < 7.0 or sleep_cmp['trend'] == 'worsened'):
        next_steps.append({
            'focus': 'Sleep Duration Window',
            'detail': (
                f"Your Day 7 sleep duration was {sleep_cmp['day7_display']} "
                f"(Day 1: {sleep_cmp['day1_display']}). Aim for 7.5–8.0 hrs nightly by shifting "
                "lights-out 20–30 minutes earlier."
            ),
            'priority': 'high',
        })

    screen_cmp = by_key.get('screen_time')
    if screen_cmp and (screen_cmp['day7'] > 45 or screen_cmp['trend'] == 'worsened'):
        next_steps.append({
            'focus': 'Evening Screen Reduction',
            'detail': (
                f"Pre-bed screen time on Day 7 was {screen_cmp['day7_display']} "
                f"(Day 1: {screen_cmp['day1_display']}). Try keeping screens ≤ 30 min during the final "
                "hour before sleep."
            ),
            'priority': 'high' if screen_cmp['day7'] >= 90 else 'medium',
        })

    water_cmp = by_key.get('water_intake_liters')
    if (water_cmp and water_cmp['day7'] < 2.0) or (avg_water is not None and avg_water < 2.0):
        cur_w = f"{avg_water:.1f} L/day avg" if avg_water is not None else water_cmp['day7_display']
        next_steps.append({
            'focus': 'Hydration Support',
            'detail': (
                f"Recorded water intake ({cur_w}) was below 2.0 L/day. Keep a 500 ml bottle nearby "
                "for morning, midday, and afternoon hydration."
            ),
            'priority': 'medium',
        })

    if most_missed:
        top_missed = most_missed[0]
        next_steps.append({
            'focus': f"Reinforce Missed Habit: {top_missed['category']}",
            'detail': (
                f"'{top_missed['title']}' had the lowest adherence among your logged days "
                f"({top_missed['not_followed']} missed, {top_missed['partially_followed']} partial). "
                "Try pairing a shorter 5–10 minute version of this habit with an existing daily cue."
            ),
            'priority': 'medium',
        })

    if avg_mood is not None and avg_mood < 3.5:
        next_steps.append({
            'focus': 'Mood & Recovery Support',
            'detail': (
                f"Your average logged daily mood score was {avg_mood}/5 across {logged_days_count} logged day(s). "
                "Consider scheduling 10 minutes of Nadi Shodhana / Bhramari breathing or a 15-minute outdoor walk "
                "around your busiest time of day."
            ),
            'priority': 'medium',
        })

    if not next_steps:
        next_steps.append({
            'focus': 'Maintain Steady Wellness Habits',
            'detail': (
                "Your logged sleep, hydration, screen limits, and daily habit adherence stayed balanced across this cycle. "
                "Continue tracking into a new 7-day cycle to observe longer-term trends."
            ),
            'priority': 'low',
        })

    return {
        'cycle_id': bundle['cycle_id'],
        'start_date': plan.get('start_date'),
        'end_date': plan.get('end_date'),
        'disclaimer': WELLNESS_DISCLAIMER,
        'dosha_prediction': dosha_prediction,
        'stress_comparison': stress_comparison,
        'lifestyle_comparison': lifestyle_comparison,
        'time_comparison': time_comparison,
        'daily_breakdown': daily_breakdown,
        'recommendation_tracking': {
            'items': rec_list,
            'most_consistent': most_consistent,
            'most_missed': most_missed,
        },
        'overall_progress': overall_progress,
        'next_steps': next_steps,
    }

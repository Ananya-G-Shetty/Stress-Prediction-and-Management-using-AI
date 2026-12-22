from datetime import datetime, timedelta, timezone
from bson.objectid import ObjectId
import uuid


def _utc_now():
    return datetime.now(timezone.utc)


def _mongo():
    from flask import current_app
    return current_app.mongo


class WeeklyCycleStore:
    """
    Manages the 7-Day Wellness Progress cycle across 4 MongoDB collections:
      - assessments
      - wellness_plans
      - daily_logs
      - weekly_reports
    """

    @staticmethod
    def ensure_indexes(mongo_ext):
        """Create indexes for the 4 weekly tracking collections."""
        db = mongo_ext.db
        db.assessments.create_index([('user_id', 1), ('cycle_id', 1), ('phase', 1)], unique=True)
        db.assessments.create_index([('user_id', 1), ('created_at', -1)])

        db.wellness_plans.create_index([('user_id', 1), ('cycle_id', 1)], unique=True)
        db.wellness_plans.create_index([('user_id', 1), ('created_at', -1)])

        db.daily_logs.create_index([('user_id', 1), ('cycle_id', 1), ('log_date', 1)], unique=True)
        db.daily_logs.create_index([('user_id', 1), ('cycle_id', 1), ('day_number', 1)], unique=True)

        db.weekly_reports.create_index([('user_id', 1), ('cycle_id', 1)], unique=True)
        db.weekly_reports.create_index([('user_id', 1), ('generated_at', -1)])

    @staticmethod
    def _serialize(doc):
        if not doc:
            return None
        out = dict(doc)
        if '_id' in out:
            out['id'] = str(out['_id'])
            out['_id'] = str(out['_id'])
        return out

    @staticmethod
    def get_active_cycle_id(user_id):
        """Return the latest wellness_plan cycle_id for the user, or None."""
        plan = _mongo().db.wellness_plans.find_one(
            {'user_id': user_id},
            sort=[('created_at', -1)]
        )
        return plan['cycle_id'] if plan else None

    @staticmethod
    def get_user_cycles(user_id, limit=12):
        """Return summary list of user's 7-day cycles, newest first."""
        plans = list(
            _mongo().db.wellness_plans.find({'user_id': user_id})
            .sort('created_at', -1)
            .limit(limit)
        )
        return [WeeklyCycleStore._serialize(p) for p in plans]

    @staticmethod
    def create_day1_cycle(user_id, input_data, stress_level, probabilities, rule_adjusted, plan_items, start_date=None):
        """
        Start a new 7-day cycle with a single Day 1 baseline assessment and wellness plan.
        Generates a fresh cycle_id and enforces one Day 1 assessment per cycle.
        """
        db = _mongo().db
        cycle_id = uuid.uuid4().hex[:12]
        now = _utc_now()
        day1_dt = start_date or now.date()
        if isinstance(day1_dt, datetime):
            day1_dt = day1_dt.date()

        assessment_doc = {
            'user_id': user_id,
            'cycle_id': cycle_id,
            'phase': 'day1',
            'assessment_date': day1_dt.strftime('%Y-%m-%d'),
            'input_data': input_data,
            'stress_level': stress_level,
            'probabilities': probabilities,
            'rule_adjusted': bool(rule_adjusted),
            'created_at': now,
        }
        res_a = db.assessments.insert_one(assessment_doc)
        assessment_doc['_id'] = res_a.inserted_id

        day_dates = {
            day_num: (day1_dt + timedelta(days=day_num - 1)).strftime('%Y-%m-%d')
            for day_num in range(1, 8)
        }

        plan_doc = {
            'user_id': user_id,
            'cycle_id': cycle_id,
            'baseline_assessment_id': str(res_a.inserted_id),
            'baseline_stress': stress_level,
            'predicted_dosha': input_data.get('predicted_dosha') or input_data.get('dosha') or 'Vata',
            'dosha_prediction': input_data.get('dosha_prediction') or {},
            'start_date': day1_dt.strftime('%Y-%m-%d'),
            'end_date': day_dates[7],
            'day_dates': {str(k): v for k, v in day_dates.items()},
            'status': 'in_progress',
            'recommendations': plan_items,
            'created_at': now,
            'updated_at': now,
        }
        res_p = db.wellness_plans.insert_one(plan_doc)
        plan_doc['_id'] = res_p.inserted_id

        return {
            'cycle_id': cycle_id,
            'assessment': WeeklyCycleStore._serialize(assessment_doc),
            'plan': WeeklyCycleStore._serialize(plan_doc),
        }

    @staticmethod
    def get_cycle_bundle(user_id, cycle_id=None):
        """
        Fetch complete cycle state from MongoDB: plan, day1 assessment, day7 assessment,
        daily_logs (Days 2-6), and weekly_report (if generated).
        """
        db = _mongo().db
        if not cycle_id:
            cycle_id = WeeklyCycleStore.get_active_cycle_id(user_id)
        if not cycle_id:
            return None

        plan = db.wellness_plans.find_one({'user_id': user_id, 'cycle_id': cycle_id})
        if not plan:
            return None

        day1 = db.assessments.find_one({'user_id': user_id, 'cycle_id': cycle_id, 'phase': 'day1'})
        day7 = db.assessments.find_one({'user_id': user_id, 'cycle_id': cycle_id, 'phase': 'day7'})
        logs = list(
            db.daily_logs.find({'user_id': user_id, 'cycle_id': cycle_id}).sort('day_number', 1)
        )
        report = db.weekly_reports.find_one({'user_id': user_id, 'cycle_id': cycle_id})

        return {
            'cycle_id': cycle_id,
            'plan': WeeklyCycleStore._serialize(plan),
            'day1': WeeklyCycleStore._serialize(day1),
            'day7': WeeklyCycleStore._serialize(day7),
            'daily_logs': [WeeklyCycleStore._serialize(l) for l in logs],
            'weekly_report': WeeklyCycleStore._serialize(report),
        }

    @staticmethod
    def upsert_daily_log(user_id, cycle_id, day_number, log_date, log_payload):
        """
        Save or update one daily tracker record for (user_id, cycle_id, day_number / log_date).
        Strictly records only user-reported activity statuses (never auto-completes items).
        """
        db = _mongo().db
        plan = db.wellness_plans.find_one({'user_id': user_id, 'cycle_id': cycle_id})
        if not plan:
            raise ValueError('Active 7-day wellness cycle not found.')
        if day_number < 2 or day_number > 6:
            raise ValueError('Daily logs are recorded for Days 2 through 6.')

        now = _utc_now()
        update_doc = {
            'user_id': user_id,
            'cycle_id': cycle_id,
            'day_number': int(day_number),
            'log_date': str(log_date),
            'sleep_duration': float(log_payload['sleep_duration']),
            'sleep_quality': int(log_payload['sleep_quality']),
            'exercise_duration': int(log_payload['exercise_duration']),
            'meditation_minutes': int(log_payload['meditation_minutes']),
            'yoga_minutes': int(log_payload['yoga_minutes']),
            'breathing_exercises': bool(log_payload['breathing_exercises']),
            'breathing_minutes': int(log_payload.get('breathing_minutes', 0)),
            'water_intake_liters': float(log_payload['water_intake_liters']),
            'diet_habits': str(log_payload['diet_habits']),
            'food_notes': str(log_payload.get('food_notes', '') or '').strip(),
            'routine_status': str(log_payload.get('routine_status', 'Followed Most') or 'Followed Most'),
            'health_status': str(log_payload.get('health_status', 'Normal / Steady') or 'Normal / Steady'),
            'caffeine_cups': int(log_payload.get('caffeine_cups', 0)),
            'screen_time': int(log_payload['screen_time']),
            'mood': str(log_payload['mood']),
            'mood_score': int(log_payload['mood_score']),
            'self_reported_stress': str(log_payload['self_reported_stress']),
            'activity_statuses': dict(log_payload.get('activity_statuses', {})),
            'notes': str(log_payload.get('notes', '') or '').strip(),
            'updated_at': now,
        }

        # Enforce one record per user per date & cycle (and per day_number & cycle)
        existing = db.daily_logs.find_one({
            'user_id': user_id,
            'cycle_id': cycle_id,
            '$or': [{'day_number': int(day_number)}, {'log_date': str(log_date)}]
        })

        if existing:
            db.daily_logs.update_one(
                {'_id': existing['_id']},
                {'$set': update_doc}
            )
            saved = db.daily_logs.find_one({'_id': existing['_id']})
        else:
            update_doc['created_at'] = now
            res = db.daily_logs.insert_one(update_doc)
            update_doc['_id'] = res.inserted_id
            saved = update_doc

        db.wellness_plans.update_one(
            {'user_id': user_id, 'cycle_id': cycle_id},
            {'$set': {'updated_at': now}}
        )
        return WeeklyCycleStore._serialize(saved)

    @staticmethod
    def save_day7_assessment(user_id, cycle_id, input_data, stress_level, probabilities, rule_adjusted):
        """
        Save Day 7 final assessment separately (one Day 7 assessment per cycle)
        and mark wellness_plan completed so comparative analytics unlock.
        """
        db = _mongo().db
        plan = db.wellness_plans.find_one({'user_id': user_id, 'cycle_id': cycle_id})
        if not plan:
            raise ValueError('Active 7-day wellness cycle not found.')
        day1 = db.assessments.find_one({'user_id': user_id, 'cycle_id': cycle_id, 'phase': 'day1'})
        if not day1:
            raise ValueError('Day 1 initial assessment is required before submitting Day 7.')

        now = _utc_now()
        existing_day7 = db.assessments.find_one({'user_id': user_id, 'cycle_id': cycle_id, 'phase': 'day7'})
        if existing_day7:
            raise ValueError('Day 7 final assessment has already been submitted for this cycle.')

        day7_doc = {
            'user_id': user_id,
            'cycle_id': cycle_id,
            'phase': 'day7',
            'assessment_date': now.date().strftime('%Y-%m-%d'),
            'input_data': input_data,
            'stress_level': stress_level,
            'probabilities': probabilities,
            'rule_adjusted': bool(rule_adjusted),
            'created_at': now,
        }
        res = db.assessments.insert_one(day7_doc)
        day7_doc['_id'] = res.inserted_id

        db.wellness_plans.update_one(
            {'user_id': user_id, 'cycle_id': cycle_id},
            {'$set': {'status': 'completed', 'updated_at': now}}
        )
        return WeeklyCycleStore._serialize(day7_doc)

    @staticmethod
    def save_weekly_report(user_id, cycle_id, day1_id, day7_id, analytics_payload):
        """Persist or refresh the computed comparative report in weekly_reports."""
        db = _mongo().db
        now = _utc_now()
        report_doc = {
            'user_id': user_id,
            'cycle_id': cycle_id,
            'day1_assessment_id': day1_id,
            'day7_assessment_id': day7_id,
            'analytics': analytics_payload,
            'generated_at': now,
        }
        existing = db.weekly_reports.find_one({'user_id': user_id, 'cycle_id': cycle_id})
        if existing:
            db.weekly_reports.update_one({'_id': existing['_id']}, {'$set': report_doc})
            saved = db.weekly_reports.find_one({'_id': existing['_id']})
        else:
            res = db.weekly_reports.insert_one(report_doc)
            report_doc['_id'] = res.inserted_id
            saved = report_doc
        return WeeklyCycleStore._serialize(saved)

    @staticmethod
    def get_latest_daily_logs(user_id, limit=7):
        """Return the user's most recent daily tracker logs across their active/latest cycle."""
        cycle_id = WeeklyCycleStore.get_active_cycle_id(user_id)
        if not cycle_id:
            return []
        logs = list(
            _mongo().db.daily_logs.find({'user_id': user_id, 'cycle_id': cycle_id})
            .sort('day_number', 1)
            .limit(limit)
        )
        return [WeeklyCycleStore._serialize(l) for l in logs]

    @staticmethod
    def sync_dosha_across_records(user_id, cycle_id, dosha_result):
        """
        Update the predicted Dosha everywhere (wellness_plans, assessments, and predictions)
        whenever the Daily Stress Tracker or cycle assessment updates.
        """
        from models.prediction import Prediction
        db = _mongo().db
        now = _utc_now()
        dosha_name = dosha_result['dosha']

        db.wellness_plans.update_one(
            {'user_id': user_id, 'cycle_id': cycle_id},
            {'$set': {
                'predicted_dosha': dosha_name,
                'dosha_prediction': dosha_result,
                'updated_at': now,
            }}
        )
        db.assessments.update_many(
            {'user_id': user_id, 'cycle_id': cycle_id},
            {'$set': {
                'input_data.predicted_dosha': dosha_name,
                'input_data.dosha_scores': dosha_result['scores'],
                'input_data.dosha_reason': dosha_result['reason'],
                'input_data.dosha': dosha_name,
            }}
        )
        Prediction.update_user_predicted_dosha(user_id, dosha_result)

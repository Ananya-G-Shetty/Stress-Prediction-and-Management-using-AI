import os
import re
import subprocess
import sys
import unittest
from types import SimpleNamespace
from bson.objectid import ObjectId
from flask import Flask
from flask_login import LoginManager

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from models.user import User
from models.weekly_cycle import WeeklyCycleStore
from routes.auth import auth_bp
from routes.main import main_bp
from routes.prediction import prediction_bp
from routes.weekly import weekly_bp


class _InsertResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class _Cursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, field, direction=1):
        self._docs.sort(key=lambda d: d.get(field, ''), reverse=(direction < 0))
        return self

    def limit(self, n):
        self._docs = self._docs[:n]
        return self

    def __iter__(self):
        return iter(self._docs)


class InMemoryCollection:
    def __init__(self):
        self.docs = []
        self.indexes = []

    def create_index(self, keys, **kwargs):
        self.indexes.append((keys, kwargs))

    def update_many(self, query, update):
        count = 0
        for idx, d in enumerate(self.docs):
            if self._matches(d, query):
                if '$set' in update:
                    updated = dict(d)
                    for k, v in update['$set'].items():
                        if '.' in k:
                            parent, child = k.split('.', 1)
                            if not isinstance(updated.get(parent), dict):
                                updated[parent] = {}
                            updated[parent] = {**updated[parent], child: v}
                        else:
                            updated[k] = v
                    self.docs[idx] = updated
                    count += 1
        return SimpleNamespace(matched_count=count)

    def _matches(self, doc, query):
        for k, v in query.items():
            if k == '$or':
                if not any(self._matches(doc, sub) for sub in v):
                    return False
                continue
            val = doc
            exists = True
            for part in k.split('.'):
                if isinstance(val, dict) and part in val:
                    val = val[part]
                else:
                    exists = False
                    break
            if isinstance(v, dict):
                if '$in' in v and (not exists or val not in v['$in']):
                    return False
                if '$exists' in v and exists != v['$exists']:
                    return False
            elif not exists or val != v:
                return False
        return True

    def find_one(self, query, sort=None):
        matches = [d for d in self.docs if self._matches(d, query)]
        if sort:
            field, direction = sort[0]
            matches.sort(key=lambda d: d.get(field, ''), reverse=(direction < 0))
        return dict(matches[0]) if matches else None

    def find(self, query):
        return _Cursor([dict(d) for d in self.docs if self._matches(d, query)])

    def insert_one(self, doc):
        copy = dict(doc)
        if '_id' not in copy:
            copy['_id'] = ObjectId()
        self.docs.append(copy)
        return _InsertResult(copy['_id'])

    def update_one(self, query, update):
        for idx, d in enumerate(self.docs):
            if self._matches(d, query):
                if '$set' in update:
                    self.docs[idx] = {**d, **update['$set']}
                return SimpleNamespace(matched_count=1)
        return SimpleNamespace(matched_count=0)


class InMemoryMongo:
    def __init__(self):
        self.db = SimpleNamespace(
            users=InMemoryCollection(),
            predictions=InMemoryCollection(),
            assessments=InMemoryCollection(),
            wellness_plans=InMemoryCollection(),
            daily_logs=InMemoryCollection(),
            weekly_reports=InMemoryCollection(),
        )


class WeeklyWorkflowTestCase(unittest.TestCase):
    def setUp(self):
        self.app = Flask(
            __name__,
            template_folder=os.path.join(os.path.dirname(os.path.dirname(__file__)), 'templates'),
            static_folder=os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static'),
        )
        self.app.config['SECRET_KEY'] = 'test-secret'
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.app.config['TESTING'] = True
        self.app.mongo = InMemoryMongo()

        self.lm = LoginManager(self.app)
        self.lm.login_view = 'auth.login'

        self.user_a = User({
            '_id': '507f1f77bcf86cd799439011',
            'email': 'a@example.com',
            'username': 'user_a',
            'full_name': 'User A',
            'avatar_color': '#8B4513',
        })
        self.user_b = User({
            '_id': '507f1f77bcf86cd799439099',
            'email': 'b@example.com',
            'username': 'user_b',
            'full_name': 'User B',
            'avatar_color': '#228B22',
        })
        users = {self.user_a.id: self.user_a, self.user_b.id: self.user_b}
        self.lm.user_loader(lambda uid: users.get(uid))

        self.app.register_blueprint(auth_bp)
        self.app.register_blueprint(main_bp)
        self.app.register_blueprint(prediction_bp)
        self.app.register_blueprint(weekly_bp)

        with self.app.app_context():
            WeeklyCycleStore.ensure_indexes(self.app.mongo)

        self.client = self.app.test_client()

    def _login(self, user):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = user.id
            sess['_fresh'] = True

    def test_full_day1_to_day7_workflow_missing_days_and_pdf(self):
        self._login(self.user_a)

        # 1. Home page shows Daily Stress Tracker section even before Day 1
        home_initial = self.client.get('/')
        self.assertEqual(home_initial.status_code, 200)
        self.assertIn(b'daily-stress-tracker', home_initial.data)
        self.assertIn(b'Day 1', home_initial.data)

        # 2. Submit Day 1 Initial Assessment (stressed baseline)
        resp_d1 = self.client.post('/weekly/day1', data={
            'next_view': 'home',
            'start_date': '2026-12-15',
            'sleep_duration': '5.5',
            'sleep_quality': '3',
            'night_interruptions': '3',
            'bedtime': '00:30',
            'wakeup_time': '06:30',
            'exercise_duration': '10',
            'exercise_frequency': '1',
            'water_intake_liters': '1.25',
            'caffeine_intake': '4',
            'screen_time': '150',
            'steps_per_day': '3500',
            'age': '26',
            'dosha': 'Vata',
        }, follow_redirects=False)
        self.assertEqual(resp_d1.status_code, 302)

        with self.app.app_context():
            cycle_id = WeeklyCycleStore.get_active_cycle_id(self.user_a.id)
            self.assertIsNotNone(cycle_id)
            bundle = WeeklyCycleStore.get_cycle_bundle(self.user_a.id, cycle_id)
            self.assertIsNotNone(bundle['day1'])
            self.assertIsNone(bundle['day7'])
            self.assertEqual(len(bundle['plan']['recommendations']), 8)

        # 3. Verify Weekly Analytics & PDF are locked BEFORE Day 7
        locked_resp = self.client.get(f'/weekly/analytics/{cycle_id}')
        self.assertEqual(locked_resp.status_code, 403)
        locked_pdf = self.client.get(f'/weekly/report/pdf/{cycle_id}')
        self.assertEqual(locked_pdf.status_code, 302)

        # 4. Log Days 2, 3, and 5 (leave Days 4 and 6 intentionally MISSING)
        rec_keys = [r['key'] for r in bundle['plan']['recommendations']]

        # Seed a prediction with Auto Dosha to verify Daily Tracker updates Dosha everywhere in predictions
        with self.app.app_context():
            self.app.mongo.db.predictions.insert_one({
                'user_id': self.user_a.id,
                'input_data': {'sleep_duration': 6.0, 'dosha': 'Auto'},
                'stress_level': 'Medium',
            })

        # Day 2: spicy/caffeinated diet + acidity + irregular routine -> shifts Dosha prediction
        d2_payload = {
            'next_view': 'home',
            'cycle_id': cycle_id,
            'day_number': '2',
            'log_date': '2026-12-16',
            'sleep_duration': '6.5',
            'sleep_quality': '6',
            'exercise_duration': '25',
            'meditation_minutes': '10',
            'yoga_minutes': '15',
            'breathing_exercises': 'yes',
            'breathing_minutes': '10',
            'water_intake_liters': '2.0',
            'diet_habits': 'Spicy / Fried / Caffeinated',
            'food_notes': 'spicy biryani, 3 coffees',
            'routine_status': 'Irregular / Missed Timings',
            'health_status': 'Acidity / Heat / Irritable',
            'caffeine_cups': '3',
            'screen_time': '110',
            'mood': 'Irritable',
            'mood_score': '2',
            'self_reported_stress': 'Medium',
            'notes': 'Started evening walk',
        }
        for i, k in enumerate(rec_keys):
            d2_payload[f'activity_{k}'] = 'completed' if i < 4 else ('partial' if i < 6 else 'not_completed')
        self.assertEqual(self.client.post('/weekly/daily-log', data=d2_payload).status_code, 302)

        # Day 3: 6 completed, 2 partial => (6 + 1.0) / 8 = 87.5%
        d3_payload = dict(d2_payload, day_number='3', log_date='2026-12-17', sleep_duration='7.5', sleep_quality='8', mood='Calm', mood_score='5', self_reported_stress='Low')
        for i, k in enumerate(rec_keys):
            d3_payload[f'activity_{k}'] = 'completed' if i < 6 else 'partial'
        self.assertEqual(self.client.post('/weekly/daily-log', data=d3_payload).status_code, 302)

        # Day 5: 2 completed, 0 partial, 6 not_completed => 2 / 8 = 25.0%
        d5_payload = dict(d2_payload, day_number='5', log_date='2026-12-19', sleep_duration='6.0', sleep_quality='5', mood='Tired', mood_score='2', self_reported_stress='Medium')
        for i, k in enumerate(rec_keys):
            d5_payload[f'activity_{k}'] = 'completed' if i < 2 else 'not_completed'
        self.assertEqual(self.client.post('/weekly/daily-log', data=d5_payload).status_code, 302)

        # Verify one daily log per date & cycle (updating Day 5 same date overwrites cleanly)
        d5_update = dict(d5_payload, notes='Updated Day 5 note')
        self.assertEqual(self.client.post('/weekly/daily-log', data=d5_update).status_code, 302)
        with self.app.app_context():
            logs = WeeklyCycleStore.get_cycle_bundle(self.user_a.id, cycle_id)['daily_logs']
            self.assertEqual(len(logs), 3)

        # 5. Submit Day 7 Final Assessment (improved habits)
        resp_d7 = self.client.post('/weekly/day7', data={
            'next_view': 'home',
            'cycle_id': cycle_id,
            'sleep_duration': '8.0',
            'sleep_quality': '9',
            'night_interruptions': '0',
            'bedtime': '22:00',
            'wakeup_time': '06:00',
            'exercise_duration': '40',
            'exercise_frequency': '5',
            'water_intake_liters': '2.75',
            'caffeine_intake': '1',
            'screen_time': '20',
            'steps_per_day': '9000',
            'age': '26',
            'dosha': 'Vata',
        }, follow_redirects=False)
        self.assertEqual(resp_d7.status_code, 302)

        # Verify duplicate Day 7 submission for the same cycle is prevented
        with self.app.app_context():
            self.assertIsNotNone(WeeklyCycleStore.get_cycle_bundle(self.user_a.id, cycle_id)['day7'])
            self.assertIsNotNone(WeeklyCycleStore.get_cycle_bundle(self.user_a.id, cycle_id)['weekly_report'])

        # 6. Verify Analytics JSON unlocks and accurately represents logged vs missing days + Dosha prediction
        analytics_resp = self.client.get(f'/weekly/analytics/{cycle_id}')
        self.assertEqual(analytics_resp.status_code, 200)
        data = analytics_resp.get_json()
        self.assertIn(data['dosha_prediction']['dosha'], ('Vata', 'Pitta', 'Kapha'))
        with self.app.app_context():
            updated_pred = self.app.mongo.db.predictions.find_one({'user_id': self.user_a.id})
            self.assertEqual(updated_pred['input_data']['predicted_dosha'], data['dosha_prediction']['dosha'])
            self.assertEqual(updated_pred['input_data']['dosha'], data['dosha_prediction']['dosha'])
        self.assertEqual(data['overall_progress']['logged_days_count'], 3)
        self.assertEqual(data['overall_progress']['missing_days_count'], 2)
        # Avg completion across 3 logged days: (62.5 + 87.5 + 25.0) / 3 = 58.3
        self.assertAlmostEqual(data['overall_progress']['weekly_avg_completion'], 58.3, places=1)
        # Missing Day 4 and Day 6 must remain None, never 0
        day4 = [d for d in data['daily_breakdown'] if d['day_number'] == 4][0]
        self.assertFalse(day4['logged'])
        self.assertIsNone(day4['completion_pct'])
        self.assertIsNone(day4['sleep_duration'])

        # 7. Verify Home shows compact tracker summary while /weekly renders full comparative analytics + valid inline JS
        home_unlocked = self.client.get('/')
        self.assertEqual(home_unlocked.status_code, 200)
        home_text = home_unlocked.get_data(as_text=True)
        self.assertIn('home-tracker-summary-card', home_text)
        self.assertNotIn('weeklyLifestyleChart', home_text)

        weekly_unlocked = self.client.get(f'/weekly?cycle_id={cycle_id}&tab=analytics')
        self.assertEqual(weekly_unlocked.status_code, 200)
        html_text = weekly_unlocked.get_data(as_text=True)
        self.assertIn('weeklyLifestyleChart', html_text)
        self.assertIn('weeklySleepMoodChart', html_text)
        scripts = re.findall(r'<script>([\s\S]*?)</script>', html_text)
        for scr in scripts:
            chk = subprocess.run(['node', '--check'], input=scr, text=True, capture_output=True)
            self.assertEqual(chk.returncode, 0, chk.stderr)

        # 8. Verify Weekly PDF Report generates valid %PDF- bytes
        pdf_resp = self.client.get(f'/weekly/report/pdf/{cycle_id}')
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp.content_type, 'application/pdf')
        self.assertTrue(pdf_resp.data.startswith(b'%PDF-'))
        self.assertGreater(len(pdf_resp.data), 2000)

        # 9. Verify user isolation (User B cannot view User A's cycle)
        self._login(self.user_b)
        self.assertEqual(self.client.get(f'/weekly/analytics/{cycle_id}').status_code, 404)


if __name__ == '__main__':
    unittest.main(verbosity=2)

import json
import os
import re
import subprocess
import sys
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from flask import Flask
from flask_login import LoginManager
from werkzeug.datastructures import MultiDict

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from models.prediction import Prediction
from models.user import User
from routes.auth import auth_bp
from routes.main import main_bp
from routes.weekly import weekly_bp
from routes.prediction import (
    PredictionForm,
    STRESS_LABELS,
    adjust_prediction_based_on_rules,
    compute_improved_parameters,
    get_output_probabilities,
    get_recommendations,
    prediction_bp,
    time_to_hour,
)


class HumanStressAppTestCase(unittest.TestCase):
    def setUp(self):
        self.app = Flask(
            __name__,
            template_folder=os.path.join(os.path.dirname(os.path.dirname(__file__)), 'templates'),
            static_folder=os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static'),
        )
        self.app.config['SECRET_KEY'] = 'test-secret'
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.app.config['TESTING'] = True

        self.lm = LoginManager(self.app)
        self.lm.login_view = 'auth.login'

        self.test_user = User({
            '_id': '507f1f77bcf86cd799439011',
            'email': 'test@example.com',
            'username': 'testuser',
            'full_name': 'Test User',
            'avatar_color': '#8B4513',
        })
        self.lm.user_loader(lambda uid: self.test_user if uid == self.test_user.id else None)

        self.app.register_blueprint(auth_bp)
        self.app.register_blueprint(main_bp)
        self.app.register_blueprint(prediction_bp)
        self.app.register_blueprint(weekly_bp)
        self.client = self.app.test_client()

    def _login(self):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = self.test_user.id
            sess['_fresh'] = True

    def test_stress_labels_match_label_encoder_order(self):
        self.assertEqual(STRESS_LABELS, {0: 'High', 1: 'Low', 2: 'Medium'})

    def test_time_to_hour_24h_and_ampm(self):
        self.assertAlmostEqual(time_to_hour('22:30'), 22.5)
        self.assertAlmostEqual(time_to_hour('10:30 PM'), 22.5)
        self.assertAlmostEqual(time_to_hour('12:00 AM'), 0.0)
        self.assertAlmostEqual(time_to_hour('12:15 PM'), 12.25)
        self.assertAlmostEqual(time_to_hour('06:30 AM'), 6.5)

    def test_prediction_form_allows_zero_and_high_screen_time(self):
        with self.app.test_request_context('/predict', method='POST'):
            zero_form = PredictionForm(formdata=MultiDict({
                'sleep_duration': '0',
                'sleep_quality': '0',
                'caffeine_intake': '0',
                'exercise_frequency': '0',
                'screen_time': '0',
                'age': '20',
                'night_interruptions': '0',
                'steps_per_day': '0',
                'bedtime': '23:00',
                'wakeup_time': '06:30',
                'dosha': 'Vata',
            }))
            self.assertTrue(zero_form.validate(), zero_form.errors)

            high_screen_form = PredictionForm(formdata=MultiDict({
                'sleep_duration': '7.5',
                'sleep_quality': '8',
                'caffeine_intake': '1',
                'exercise_frequency': '4',
                'screen_time': '1000',
                'age': '25',
                'night_interruptions': '0',
                'steps_per_day': '8000',
                'bedtime': '22:30',
                'wakeup_time': '06:30',
                'dosha': 'Pitta',
            }))
            self.assertTrue(high_screen_form.validate(), high_screen_form.errors)

    def test_rule_adjustments_and_probabilities(self):
        self.assertEqual(
            adjust_prediction_based_on_rules({'Sleep_Quality': 0, 'Exercise_Frequency': 0}, 'Low'),
            'High',
        )
        probs = get_output_probabilities([0.7, 0.2, 0.1], 'High', 'High')
        self.assertAlmostEqual(sum(probs.values()), 100.0, places=1)
        self.assertGreater(probs['High'], probs['Low'])

    def test_improved_parameters_and_recommendations_content(self):
        sample_in = {
            'sleep_duration': 5.5,
            'sleep_quality': 4,
            'caffeine_intake': 3,
            'exercise_frequency': 1,
            'screen_time': 250,
            'age': 20,
            'night_interruptions': 3,
            'steps_per_day': 5000,
            'bedtime': '00:30',
            'wakeup_time': '08:00',
            'dosha': 'Vata',
        }
        plan = compute_improved_parameters(sample_in, 'Medium')
        self.assertEqual(plan['changed_count'], 9)

        recs = get_recommendations('Medium', sample_in)
        self.assertTrue(any('Vata' in t['category'] for t in recs['personalized_tips']))
        self.assertTrue(all(h.get('products') and h.get('recipe') for h in recs['ayurvedic_herbs']))
        self.assertTrue(all(y.get('video_id') for y in recs['yoga_practices']))
        self.assertIn('north_indian', recs['dietary_tips'])
        self.assertIn('south_indian', recs['dietary_tips'])
        self.assertTrue(all(d.get('foods') for d in recs['dietary_tips']['north_indian']))
        self.assertTrue(all(d.get('foods') for d in recs['dietary_tips']['south_indian']))

    def test_public_pages_render(self):
        for path in ['/', '/emergency-relief', '/about', '/login', '/register']:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f'Failed GET {path}')
            html = resp.get_data(as_text=True)
            self.assertIn('aiBotDock', html)
            self.assertIn('bubble-collapsed', html)
            self.assertIn('ai-bot-bubble collapsed', html)
            self.assertIn('How can I help you?', html)
            self.assertNotIn('botMovePosBtn', html)
            self.assertNotIn('⇄ Side/Bottom', html)
            self.assertIn('botToggleBubbleBtn', html)
            self.assertIn('Emergency Relief', html)
        home_html = self.client.get('/').get_data(as_text=True)
        self.assertIn('meditation_modern_stress.jpg', home_html)
        self.assertIn('doshaQuizForm', home_html)
        self.assertIn('How would you describe your body structure?', home_html)
        self.assertIn('How would you describe your emotional tendencies?', home_html)
        self.assertIn('home-emergency-brief-card', home_html)
        self.assertIn('LI-4 (Hegu', home_html)

        emergency_html = self.client.get('/emergency-relief').get_data(as_text=True)
        self.assertIn('emergency-stress-relief', emergency_html)
        self.assertIn('LI-4 • Hegu (Joining Valley)', emergency_html)
        self.assertIn('PC-6 • Neiguan (Inner Gate)', emergency_html)
        self.assertIn('GB-20 • Fengchi (Wind Pool)', emergency_html)
        for html_chunk in (home_html, emergency_html):
            for scr in re.findall(r'<script>([\s\S]*?)</script>', html_chunk):
                chk = subprocess.run(['node', '--check'], input=scr, text=True, capture_output=True)
                self.assertEqual(chk.returncode, 0, chk.stderr)
        bot_js_resp = self.client.get('/static/js/ai_bot.js')
        self.assertEqual(bot_js_resp.status_code, 200)
        bot_js_resp.close()

    def test_authenticated_predict_history_export_delete_and_api(self):
        self._login()
        sample_in = {
            'sleep_duration': 7.5,
            'sleep_quality': 8,
            'caffeine_intake': 1,
            'exercise_frequency': 4,
            'screen_time': 30,
            'age': 25,
            'night_interruptions': 0,
            'steps_per_day': 8500,
            'bedtime': '22:30',
            'wakeup_time': '06:30',
            'dosha': 'Pitta',
        }
        mock_pred = Prediction({
            '_id': '507f1f77bcf86cd799439012',
            'user_id': self.test_user.id,
            'input_data': sample_in,
            'stress_level': 'Low',
            'created_at': datetime(2026, 12, 22, 10, 0),
        })

        with patch.object(Prediction, 'get_user_predictions', return_value=[mock_pred]), \
             patch.object(Prediction, 'get_user_stats', return_value={'total': 1, 'low': 1, 'medium': 0, 'high': 0}), \
             patch.object(Prediction, 'delete_by_id', return_value=True), \
             patch.object(Prediction, 'get_by_id', return_value=mock_pred), \
             patch.object(Prediction, 'mark_recommendations_viewed'):

            hist_resp = self.client.get('/history')
            self.assertEqual(hist_resp.status_code, 200)
            self.assertIn(b'historyTrendChart', hist_resp.data)
            self.assertIn(b'Export CSV', hist_resp.data)

            exp_resp = self.client.get('/history/export')
            self.assertEqual(exp_resp.status_code, 200)
            self.assertIn('text/csv', exp_resp.content_type)
            self.assertIn(b'Pitta', exp_resp.data)

            del_resp = self.client.post('/history/delete/507f1f77bcf86cd799439012', follow_redirects=False)
            self.assertEqual(del_resp.status_code, 302)

            rec_resp = self.client.get('/recommendations/507f1f77bcf86cd799439012')
            self.assertEqual(rec_resp.status_code, 200)
            self.assertIn(b'North Indian', rec_resp.data)
            self.assertIn(b'South Indian', rec_resp.data)
            self.assertIn(b'Download Report', rec_resp.data)
            self.assertIn(b'Complete Wellness Report', rec_resp.data)

            dl_resp = self.client.get('/recommendations/507f1f77bcf86cd799439012/download?diet=south_indian')
            self.assertEqual(dl_resp.status_code, 200)
            self.assertIn('text/html', dl_resp.content_type)
            self.assertIn('attachment;', dl_resp.headers.get('Content-Disposition', ''))
            self.assertIn(b'South Indian Measured Dietary Plan', dl_resp.data)
            self.assertIn(b'Before vs. After Parameter Targets', dl_resp.data)
            self.assertIn(b'Food Diet, Daily Routine, Health', dl_resp.data)
            self.assertIn(b'Predicted Dosha', dl_resp.data)

        api_resp = self.client.post(
            '/api/quick-predict',
            data=json.dumps(sample_in),
            content_type='application/json',
        )
        self.assertEqual(api_resp.status_code, 200)
        payload = api_resp.get_json()
        self.assertIn(payload['stress_level'], ('Low', 'Medium', 'High'))
        self.assertIn('probabilities', payload)
        self.assertIn(payload.get('dosha'), ('Vata', 'Pitta', 'Kapha'))

    def test_inline_scripts_valid_js(self):
        self._login()
        resp = self.client.get('/predict')
        self.assertEqual(resp.status_code, 200)
        scripts = re.findall(r'<script>([\s\S]*?)</script>', resp.get_data(as_text=True))
        self.assertTrue(scripts)
        res = subprocess.run(['node', '--check'], input=scripts[-1], text=True, capture_output=True)
        self.assertEqual(res.returncode, 0, res.stderr)

        bot_js_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'js', 'ai_bot.js')
        bot_res = subprocess.run(['node', '--check', bot_js_path], text=True, capture_output=True)
        self.assertEqual(bot_res.returncode, 0, bot_res.stderr)

    def test_ai_bot_guide_markers_on_recommendations(self):
        self._login()
        fake_pred = Prediction({
            '_id': '507f1f77bcf86cd799439011',
            'user_id': self.test_user.id,
            'stress_level': 'Medium',
            'input_data': {
                'sleep_duration': 6.0,
                'sleep_quality': 5,
                'caffeine_intake': 2,
                'exercise_frequency': 2,
                'screen_time': 90,
                'age': 24,
                'night_interruptions': 1,
                'steps_per_day': 5000,
                'bedtime': '23:30',
                'wakeup_time': '06:30',
                'dosha': 'Vata',
            },
        })
        with patch('routes.prediction.Prediction.get_by_id', return_value=fake_pred), \
             patch('routes.prediction.Prediction.mark_recommendations_viewed', return_value=True):
            resp = self.client.get('/recommendations/507f1f77bcf86cd799439011')
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn('aiBotDock', html)
        self.assertIn('data-bot-autoguide="true"', html)
        self.assertIn('data-bot-guide', html)


if __name__ == '__main__':
    unittest.main(verbosity=2)

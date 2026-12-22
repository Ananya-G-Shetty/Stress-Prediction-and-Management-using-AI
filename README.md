# Ayurvedic Wellness — Human Stress Prediction & Holistic Recommendation System

A full-stack **Flask + MongoDB + XGBoost** web application that predicts a user's stress level (`Low`, `Medium`, `High`) from sleep and lifestyle metrics, visualizes **Before & After** parameter distributions with interactive pie charts, animates reactive **Anime Brain Stress Mascots**, and delivers personalized **Ayurvedic recommendations** with measured dosages, real Indian products, recipes, embedded Yoga/Pranayama demo videos, and toggleable **North Indian / South Indian** dietary plans.

---

## Table of Contents

1. [Tech Stack](#tech-stack)
2. [Project Structure](#project-structure)
3. [Features Overview](#features-overview)
4. [Setup & Running Locally](#setup--running-locally)
5. [Routes & Endpoints](#routes--endpoints)
6. [MongoDB Collections & Schema](#mongodb-collections--schema)
7. [Machine Learning Pipeline](#machine-learning-pipeline)
8. [Developer Guide: How to Add or Change Features](#developer-guide-how-to-add-or-change-features)
9. [Troubleshooting](#troubleshooting)

---

## Tech Stack

- **Backend:** Python 3.14, Flask, Flask-Login, Flask-WTF, WTForms, Flask-PyMongo, PyMongo, bcrypt, python-dotenv
- **ML & Data:** XGBoost, scikit-learn (`StandardScaler`), pandas, numpy, joblib
- **Frontend:** Jinja2 HTML templates, custom CSS (`static/css/style.css`), vanilla JS (`static/js/main.js`), locally bundled **Chart.js 4.4.7** + **chartjs-plugin-datalabels 2.2.0** (`static/js/`), inline animated SVG mascots (`templates/_anime_brain.html`)
- **Database:** MongoDB (Atlas or local MongoDB instance)

---

## Project Structure

```text
HumanStress/
├── app.py                          # App factory (create_app), blueprint registration, MongoDB indexes
├── config.py                       # Config class loading SECRET_KEY and MONGO_URI from .env
├── requirements.txt                # Python dependencies
├── .env                            # Environment variables (MONGO_URI, etc. — do not commit secrets)
├── README.md                       # Project documentation
├── .gitignore                      # Ignores .env, venv/, __pycache__/
│
├── tests/
│   └── test_app.py                 # Automated unit & route tests (unittest)
│
├── models/
│   ├── __init__.py
│   ├── user.py                     # User model (bcrypt password hashing, Flask-Login UserMixin)
│   └── prediction.py               # Prediction model (CRUD + aggregation stats for history)
│
├── routes/
│   ├── __init__.py
│   ├── main.py                     # Landing page ('/') and '/about'
│   ├── auth.py                     # '/login', '/register', '/logout' + LoginForm / RegisterForm
│   └── prediction.py               # '/predict', '/history', '/recommendations/<id>', '/api/quick-predict'
│                                   # + PredictionForm, ML inference, rule adjustments, improvement & Ayurvedic engines
│
├── training/
│   ├── HumanStress.ipynb           # Model training notebook
│   ├── synthetic_sleep_stress_dataset.csv
│   ├── best_stress_model_xgb.pkl   # Active XGBoost classifier loaded by routes/prediction.py
│   └── feature_scaler.pkl          # Active StandardScaler loaded by routes/prediction.py
│
├── ml_models/                      # Backup/copy of trained pickle artifacts
│   ├── best_stress_model_xgb.pkl
│   └── feature_scaler.pkl
│
├── static/
│   ├── css/
│   │   └── style.css               # Complete theme, charts, AM/PM pickers, North/South toggle, anime mascot animations
│   └── js/
│       ├── main.js                 # Navbar, alerts, form validation, range sliders, spinners
│       ├── chart.umd.min.js        # Local Chart.js bundle
│       └── chartjs-plugin-datalabels.min.js
│
└── templates/
    ├── base.html                   # Shared navbar, flash alerts, layout wrapper
    ├── _anime_brain.html           # Reusable animated anime brain SVG macro (moods: low, medium, high, calm)
    ├── about.html                  # Model overview, Dosha guide, and wellness disclaimer
    ├── home.html                   # Split hero with interactive Anime Mind Buddy + Ayurveda overview
    ├── login.html                  # Sign-in page
    ├── register.html               # Account registration page
    ├── prediction.html             # Prediction form (0-allowed, AM/PM pickers, Dosha), Live Mind Buddy, Before & After pie charts
    ├── history.html                # Prediction history table, trend line chart, overall & modal pie charts, CSV export, delete
    └── recommendation.html         # Personalized improvements, Dosha care, real products/recipes, Yoga videos, Indian diet toggle
```

---

## Features Overview

1. **Authentication (`routes/auth.py`, `models/user.py`)**
   - Email/password registration and login with `bcrypt` hashing and session cookies via `Flask-Login`.
2. **Stress Prediction & Live Preview (`templates/prediction.html`, `routes/prediction.py`)**
   - **10 Lifestyle Inputs:** Sleep Duration (`0–24 hrs`), Sleep Quality (`0–10`), Night Interruptions (`0–20`), Bedtime (`12h + AM/PM`), Wake-up Time (`12h + AM/PM`), Caffeine Intake (`0–20 cups`), Exercise Frequency (`0–7 days/wk`), Screen Time Before Bed (`0+ min`, no upper cap), Steps Per Day (`0–50,000`), and Age (`10–120 yrs`).
   - **Live Anime Brain Buddy:** Reacts dynamically as you change inputs (`Low` Zen Lotus, `Medium` Busy Mind, `High` Overloaded Sparks).
   - **Before Prediction Pie Chart:** Live normalized breakdown of all 10 inputs showing each parameter's name, exact entered number/unit, and percentage share.
   - **After Prediction Pie Chart:** Shows **Recommended Parameter Improvements** (`Before → After`, numeric delta `+`/`-`, and new percentage share) calculated by `compute_improved_parameters()`.
3. **Prediction History (`templates/history.html`, `models/prediction.py`)**
   - Summary cards (`Total`, `Low`, `Medium`, `High`), **Overall Stress History Distribution** pie chart, full history table, and a **Pie Charts** modal on every row showing that record's Before & After pie charts.
4. **Ayurvedic Recommendations (`templates/recommendation.html`, `routes/prediction.py`)**
   - **Personalized Improvisations:** Every parameter needing improvement with `Now → Target (Delta)` badges and exact measured action steps.
   - **Ayurvedic Herbs & Supplements:** Exact dosages (`mg`/`g`/`tsp`/`ml`), real Indian Ayurvedic product names, and step-by-step preparation recipes.
   - **Yogasana & Pranayama:** Exact hold times, sets, and breath counts (`4s:6s`) + embedded YouTube demo videos + direct YouTube fallback links.
   - **Indian Dietary Plans:** Interactive **North Indian / South Indian** cuisine toggle with measured meals (`g`, `ml`, `pcs`, `kcal`) and `localStorage` persistence.
   - **Lifestyle, Meditation & Dinacharya:** Measured daily routine from morning wake-up to bedtime.

---

## Setup & Running Locally

### 1. Prerequisites
- Python 3.11+ (project `venv` uses Python 3.14)
- MongoDB Atlas cluster (or local MongoDB running on `mongodb://localhost:27017`)

### 2. Environment Configuration (`.env`)
`config.py` reads `MONGO_URI` (and optionally `SECRET_KEY`) from `.env`:

```env
MONGO_URI="mongodb+srv://<db_username>:<db_password>@<cluster-host>/stress_prediction_db?retryWrites=true&w=majority&appName=Cluster0"
# Optional:
# SECRET_KEY="your-secret-key"
```

> **Note for MongoDB Atlas:** Under **Security → Network Access**, allow your current IPv4 address or `0.0.0.0/0` (Allow Access from Anywhere) if your ISP IP changes frequently; otherwise Python will raise `[SSL: TLSV1_ALERT_INTERNAL_ERROR]` during startup.

### 3. Install Dependencies (if setting up fresh)
```powershell
cd "C:\Users\Lenovo\Downloads\HumanStress\HumanStress"
python -m venv venv
.\venv\Scripts\pip.exe install -r requirements.txt
```

### 4. Run the Server
```powershell
cd "C:\Users\Lenovo\Downloads\HumanStress\HumanStress"
.\venv\Scripts\python.exe app.py
```
Then open **http://127.0.0.1:5000** in your browser.

---

## Routes & Endpoints

| Method | Path | Handler (`routes/`) | Auth Required | Purpose |
| :--- | :--- | :--- | :---: | :--- |
| `GET` | `/` | `main.home` | No | Landing page with interactive Anime Mind Buddy |
| `GET` | `/about` | `main.about` | No | About view (requires `templates/about.html` if used) |
| `GET, POST` | `/login` | `auth.login` | No | User sign-in |
| `GET, POST` | `/register` | `auth.register` | No | New user registration |
| `GET` | `/logout` | `auth.logout` | Yes | Sign out |
| `GET, POST` | `/predict` | `prediction.predict` | Yes | Stress prediction form + live Before/After pie charts |
| `GET` | `/history` | `prediction.history` | Yes | User prediction history + trend, overview & modal pie charts |
| `GET` | `/history/export` | `prediction.export_history` | Yes | Download prediction history as CSV |
| `POST` | `/history/delete/<prediction_id>` | `prediction.delete_prediction` | Yes | Delete a prediction record from history |
| `GET` | `/recommendations/<prediction_id>` | `prediction.recommendations` | Yes | Personalized Ayurvedic recommendations page |
| `POST` | `/api/quick-predict` | `prediction.quick_predict` | Yes | JSON API returning `stress_level` and `message` |

---

## MongoDB Collections & Schema

Configured in `app.py` (`create_app()` creates indexes automatically on startup):

1. **`users`** (unique index on `email`)
   ```json
   {
     "_id": "ObjectId",
     "email": "user@example.com",
     "username": "Ananya_Shetty",
     "password": "bcrypt_hashed_bytes",
     "full_name": "Ananya Shetty",
     "avatar_color": "#8B4513",
     "created_at": "ISODate"
   }
   ```

2. **`predictions`** (indexes on `user_id`, `created_at`)
   ```json
   {
     "_id": "ObjectId",
     "user_id": "string(user._id)",
     "input_data": {
       "sleep_duration": 7.0,
       "sleep_quality": 8,
       "caffeine_intake": 0,
       "exercise_frequency": 1,
       "screen_time": 120,
       "age": 20,
       "night_interruptions": 1,
       "steps_per_day": 5000,
       "bedtime": "22:30",
       "wakeup_time": "06:30"
     },
     "stress_level": "Low | Medium | High",
     "created_at": "ISODate",
     "recommendations_viewed": false
   }
   ```

---

## Machine Learning Pipeline

- **Model Artifacts:** `routes/prediction.py` loads `training/best_stress_model_xgb.pkl` and `training/feature_scaler.pkl` on module import.
- **Feature Order Expected by Scaler & Model:**
  1. `Sleep_Duration` (float)
  2. `Sleep_Quality` (int, `0–10`)
  3. `Caffeine_Intake` (int)
  4. `Exercise_Frequency` (int, `0–7`)
  5. `Screen_Time_Before_Bed` (int)
  6. `Age` (int)
  7. `Night_Interruptions` (int)
  8. `Steps_per_Day` (int)
  9. `Bedtime_Hour` (decimal hour via `time_to_hour()`)
  10. `Wakeup_Hour` (decimal hour via `time_to_hour()`)
- **Label Mapping:** `STRESS_LABELS = {0: 'High', 1: 'Low', 2: 'Medium'}` (matches `sklearn.preprocessing.LabelEncoder` alphabetical order)
- **Rule-Based Overrides (`adjust_prediction_based_on_rules()`):**
  - If `Sleep_Quality == 0` and `Exercise_Frequency == 0` → `High`.
  - If `Sleep_Quality <= 2` and `>= 2` negative lifestyle factors → upgrades `Low` to `Medium`.
  - If `Exercise_Frequency == 0` and `Sleep_Quality <= 3` → upgrades `Low` to `Medium`.

---

## Developer Guide: How to Add or Change Features

### 1. Add or Modify Form Inputs & Validation
- **Backend Form & Route (`routes/prediction.py`):**
  - Update `PredictionForm` (use `InputRequired()` for any field where `0` is valid; `DataRequired()` treats `0` as empty).
  - Add the field to `input_data`, `readable_input`, `build_model_input()`, and `compute_improved_parameters()`.
- **Frontend Form (`templates/prediction.html` & `static/js/main.js`):**
  - Add the form field HTML in `prediction.html`.
  - Add its metadata entry (`id`, `name`, `max`, `unit`, `color`, `isTime`) to `INPUT_FIELDS_META` in `templates/prediction.html` and `INPUT_META` in `templates/history.html` so both pie charts include it.
  - Note that `static/js/main.js` runs client-side `validateInput()` on `.form-input` elements (`min`/`max`/`required`).

### 2. Swap or Retrain the ML Model
- Retrain in `training/HumanStress.ipynb`, keeping the exact 10 feature column names and order (or update `input_data` keys in `routes/prediction.py` to match).
- Export the new model and scaler to `training/best_stress_model_xgb.pkl` and `training/feature_scaler.pkl`.
- Keep `ml_models/` synced if you also store backups there.

### 3. Update Rule Adjustments or Target Improvement Thresholds
- **Stress Rule Overrides:** Edit `adjust_prediction_based_on_rules()` in `routes/prediction.py`.
- **After-Prediction Improvement Targets:** Edit `compute_improved_parameters()` in `routes/prediction.py` (controls target sleep hours, quality, bedtime, wake-up time, caffeine cap, exercise days, screen time cap, and step targets).

### 4. Add/Edit Ayurvedic Products, Recipes, Yoga Videos, or Indian Diets
- Everything is data-driven inside `get_recommendations(stress_level, input_data)` in `routes/prediction.py`:
  - **`ayurvedic_herbs`:** Add/update `name`, `description`, `dosage`, `products` (list of strings), `recipe` (string), and `icon`.
  - **`yoga_practices`:** Add/update `name`, `description`, `duration`, `video_id` (YouTube 11-char ID), `video_title`, `video_url`, and `icon`.
  - **`dietary_tips`:** Structured as `{'north_indian': [...], 'south_indian': [...]}`. Add a third cuisine style (e.g., `'east_indian'` or `'west_indian'`) by adding its key here plus a matching `<button class="diet-toggle-btn" data-diet="...">` and `<div class="diet-panel" id="diet-panel-...">` in `templates/recommendation.html`.
  - **`personalized_tips`:** Controlled by `improvement_guidance` inside `get_recommendations()`—keys must match the parameter `name` values from `compute_improved_parameters()`.

### 5. Customize Anime Brain Mascots & Animations
- **SVG Character & Expressions:** Edit `templates/_anime_brain.html`. Pass `{{ anime_brain(mood, size, id_prefix) }}` where `mood` is `'low'`, `'medium'`, `'high'`, or `'calm'`, and `size` is `'sm'`, `'md'`, or `'lg'`.
- **Keyframes & Aura Colors:** Edit the `.anime-brain-*` and `@keyframes anime*` sections at the bottom of `static/css/style.css`.
- **Live Reactivity Rules on `/predict`:** Edit `updateLiveBrainMascot()` in `templates/prediction.html`.

### 6. Add a New Page or Route
- Add a route function to an existing blueprint (`routes/main.py`, `routes/auth.py`, `routes/prediction.py`) or create a new blueprint and register it inside `create_app()` in `app.py`.
- Create a template extending `{% extends "base.html" %}` in `templates/`.

---

## Troubleshooting

- **`ServerSelectionTimeoutError: [SSL: TLSV1_ALERT_INTERNAL_ERROR]` on startup:**
  - Your current public IPv4 is not in MongoDB Atlas **Network Access**, or the Atlas cluster is paused. Add `0.0.0.0/0` (or your current IPv4) and ensure `Cluster0` is resumed/active.
- **Changes to CSS/JS not appearing in browser:**
  - Hard-refresh with **`Ctrl + F5`** to clear cached `static/css/style.css` or `static/js/`.
- **YouTube embed shows playback error on a specific video:**
  - The video owner may have disabled embedding on `localhost`; click the **Watch Demo on YouTube** link right below the player or replace `video_id` in `routes/prediction.py` with another embeddable video ID.
- **Pickle / sklearn version warnings in console:**
  - Warning logs from loading `best_stress_model_xgb.pkl` / `StandardScaler` under newer `xgboost` / `scikit-learn` versions are non-fatal; re-saving the model in the current `venv` removes them if desired.

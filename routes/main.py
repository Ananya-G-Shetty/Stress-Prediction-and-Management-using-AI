from flask import Blueprint, render_template, request
from flask_login import current_user

main_bp = Blueprint('main', __name__)

@main_bp.route('/')
def home():
    weekly_ctx = {}
    if current_user.is_authenticated:
        from routes.weekly import build_weekly_context
        cycle_id = request.args.get('cycle_id')
        start_new = request.args.get('new_cycle') == '1'
        tab = request.args.get('tab')
        weekly_ctx = build_weekly_context(
            current_user.id, cycle_id=cycle_id, start_new=start_new, requested_tab=tab
        )
    return render_template('home.html', **weekly_ctx)

@main_bp.route('/emergency-relief')
def emergency_relief():
    return render_template('emergency_relief.html')

@main_bp.route('/about')
def about():
    return render_template('about.html')
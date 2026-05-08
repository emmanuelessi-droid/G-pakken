from flask import Blueprint, render_template, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

planning_bp = Blueprint('planning', __name__)

@planning_bp.route('/planning-activites')
@login_required
def index():
    return render_template('planning/index.html', **get_common("Planning et activites"))

@planning_bp.route('/planning')
@login_required
def planning():
    conn = get_db()
    items = conn.execute("SELECT * FROM planning WHERE school_id = ? ORDER BY day_of_week, time_start", (session['user']['school_id'],)).fetchall()
    return render_template('planning/planning.html', items=[dict(i) for i in items], **get_common("Planning"))

@planning_bp.route('/activities')
@login_required
def activities():
    conn = get_db()
    items = conn.execute("SELECT * FROM activities WHERE school_id = ? ORDER BY date DESC", (session['user']['school_id'],)).fetchall()
    return render_template('planning/activities.html', items=[dict(i) for i in items], **get_common("Activites"))

def get_common(page_title="Planning et activites"):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    initials = get_user_initials(user['full_name'])
    return dict(user=user, settings=settings, initials=initials, page_title=page_title)

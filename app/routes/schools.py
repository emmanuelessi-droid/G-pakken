from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, superadmin_required, get_user_initials
from app.db import get_db, fetch_settings

schools_bp = Blueprint('schools', __name__)

@schools_bp.route('/schools')
@superadmin_required
def index():
    user = session['user']
    settings = fetch_settings(user['school_id'])
    conn = get_db()
    schools = conn.execute("SELECT * FROM schools ORDER BY name").fetchall()
    return render_template('schools/list.html',
        page_title='Ecoles',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        schools=[dict(s) for s in schools],
    )

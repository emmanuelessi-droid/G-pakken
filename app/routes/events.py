from flask import Blueprint, render_template, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

events_bp = Blueprint('events', __name__)

@events_bp.route('/pakken-event')
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    space_bookings = conn.execute("SELECT * FROM space_bookings WHERE school_id = ? ORDER BY event_date DESC", (school_id,)).fetchall()
    pool_subs = conn.execute("SELECT * FROM pool_subscriptions WHERE school_id = ? ORDER BY created_at DESC", (school_id,)).fetchall()
    return render_template('events/index.html',
        page_title='Pakken Event',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        space_bookings=[dict(b) for b in space_bookings],
        pool_subscriptions=[dict(s) for s in pool_subs],
    )

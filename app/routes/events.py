import os
import time
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
import config

events_bp = Blueprint('events', __name__)

@events_bp.route('/pakken-event')
@login_required
@permission_required('events.view')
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

@events_bp.route('/pakken-event/booking/add', methods=['POST'])
@login_required
@permission_required('events.manage')
def add_booking():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("""INSERT INTO space_bookings (school_id, client_name, client_phone, client_email, event_type, event_date, event_start_time, event_end_time, guest_count, price, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (school_id,
         request.form.get('client_name', '').strip(),
         request.form.get('client_phone', '').strip(),
         request.form.get('client_email', '').strip(),
         request.form.get('event_type', '').strip(),
         request.form.get('event_date', '').strip(),
         request.form.get('event_start_time', '').strip(),
         request.form.get('event_end_time', '').strip(),
         int(request.form.get('guest_count', 0)),
         float(request.form.get('price', 0)),
         request.form.get('notes', '').strip()))
    conn.commit()
    flash('Reservation enregistree.', 'success')
    return redirect(url_for('events.index'))

@events_bp.route('/pakken-event/subscription/add', methods=['POST'])
@login_required
@permission_required('events.manage')
def add_subscription():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    sub_type = request.form.get('subscription_type', '')
    entries = int(request.form.get('entries_remaining', 0)) if sub_type == '10-entry' else None

    photo = request.files.get('photo')
    photo_url = None
    if photo and photo.filename:
        upload_dir = config.UPLOADS_DIR / 'subscriptions'
        os.makedirs(upload_dir, exist_ok=True)
        ext = os.path.splitext(photo.filename)[1].lower()
        if ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
            filename = secure_filename(f"sub_{user['id']}_{int(time.time())}{ext}")
            photo.save(os.path.join(upload_dir, filename))
            photo_url = '/static/uploads/subscriptions/' + filename

    conn.execute("""INSERT INTO pool_subscriptions (school_id, full_name, phone, email, address, subscription_type, start_date, end_date, price, entries_remaining, photo_url)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (school_id,
         request.form.get('full_name', '').strip(),
         request.form.get('phone', '').strip(),
         request.form.get('email', '').strip(),
         request.form.get('address', '').strip(),
         sub_type,
         request.form.get('start_date', '').strip(),
         request.form.get('end_date', '').strip(),
         float(request.form.get('price', 0)),
         entries,
         photo_url))
    conn.commit()
    flash('Abonnement enregistre.', 'success')
    return redirect(url_for('events.index'))

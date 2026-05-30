import json
from datetime import datetime
from flask import Blueprint, render_template, request, session, redirect, url_for, flash
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from app.push import send_to_school

staff_space_bp = Blueprint('staff_space', __name__)

def _get_staff_id(conn, user, school_id):
    sid = user.get('linked_staff_id')
    if sid:
        row = conn.execute("SELECT id FROM staff WHERE id = ? AND school_id = ?", (sid, school_id)).fetchone()
        if row:
            return row['id']
    row = conn.execute(
        "SELECT id FROM staff WHERE full_name = ? AND school_id = ? ORDER BY id DESC LIMIT 1",
        (user['full_name'], school_id),
    ).fetchone()
    if row:
        conn.execute("UPDATE users SET linked_staff_id = ? WHERE id = ?", (row['id'], user['id']))
        user['linked_staff_id'] = row['id']
        session['user'] = user
        return row['id']
    return None

@staff_space_bp.route('/staff-space', methods=['GET', 'POST'])
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    staff_id = _get_staff_id(conn, user, school_id)

    if request.method == 'POST':
        if staff_id:
            permission_type = request.form.get('permission_type', '').strip()
            start_date = request.form.get('start_date', '').strip()
            end_date = request.form.get('end_date', '').strip() or None
            start_time = request.form.get('start_time', '').strip() or None
            end_time = request.form.get('end_time', '').strip() or None
            reason = request.form.get('reason', '').strip() or None
            if permission_type and start_date:
                conn.execute("""
                    INSERT INTO staff_permissions (school_id, staff_id, permission_type, start_date, end_date, start_time, end_time, reason, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """, (school_id, staff_id, permission_type, start_date, end_date, start_time, end_time, reason))
                msg = f"Demande de permission de {user['full_name']} ({permission_type})"
                conn.execute(
                    "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
                    ('info', msg, '/staff/permissions', school_id),
                )
                conn.commit()
                flash('Permission soumise avec succes.', 'success')
            else:
                flash('Type et date debut sont requis.', 'error')
        return redirect(url_for('staff_space.index'))

    member = conn.execute("SELECT * FROM staff WHERE id = ? AND school_id = ?", (staff_id, school_id)).fetchone() if staff_id else None

    evaluations = []
    permissions = []
    pointages = []
    weekly_bilans = []

    if member:
        evaluations = conn.execute(
            "SELECT * FROM staff_evaluations WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id),
        ).fetchall()
        evaluations = [dict(e) for e in evaluations]
        for e in evaluations:
            if e.get('criteria_json'):
                try:
                    e['criteria_json'] = json.loads(e['criteria_json'])
                except (json.JSONDecodeError, TypeError):
                    pass
        permissions = conn.execute(
            "SELECT * FROM staff_permissions WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC LIMIT 5",
            (staff_id, school_id),
        ).fetchall()
        pointages = conn.execute(
            "SELECT * FROM staff_pointage WHERE staff_id = ? AND school_id = ? ORDER BY date DESC LIMIT 10",
            (staff_id, school_id),
        ).fetchall()
        weekly_bilans = conn.execute(
            "SELECT * FROM staff_weekly_bilans WHERE staff_id = ? AND school_id = ? ORDER BY week_start DESC LIMIT 5",
            (staff_id, school_id),
        ).fetchall()

    return render_template('staff_space.html',
        page_title='Espace personnel',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        member=dict(member) if member else None,
        evaluations=evaluations,
        permissions=[dict(p) for p in permissions],
        pointages=[dict(p) for p in pointages],
        weekly_bilans=[dict(b) for b in weekly_bilans],
    )

@staff_space_bp.route('/staff-space/messages', methods=['GET', 'POST'])
@login_required
def staff_messages():
    user = session['user']
    if user['role'] != 'staff':
        flash('Acces reserve au personnel.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    linked_staff_id = user.get('linked_staff_id')
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        subject = request.form.get('subject', '').strip()
        body = request.form.get('body', '').strip()
        if not subject or not body:
            flash('Sujet et message sont requis.', 'error')
            return redirect(url_for('staff_space.staff_messages'))

        conn.execute("""
            INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role)
            VALUES (?, ?, ?, ?, 'staff')
        """, (school_id, linked_staff_id, subject, body))
        msg = f"Nouveau message de {user['full_name']}: {subject}"
        conn.execute(
            "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
            ('message', msg, '/messaging/staff', school_id),
        )
        send_to_school(conn, school_id, f"Nouveau message du personnel", subject, '/messaging/staff')
        conn.commit()
        flash('Message envoye. L\'ecole vous repondra bientot.', 'success')
        return redirect(url_for('staff_space.staff_messages'))

    messages = conn.execute("""
        SELECT * FROM staff_messages WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC
    """, (linked_staff_id, school_id)).fetchall()

    conn.execute("UPDATE staff_messages SET is_read = 1 WHERE staff_id = ? AND school_id = ? AND sender_role = 'admin'", (linked_staff_id, school_id))
    conn.commit()

    return render_template('staff_space_messages.html',
        page_title='Messagerie',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        messages=[dict(m) for m in messages],
    )

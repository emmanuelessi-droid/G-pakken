from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings

attendance_bp = Blueprint('attendance', __name__)

@attendance_bp.route('/staff/pointage')
@login_required
@permission_required('staff.view')
def pointage():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    rows = conn.execute("""
        SELECT sp.*, s.full_name as staff_name, s.position
        FROM staff_pointage sp
        JOIN staff s ON sp.staff_id = s.id
        WHERE sp.school_id = ?
        ORDER BY sp.date DESC, sp.created_at DESC
    """, (school_id,)).fetchall()

    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()

    return render_template('attendance/list.html',
        page_title='Pointage',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        records=[dict(r) for r in rows],
        staff_list=[dict(s) for s in staff_list],
    )

@attendance_bp.route('/staff/pointage/add', methods=['POST'])
@login_required
@permission_required('staff.manage')
def add_pointage():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    staff_id = request.form.get('staff_id', '')
    date = request.form.get('date', '').strip()
    check_in = request.form.get('check_in', '').strip()
    check_out = request.form.get('check_out', '').strip()
    status = request.form.get('status', 'present').strip()
    notes = request.form.get('notes', '').strip()
    conn.execute(
        "INSERT INTO staff_pointage(school_id, staff_id, date, check_in, check_out, status, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (school_id, int(staff_id), date, check_in, check_out, status, notes),
    )
    conn.commit()
    flash('Pointage enregistre.', 'success')
    return redirect(url_for('attendance.pointage'))

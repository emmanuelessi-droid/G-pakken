from flask import Blueprint, render_template, session, redirect, url_for, flash, request
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from app.push import send_to_user

appointments_bp = Blueprint('appointments', __name__)

@appointments_bp.route('/appointments')
@login_required
@permission_required('planning.view')
def list_appointments():
    user = session['user']
    if user['role'] in ('parent', 'staff'):
        flash('Acces reserve a l\'administration.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    conn = get_db()
    status_filter = request.args.get('status', '')

    query = """
        SELECT a.*, p.full_name as parent_name, p.phone as parent_phone
        FROM appointments a
        JOIN parents p ON a.parent_id = p.id
        WHERE a.school_id = ?
    """
    params = [school_id]
    if status_filter:
        query += " AND a.status = ?"
        params.append(status_filter)
    query += " ORDER BY a.appointment_date DESC, a.time_slot DESC"

    appointments = conn.execute(query, params).fetchall()

    return render_template('appointments/list.html',
        page_title='Rendez-vous',
        user=user,
        settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        appointments=[dict(a) for a in appointments],
        current_status=status_filter,
    )

@appointments_bp.route('/appointments/<int:id>/status', methods=['POST'])
@login_required
@permission_required('planning.manage')
def update_status(id):
    user = session['user']
    if user['role'] in ('parent', 'staff'):
        flash('Acces reserve a l\'administration.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    conn = get_db()
    appointment = conn.execute("SELECT * FROM appointments WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not appointment:
        flash('Rendez-vous introuvable.', 'error')
        return redirect(url_for('appointments.list_appointments'))

    new_status = request.form.get('status', '')
    admin_notes = request.form.get('admin_notes', '').strip()

    if new_status in ('confirmed', 'cancelled', 'completed'):
        conn.execute("""
            UPDATE appointments SET status = ?, admin_notes = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S','now')
            WHERE id = ?
        """, (new_status, admin_notes or None, id))
        conn.commit()

        parent = conn.execute("SELECT full_name FROM parents WHERE id = ?", (appointment['parent_id'],)).fetchone()
        parent_name = parent['full_name'] if parent else 'Un parent'
        msg = f"Rendez-vous {new_status} pour {parent_name} le {appointment['appointment_date']} a {appointment['time_slot']}"
        conn.execute(
            "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
            ('appointment', msg, '/appointments', school_id),
        )

        status_labels = {'confirmed': 'confirme', 'cancelled': 'annule', 'completed': 'termine'}
        parent_msg = f"Votre rendez-vous du {appointment['appointment_date']} a {appointment['time_slot']} a ete {status_labels.get(new_status, new_status)}"
        parent_users = conn.execute(
            "SELECT id FROM users WHERE linked_parent_id = ? AND school_id = ?",
            (appointment['parent_id'], school_id),
        ).fetchall()
        for pu in parent_users:
            send_to_user(conn, pu['id'], "Rendez-vous " + status_labels.get(new_status, new_status), parent_msg, '/parents-space/appointments')

        conn.commit()
        flash(f'Rendez-vous {new_status}.', 'success')

    return redirect(url_for('appointments.list_appointments'))

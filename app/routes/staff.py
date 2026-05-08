from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

staff_bp = Blueprint('staff', __name__)

@staff_bp.route('/staff')
@login_required
def list_staff():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff = conn.execute("SELECT * FROM staff WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('staff/list.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Personnel',
        staff=[dict(s) for s in staff],
    )

@staff_bp.route('/staff/add', methods=['GET', 'POST'])
@login_required
def add_staff():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        position = request.form.get('position', '').strip()
        phone = request.form.get('phone', '').strip()
        email = request.form.get('email', '').strip()
        conn.execute(
            "INSERT INTO staff(school_id, full_name, position, phone, email) VALUES (?, ?, ?, ?, ?)",
            (school_id, full_name, position, phone, email),
        )
        conn.commit()
        flash('Membre ajoute avec succes.', 'success')
        return redirect(url_for('staff.list_staff'))

    return render_template('staff/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Ajouter un membre',
        member=None,
    )

@staff_bp.route('/staff/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_staff(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        position = request.form.get('position', '').strip()
        phone = request.form.get('phone', '').strip()
        email = request.form.get('email', '').strip()
        conn.execute(
            "UPDATE staff SET full_name=?, position=?, phone=?, email=? WHERE id=? AND school_id=?",
            (full_name, position, phone, email, id, school_id),
        )
        conn.commit()
        flash('Membre modifie avec succes.', 'success')
        return redirect(url_for('staff.list_staff'))

    member = conn.execute("SELECT * FROM staff WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not member:
        flash('Membre introuvable.', 'error')
        return redirect(url_for('staff.list_staff'))
    return render_template('staff/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Modifier un membre',
        member=dict(member),
    )

@staff_bp.route('/staff/delete/<int:id>', methods=['POST'])
@login_required
def delete_staff(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM staff WHERE id = ? AND school_id = ?", (id, school_id))
    conn.commit()
    flash('Membre supprime.', 'success')
    return redirect(url_for('staff.list_staff'))

@staff_bp.route('/staff/evaluations')
@login_required
def evaluations():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("""
        SELECT se.*, s.full_name as staff_name, s.position
        FROM staff_evaluations se
        JOIN staff s ON se.staff_id = s.id
        WHERE se.school_id = ?
        ORDER BY se.created_at DESC
    """, (school_id,)).fetchall()
    return render_template('staff/evaluations.html',
        page_title='Evaluations',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        evaluations=[dict(i) for i in items],
    )

@staff_bp.route('/staff/permissions')
@login_required
def permissions():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("""
        SELECT sp.*, s.full_name as staff_name, s.position
        FROM staff_permissions sp
        JOIN staff s ON sp.staff_id = s.id
        WHERE sp.school_id = ?
        ORDER BY sp.created_at DESC
    """, (school_id,)).fetchall()
    return render_template('staff/permissions.html',
        page_title='Permissions',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        permissions=[dict(i) for i in items],
    )

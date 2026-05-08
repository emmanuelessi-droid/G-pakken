from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

admissions_bp = Blueprint('admissions', __name__)

@admissions_bp.route('/admissions')
@login_required
def list_admissions():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("SELECT * FROM admissions WHERE school_id = ? ORDER BY created_at DESC", (school_id,)).fetchall()
    return render_template('admissions/list.html',
        page_title='Inscriptions',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        admissions=[dict(a) for a in items],
    )

@admissions_bp.route('/admissions/approve/<int:id>', methods=['POST'])
@login_required
def approve(id):
    user = session['user']
    conn = get_db()
    conn.execute("UPDATE admissions SET status='approved' WHERE id=? AND school_id=?", (id, user['school_id']))
    conn.commit()
    flash('Inscription approuvee.', 'success')
    return redirect(url_for('admissions.list_admissions'))

@admissions_bp.route('/admissions/reject/<int:id>', methods=['POST'])
@login_required
def reject(id):
    user = session['user']
    conn = get_db()
    conn.execute("UPDATE admissions SET status='rejected' WHERE id=? AND school_id=?", (id, user['school_id']))
    conn.commit()
    flash('Inscription rejetee.', 'success')
    return redirect(url_for('admissions.list_admissions'))

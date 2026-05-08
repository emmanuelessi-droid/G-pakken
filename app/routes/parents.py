from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

parents_bp = Blueprint('parents', __name__)

@parents_bp.route('/parents')
@login_required
def list_parents():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    parents = conn.execute(
        "SELECT p.*, (SELECT COUNT(*) FROM students WHERE parent_id = p.id) as children_count FROM parents p WHERE p.school_id = ? ORDER BY p.full_name",
        (school_id,),
    ).fetchall()
    return render_template('parents/list.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Parents',
        parents=[dict(p) for p in parents],
    )

@parents_bp.route('/parents/add', methods=['GET', 'POST'])
@login_required
def add_parent():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        phone = request.form.get('phone', '').strip()
        email = request.form.get('email', '').strip()
        address = request.form.get('address', '').strip()
        conn.execute(
            "INSERT INTO parents(school_id, full_name, phone, email, address) VALUES (?, ?, ?, ?, ?)",
            (school_id, full_name, phone, email, address),
        )
        conn.commit()
        flash('Parent ajoute avec succes.', 'success')
        return redirect(url_for('parents.list_parents'))

    return render_template('parents/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Ajouter un parent',
        parent=None,
    )

@parents_bp.route('/parents/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_parent(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        phone = request.form.get('phone', '').strip()
        email = request.form.get('email', '').strip()
        address = request.form.get('address', '').strip()
        conn.execute(
            "UPDATE parents SET full_name=?, phone=?, email=?, address=? WHERE id=? AND school_id=?",
            (full_name, phone, email, address, id, school_id),
        )
        conn.commit()
        flash('Parent modifie avec succes.', 'success')
        return redirect(url_for('parents.list_parents'))

    parent = conn.execute("SELECT * FROM parents WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not parent:
        flash('Parent introuvable.', 'error')
        return redirect(url_for('parents.list_parents'))
    return render_template('parents/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Modifier un parent',
        parent=dict(parent),
    )

@parents_bp.route('/parents/delete/<int:id>', methods=['POST'])
@login_required
def delete_parent(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM parents WHERE id = ? AND school_id = ?", (id, school_id))
    conn.commit()
    flash('Parent supprime.', 'success')
    return redirect(url_for('parents.list_parents'))

from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from app.db import get_db, fetch_settings
from app.auth import login_required, permission_required
from helpers import notify_deletion
from auth import hash_password

users_bp = Blueprint('users', __name__)

# Roles that can be assigned manually. 'superadmin' is reserved to the system
# admin and must never be granted through this UI.
ASSIGNABLE_ROLES = {'admin', 'staff', 'parent', 'teacher', 'director', 'accountant', 'secretary'}

@users_bp.route('/users')
@login_required
@permission_required('users.view')
def list_users():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    rows = conn.execute("""
        SELECT u.id, u.username, u.full_name, u.role, u.linked_parent_id, u.linked_staff_id,
               p.full_name AS parent_name, s.full_name AS staff_name
        FROM users u
        LEFT JOIN parents p ON p.id = u.linked_parent_id
        LEFT JOIN staff s ON s.id = u.linked_staff_id
        WHERE u.school_id = ?
        ORDER BY u.role, u.full_name
    """, (school_id,)).fetchall()
    return render_template('users/list.html', user=user, settings=settings, users=[dict(r) for r in rows])

@users_bp.route('/users/add', methods=['GET', 'POST'])
@login_required
@permission_required('users.manage')
def add_user():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    parents = conn.execute("SELECT id, full_name FROM parents WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    staff = conn.execute("SELECT id, full_name FROM staff WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    roles = conn.execute("SELECT id, name FROM roles WHERE school_id = ? ORDER BY name", (school_id,)).fetchall()

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        full_name = request.form.get('full_name', '').strip()
        password = request.form.get('password', '')
        role = request.form.get('role', 'admin')
        role_id = request.form.get('role_id') or None

        if not username or not full_name or not password:
            flash('Tous les champs sont requis.', 'error')
            return render_template('users/form.html', edit_user=False, user=user, settings=settings, parents=[dict(p) for p in parents], staff=[dict(s) for s in staff], roles=[dict(r) for r in roles])

        if role not in ASSIGNABLE_ROLES:
            flash('Role non autorise.', 'error')
            return render_template('users/form.html', edit_user=False, user=user, settings=settings, parents=[dict(p) for p in parents], staff=[dict(s) for s in staff], roles=[dict(r) for r in roles])

        if len(password) < 6:
            flash('Le mot de passe doit contenir au moins 6 caracteres.', 'error')
            return render_template('users/form.html', edit_user=False, user=user, settings=settings, parents=[dict(p) for p in parents], staff=[dict(s) for s in staff], roles=[dict(r) for r in roles])

        existing = conn.execute("SELECT id FROM users WHERE username = ? AND school_id = ?", (username, school_id)).fetchone()
        if existing:
            flash('Ce nom d\'utilisateur est deja pris.', 'error')
            return render_template('users/form.html', edit_user=False, user=user, settings=settings, parents=[dict(p) for p in parents], staff=[dict(s) for s in staff], roles=[dict(r) for r in roles])

        linked_parent_id = None
        linked_staff_id = None
        if role == 'parent':
            linked_parent_id = request.form.get('linked_parent_id') or None
        elif role == 'staff':
            linked_staff_id = request.form.get('linked_staff_id') or None

        conn.execute(
            "INSERT INTO users(school_id, username, full_name, password_hash, role, linked_parent_id, linked_staff_id, role_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, username, full_name, hash_password(password), role, linked_parent_id, linked_staff_id, role_id),
        )
        conn.commit()
        flash(f'Compte {role} cree pour {full_name}.', 'success')
        return redirect(url_for('users.list_users'))

    return render_template('users/form.html', edit_user=False, user=user, settings=settings, parents=[dict(p) for p in parents], staff=[dict(s) for s in staff], roles=[dict(r) for r in roles])

@users_bp.route('/users/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('users.manage')
def edit_user(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    u = conn.execute("SELECT * FROM users WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not u:
        flash('Utilisateur introuvable.', 'error')
        return redirect(url_for('users.list_users'))

    parents = conn.execute("SELECT id, full_name FROM parents WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    staff = conn.execute("SELECT id, full_name FROM staff WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    roles = conn.execute("SELECT id, name FROM roles WHERE school_id = ? ORDER BY name", (school_id,)).fetchall()

    if request.method == 'POST':
        role = request.form.get('role', u['role'])
        role_id = request.form.get('role_id') or None
        password = request.form.get('password', '')

        if role not in ASSIGNABLE_ROLES:
            flash('Role non autorise.', 'error')
            return render_template('users/form.html', edit_user=dict(u), user=user, settings=settings, parents=[dict(p) for p in parents], staff=[dict(s) for s in staff], roles=[dict(r) for r in roles])

        if password and len(password) < 6:
            flash('Le mot de passe doit contenir au moins 6 caracteres.', 'error')
            return render_template('users/form.html', edit_user=dict(u), user=user, settings=settings, parents=[dict(p) for p in parents], staff=[dict(s) for s in staff], roles=[dict(r) for r in roles])

        if role != u['role']:
            conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, id))

        conn.execute("UPDATE users SET role_id = ? WHERE id = ?", (role_id, id))

        if password:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(password), id))

        if role == 'parent':
            linked_parent_id = request.form.get('linked_parent_id') or None
            conn.execute("UPDATE users SET linked_parent_id = ? WHERE id = ?", (linked_parent_id, id))
        elif role == 'staff':
            linked_staff_id = request.form.get('linked_staff_id') or None
            conn.execute("UPDATE users SET linked_staff_id = ? WHERE id = ?", (linked_staff_id, id))
        else:
            conn.execute("UPDATE users SET linked_parent_id = NULL, linked_staff_id = NULL WHERE id = ?", (id,))

        conn.commit()
        flash('Compte mis a jour.', 'success')
        return redirect(url_for('users.list_users'))

    return render_template('users/form.html', edit_user=dict(u), user=user, settings=settings, parents=[dict(p) for p in parents], staff=[dict(s) for s in staff], roles=[dict(r) for r in roles])

@users_bp.route('/users/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('users.manage')
def delete_user(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    u = conn.execute("SELECT id, full_name, username FROM users WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not u:
        flash('Utilisateur introuvable.', 'error')
        return redirect(url_for('users.list_users'))

    if id == session['user']['id']:
        flash('Impossible de supprimer votre propre compte.', 'error')
        return redirect(url_for('users.list_users'))

    conn.execute("DELETE FROM users WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], f"le compte {u['username']}", url_for('users.list_users'), school_id)
    conn.commit()
    flash(f'Compte {u["username"]} supprime.', 'success')
    return redirect(url_for('users.list_users'))

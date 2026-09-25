from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from auth import hash_password
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from app.helpers import validate_password
from helpers import notify_deletion

parents_bp = Blueprint('parents', __name__)

@parents_bp.route('/parents')
@login_required
@permission_required('parents.view')
def list_parents():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    parents = conn.execute(
        "SELECT p.*, u.username, (SELECT COUNT(*) FROM students WHERE parent_id = p.id) as children_count FROM parents p LEFT JOIN users u ON u.linked_parent_id = p.id WHERE p.school_id = ? ORDER BY p.full_name",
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
@permission_required('parents.manage')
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
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        if not username or not password:
            flash('Nom d\'utilisateur et mot de passe requis.', 'error')
            return redirect(url_for('parents.add_parent'))
        pw_errors = validate_password(password)
        if pw_errors:
            flash('Mot de passe trop faible : ' + ', '.join(pw_errors), 'error')
            return redirect(url_for('parents.add_parent'))

        existing = conn.execute(
            "SELECT id FROM users WHERE username = ? AND school_id = ?",
            (username, school_id),
        ).fetchone()
        if existing:
            flash('Ce nom d\'utilisateur est deja pris.', 'error')
            return redirect(url_for('parents.add_parent'))

        cursor = conn.execute(
            "INSERT INTO parents(school_id, full_name, phone, email, address) VALUES (?, ?, ?, ?, ?)",
            (school_id, full_name, phone, email, address),
        )
        parent_id = cursor.lastrowid
        conn.execute(
            "INSERT INTO users(school_id, username, full_name, password_hash, role, linked_parent_id) VALUES (?, ?, ?, ?, 'parent', ?)",
            (school_id, username, full_name, hash_password(password), parent_id),
        )
        conn.commit()
        flash('Parent ajoute avec succes.', 'success')
        return redirect(url_for('parents.list_parents'))

    return render_template('parents/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Ajouter un parent',
        parent=None,
        linked_user=None,
    )

@parents_bp.route('/parents/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('parents.manage')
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
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        if not username:
            flash('Nom d\'utilisateur requis.', 'error')
            return redirect(url_for('parents.edit_parent', id=id))
        if password:
            pw_errors = validate_password(password)
            if pw_errors:
                flash('Mot de passe trop faible : ' + ', '.join(pw_errors), 'error')
                return redirect(url_for('parents.edit_parent', id=id))

        existing = conn.execute(
            "SELECT u.id FROM users u WHERE u.username = ? AND u.school_id = ? AND (u.linked_parent_id IS NULL OR u.linked_parent_id != ?)",
            (username, school_id, id),
        ).fetchone()
        if existing:
            flash('Ce nom d\'utilisateur est deja pris.', 'error')
            return redirect(url_for('parents.edit_parent', id=id))

        conn.execute(
            "UPDATE parents SET full_name=?, phone=?, email=?, address=? WHERE id=? AND school_id=?",
            (full_name, phone, email, address, id, school_id),
        )

        user_row = conn.execute(
            "SELECT id FROM users WHERE linked_parent_id = ? AND school_id = ?",
            (id, school_id),
        ).fetchone()
        if user_row:
            if password:
                conn.execute(
                    "UPDATE users SET username=?, password_hash=? WHERE id=?",
                    (username, hash_password(password), user_row['id']),
                )
            else:
                conn.execute(
                    "UPDATE users SET username=? WHERE id=?",
                    (username, user_row['id']),
                )
        else:
            if not password:
                flash('Mot de passe requis pour creer un compte.', 'error')
                return redirect(url_for('parents.edit_parent', id=id))
            conn.execute(
                "INSERT INTO users(school_id, username, full_name, password_hash, role, linked_parent_id) VALUES (?, ?, ?, ?, 'parent', ?)",
                (school_id, username, full_name, hash_password(password), id),
            )
        conn.commit()
        flash('Parent modifie avec succes.', 'success')
        return redirect(url_for('parents.list_parents'))

    parent = conn.execute("SELECT * FROM parents WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not parent:
        flash('Parent introuvable.', 'error')
        return redirect(url_for('parents.list_parents'))
    linked_user = conn.execute(
        "SELECT username FROM users WHERE linked_parent_id = ? AND school_id = ?",
        (id, school_id),
    ).fetchone()
    return render_template('parents/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Modifier un parent',
        parent=dict(parent),
        linked_user=dict(linked_user) if linked_user else None,
    )

@parents_bp.route('/parents/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('parents.manage')
def delete_parent(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM students WHERE parent_id = ? AND school_id = ?", (id, school_id))
    conn.execute("UPDATE book_loans SET parent_id = 0 WHERE parent_id = ?", (id,))
    conn.execute("DELETE FROM communications WHERE parent_id = ?", (id,))
    conn.execute("DELETE FROM users WHERE linked_parent_id = ? AND school_id = ?", (id, school_id))
    conn.execute("DELETE FROM messages WHERE parent_id = ?", (id,))
    conn.execute("DELETE FROM appointments WHERE parent_id = ?", (id,))
    conn.execute("DELETE FROM payment_requests WHERE parent_id = ?", (id,))
    conn.execute("UPDATE online_transactions SET parent_id = NULL WHERE parent_id = ?", (id,))
    conn.execute("DELETE FROM parents WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "un parent", url_for('parents.list_parents'), session['user']['school_id'])
    conn.commit()
    flash('Parent supprime.', 'success')
    return redirect(url_for('parents.list_parents'))

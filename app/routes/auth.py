from flask import Blueprint, render_template, request, redirect, url_for, session, flash
import auth as auth_module
from app.db import get_db
from app.auth import write_audit_log

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        conn = get_db()
        schools = conn.execute("SELECT id, name FROM schools WHERE status = 'active' ORDER BY name").fetchall()
        return render_template('login.html', schools=[dict(s) for s in schools])

    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    school_id = request.form.get('school_id', '1')
    ip = request.remote_addr or ''

    conn = get_db()
    schools = conn.execute("SELECT id, name FROM schools WHERE status = 'active' ORDER BY name").fetchall()
    schools_list = [dict(s) for s in schools]

    if auth_module.is_ip_locked(ip):
        flash('Trop de tentatives. Reessayez dans 5 minutes.', 'error')
        return render_template('login.html', schools=schools_list)

    conn = get_db()
    user = conn.execute(
        "SELECT id, username, full_name, password_hash, role, school_id, linked_parent_id FROM users WHERE username = ? AND school_id = ?",
        (username, int(school_id) if school_id.isdigit() else 1),
    ).fetchone()

    if user and auth_module.verify_password(password, user['password_hash']):
        auth_module.record_login_attempt(ip, True)
        session['user'] = {
            'id': user['id'],
            'username': user['username'],
            'full_name': user['full_name'],
            'role': user['role'],
            'school_id': user['school_id'],
            'linked_parent_id': user['linked_parent_id'],
            'school_year': '2025-2026',
        }
        write_audit_log('login', f"Connexion reussie pour {username}", user['full_name'], ip)
        return redirect(url_for('dashboard.index'))

    auth_module.record_login_attempt(ip, False)
    flash('Identifiants incorrects.', 'error')
    return render_template('login.html', schools=schools_list)

@auth_bp.route('/logout')
def logout():
    user = session.pop('user', None)
    if user:
        write_audit_log('logout', f"Deconnexion pour {user['username']}", user['full_name'])
    session.clear()
    return redirect(url_for('auth.login'))

@auth_bp.route('/switch-school/<int:school_id>')
def switch_school(school_id):
    user = session.get('user')
    if user and user['role'] == 'superadmin':
        conn = get_db()
        school = conn.execute("SELECT id FROM schools WHERE id = ? AND status = 'active'", (school_id,)).fetchone()
        if school:
            user['school_id'] = school_id
            session['user'] = user
    return redirect(url_for('dashboard.index'))

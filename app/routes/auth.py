from flask import Blueprint, render_template, request, redirect, url_for, session, flash
import secrets
from datetime import datetime, timedelta
import auth as auth_module
from app.db import get_db
from app.auth import write_audit_log
from app.helpers import validate_password

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    conn = get_db()
    schools = conn.execute("SELECT id, name FROM schools WHERE status = 'active' ORDER BY name").fetchall()
    schools_list = [dict(s) for s in schools]
    school_name = schools_list[0]['name'] if schools_list else "Maison Pakken"

    if request.method == 'GET':
        return render_template('login.html', schools=schools_list, school_name=school_name)

    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    school_id = request.form.get('school_id', '1')
    ip = request.remote_addr or ''

    if auth_module.is_ip_locked(ip):
        flash('Trop de tentatives. Reessayez dans 5 minutes.', 'error')
        return render_template('login.html', schools=schools_list, school_name=school_name)

    user = conn.execute(
        "SELECT id, username, full_name, password_hash, role, school_id, linked_parent_id, linked_staff_id FROM users WHERE username = ? AND school_id = ?",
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
            'linked_staff_id': user['linked_staff_id'],
            'school_year': '2025-2026',
        }
        write_audit_log('login', f"Connexion reussie pour {username}", user['full_name'], ip)
        if user['role'] == 'parent':
            return redirect(url_for('parents_space.index'))
        if user['role'] == 'staff':
            return redirect(url_for('staff_space.index'))
        return redirect(url_for('dashboard.index'))

    auth_module.record_login_attempt(ip, False)
    flash('Identifiants incorrects.', 'error')
    return render_template('login.html', schools=schools_list, school_name=school_name)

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

@auth_bp.route('/mot-de-passe-oublie', methods=['GET', 'POST'])
def forgot_password():
    conn = get_db()
    schools = conn.execute("SELECT id, name FROM schools WHERE status = 'active' ORDER BY name").fetchall()
    schools_list = [dict(s) for s in schools]
    school_name = schools_list[0]['name'] if schools_list else "Maison Pakken"

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        school_id = request.form.get('school_id', '1')

        user = conn.execute(
            "SELECT id, full_name FROM users WHERE username = ? AND school_id = ?",
            (username, int(school_id) if school_id.isdigit() else 1),
        ).fetchone()

        if not user:
            flash('Nom d\'utilisateur introuvable.', 'error')
            return render_template('forgot_password.html', schools=schools_list, school_name=school_name)

        token = secrets.token_hex(4)
        expiry = (datetime.now() + timedelta(minutes=15)).strftime('%Y-%m-%d %H:%M:%S')
        conn.execute("UPDATE users SET reset_token=?, reset_expiry=? WHERE id=?", (token, expiry, user['id']))
        conn.commit()

        return render_template('forgot_password.html', schools=schools_list, school_name=school_name,
            token=token, username=username, full_name=user['full_name'])

    return render_template('forgot_password.html', schools=schools_list, school_name=school_name)

@auth_bp.route('/reinitialiser-mot-de-passe/<username>', methods=['GET', 'POST'])
def reset_password(username):
    conn = get_db()
    schools = conn.execute("SELECT id, name FROM schools WHERE status = 'active' ORDER BY name").fetchall()
    schools_list = [dict(s) for s in schools]
    school_name = schools_list[0]['name'] if schools_list else "Maison Pakken"

    if request.method == 'POST':
        token = request.form.get('token', '').strip()
        new_password = request.form.get('new_password', '')
        confirm = request.form.get('confirm_password', '')

        user = conn.execute(
            "SELECT id, reset_token, reset_expiry FROM users WHERE username = ?",
            (username,),
        ).fetchone()

        if not user or not user['reset_token']:
            flash('Aucune demande de reinitialisation.', 'error')
            return redirect(url_for('auth.forgot_password'))

        expiry = user['reset_expiry']
        if expiry and datetime.now() > datetime.strptime(expiry, '%Y-%m-%d %H:%M:%S'):
            flash('Le code a expire. Recommencez.', 'error')
            conn.execute("UPDATE users SET reset_token=NULL, reset_expiry=NULL WHERE id=?", (user['id'],))
            conn.commit()
            return redirect(url_for('auth.forgot_password'))

        if token != user['reset_token']:
            flash('Code incorrect.', 'error')
            return render_template('reset_password.html', schools=schools_list, school_name=school_name, username=username)

        if new_password != confirm:
            flash('Les mots de passe ne correspondent pas.', 'error')
            return render_template('reset_password.html', schools=schools_list, school_name=school_name, username=username)

        pw_errors = validate_password(new_password)
        if pw_errors:
            flash('Mot de passe trop faible : ' + ', '.join(pw_errors), 'error')
            return render_template('reset_password.html', schools=schools_list, school_name=school_name, username=username)

        new_hash = auth_module.hash_password(new_password)
        conn.execute("UPDATE users SET password_hash=?, reset_token=NULL, reset_expiry=NULL WHERE id=?", (new_hash, user['id']))
        conn.commit()
        flash('Mot de passe reinitialise avec succes. Connectez-vous.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('reset_password.html', schools=schools_list, school_name=school_name, username=username)

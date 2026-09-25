from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from flask import current_app
import secrets
from datetime import datetime, timedelta
import auth as auth_module
import config
from app.db import get_db
from app.auth import write_audit_log
from app.helpers import validate_password
from app.email_utils import send_email

auth_bp = Blueprint('auth', __name__)

RESET_RATE_LIMIT = 3
RESET_RATE_WINDOW = 30  # minutes


def _get_email_for_user(user):
    email = user.get('email') or ''
    if email:
        return email
    conn = get_db()
    if user['linked_parent_id']:
        p = conn.execute("SELECT email FROM parents WHERE id = ?", (user['linked_parent_id'],)).fetchone()
        if p and p['email']:
            return p['email']
    if user['linked_staff_id']:
        s = conn.execute("SELECT email FROM staff WHERE id = ?", (user['linked_staff_id'],)).fetchone()
        if s and s['email']:
            return s['email']
    return ''


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    school_name = "Maison Pakken"

    if request.method == 'GET':
        return render_template('login.html', school_name=school_name)

    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    ip = request.remote_addr or ''

    if auth_module.is_ip_locked(ip):
        flash('Trop de tentatives. Reessayez dans 5 minutes.', 'error')
        return render_template('login.html', school_name=school_name)

    conn = get_db()
    user = conn.execute(
        "SELECT id, username, full_name, password_hash, role, school_id, "
        "linked_parent_id, linked_staff_id, role_id FROM users "
        "WHERE username = ? AND school_id = ?",
        (username, 1),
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
            'role_id': user['role_id'],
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
    return render_template('login.html', school_name=school_name)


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
    school_name = "Maison Pakken"
    ip = request.remote_addr or ''

    if request.method == 'POST':
        # Rate limiting
        rate_key = f'reset_rate_{ip}'
        now_ts = int(datetime.now().timestamp())
        attempts = session.get(rate_key, [])
        attempts = [t for t in attempts if (now_ts - t) < RESET_RATE_WINDOW * 60]
        if len(attempts) >= RESET_RATE_LIMIT:
            flash('Trop de demandes. Reessayez dans 30 minutes.', 'error')
            return render_template('password_reset_request.html', school_name=school_name)

        email = request.form.get('email', '').strip().lower()
        conn = get_db()

        # Find user by email (users.email, parents.email, or staff.email)
        user = conn.execute("SELECT id, full_name, email, linked_parent_id, linked_staff_id "
                            "FROM users WHERE email = ? AND school_id = 1", (email,)).fetchone()

        if not user:
            user = conn.execute(
                "SELECT u.id, u.full_name, u.linked_parent_id, u.linked_staff_id "
                "FROM users u JOIN parents p ON u.linked_parent_id = p.id "
                "WHERE p.email = ? AND u.school_id = 1", (email,)).fetchone()
        if not user:
            user = conn.execute(
                "SELECT u.id, u.full_name, u.linked_parent_id, u.linked_staff_id "
                "FROM users u JOIN staff s ON u.linked_staff_id = s.id "
                "WHERE s.email = ? AND u.school_id = 1", (email,)).fetchone()

        # Always show generic message
        success_msg = "Si cette adresse email est associee a un compte, vous recevrez un lien de reinitialisation."

        if user:
            token = secrets.token_urlsafe(32)
            expiry = (datetime.now() + timedelta(minutes=30)).strftime('%Y-%m-%d %H:%M:%S')
            conn.execute("UPDATE users SET reset_token=?, reset_expiry=? WHERE id=?",
                         (token, expiry, user['id']))
            conn.commit()

            site_url = (config.BASE_URL or request.host_url.rstrip('/'))
            reset_url = f"{site_url}/reinitialiser-mot-de-passe/{token}"

            html = f"""<!DOCTYPE html>
<html><body style="font-family:sans-serif;padding:24px;max-width:560px;margin:auto">
<h2 style="color:#1c1c1c">Reinitialisation de mot de passe</h2>
<p style="color:#546e7a">Bonjour <strong>{user['full_name']}</strong>,</p>
<p style="color:#546e7a">Vous avez demande la reinitialisation de votre mot de passe.</p>
<p style="color:#546e7a">Cliquez sur le bouton ci-dessous pour definir un nouveau mot de passe :</p>
<div style="text-align:center;margin:24px 0">
<a href="{reset_url}" style="display:inline-block;padding:12px 28px;background:#0EA5E9;color:#fff;text-decoration:none;border-radius:8px;font-size:1rem">Reinitialiser mon mot de passe</a>
</div>
<p style="color:#78909c;font-size:0.85rem">Ce lien expirera dans 30 minutes.</p>
<p style="color:#78909c;font-size:0.85rem">Si vous n'etes pas a l'origine de cette demande, ignorez simplement cet email.</p>
<hr style="border:none;border-top:1px solid #eee;margin:24px 0">
<p style="color:#b0bec5;font-size:0.75rem">Maison Pakken</p>
</body></html>"""

            sent = send_email(email, "Reinitialisation de votre mot de passe", html)

        # Record attempt regardless
        attempts.append(now_ts)
        session[rate_key] = attempts
        session.modified = True

        flash(success_msg, 'success')
        return render_template('password_reset_request.html', school_name=school_name)

    return render_template('password_reset_request.html', school_name=school_name)


@auth_bp.route('/reinitialiser-mot-de-passe/<token>', methods=['GET', 'POST'])
def reset_password(token):
    conn = get_db()
    school_name = "Maison Pakken"

    if request.method == 'GET':
        user = conn.execute(
            "SELECT id, reset_expiry FROM users WHERE reset_token = ? AND school_id = 1",
            (token,),
        ).fetchone()
        if not user or not user['reset_expiry']:
            flash('Lien invalide. Demandez un nouveau lien.', 'error')
            return redirect(url_for('auth.forgot_password'))
        expiry = datetime.strptime(user['reset_expiry'], '%Y-%m-%d %H:%M:%S')
        if datetime.now() > expiry:
            conn.execute("UPDATE users SET reset_token=NULL, reset_expiry=NULL WHERE id=?", (user['id'],))
            conn.commit()
            flash('Le lien a expire. Recommencez.', 'error')
            return redirect(url_for('auth.forgot_password'))
        return render_template('password_reset_form.html', school_name=school_name, token=token)

    if request.method == 'POST':
        new_password = request.form.get('new_password', '')
        confirm = request.form.get('confirm_password', '')

        user = conn.execute(
            "SELECT id, reset_expiry FROM users WHERE reset_token = ? AND school_id = 1",
            (token,),
        ).fetchone()

        if not user or not user['reset_expiry']:
            flash('Lien invalide. Demandez un nouveau lien.', 'error')
            return redirect(url_for('auth.forgot_password'))

        expiry = datetime.strptime(user['reset_expiry'], '%Y-%m-%d %H:%M:%S')
        if datetime.now() > expiry:
            conn.execute("UPDATE users SET reset_token=NULL, reset_expiry=NULL WHERE id=?", (user['id'],))
            conn.commit()
            flash('Le lien a expire. Recommencez.', 'error')
            return redirect(url_for('auth.forgot_password'))

        if new_password != confirm:
            flash('Les mots de passe ne correspondent pas.', 'error')
            return render_template('password_reset_form.html', school_name=school_name, token=token)

        pw_errors = validate_password(new_password)
        if pw_errors:
            flash('Mot de passe trop faible : ' + ', '.join(pw_errors), 'error')
            return render_template('password_reset_form.html', school_name=school_name, token=token)

        new_hash = auth_module.hash_password(new_password)
        conn.execute(
            "UPDATE users SET password_hash=?, reset_token=NULL, reset_expiry=NULL WHERE id=?",
            (new_hash, user['id']),
        )
        conn.commit()
        flash('Mot de passe reinitialise avec succes. Connectez-vous.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('password_reset_form.html', school_name=school_name, token=token)

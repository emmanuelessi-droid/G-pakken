import functools
from flask import session, redirect, url_for, g, request
from app.db import get_db

SESSION_TTL = 60 * 60 * 10

def login_required(view):
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        user = session.get('user')
        if user is None:
            return redirect(url_for('auth.login'))
        g.user = user
        g.school_id = user.get('school_id', 1)
        return view(**kwargs)
    return wrapped_view

def admin_required(view):
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        user = session.get('user')
        if user is None:
            return redirect(url_for('auth.login'))
        if user['role'] not in ('admin', 'superadmin'):
            return redirect(url_for('dashboard.index'))
        g.user = user
        g.school_id = user.get('school_id', 1)
        return view(**kwargs)
    return wrapped_view

def superadmin_required(view):
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        user = session.get('user')
        if user is None:
            return redirect(url_for('auth.login'))
        if user['role'] != 'superadmin':
            return redirect(url_for('dashboard.index'))
        g.user = user
        g.school_id = user.get('school_id', 1)
        return view(**kwargs)
    return wrapped_view

def get_user_initials(full_name):
    return "".join(w[0].upper() for w in full_name.split() if w)[:2]

def write_audit_log(action, details, user="", ip=""):
    from app.db import get_db
    try:
        conn = get_db()
        conn.execute(
            "INSERT INTO audit_log(action, user, ip, details, created_at) VALUES (?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%S', 'now'))",
            (action, user, ip, details),
        )
        conn.commit()
    except Exception:
        pass

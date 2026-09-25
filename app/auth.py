import functools
import logging
from flask import session, redirect, url_for, g, request, flash, abort
from app.db import get_db

logger = logging.getLogger(__name__)

def has_permission(code):
    """Check if the current user has a given permission code.
    Caches permissions in g.user_perms for the request lifetime.
    superadmin bypasses all checks.
    """
    user = session.get('user')
    if not user:
        return False
    if user.get('role') == 'superadmin':
        return True
    if 'user_perms' not in g:
        conn = get_db()
        role_id = user.get('role_id')
        if not role_id:
            g.user_perms = set()
        else:
            rows = conn.execute("""
                SELECT p.code FROM permissions p
                JOIN role_permissions rp ON rp.permission_id = p.id
                WHERE rp.role_id = ?
            """, (role_id,)).fetchall()
            g.user_perms = {r['code'] for r in rows}
    return code in g.user_perms

def permission_required(code):
    """Decorator that checks a specific permission."""
    def decorator(view):
        @functools.wraps(view)
        def wrapped_view(**kwargs):
            if not has_permission(code):
                abort(403)
            return view(**kwargs)
        return wrapped_view
    return decorator

def login_required(view):
    @functools.wraps(view)
    def wrapped_view(**kwargs):
        user = session.get('user')
        if user is None:
            return redirect(url_for('auth.login'))
        if user['role'] == 'parent' and (not request.endpoint or not (request.endpoint.startswith('parents_space.') or request.endpoint.startswith('online_payments.') or request.endpoint.startswith('admissions.'))):
            return redirect(url_for('parents_space.index'))
        if user['role'] == 'staff' and (not request.endpoint or not request.endpoint.startswith('staff_space.')):
            return redirect(url_for('staff_space.index'))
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
    try:
        conn = get_db()
        conn.execute(
            "INSERT INTO audit_log(action, user, ip, details, created_at) VALUES (?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%S', 'now'))",
            (action, user, ip, details),
        )
        conn.commit()
    except Exception as e:
        logger.warning("Audit log failed: %s", e)

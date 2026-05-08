from flask import Blueprint, redirect, request, url_for, session
from app.auth import login_required
from app.db import get_db

notif_bp = Blueprint('notifications', __name__)

@notif_bp.route('/notif/read-all')
@login_required
def read_all():
    conn = get_db()
    conn.execute("UPDATE notifications SET is_read = 1 WHERE school_id = ?", (session['user']['school_id'],))
    conn.commit()
    return redirect(request.referrer or url_for('dashboard.index'))

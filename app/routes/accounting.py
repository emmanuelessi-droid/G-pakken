from flask import Blueprint, render_template, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

accounting_bp = Blueprint('accounting', __name__)

@accounting_bp.route('/accounting')
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    total_revenue = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE school_id = ?", (school_id,)).fetchone()[0]
    entries = conn.execute("SELECT * FROM accounting_entries WHERE school_id = ? ORDER BY entry_date DESC LIMIT 20", (school_id,)).fetchall()

    return render_template('accounting/index.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        total_revenue=total_revenue,
        entries=[dict(e) for e in entries],
    )

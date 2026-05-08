from flask import Blueprint, jsonify, session
from app.auth import login_required
from app.db import get_db

api_bp = Blueprint('api', __name__)

@api_bp.route('/api/dashboard/stats')
@login_required
def dashboard_stats():
    school_id = session['user']['school_id']
    conn = get_db()

    students_by_class = [dict(r) for r in conn.execute(
        "SELECT class_name, COUNT(*) as count FROM students WHERE school_id = ? GROUP BY class_name ORDER BY class_name",
        (school_id,),
    ).fetchall()]

    payments_by_month = [dict(r) for r in conn.execute(
        "SELECT strftime('%m', payment_date) as month, strftime('%Y', payment_date) as year, SUM(amount) as total FROM payments WHERE school_id = ? AND payment_date IS NOT NULL GROUP BY year, month ORDER BY year, month LIMIT 12",
        (school_id,),
    ).fetchall()]

    payment_types = [dict(r) for r in conn.execute(
        "SELECT payment_type, SUM(amount) as total FROM payments WHERE school_id = ? GROUP BY payment_type",
        (school_id,),
    ).fetchall()]

    staff_by_position = [dict(r) for r in conn.execute(
        "SELECT position, COUNT(*) as count FROM staff WHERE school_id = ? GROUP BY position ORDER BY count DESC",
        (school_id,),
    ).fetchall()]

    return jsonify({
        "students_by_class": students_by_class,
        "payments_by_month": payments_by_month,
        "payment_types": payment_types,
        "staff_by_position": staff_by_position,
    })

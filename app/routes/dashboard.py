from flask import Blueprint, render_template, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

dashboard_bp = Blueprint('dashboard', __name__)

@dashboard_bp.route('/')
@dashboard_bp.route('/dashboard')
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    students_count = conn.execute("SELECT COUNT(*) FROM students WHERE school_id = ?", (school_id,)).fetchone()[0]
    parents_count = conn.execute("SELECT COUNT(*) FROM parents WHERE school_id = ?", (school_id,)).fetchone()[0]
    staff_count = conn.execute("SELECT COUNT(*) FROM staff WHERE school_id = ?", (school_id,)).fetchone()[0]
    pending_admissions = conn.execute("SELECT COUNT(*) FROM admissions WHERE status = 'pending' AND school_id = ?", (school_id,)).fetchone()[0]

    total_revenue = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE school_id = ?", (school_id,)).fetchone()[0]

    students_by_class = conn.execute(
        "SELECT class_name, COUNT(*) as count FROM students WHERE school_id = ? GROUP BY class_name ORDER BY class_name",
        (school_id,),
    ).fetchall()

    payments_by_month = conn.execute(
        "SELECT strftime('%m', payment_date) as month, strftime('%Y', payment_date) as year, SUM(amount) as total FROM payments WHERE school_id = ? AND payment_date IS NOT NULL GROUP BY year, month ORDER BY year, month LIMIT 12",
        (school_id,),
    ).fetchall()

    payment_types = conn.execute(
        "SELECT payment_type, SUM(amount) as total FROM payments WHERE school_id = ? GROUP BY payment_type",
        (school_id,),
    ).fetchall()

    staff_by_position = conn.execute(
        "SELECT position, COUNT(*) as count FROM staff WHERE school_id = ? GROUP BY position ORDER BY count DESC",
        (school_id,),
    ).fetchall()

    staff_performance = conn.execute("""
        SELECT s.full_name as staff_name, s.position,
               COALESCE(AVG(swb.performance_score), 0) as avg_score,
               COUNT(swb.id) as total_bilans
        FROM staff s
        LEFT JOIN staff_weekly_bilans swb ON swb.staff_id = s.id AND swb.school_id = s.school_id
        WHERE s.school_id = ?
        GROUP BY s.id
        ORDER BY avg_score DESC
    """, (school_id,)).fetchall()

    recent_admissions = conn.execute(
        "SELECT * FROM admissions WHERE school_id = ? ORDER BY created_at DESC LIMIT 5",
        (school_id,),
    ).fetchall()

    recent_payments = conn.execute(
        "SELECT * FROM payments WHERE school_id = ? ORDER BY payment_date DESC LIMIT 5",
        (school_id,),
    ).fetchall()

    return render_template('dashboard.html',
        user=user,
        settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Tableau de bord',
        students_count=students_count,
        parents_count=parents_count,
        staff_count=staff_count,
        pending_admissions=pending_admissions,
        total_revenue=total_revenue,
        students_by_class=[dict(r) for r in students_by_class],
        payments_by_month=[dict(r) for r in payments_by_month],
        payment_types=[dict(r) for r in payment_types],
        staff_by_position=[dict(r) for r in staff_by_position],
        staff_performance=[dict(r) for r in staff_performance],
        recent_admissions=[dict(r) for r in recent_admissions],
        recent_payments=[dict(r) for r in recent_payments],
    )

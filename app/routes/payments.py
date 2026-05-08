from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

payments_bp = Blueprint('payments', __name__)

@payments_bp.route('/billing')
@login_required
def billing():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    payments = conn.execute("SELECT * FROM payments WHERE school_id = ? ORDER BY payment_date DESC", (school_id,)).fetchall()
    total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE school_id = ?", (school_id,)).fetchone()[0]

    return render_template('payments/list.html',
        page_title='Facturation',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        payments=[dict(p) for p in payments],
        total=total,
    )

@payments_bp.route('/billing/add', methods=['GET', 'POST'])
@login_required
def add_payment():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        parent_name = request.form.get('parent_name', '').strip()
        student_name = request.form.get('student_name', '').strip()
        payment_type = request.form.get('payment_type', '').strip()
        amount = request.form.get('amount', '0')
        description = request.form.get('description', '').strip()
        conn.execute(
            "INSERT INTO payments(school_id, parent_name, student_name, payment_type, amount, description) VALUES (?, ?, ?, ?, ?, ?)",
            (school_id, parent_name, student_name, payment_type, int(float(amount)), description),
        )
        conn.commit()
        flash('Paiement enregistre.', 'success')
        return redirect(url_for('payments.billing'))

    students = conn.execute("SELECT full_name FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    parents = conn.execute("SELECT full_name FROM parents WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('payments/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Nouveau paiement',
        students=[dict(s) for s in students],
        parents=[dict(p) for p in parents],
    )

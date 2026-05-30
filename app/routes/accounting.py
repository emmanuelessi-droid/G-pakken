from flask import Blueprint, render_template, request, redirect, url_for, flash, session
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
        page_title='Comptabilite',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        total_revenue=total_revenue,
        entries=[dict(e) for e in entries],
    )

@accounting_bp.route('/payroll')
@login_required
def payroll():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("""
        SELECT p.*, s.full_name as staff_name, s.position
        FROM payroll p
        JOIN staff s ON p.staff_id = s.id
        WHERE p.school_id = ?
        ORDER BY p.created_at DESC
    """, (school_id,)).fetchall()
    staff_list = conn.execute(
        "SELECT id, full_name, position FROM staff WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    return render_template('accounting/payroll.html',
        page_title='Paie',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        payroll_items=[dict(i) for i in items],
        staff_list=[dict(s) for s in staff_list],
    )

@accounting_bp.route('/payroll/add', methods=['GET', 'POST'])
@login_required
def add_payroll():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        month = request.form.get('month', '').strip()
        base_salary = float(request.form.get('base_salary', '0'))
        bonuses = float(request.form.get('bonuses', '0'))
        deductions = float(request.form.get('deductions', '0'))
        net_salary = base_salary + bonuses - deductions
        status = request.form.get('status', 'pending')
        notes = request.form.get('notes', '').strip()

        if not staff_id or not month:
            flash('Membre et mois sont obligatoires.', 'error')
            return redirect(url_for('accounting.add_payroll'))

        conn.execute(
            "INSERT INTO payroll(school_id, staff_id, month, base_salary, bonuses, deductions, net_salary, status, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, staff_id, month, base_salary, bonuses, deductions, net_salary, status, notes or None),
        )
        conn.commit()
        flash('Fiche de paie ajoutee avec succes.', 'success')
        return redirect(url_for('accounting.payroll'))

    staff_list = conn.execute(
        "SELECT id, full_name, position FROM staff WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    return render_template('accounting/payroll_form.html',
        page_title='Ajouter une fiche de paie',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
    )

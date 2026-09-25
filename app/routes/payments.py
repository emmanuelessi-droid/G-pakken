import json
from datetime import date, datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import notify_deletion
import app.billing as billing_mod

payments_bp = Blueprint('payments', __name__)

@payments_bp.route('/billing')
@login_required
@permission_required('payments.view')
def billing_legacy():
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
@permission_required('payments.manage')
def add_payment():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        parent_name = request.form.get('parent_name', '').strip()
        student_name = request.form.get('student_name', '').strip()
        types = request.form.getlist('payment_type')
        autre = request.form.get('payment_type_autre', '').strip()
        payment_type = ', '.join(autre if t == '__autre__' else t for t in types)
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

@payments_bp.route('/billing/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('payments.manage')
def delete_payment(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM payments WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "un paiement", url_for('payments.billing'), session['user']['school_id'])
    conn.commit()
    flash('Paiement supprime.', 'success')
    return redirect(url_for('payments.billing'))

@payments_bp.route('/billing/receipt/<int:id>')
@login_required
@permission_required('payments.view')
def receipt(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    payment = conn.execute("SELECT * FROM payments WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not payment:
        flash('Paiement introuvable.', 'error')
        return redirect(url_for('payments.billing'))
    from datetime import datetime
    return render_template('payments/receipt.html',
        page_title='Reçu',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        payment=dict(payment),
        now=datetime.now().strftime('%d/%m/%Y %H:%M'),
    )

# ═══════════════════ Module FACTURATION & PAIEMENTS élèves ══════════════════

_PAY_STATUS_FR = {
    'draft': 'Brouillon', 'pending': 'En attente', 'validated': 'Validé',
    'cancelled': 'Annulé',
}

_CHILD_STATUS_FR = {
    'Non payé': 'Non payé',
    'Entièrement payé': 'Entièrement payé',
    'Échéance en retard': 'Échéance en retard',
    'Échéance proche': 'Échéance proche',
    'À jour': 'À jour',
    'Partiellement payé': 'Partiellement payé',
}

def _page(user, settings):
    return {'user': user, 'settings': settings, 'initials': get_user_initials(user['full_name'])}


def _ctx_extra(**kw):
    return kw

def _ensure_enrollment(conn, school_id, student_id, user=None):
    """Garantit une inscription + échéancier pour l'année courante (additif)."""
    annee = billing_mod.current_annee_scolaire()
    enr = conn.execute("SELECT * FROM student_enrollments WHERE student_id = ? AND annee_scolaire = ?",
                       (student_id, annee)).fetchone()
    if enr:
        return enr['id'], annee
    created_by = user['full_name'] if user else None
    eid = billing_mod.create_enrollment(conn, school_id, student_id, annee, created_by=created_by)
    billing_mod.generate_installments(conn, school_id, eid, annee, student_id)
    conn.commit()
    return eid, annee

@payments_bp.route('/billing/dashboard')
@login_required
@permission_required('payments.view')
def billing_dashboard():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    annee = billing_mod.current_annee_scolaire()
    year = request.args.get('year', annee)

    # Enfants inscrits pour l'année → enrôlés
    rows = conn.execute("""
        SELECT s.id AS id, s.full_name, s.class_name, s.matricule,
               e.id AS enrollment_id
        FROM students s
        JOIN student_enrollments e ON e.student_id = s.id AND e.annee_scolaire = ?
        WHERE s.school_id = ?
        ORDER BY s.full_name""", (year, school_id)).fetchall()
    students = []
    total_due = 0.0
    total_paid = 0.0
    backlog = []
    for r in rows:
        fup = billing_mod.enrollment_followup(conn, r['enrollment_id'])
        if not fup:
            continue
        total_due += fup['total']
        total_paid += fup['paid_total']
        students.append({
            'student': dict(r), 'followup': fup, 'statut': billing_mod.billing_status(fup),
        })
        nxt = fup['next_installment']
        if nxt and fup['days_to_next'] is not None and fup['days_to_next'] < 0:
            backlog.append({'student': dict(r), 'installment': nxt})

    # Paiements validés de l'année
    pays = conn.execute("""
        SELECT p.*, s.full_name AS student_name, s.class_name
        FROM student_payments p JOIN students s ON s.id = p.student_id
        WHERE p.school_id = ? AND p.annee_scolaire = ? AND p.status = 'validated'
        ORDER BY p.payment_date DESC""", (school_id, year)).fetchall()
    total_encaisse = sum(float(p['amount']) for p in pays)
    enc_by_type = {
        'scolarite': sum(float(p['amount_scolarite']) for p in pays),
        'cantine': sum(float(p['amount_cantine']) for p in pays),
        'transport': sum(float(p['amount_transport']) for p in pays),
        'tenue': sum(float(p['amount_tenue']) for p in pays),
        'autres': sum(float(p['amount_autres']) for p in pays),
    }
    reste_total = round(total_due - total_paid, 2)
    taux = round(total_paid / total_due * 100, 1) if total_due > 0 else 0

    statut_counts = {'À jour': 0, 'Partiellement payé': 0, 'Non payé': 0, 'Entièrement payé': 0,
                     'Échéance proche': 0, 'Échéance en retard': 0}
    for s in students:
        st = s['statut']
        if st in statut_counts:
            statut_counts[st] += 1
        else:
            statut_counts['Non payé'] += 1

    # Autres revenus (hors paiements élèves) de l'année
    other_rev = conn.execute("""
        SELECT COALESCE(SUM(amount),0) AS s FROM accounting_entries
        WHERE school_id = ? AND entry_type='revenue'
        AND (reference_type != 'student_payment' OR reference_type IS NULL)
        AND substr(entry_date,1,4) = ?""", (school_id, year.split('-')[0])).fetchone()['s']

    # Graphique 8 mois (revenus paiements élèves validés)
    chart = []
    today = date.today()
    for i in range(7, -1, -1):
        m = today.month - i
        yr = today.year
        if m < 1:
            m += 12
            yr -= 1
        label = f"{yr:04d}-{m:02d}"
        amt = conn.execute("""
            SELECT COALESCE(SUM(amount),0) AS s FROM accounting_entries
            WHERE school_id = ? AND entry_type='revenue' AND reference_type='student_payment'
            AND substr(entry_date,1,7) = ?""", (school_id, label)).fetchone()['s']
        chart.append({'m': f"{yr}-{m:02d}", 'label': f"{m:02d}/{yr}", 'total': round(float(amt), 0)})

    echeances_proches = []
    for s in students:
        nxt = s['followup']['next_installment']
        if nxt and s['followup']['days_to_next'] is not None and 0 <= s['followup']['days_to_next'] <= 7:
            echeances_proches.append({'student': s['student'], 'installment': nxt})

    classes = [r['class_name'] for r in conn.execute(
        "SELECT DISTINCT class_name FROM students WHERE school_id = ? ORDER BY class_name",
        (school_id,)).fetchall()]

    return render_template('payments/dashboard.html', **_page(user, settings), **_ctx_extra(
        annee=annee, year=year, students=students, total_due=total_due, total_paid=total_paid,
        reste_total=reste_total, taux_recouvrement=taux, statut_counts=statut_counts,
        total_encaisse=total_encaisse, enc_by_type=enc_by_type, other_rev=float(other_rev),
        backlog=backlog, echeances_proches=echeances_proches, chart=json.dumps(chart),
        classes=classes, status_labels=_PAY_STATUS_FR,
    ))

@payments_bp.route('/billing/enfants')
@login_required
@permission_required('payments.view')
def billing_children():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    annee = billing_mod.current_annee_scolaire()
    classe = request.args.get('classe', '')
    statut = request.args.get('statut', '')

    kids = conn.execute("""
        SELECT s.id, s.full_name, s.class_name, s.matricule, s.photo_url, s.parent_id,
               pa.full_name AS parent_name
        FROM students s JOIN parents pa ON pa.id = s.parent_id
        WHERE s.school_id = ? ORDER BY s.full_name""", (school_id,)).fetchall()
    students = []
    tot_due = tot_paid = 0.0
    for k in kids:
        eid, _ = _ensure_enrollment(conn, school_id, k['id'], user)
        fup = billing_mod.enrollment_followup(conn, eid)
        if not fup:
            continue
        tot_due += fup['total']
        tot_paid += fup['paid_total']
        st = billing_mod.billing_status(fup)
        st_label = _CHILD_STATUS_FR.get(st, st)
        if classe and fup['class_name'] != classe:
            continue
        if statut and st != statut:
            continue
        students.append({'student': dict(k), 'followup': fup, 'statut': st, 'statut_label': st_label})

    classes = [r['class_name'] for r in conn.execute(
        "SELECT DISTINCT class_name FROM students WHERE school_id = ? ORDER BY class_name",
        (school_id,)).fetchall()]
    return render_template('payments/children.html', **_page(user, settings), **_ctx_extra(
        annee=annee, students=students, classe=classe, statut=statut, classes=classes,
        tot_due=tot_due, tot_paid=tot_paid, status_labels=_CHILD_STATUS_FR,
    ))

@payments_bp.route('/billing/enfants/<int:student_id>/echeancier')
@login_required
@permission_required('payments.view')
def billing_schedule(student_id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    student = conn.execute("SELECT * FROM students WHERE id = ? AND school_id = ?",
                           (student_id, school_id)).fetchone()
    if not student:
        flash('Élève introuvable.', 'error')
        return redirect(url_for('payments.billing_children'))
    eid, annee = _ensure_enrollment(conn, school_id, student_id, user)
    fup = billing_mod.enrollment_followup(conn, eid)
    if fup and not fup['installments'] and fup['total'] > 0:
        billing_mod.generate_installments(conn, school_id, eid, annee, student_id)
        conn.commit()
        fup = billing_mod.enrollment_followup(conn, eid)
    pays = conn.execute("""
        SELECT p.*, r.receipt_number FROM student_payments p
        LEFT JOIN payment_receipts r ON r.payment_id = p.id
        WHERE p.enrollment_id = ? ORDER BY p.created_at DESC, p.id DESC""", (eid,)).fetchall()
    return render_template('payments/schedule.html', **_page(user, settings), **_ctx_extra(
        annee=annee, student=dict(student), followup=fup,
        pays=[dict(p) for p in pays], status_labels=_PAY_STATUS_FR,
    ))

@payments_bp.route('/billing/enfants/<int:student_id>/echeancier/rebuild', methods=['POST'])
@login_required
@permission_required('payments.manage')
def billing_rebuild(student_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    student = conn.execute("SELECT * FROM students WHERE id = ? AND school_id = ?",
                           (student_id, school_id)).fetchone()
    if not student:
        flash('Élève introuvable.', 'error')
        return redirect(url_for('payments.billing_children'))
    eid, annee = _ensure_enrollment(conn, school_id, student_id, user)
    billing_mod.reset_installments(conn, school_id, eid, annee, student_id)
    conn.commit()
    flash('Échéancier reconstruit à partir des tarifs.', 'success')
    return redirect(url_for('payments.billing_schedule', student_id=student_id))

@payments_bp.route('/billing/enfants/<int:student_id>/paiement', methods=['GET', 'POST'])
@login_required
@permission_required('payments.manage')
def billing_payment_new(student_id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    student = conn.execute("SELECT * FROM students WHERE id = ? AND school_id = ?",
                           (student_id, school_id)).fetchone()
    if not student:
        flash('Élève introuvable.', 'error')
        return redirect(url_for('payments.billing_children'))
    eid, annee = _ensure_enrollment(conn, school_id, student_id, user)
    fup = billing_mod.enrollment_followup(conn, eid)

    if request.method == 'POST':
        def _flt(name):
            try:
                return max(0.0, float(request.form.get(name, '0') or 0))
            except (TypeError, ValueError):
                return 0.0
        amount = _flt('amount')
        split = {'scolarite': _flt('amount_scolarite'), 'cantine': _flt('amount_cantine'),
                 'transport': _flt('amount_transport'), 'tenue': _flt('amount_tenue'),
                 'autres': _flt('amount_autres')}
        ok, msg = billing_mod.validate_split(amount, split)
        if not ok:
            flash(msg, 'error')
        elif amount <= 0:
            flash('Le montant doit être supérieur à 0.', 'error')
        else:
            pid = billing_mod.create_payment(
                conn, school_id, student_id, student['parent_id'], eid, annee, amount, split,
                request.form.get('payment_method', 'especes'),
                request.form.get('payment_date') or date.today().isoformat(),
                user['full_name'], user.get('id'), request.form.get('notes', '').strip())
            conn.commit()
            flash(f"Paiement {amount:,.0f} FCFA enregistré (en attente de validation).", 'success')
            return redirect(url_for('payments.billing_schedule', student_id=student_id))

    parents = conn.execute("SELECT id, full_name FROM parents WHERE id = ?",
                           (student['parent_id'],)).fetchone()
    return render_template('payments/payment_form.html', **_page(user, settings), **_ctx_extra(
        annee=annee, student=dict(student), followup=fup, parent=dict(parents) if parents else {},
        today=date.today().isoformat(),
    ))

@payments_bp.route('/billing/paiements')
@login_required
@permission_required('payments.view')
def billing_payments():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    annee = billing_mod.current_annee_scolaire()
    year = request.args.get('year', '')
    status = request.args.get('status', '')
    search = (request.args.get('search') or request.args.get('q', '')).strip()

    q = "SELECT p.*, s.full_name AS student_name, s.class_name FROM student_payments p JOIN students s ON s.id = p.student_id WHERE p.school_id = ?"
    args = [school_id]
    if year:
        q += " AND p.annee_scolaire = ?"
        args.append(year)
    if status:
        q += " AND p.status = ?"
        args.append(status)
    if search:
        q += " AND (s.full_name LIKE ? OR p.reference LIKE ? OR s.matricule LIKE ?)"
        args += [f"%{search}%", f"%{search}%", f"%{search}%"]
    q += " ORDER BY p.created_at DESC, p.id DESC"
    pays = conn.execute(q, args).fetchall()
    recus = {}
    for p in pays:
        r = conn.execute("SELECT receipt_number FROM payment_receipts WHERE payment_id = ?",
                         (p['id'],)).fetchone()
        recus[p['id']] = r['receipt_number'] if r else None
    years = [r['annee_scolaire'] for r in conn.execute(
        "SELECT DISTINCT annee_scolaire FROM student_payments WHERE school_id = ? ORDER BY annee_scolaire DESC",
        (school_id,)).fetchall()]
    if annee not in years:
        years = [annee] + years
    total_encaisse = sum(float(p['amount']) for p in pays if p['status'] == 'validated')
    return render_template('payments/payments_list.html', **_page(user, settings), **_ctx_extra(
        annee=annee, year=year, status=status, search=search, years=years,
        pays=[dict(p) for p in pays], recus=recus, total_encaisse=total_encaisse,
        status_labels=_PAY_STATUS_FR,
    ))

@payments_bp.route('/billing/paiements/<int:id>/valider', methods=['POST'])
@login_required
@permission_required('payments.manage')
def billing_payment_validate(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    p = conn.execute("SELECT * FROM student_payments WHERE id = ? AND school_id = ?",
                     (id, school_id)).fetchone()
    if not p:
        flash('Paiement introuvable.', 'error')
        return redirect(url_for('payments.billing_payments'))
    if p['status'] != 'pending':
        flash('Ce paiement ne peut pas être validé (statut actuel : {0}).'.format(p['status']), 'error')
        return redirect(url_for('payments.billing_payments'))
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn.execute("UPDATE student_payments SET status='validated', validated_by=?, validated_by_id=?, validated_at=? WHERE id=?",
                 (user['full_name'], user.get('id'), now, id))
    # Répartition sur les échéances + comptabilisation + reçu
    billing_mod.apply_allocations(conn, id)
    billing_mod.post_to_accounting(conn, school_id, p)
    receipt_id, num = billing_mod.create_receipt(conn, school_id, p, user['full_name'])
    conn.commit()
    flash(f'Paiement validé et reçu {num} généré. Comptabilisé en trésorerie.', 'success')
    return redirect(url_for('payments.billing_receipt', id=receipt_id))

@payments_bp.route('/billing/paiements/<int:id>/annuler', methods=['POST'])
@login_required
@permission_required('payments.manage')
def billing_payment_cancel(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    p = conn.execute("SELECT * FROM student_payments WHERE id = ? AND school_id = ?",
                     (id, school_id)).fetchone()
    if not p:
        flash('Paiement introuvable.', 'error')
        return redirect(url_for('payments.billing_payments'))
    if p['status'] not in ('pending', 'validated'):
        flash('Ce paiement ne peut pas être annulé (statut actuel : {0}).'.format(p['status']), 'error')
        return redirect(url_for('payments.billing_payments'))
    reason = request.form.get('cancel_reason', '').strip()
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn.execute("DELETE FROM student_payment_allocations WHERE payment_id = ?", (id,))
    if p['status'] == 'validated':
        billing_mod.reverse_accounting(conn, school_id, p, user['full_name'])
    conn.execute("""UPDATE student_payments SET status='cancelled', cancelled_by=?, cancelled_at=?, cancel_reason=? WHERE id=?""",
                 (user['full_name'], now, reason or 'Annulation par la direction', id))
    conn.commit()
    flash(f'Paiement {p["reference"]} annulé et sortie de trésorerie compensée.', 'success')
    return redirect(url_for('payments.billing_schedule', student_id=p['student_id']))

@payments_bp.route('/billing/receipts')
@login_required
@permission_required('payments.view')
def billing_receipts():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    recus = conn.execute("""
        SELECT r.*, p.amount, p.reference, p.payment_date, p.status, s.full_name AS student_name
        FROM payment_receipts r
        JOIN student_payments p ON p.id = r.payment_id
        JOIN students s ON s.id = p.student_id
        WHERE r.school_id = ? ORDER BY r.generated_at DESC""", (school_id,)).fetchall()
    return render_template('payments/receipts.html', **_page(user, settings), **_ctx_extra(
        recus=[dict(r) for r in recus], status_labels=_PAY_STATUS_FR,
    ))

@payments_bp.route('/billing/receipts/<int:id>')
@login_required
@permission_required('payments.view')
def billing_receipt(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    data = billing_mod.receipt_data(conn, school_id, id)
    if not data:
        flash('Reçu introuvable.', 'error')
        return redirect(url_for('payments.billing_receipts'))
        return render_template('payments/bills_receipt.html', **_page(user, settings), **_ctx_extra(
            data=data, pdf_url=url_for('payments.billing_api_receipt', id=id),
            legacy_liens=url_for('payments.billing_receipts'),
        ))

@payments_bp.route('/billing/api/receipt/<int:id>')
@login_required
@permission_required('payments.view')
def billing_api_receipt(id):
    school_id = session['user']['school_id']
    conn = get_db()
    data = billing_mod.receipt_data(conn, school_id, id)
    if not data:
        return jsonify({'error': 'not found'}), 404
    return jsonify(data)

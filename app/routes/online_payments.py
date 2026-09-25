import secrets
import hmac
import hashlib
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import create_notification, notify_deletion
import config

online_payments_bp = Blueprint('online_payments', __name__)

def _verify_payment_webhook_signature():
    """Verify the payment gateway webhook signature (HMAC-SHA256 of the raw
    body). Fails closed when no WEBHOOK_SECRET is configured."""
    secret = config.WEBHOOK_SECRET
    if not secret:
        return False
    signature = request.headers.get('X-Webhook-Signature', '') or request.headers.get('X-Signature', '')
    if not signature:
        return False
    computed = hmac.new(secret.encode('utf-8'), request.get_data(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, signature.lower())

def _generate_ref(prefix='ONL'):
    return f"{prefix}-{datetime.now().strftime('%Y%m%d')}-{secrets.token_hex(4).upper()}"

@online_payments_bp.route('/paiements')
@login_required
@permission_required('online_payments.view')
def dashboard():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    now = datetime.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).strftime('%Y-%m-%d %H:%M:%S')
    year = now.strftime('%Y')

    total_collected = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE school_id = ? AND payment_date >= ?",
        (school_id, month_start),
    ).fetchone()[0]

    total_all_time = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE school_id = ?",
        (school_id,),
    ).fetchone()[0]

    pending_amount = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM payment_requests WHERE school_id = ? AND status = 'pending'",
        (school_id,),
    ).fetchone()[0]

    pending_count = conn.execute(
        "SELECT COUNT(*) FROM payment_requests WHERE school_id = ? AND status = 'pending'",
        (school_id,),
    ).fetchone()[0]

    total_tx = conn.execute(
        "SELECT COUNT(*) FROM online_transactions WHERE school_id = ?",
        (school_id,),
    ).fetchone()[0]

    completed_tx = conn.execute(
        "SELECT COUNT(*) FROM online_transactions WHERE school_id = ? AND status = 'completed'",
        (school_id,),
    ).fetchone()[0]
    success_rate = round((completed_tx / total_tx * 100) if total_tx > 0 else 0)

    online_collected = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM online_transactions WHERE school_id = ? AND status = 'completed'",
        (school_id,),
    ).fetchone()[0]

    daily_revenue = conn.execute(
        "SELECT DATE(payment_date) as day, COALESCE(SUM(amount), 0) as total FROM payments WHERE school_id = ? AND payment_date >= date('now', '-30 days') GROUP BY DATE(payment_date) ORDER BY day",
        (school_id,),
    ).fetchall()

    payment_methods = conn.execute(
        "SELECT payment_method, COALESCE(SUM(amount), 0) as total, COUNT(*) as count FROM online_transactions WHERE school_id = ? AND status = 'completed' GROUP BY payment_method ORDER BY total DESC",
        (school_id,),
    ).fetchall()

    recent_transactions = conn.execute(
        "SELECT * FROM online_transactions WHERE school_id = ? ORDER BY created_at DESC LIMIT 10",
        (school_id,),
    ).fetchall()

    recent_requests = conn.execute(
        "SELECT * FROM payment_requests WHERE school_id = ? AND status = 'pending' ORDER BY created_at DESC LIMIT 5",
        (school_id,),
    ).fetchall()

    payment_type_breakdown = conn.execute(
        "SELECT payment_type, COALESCE(SUM(amount), 0) as total FROM payments WHERE school_id = ? AND payment_date >= ? GROUP BY payment_type ORDER BY total DESC",
        (school_id, month_start),
    ).fetchall()

    return render_template('online_payments/dashboard.html',
        page_title='Paiements en ligne',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        total_collected=total_collected,
        total_all_time=total_all_time,
        pending_amount=pending_amount,
        pending_count=pending_count,
        total_tx=total_tx,
        completed_tx=completed_tx,
        success_rate=success_rate,
        online_collected=online_collected,
        daily_revenue=[dict(r) for r in daily_revenue],
        payment_methods=[dict(m) for m in payment_methods],
        recent_transactions=[dict(t) for t in recent_transactions],
        recent_requests=[dict(r) for r in recent_requests],
        payment_type_breakdown=[dict(p) for p in payment_type_breakdown],
    )

@online_payments_bp.route('/paiements/effectuer', methods=['GET', 'POST'])
@login_required
@permission_required('online_payments.manage')
def effectuer():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        parent_name = request.form.get('parent_name', '').strip()
        student_name = request.form.get('student_name', '').strip()
        payment_type = request.form.get('payment_type', '').strip()
        amount = request.form.get('amount', '0')
        payment_method = request.form.get('payment_method', 'wave')
        notes = request.form.get('notes', '').strip()

        if not all([parent_name, student_name, payment_type, amount]):
            flash('Tous les champs obligatoires sont requis.', 'error')
            return redirect(url_for('online_payments.effectuer'))

        try:
            amount = int(amount)
        except (ValueError, TypeError):
            flash('Montant invalide.', 'error')
            return redirect(url_for('online_payments.effectuer'))

        if amount <= 0:
            flash('Le montant doit etre superieur a 0.', 'error')
            return redirect(url_for('online_payments.effectuer'))

        reference = _generate_ref()
        if user['role'] == 'parent':
            parent_id = user.get('linked_parent_id')
        else:
            parent_row = conn.execute(
                "SELECT id FROM parents WHERE full_name = ? AND school_id = ?",
                (parent_name, school_id),
            ).fetchone()
            parent_id = parent_row['id'] if parent_row else None

        conn.execute(
            "INSERT INTO payment_requests(school_id, parent_id, parent_name, student_name, payment_type, payment_method, amount, reference, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
            (school_id, parent_id, parent_name, student_name, payment_type, payment_method, amount, reference),
        )
        conn.execute(
            "INSERT INTO online_transactions(school_id, parent_id, parent_name, student_name, payment_type, amount, payment_method, reference, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
            (school_id, parent_id, parent_name, student_name, payment_type, amount, payment_method, reference),
        )
        conn.commit()

        msg = f"Nouvelle demande de paiement: {parent_name} - {amount} FCFA ({payment_method})"
        create_notification(conn, 'payment_request', msg, '/paiements', school_id)

        try:
            from app.routes.notifications import send_push_notification
            send_push_notification(msg, school_id=school_id)
        except Exception:
            pass

        flash(f'Demande de paiement initiee. Reference: {reference}', 'success')
        return redirect(url_for('online_payments.transactions'))

    students = conn.execute(
        "SELECT full_name FROM students WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    parents = conn.execute(
        "SELECT full_name FROM parents WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    tarifs = conn.execute(
        "SELECT label FROM school_tariffs WHERE school_id = ? ORDER BY label",
        (school_id,),
    ).fetchall()

    return render_template('online_payments/effectuer_paiement.html',
        page_title='Effectuer un paiement',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        students=[dict(s) for s in students],
        parents=[dict(p) for p in parents],
        tarifs=[dict(t) for t in tarifs],
    )

@online_payments_bp.route('/paiements/transactions')
@login_required
@permission_required('online_payments.view')
def transactions():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    status_filter = request.args.get('status', '')
    method_filter = request.args.get('method', '')
    search = request.args.get('search', '').strip()

    query = "SELECT * FROM online_transactions WHERE school_id = ?"
    params = [school_id]

    if status_filter:
        query += " AND status = ?"
        params.append(status_filter)
    if method_filter:
        query += " AND payment_method = ?"
        params.append(method_filter)
    if search:
        query += " AND (parent_name LIKE ? OR student_name LIKE ? OR reference LIKE ?)"
        s = f"%{search}%"
        params.extend([s, s, s])

    query += " ORDER BY created_at DESC"

    rows = conn.execute(query, params).fetchall()

    return render_template('online_payments/transactions.html',
        page_title='Transactions',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        transactions=[dict(r) for r in rows],
        status_filter=status_filter,
        method_filter=method_filter,
        search=search,
    )

@online_payments_bp.route('/paiements/recu/<int:id>')
@login_required
@permission_required('online_payments.view')
def recu(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    tx = conn.execute(
        "SELECT * FROM online_transactions WHERE id = ? AND school_id = ?",
        (id, school_id),
    ).fetchone()

    if not tx:
        payment = conn.execute(
            "SELECT * FROM payments WHERE id = ? AND school_id = ?",
            (id, school_id),
        ).fetchone()
        if not payment:
            flash('Transaction introuvable.', 'error')
            return redirect(url_for('online_payments.transactions'))
        return render_template('payments/receipt.html',
            page_title='Recu de paiement',
            user=user, settings=settings,
            initials=get_user_initials(user['full_name']),
            payment=dict(payment),
            now=datetime.now().strftime('%d/%m/%Y %H:%M'),
        )

    return render_template('online_payments/recu.html',
        page_title='Recu de paiement',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        tx=dict(tx),
        now=datetime.now().strftime('%d/%m/%Y %H:%M'),
    )

@online_payments_bp.route('/paiements/requetes')
@login_required
@permission_required('online_payments.view')
def requetes():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    requests = conn.execute(
        "SELECT * FROM payment_requests WHERE school_id = ? ORDER BY created_at DESC",
        (school_id,),
    ).fetchall()

    return render_template('online_payments/requetes.html',
        page_title='Demandes de paiement',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        requetes=[dict(r) for r in requests],
    )

@online_payments_bp.route('/paiements/requetes/<int:id>/approuver', methods=['POST'])
@login_required
@permission_required('online_payments.manage')
def approuver_requete(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    req = conn.execute(
        "SELECT * FROM payment_requests WHERE id = ? AND school_id = ?",
        (id, school_id),
    ).fetchone()
    if not req:
        flash('Demande introuvable.', 'error')
        return redirect(url_for('online_payments.requetes'))
    if req['status'] != 'pending':
        flash('Cette demande a deja ete traitee.', 'error')
        return redirect(url_for('online_payments.requetes'))

    conn.execute(
        "INSERT INTO payments(school_id, parent_name, student_name, payment_type, amount, description, payment_method) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (school_id, req['parent_name'], req['student_name'], req['payment_type'], req['amount'],
         'Paiement en ligne: ' + (req['reference'] or ''), req['payment_method']),
    )
    conn.execute("UPDATE payment_requests SET status='approved' WHERE id=?", (id,))
    conn.execute(
        "UPDATE online_transactions SET status='completed', paid_at=? WHERE reference=? AND school_id=?",
        (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), req['reference'], school_id),
    )
    conn.commit()

    flash('Demande approuvee et paiement enregistre.', 'success')
    return redirect(url_for('online_payments.requetes'))

@online_payments_bp.route('/paiements/requetes/<int:id>/rejeter', methods=['POST'])
@login_required
@permission_required('online_payments.manage')
def rejeter_requete(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    req = conn.execute(
        "SELECT * FROM payment_requests WHERE id = ? AND school_id = ?",
        (id, school_id),
    ).fetchone()
    if not req:
        flash('Demande introuvable.', 'error')
        return redirect(url_for('online_payments.requetes'))

    conn.execute("UPDATE payment_requests SET status='rejected' WHERE id=?", (id,))
    conn.execute(
        "UPDATE online_transactions SET status='failed' WHERE reference=? AND school_id=?",
        (req['reference'], school_id),
    )
    conn.commit()

    flash('Demande rejetee.', 'success')
    return redirect(url_for('online_payments.requetes'))

@online_payments_bp.route('/paiements/transactions/<int:id>/supprimer', methods=['POST'])
@login_required
@permission_required('online_payments.manage')
def supprimer_transaction(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    tx = conn.execute(
        "SELECT * FROM online_transactions WHERE id = ? AND school_id = ?",
        (id, school_id),
    ).fetchone()
    if not tx:
        flash('Transaction introuvable.', 'error')
        return redirect(url_for('online_payments.transactions'))
    conn.execute("DELETE FROM payment_requests WHERE reference = ? AND school_id = ?", (tx['reference'], school_id))
    if tx['status'] == 'completed':
        conn.execute("DELETE FROM payments WHERE description LIKE ? AND school_id = ?", ('%' + tx['reference'] + '%', school_id))
    conn.execute("DELETE FROM online_transactions WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "une transaction", url_for('online_payments.transactions'), session['user']['school_id'])
    conn.commit()
    flash('Transaction supprimee.', 'success')
    return redirect(url_for('online_payments.transactions'))

@online_payments_bp.route('/paiements/api/stats')
@login_required
@permission_required('online_payments.view')
def api_stats():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    daily = conn.execute(
        "SELECT DATE(payment_date) as day, COALESCE(SUM(amount), 0) as total FROM payments WHERE school_id = ? AND payment_date >= date('now', '-30 days') GROUP BY DATE(payment_date) ORDER BY day",
        (school_id,),
    ).fetchall()

    methods = conn.execute(
        "SELECT payment_method, COALESCE(SUM(amount), 0) as total FROM online_transactions WHERE school_id = ? AND status = 'completed' GROUP BY payment_method",
        (school_id,),
    ).fetchall()

    return jsonify({
        'daily': [{'day': r['day'], 'total': r['total']} for r in daily],
        'methods': [{'method': r['payment_method'], 'total': r['total']} for r in methods],
    })

@online_payments_bp.route('/paiements/initier', methods=['POST'])
def initier_paiement():
    data = request.get_json(silent=True) or request.form
    school_id = data.get('school_id') or (session.get('user', {}) or {}).get('school_id', 1)
    parent_name = data.get('parent_name', '').strip() or (session.get('user', {}) or {}).get('full_name', '')
    parent_id = data.get('parent_id')
    student_name = data.get('student_name', '').strip()
    payment_type = data.get('payment_type', '').strip()
    amount = data.get('amount')
    payment_method = data.get('payment_method', 'wave')
    reference = _generate_ref()

    if not all([student_name, payment_type, amount]):
        return jsonify({'success': False, 'error': 'Champs obligatoires manquants.'}), 400

    try:
        amount = int(amount)
    except (ValueError, TypeError):
        return jsonify({'success': False, 'error': 'Montant invalide.'}), 400

    if amount <= 0:
        return jsonify({'success': False, 'error': 'Le montant doit etre superieur a 0.'}), 400

    conn = get_db()

    conn.execute(
        "INSERT INTO online_transactions(school_id, parent_id, parent_name, student_name, payment_type, amount, payment_method, reference, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
        (school_id, parent_id or None, parent_name, student_name, payment_type, amount, payment_method, reference),
    )
    conn.execute(
        "INSERT INTO payment_requests(school_id, parent_id, parent_name, student_name, payment_type, payment_method, amount, reference, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
        (school_id, parent_id or None, parent_name, student_name, payment_type, payment_method, amount, reference),
    )
    conn.commit()

    msg = f"Nouveau paiement en ligne: {parent_name} - {amount} FCFA"
    create_notification(conn, 'payment_request', msg, '/paiements', school_id)

    try:
        from app.routes.notifications import send_push_notification
        send_push_notification(msg, school_id=school_id)
    except Exception:
        pass

    return jsonify({
        'success': True,
        'reference': reference,
        'amount': amount,
        'message': 'Paiement initie avec succes.',
    })

@online_payments_bp.route('/paiements/webhook', methods=['POST'])
def webhook():
    if not _verify_payment_webhook_signature():
        return jsonify({'received': False, 'error': 'Signature invalide.'}), 401
    data = request.get_json(silent=True) or {}
    reference = data.get('reference', '') or data.get('client_reference', '')
    gateway_status = data.get('status', '') or data.get('event_type', '')
    gateway_tx_id = data.get('transaction_id', '') or data.get('id', '')

    if not reference:
        return jsonify({'received': False, 'error': 'No reference'}), 400

    conn = get_db()
    tx = conn.execute(
        "SELECT * FROM online_transactions WHERE reference = ?",
        (reference,),
    ).fetchone()

    if not tx:
        return jsonify({'received': False, 'error': 'Transaction not found'}), 404

    is_success = any(k in gateway_status.lower() for k in ['complete', 'success', 'paid', 'approved'])

    if is_success and tx['status'] == 'pending':
        conn.execute(
            "UPDATE online_transactions SET status='completed', paid_at=?, gateway_transaction_id=? WHERE id=?",
            (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), gateway_tx_id, tx['id']),
        )
        conn.execute(
            "INSERT INTO payments(school_id, parent_name, student_name, payment_type, amount, description, payment_method) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (tx['school_id'], tx['parent_name'], tx['student_name'], tx['payment_type'], tx['amount'],
             'Paiement en ligne ref: ' + reference, tx['payment_method']),
        )
        conn.execute(
            "UPDATE payment_requests SET status='approved' WHERE reference=?",
            (reference,),
        )
        conn.commit()

    return jsonify({'received': True}), 200

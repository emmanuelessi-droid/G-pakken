import json
import hmac
import hashlib
import secrets
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
from auth import hash_password
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import create_notification
import config

payment_gw_bp = Blueprint('payment_gateway', __name__)

def _verify_wave_signature():
    """Verify the Wave webhook signature (HMAC-SHA256 of raw body using the
    configured secret key). Fails closed when no secret is configured."""
    secret = config.WEBHOOK_SECRET
    if not secret:
        return False
    signature = request.headers.get('X-Wave-Signature', '') or request.headers.get('X-Signature', '')
    if not signature:
        return False
    computed = hmac.new(secret.encode('utf-8'), request.get_data(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, signature.lower())

@payment_gw_bp.route('/payments/requests')
@login_required
def list_requests():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    requests = conn.execute(
        "SELECT * FROM payment_requests WHERE school_id = ? ORDER BY created_at DESC",
        (school_id,),
    ).fetchall()
    return render_template('payments/requests.html',
        page_title='Demandes de paiement', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        requests=[dict(r) for r in requests],
    )

@payment_gw_bp.route('/payments/requests/approve/<int:id>', methods=['POST'])
@login_required
@permission_required('payments.manage')
def approve_request(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    req = conn.execute(
        "SELECT * FROM payment_requests WHERE id = ? AND school_id = ?",
        (id, school_id),
    ).fetchone()
    if not req:
        flash('Demande introuvable.', 'error')
        return redirect(url_for('payment_gateway.list_requests'))
    if req['status'] != 'pending':
        flash('Cette demande a deja ete traitee.', 'error')
        return redirect(url_for('payment_gateway.list_requests'))
    conn.execute(
        "INSERT INTO payments(school_id, parent_name, student_name, payment_type, amount, description, payment_method) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (school_id, req['parent_name'], req['student_name'], req['payment_type'], req['amount'],
         'Paiement via Wave: ' + (req.get('reference') or ''), 'wave'),
    )
    conn.execute("UPDATE payment_requests SET status='approved' WHERE id=?", (id,))
    conn.commit()
    flash('Demande approuvee et paiement enregistre.', 'success')
    return redirect(url_for('payment_gateway.list_requests'))

@payment_gw_bp.route('/payments/requests/reject/<int:id>', methods=['POST'])
@login_required
@permission_required('payments.manage')
def reject_request(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    req = conn.execute(
        "SELECT * FROM payment_requests WHERE id = ? AND school_id = ?",
        (id, school_id),
    ).fetchone()
    if not req:
        flash('Demande introuvable.', 'error')
        return redirect(url_for('payment_gateway.list_requests'))
    conn.execute("UPDATE payment_requests SET status='rejected' WHERE id=?", (id,))
    conn.commit()
    flash('Demande rejetee.', 'success')
    return redirect(url_for('payment_gateway.list_requests'))

@payment_gw_bp.route('/paiement/wave/initier', methods=['POST'])
def initier_paiement_wave():
    data = request.get_json(silent=True) or request.form
    parent_id = data.get('parent_id')
    student_name = data.get('student_name', '').strip()
    payment_type = data.get('payment_type', '').strip()
    amount = data.get('amount')
    school_id = data.get('school_id')

    if not all([parent_id, student_name, payment_type, amount, school_id]):
        return jsonify({'success': False, 'error': 'Champs obligatoires manquants.'}), 400

    try:
        amount = int(amount)
    except (ValueError, TypeError):
        return jsonify({'success': False, 'error': 'Montant invalide.'}), 400

    if amount <= 0:
        return jsonify({'success': False, 'error': 'Le montant doit etre superieur a 0.'}), 400

    conn = get_db()
    parent = conn.execute("SELECT full_name FROM parents WHERE id = ? AND school_id = ?", (parent_id, school_id)).fetchone()
    if not parent:
        return jsonify({'success': False, 'error': 'Parent introuvable.'}), 404

    reference = 'WAVE-' + secrets.token_hex(8).upper()

    conn.execute(
        "INSERT INTO payment_requests(school_id, parent_id, parent_name, student_name, payment_type, payment_method, amount, reference, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
        (school_id, parent_id, parent['full_name'], student_name, payment_type, 'wave', amount, reference),
    )
    conn.commit()

    try:
        from app.routes.notifications import send_push_notification
        wave_settings = {}
        for k in ['wave_api_key', 'wave_secret_key', 'wave_sandbox']:
            row = conn.execute("SELECT value FROM settings WHERE school_id = ? AND key = ?", (school_id, k)).fetchone()
            if row:
                wave_settings[k] = row['value']
        sandbox = wave_settings.get('wave_sandbox', '1') == '1'
        api_key = wave_settings.get('wave_api_key', '')

        if api_key and not sandbox:
            wave_url = f"https://api.wave.com/v1/checkout/sessions"
            headers = {
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            }
            payload = {
                'amount': amount,
                'currency': 'XOF',
                'error_url': request.host_url.rstrip('/') + '/paiement/wave/erreur',
                'success_url': request.host_url.rstrip('/') + '/paiement/wave/succes?reference=' + reference,
                'reference': reference,
            }
            import requests as http_req
            resp = http_req.post(wave_url, json=payload, headers=headers, timeout=30)
            if resp.ok:
                result = resp.json()
                payment_url = result.get('payment_url', '')
            else:
                payment_url = ''
        else:
            payment_url = ''
    except Exception:
        payment_url = ''

    settings = fetch_settings(school_id)
    notif_msg = f"Nouvelle demande de paiement Wave: {parent['full_name']} - {amount} FCFA"
    create_notification(conn, 'payment_request', notif_msg, '/payments/requests', school_id)
    try:
        send_push_notification(notif_msg, school_id=school_id)
    except Exception:
        pass

    return jsonify({
        'success': True,
        'reference': reference,
        'payment_url': payment_url,
        'amount': amount,
        'message': 'Demande de paiement initiee. En attente de validation.'
    })

@payment_gw_bp.route('/paiement/wave/succes')
def paiement_succes():
    reference = request.args.get('reference', '')
    flash('Votre paiement est en cours de validation. Vous serez informe une fois le paiement confirme.', 'success')
    return redirect(url_for('parents_space.index'))

@payment_gw_bp.route('/paiement/wave/erreur')
def paiement_erreur():
    flash('Le paiement a ete annule ou a echoue. Veuillez reessayer.', 'error')
    return redirect(url_for('parents_space.index'))

@payment_gw_bp.route('/api/webhook/wave', methods=['POST'])
def wave_webhook():
    if not _verify_wave_signature():
        return jsonify({'received': False, 'error': 'Signature invalide.'}), 401
    data = request.get_json(silent=True) or {}
    reference = data.get('reference', '') or data.get('client_reference', '')
    status = data.get('status', '') or data.get('event_type', '')
    if 'complete' in status.lower() or 'success' in status.lower():
        if reference:
            conn = get_db()
            req = conn.execute("SELECT * FROM payment_requests WHERE reference = ?", (reference,)).fetchone()
            if req and req['status'] == 'pending':
                conn.execute(
                    "INSERT INTO payments(school_id, parent_name, student_name, payment_type, amount, description, payment_method) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (req['school_id'], req['parent_name'], req['student_name'], req['payment_type'], req['amount'],
                     'Paiement Wave webhook ref: ' + reference, 'wave'),
                )
                conn.execute("UPDATE payment_requests SET status='approved' WHERE id=?", (req['id'],))
                conn.commit()
    return jsonify({'received': True}), 200

import json
from datetime import datetime
from flask import Blueprint, render_template, session, redirect, url_for, flash, request
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from app.push import send_to_school
import app.billing as billing

parents_space_bp = Blueprint('parents_space', __name__)

@parents_space_bp.route('/parents-space', methods=['GET', 'POST'])
@login_required
def index():
    user = session['user']
    if user['role'] != 'parent':
        flash('Cette section est reservee aux parents.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    linked_parent_id = user.get('linked_parent_id')
    billing_map = {}

    if request.method == 'POST' and request.form.get('action') == 'suggest':
        content = request.form.get('content', '').strip()
        category = request.form.get('category', 'suggestion').strip()
        if category not in ('suggestion', 'reclamation', 'pas_content'):
            category = 'suggestion'
        if content:
            conn.execute(
                "INSERT INTO suggestions(school_id, parent_name, category, content, author_role) VALUES (?, ?, ?, ?, 'parent')",
                (school_id, user['full_name'], category, content),
            )
            msg = f"Suggestion de {user['full_name']}: {content[:80]}{'...' if len(content) > 80 else ''}"
            conn.execute(
                "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
                ('suggestion', msg, '/suggestions', school_id),
            )
            conn.commit()
            flash('Votre suggestion a ete envoyee. Merci !', 'success')
        else:
            flash('Veuillez ecrire une suggestion.', 'error')
        return redirect(url_for('parents_space.index'))

    children = []
    if linked_parent_id:
        rows = conn.execute(
            "SELECT * FROM students WHERE parent_id = ? ORDER BY full_name",
            (linked_parent_id,),
        ).fetchall()
        billing.sync_parent_due_notifications(conn, school_id, linked_parent_id)
        billing_map = {b['student']['id']: b for b in billing.parent_billing_ctx(conn, school_id, linked_parent_id)}
        for row in rows:
            child = dict(row)
            child['payments'] = conn.execute(
                "SELECT id, payment_type, amount, payment_date, description, parent_name FROM payments WHERE student_name = ? AND school_id = ? ORDER BY payment_date DESC LIMIT 5",
                (child['full_name'], school_id),
            ).fetchall()
            bilan_rows = conn.execute(
                "SELECT period_type, period_label, competences, NULL as comportement, NULL as evolution, niveau_general as niveaux_progression, commentaires as comments, created_at FROM student_assessments WHERE student_name = ? AND school_id = ? AND published = 1 ORDER BY created_at DESC LIMIT 5",
                (child['full_name'], school_id),
            ).fetchall()
            bilans = []
            for b in bilan_rows:
                bd = dict(b)
                if bd.get('competences'):
                    try:
                        bd['skills'] = json.loads(bd['competences'])
                    except Exception:
                        bd['skills'] = []
                else:
                    bd['skills'] = []
                bilans.append(bd)
            child['bilans'] = bilans
            child['medical'] = conn.execute(
                "SELECT * FROM student_medical_dossiers WHERE student_id = ? AND school_id = ?",
                (child['id'], school_id),
            ).fetchone()
            child['exercices'] = conn.execute(
                "SELECT id, title, subject, description, file_url, created_at FROM exercices WHERE school_id = ? AND class_name = ? ORDER BY created_at DESC LIMIT 5",
                (school_id, child['class_name']),
            ).fetchall()
            child['notes'] = conn.execute(
                "SELECT subject, note, max_note, appreciation, created_at FROM student_notes WHERE student_id = ? AND school_id = ? ORDER BY created_at DESC LIMIT 5",
                (child['id'], school_id),
            ).fetchall()
            child['cahier'] = conn.execute(
                "SELECT report_type, report_date, presence, humeur, activites, comportement, petit_dejeuner, dejeuner, gouter, quantite_mangee, sieste, duree_sommeil, temperature, medicaments, incident, communication_parents, photos, teacher_name, week_start, week_end, observations, parent_message FROM daily_reports WHERE student_id = ? AND school_id = ? ORDER BY report_date DESC LIMIT 10",
                (child['id'], school_id),
            ).fetchall()
            child['documents'] = conn.execute(
                "SELECT id, file_name, file_path, category, description, file_size, created_at FROM student_documents WHERE student_id = ? AND school_id = ? ORDER BY created_at DESC LIMIT 5",
                (child['id'], school_id),
            ).fetchall()
            child['transport'] = conn.execute(
                "SELECT e.id, c.name AS circuit_name, c.start_time, c.end_time, st.name AS pickup_stop, st.pickup_time, st2.name AS dropoff_stop, v.vehicle_number, d.name AS driver_name "
                "FROM transport_enrollments e "
                "JOIN transport_circuits c ON c.id = e.circuit_id "
                "LEFT JOIN transport_stops st ON st.id = e.pickup_stop_id "
                "LEFT JOIN transport_stops st2 ON st2.id = e.dropoff_stop_id "
                "LEFT JOIN vehicles v ON v.id = c.vehicle_id "
                "LEFT JOIN vehicle_drivers d ON d.id = c.driver_id "
                "WHERE e.student_id = ? AND e.active = 1",
                (child['id'],),
            ).fetchone()
            child['billing'] = billing_map.get(child['id'])
            children.append(child)

    communications = conn.execute(
        "SELECT * FROM communications WHERE school_id = ? AND (target = 'all' OR parent_id = ?) ORDER BY created_at DESC LIMIT 10",
        (school_id, linked_parent_id or 0),
    ).fetchall()

    gallery_items = conn.execute(
        "SELECT * FROM gallery WHERE school_id = ? ORDER BY id DESC",
        (school_id,),
    ).fetchall()

    activities = conn.execute(
        "SELECT * FROM activities WHERE school_id = ? ORDER BY date DESC LIMIT 10",
        (school_id,),
    ).fetchall()

    cantine_menus = conn.execute(
        "SELECT * FROM cantine_menus WHERE school_id = ? ORDER BY menu_date DESC LIMIT 10",
        (school_id,),
    ).fetchall()

    tarifs = conn.execute(
        "SELECT * FROM school_tariffs WHERE school_id = ? ORDER BY category, label",
        (school_id,),
    ).fetchall()

    dossiers = conn.execute(
        "SELECT * FROM admission_dossiers WHERE school_id = ? ORDER BY order_index",
        (school_id,),
    ).fetchall()

    books = conn.execute(
        "SELECT * FROM books WHERE school_id = ? ORDER BY title",
        (school_id,),
    ).fetchall()

    return render_template('parents_space.html',
        page_title='Espace parents',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        children=children,
        billing_present=bool(billing_map),
        communications=[dict(c) for c in communications],
        gallery_items=[dict(g) for g in gallery_items],
        activities=[dict(a) for a in activities],
        cantine_menus=[dict(m) for m in cantine_menus],
        tarifs=[dict(t) for t in tarifs],
        dossiers=[dict(d) for d in dossiers],
        books=[dict(b) for b in books],
        linked_parent_id=linked_parent_id,
        csrf_token=session.get('_csrf_token', ''),
    )

@parents_space_bp.route('/parents-space/child/<int:id>')
@login_required
def child_profile(id):
    user = session['user']
    if user['role'] != 'parent':
        flash('Acces reserve aux parents.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    linked_parent_id = user.get('linked_parent_id')

    student = conn.execute(
        "SELECT s.*, p.full_name as parent_name, p.phone as parent_phone, p.email as parent_email, p.address as parent_address FROM students s LEFT JOIN parents p ON s.parent_id = p.id WHERE s.id = ? AND s.school_id = ? AND s.parent_id = ?",
        (id, school_id, linked_parent_id),
    ).fetchone()
    if not student:
        flash('Enfant introuvable.', 'error')
        return redirect(url_for('parents_space.index'))

    payments = conn.execute(
        "SELECT * FROM payments WHERE school_id = ? AND student_name = ? ORDER BY payment_date DESC",
        (school_id, student['full_name']),
    ).fetchall()
    medical = conn.execute(
        "SELECT * FROM student_medical_dossiers WHERE student_id = ? AND school_id = ?",
        (id, school_id),
    ).fetchone()
    documents = conn.execute(
        "SELECT * FROM student_documents WHERE student_id = ? AND school_id = ? ORDER BY created_at DESC",
        (id, school_id),
    ).fetchall()
    notes = conn.execute(
        "SELECT subject, note, max_note, appreciation, created_at FROM student_notes WHERE student_id = ? AND school_id = ? ORDER BY created_at DESC",
        (id, school_id),
    ).fetchall()

    return render_template('students/profile.html',
        page_title='Profil enfant',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        student=dict(student),
        payments=[dict(p) for p in payments],
        medical=dict(medical) if medical else None,
        documents=[dict(d) for d in documents],
        notes=[dict(n) for n in notes],
        csrf_token=session.get('_csrf_token', ''),
    )

@parents_space_bp.route('/parents-space/messages', methods=['GET', 'POST'])
@login_required
def parent_messages():
    user = session['user']
    if user['role'] != 'parent':
        flash('Acces reserve aux parents.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    linked_parent_id = user.get('linked_parent_id')
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        subject = request.form.get('subject', '').strip()
        body = request.form.get('body', '').strip()
        student_name = request.form.get('student_name', '').strip()
        student_id = request.form.get('student_id', '').strip()
        if not subject or not body:
            flash('Sujet et message sont requis.', 'error')
            return redirect(url_for('parents_space.parent_messages'))

        cur = conn.execute("""
            INSERT INTO messages (school_id, parent_id, student_name, student_id, subject, body, sender_role, is_draft, archived)
            VALUES (?, ?, ?, ?, ?, ?, 'parent', 0, 0)
        """, (school_id, linked_parent_id, student_name or None, int(student_id) if student_id and student_id.isdigit() else None, subject, body))
        msg_id = cur.lastrowid
        fichier = request.files.get('fichier')
        if fichier and fichier.filename:
            from app.helpers import validate_upload_file
            ok, err = validate_upload_file(fichier)
            if not ok:
                flash(err, 'error')
                return redirect(url_for('parents_space.parent_messages'))
            from werkzeug.utils import secure_filename
            import os, time
            import config as _config
            folder = str(_config.UPLOADS_DIR / 'messages')
            os.makedirs(folder, exist_ok=True)
            original_name = secure_filename(fichier.filename) or fichier.filename
            ext = os.path.splitext(original_name)[1].lower()
            filename = secure_filename(f"att_{int(time.time() * 1000)}_{msg_id}{ext}")
            fichier.save(os.path.join(folder, filename))
            try:
                size = os.path.getsize(os.path.join(folder, filename))
            except Exception:
                size = 0
            conn.execute(
                "INSERT INTO message_attachments(message_id, school_id, filename, original_name, file_size, file_type, uploaded_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (msg_id, school_id, filename, original_name, size, ext, user['id']),
            )
        conn.execute(
            "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
            ('message', f"Nouveau message de {user['full_name']}: {subject[:60]}", '/messaging', school_id),
        )
        conn.commit()
        flash('Message envoye. L\'ecole vous repondra bientot.', 'success')
        return redirect(url_for('parents_space.parent_messages'))

    messages = conn.execute("""
        SELECT * FROM messages WHERE parent_id = ? AND school_id = ? AND student_id IS NULL ORDER BY created_at DESC
    """, (linked_parent_id, school_id)).fetchall()

    cahier = conn.execute("""
        SELECT * FROM messages WHERE parent_id = ? AND school_id = ? AND student_id IS NOT NULL AND is_draft = 0 ORDER BY created_at DESC
    """, (linked_parent_id, school_id)).fetchall()

    conn.execute("UPDATE messages SET is_read = 1, read_at = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE parent_id = ? AND school_id = ? AND sender_role = 'admin'", (linked_parent_id, school_id))
    conn.commit()

    students = conn.execute(
        "SELECT id, full_name FROM students WHERE parent_id = ? ORDER BY full_name",
        (linked_parent_id,),
    ).fetchall() if linked_parent_id else []

    msg_ids = [m['id'] for m in messages]
    attachments = {}
    if msg_ids:
        for row in conn.execute(
            "SELECT * FROM message_attachments WHERE message_id IN ({})".format(','.join('?' * len(msg_ids))),
            msg_ids,
        ).fetchall():
            attachments.setdefault(row['message_id'], []).append(dict(row))

    from app.routes.messaging import LIASON_CATEGORIES
    return render_template('parents_space_messages.html',
        page_title='Messagerie',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        messages=[dict(m) for m in messages],
        cahier=[dict(m) for m in cahier],
        attachments=attachments,
        students=[dict(s) for s in students],
        categories=LIASON_CATEGORIES,
    )

@parents_space_bp.route('/parents-space/appointments', methods=['GET', 'POST'])
@login_required
def parent_appointments():
    user = session['user']
    if user['role'] != 'parent':
        flash('Acces reserve aux parents.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    linked_parent_id = user.get('linked_parent_id')
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        appointment_date = request.form.get('appointment_date', '').strip()
        time_slot = request.form.get('time_slot', '').strip()
        reason = request.form.get('reason', '').strip()
        student_name = request.form.get('student_name', '').strip()

        if not appointment_date or not time_slot or not reason:
            flash('Date, creneau horaire et motif sont requis.', 'error')
            return redirect(url_for('parents_space.parent_appointments'))

        conn.execute("""
            INSERT INTO appointments (school_id, parent_id, student_name, appointment_date, time_slot, reason)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (school_id, linked_parent_id, student_name or None, appointment_date, time_slot, reason))
        conn.commit()

        msg = f"Nouveau rendez-vous de {user['full_name']} le {appointment_date} a {time_slot}"
        conn.execute(
            "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
            ('appointment', msg, '/appointments', school_id),
        )
        send_to_school(conn, school_id, "Nouveau rendez-vous", msg, '/appointments', exclude_user_id=session['user']['id'])
        flash('Votre demande de rendez-vous a ete envoyee. L\'ecole vous confirmara la date.', 'success')
        return redirect(url_for('parents_space.parent_appointments'))

    conn.execute("UPDATE appointments SET is_read = 1 WHERE parent_id = ? AND school_id = ? AND is_read = 0", (linked_parent_id, school_id))
    conn.commit()

    appointments = conn.execute("""
        SELECT * FROM appointments WHERE parent_id = ? AND school_id = ? ORDER BY appointment_date DESC, time_slot DESC
    """, (linked_parent_id, school_id)).fetchall()

    students = conn.execute(
        "SELECT id, full_name FROM students WHERE parent_id = ? ORDER BY full_name",
        (linked_parent_id,),
    ).fetchall() if linked_parent_id else []

    return render_template('parents_space_appointments.html',
        page_title='Rendez-vous',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        appointments=[dict(a) for a in appointments],
        students=[dict(s) for s in students],
    )

@parents_space_bp.route('/parents-space/payments')
@login_required
def parent_payments():
    user = session['user']
    if user['role'] != 'parent':
        flash('Cette section est reservee aux parents.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    linked_parent_id = user.get('linked_parent_id')

    children_names = []
    if linked_parent_id:
        children_names = [r['full_name'] for r in conn.execute("SELECT full_name FROM students WHERE parent_id = ?", (linked_parent_id,)).fetchall()]

    # Payments from traditional payments table
    payments_list = []
    if children_names:
        placeholders = ','.join('?' for _ in children_names)
        payments_list = conn.execute(
            f"SELECT id, parent_name, student_name, payment_type, amount, payment_date, description, payment_method, 'payments' as src FROM payments WHERE school_id = ? AND student_name IN ({placeholders}) ORDER BY payment_date DESC",
            (school_id, *children_names),
        ).fetchall()

    # Also include completed online transactions for this parent
    online_txs = []
    if linked_parent_id:
        online_txs = conn.execute(
            "SELECT id, parent_name, student_name, payment_type, amount, paid_at as payment_date, notes as description, payment_method, 'online' as src FROM online_transactions WHERE school_id = ? AND parent_id = ? AND status = 'completed' ORDER BY paid_at DESC",
            (school_id, linked_parent_id),
        ).fetchall()

    all_payments = [dict(p) for p in payments_list] + [dict(t) for t in online_txs]
    all_payments.sort(key=lambda x: x.get('payment_date', ''), reverse=True)

    return render_template('parents_space_payments.html',
        page_title='Mes paiements',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        payments=all_payments,
    )

@parents_space_bp.route('/parents-space/receipt/<int:id>')
@login_required
def receipt(id):
    user = session['user']
    if user['role'] != 'parent':
        flash('Acces reserve aux parents.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    linked_parent_id = user.get('linked_parent_id')

    children_names = []
    if linked_parent_id:
        children_names = [r['full_name'] for r in conn.execute("SELECT full_name FROM students WHERE parent_id = ?", (linked_parent_id,)).fetchall()]

    src = request.args.get('src', 'payments')
    if src == 'online':
        tx = conn.execute("SELECT * FROM online_transactions WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
        if not tx:
            flash('Paiement introuvable.', 'error')
            return redirect(url_for('parents_space.index'))
        if linked_parent_id and tx['parent_id'] != linked_parent_id:
            flash('Acces refuse a ce paiement.', 'error')
            return redirect(url_for('parents_space.index'))
        return render_template('online_payments/recu.html',
            page_title='Recu de paiement',
            user=user, settings=settings,
            initials=get_user_initials(user['full_name']),
            tx=dict(tx),
            now=datetime.now().strftime('%d/%m/%Y %H:%M'),
        )
    else:
        payment = conn.execute("SELECT * FROM payments WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
        if not payment:
            flash('Paiement introuvable.', 'error')
            return redirect(url_for('parents_space.index'))
        if payment['student_name'] not in children_names:
            flash('Acces refuse a ce paiement.', 'error')
            return redirect(url_for('parents_space.index'))
        return render_template('payments/receipt.html',
            page_title='Recu de paiement',
            user=user, settings=settings,
            initials=get_user_initials(user['full_name']),
            payment=dict(payment),
            now=datetime.now().strftime('%d/%m/%Y %H:%M'),
        )

@parents_space_bp.route('/parents-space/echeancier/<int:student_id>')
@login_required
def parent_echeancier(student_id):
    user = session['user']
    if user['role'] != 'parent':
        flash('Acces reserve aux parents.', 'error')
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    linked_parent_id = user.get('linked_parent_id')
    student = conn.execute("SELECT * FROM students WHERE id = ? AND school_id = ?",
                           (student_id, school_id)).fetchone()
    if not student or (linked_parent_id and student['parent_id'] != linked_parent_id):
        flash('Eleve introuvable.', 'error')
        return redirect(url_for('parents_space.index'))
    enr = conn.execute("""
        SELECT id FROM student_enrollments WHERE student_id = ? AND school_id = ?
        ORDER BY annee_scolaire DESC LIMIT 1""", (student_id, school_id)).fetchone()
    conn.execute("UPDATE parent_notifications SET is_read = 1 WHERE school_id = ? AND parent_id = ? AND student_id = ?",
                 (school_id, linked_parent_id, student_id))
    conn.commit()
    followup = billing.enrollment_followup(conn, enr['id']) if enr else None
    pays = conn.execute("""
        SELECT p.*, r.receipt_number FROM student_payments p
        LEFT JOIN payment_receipts r ON r.payment_id = p.id
        WHERE p.enrollment_id = ? AND p.status IN ('validated','pending')
        ORDER BY p.created_at DESC""", (enr['id'],)).fetchall() if enr else []
    return render_template('parents_space_echeancier.html',
        page_title='Echeancier et paiements',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        student=dict(student),
        followup=followup,
        pays=[dict(p) for p in pays],
    )

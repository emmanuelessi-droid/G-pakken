import json
from datetime import datetime
from flask import Blueprint, render_template, session, redirect, url_for, flash, request
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from app.push import send_to_school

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

    if request.method == 'POST' and request.form.get('action') == 'suggest':
        content = request.form.get('content', '').strip()
        category = request.form.get('category', 'suggestion').strip()
        if category not in ('suggestion', 'reclamation', 'pas_content'):
            category = 'suggestion'
        if content:
            conn.execute(
                "INSERT INTO suggestions(school_id, parent_name, category, content) VALUES (?, ?, ?, ?)",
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
        for row in rows:
            child = dict(row)
            child['payments'] = conn.execute(
                "SELECT id, payment_type, amount, payment_date, description, parent_name FROM payments WHERE student_name = ? AND school_id = ? ORDER BY payment_date DESC LIMIT 5",
                (child['full_name'], school_id),
            ).fetchall()
            bilan_rows = conn.execute(
                "SELECT period_type, period_label, competences, comportement, evolution, niveaux_progression, comments, created_at FROM bilans_competences WHERE student_name = ? AND school_id = ? ORDER BY created_at DESC LIMIT 5",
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

    return render_template('students/profile.html',
        page_title='Profil enfant',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        student=dict(student),
        payments=[dict(p) for p in payments],
        medical=dict(medical) if medical else None,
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
        if not subject or not body:
            flash('Sujet et message sont requis.', 'error')
            return redirect(url_for('parents_space.parent_messages'))

        conn.execute("""
            INSERT INTO messages (school_id, parent_id, student_name, subject, body, sender_role)
            VALUES (?, ?, ?, ?, ?, 'parent')
        """, (school_id, linked_parent_id, student_name or None, subject, body))
        conn.commit()
        flash('Message envoye. L\'ecole vous repondra bientot.', 'success')
        return redirect(url_for('parents_space.parent_messages'))

    messages = conn.execute("""
        SELECT * FROM messages WHERE parent_id = ? AND school_id = ? ORDER BY created_at DESC
    """, (linked_parent_id, school_id)).fetchall()

    conn.execute("UPDATE messages SET is_read = 1 WHERE parent_id = ? AND school_id = ? AND sender_role = 'admin'", (linked_parent_id, school_id))
    conn.commit()

    students = conn.execute(
        "SELECT id, full_name FROM students WHERE parent_id = ? ORDER BY full_name",
        (linked_parent_id,),
    ).fetchall() if linked_parent_id else []

    return render_template('parents_space_messages.html',
        page_title='Messagerie',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        messages=[dict(m) for m in messages],
        students=[dict(s) for s in students],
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
    payment = conn.execute("SELECT * FROM payments WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not payment:
        flash('Paiement introuvable.', 'error')
        return redirect(url_for('parents_space.index'))

    return render_template('payments/receipt.html',
        page_title='Recu de paiement',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        payment=dict(payment),
        now=datetime.now().strftime('%d/%m/%Y %H:%M'),
    )

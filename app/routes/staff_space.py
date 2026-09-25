import json, os
from datetime import datetime
from flask import Blueprint, render_template, request, session, redirect, url_for, flash, send_file, abort
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from app.push import send_to_school
import config

from app.routes.hr import (
    _paie_bulletin_get, _paie_items, _paie_synthese, _paie_month_label,
    _paie_anciennete, _float,
    MONTHS_FR_PAIE_ACCENT, PAIE_STATUS_LABELS, PAIE_STATUS_COLORS,
)

DOC_TYPES = {
    'contrat': 'Contrat',
    'carte_identite': "Carte d'identite",
    'diplome': 'Diplome',
    'casier_judiciaire': 'Casier judiciaire',
    'certificat_medical': 'Certificat medical',
    'attestation_bancaire': 'Attestation bancaire',
    'cv': 'CV',
    'photo': "Photo d'identite",
    'lettre_nomination': 'Lettre de nomination',
    'evaluation': "Evaluation",
    'avertissement': 'Avertissement',
}

staff_space_bp = Blueprint('staff_space', __name__)

def _get_staff_id(conn, user, school_id):
    sid = user.get('linked_staff_id')
    if sid:
        row = conn.execute("SELECT id FROM staff WHERE id = ? AND school_id = ?", (sid, school_id)).fetchone()
        if row:
            return row['id']
    row = conn.execute(
        "SELECT id FROM staff WHERE full_name = ? AND school_id = ? ORDER BY id DESC LIMIT 1",
        (user['full_name'], school_id),
    ).fetchone()
    if row:
        conn.execute("UPDATE users SET linked_staff_id = ? WHERE id = ?", (row['id'], user['id']))
        user['linked_staff_id'] = row['id']
        session['user'] = user
        return row['id']
    return None

@staff_space_bp.route('/staff-space', methods=['GET', 'POST'])
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    staff_id = _get_staff_id(conn, user, school_id)

    if request.method == 'POST':
        action = request.form.get('action', '').strip()
        if action == 'suggest':
            content = request.form.get('content', '').strip()
            category = request.form.get('category', 'suggestion').strip()
            if category not in ('suggestion', 'reclamation', 'pas_content'):
                category = 'suggestion'
            if content:
                conn.execute(
                    "INSERT INTO suggestions(school_id, parent_name, category, content, author_role) VALUES (?, ?, ?, ?, 'staff')",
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
            return redirect(url_for('staff_space.index'))

        if staff_id:
            permission_type = request.form.get('permission_type', '').strip()
            start_date = request.form.get('start_date', '').strip()
            end_date = request.form.get('end_date', '').strip() or None
            start_time = request.form.get('start_time', '').strip() or None
            end_time = request.form.get('end_time', '').strip() or None
            reason = request.form.get('reason', '').strip() or None
            if permission_type and start_date:
                conn.execute("""
                    INSERT INTO staff_permissions (school_id, staff_id, permission_type, start_date, end_date, start_time, end_time, reason, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """, (school_id, staff_id, permission_type, start_date, end_date, start_time, end_time, reason))
                msg = f"Demande de permission de {user['full_name']} ({permission_type})"
                conn.execute(
                    "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
                    ('info', msg, '/staff/permissions', school_id),
                )
                conn.commit()
                flash('Permission soumise avec succes.', 'success')
            else:
                flash('Type et date debut sont requis.', 'error')
        return redirect(url_for('staff_space.index'))

    member = conn.execute("SELECT * FROM staff WHERE id = ? AND school_id = ?", (staff_id, school_id)).fetchone() if staff_id else None

    evaluations = []
    permissions = []
    pointages = []
    weekly_bilans = []
    contrats = []
    formations = []
    disciplines = []
    docs = []
    absences = []
    retards = []
    competences = []
    certifications = []
    carrieres = []
    objectifs = []
    entretiens = []
    primes = []
    recompenses = []
    onboards = []
    solde = None
    active_contrat = None
    total_absences = 0
    total_retards = 0
    total_formations = 0
    total_recompenses = 0

    if member:
        evaluations = conn.execute(
            "SELECT * FROM staff_evaluations WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id),
        ).fetchall()
        evaluations = [dict(e) for e in evaluations]
        for e in evaluations:
            if e.get('criteria_json'):
                try:
                    e['criteria_json'] = json.loads(e['criteria_json'])
                except (json.JSONDecodeError, TypeError):
                    pass
        permissions = conn.execute(
            "SELECT * FROM staff_permissions WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC LIMIT 5",
            (staff_id, school_id),
        ).fetchall()
        pointages = conn.execute(
            "SELECT * FROM staff_pointage WHERE staff_id = ? AND school_id = ? ORDER BY date DESC LIMIT 10",
            (staff_id, school_id),
        ).fetchall()
        weekly_bilans = conn.execute(
            "SELECT * FROM staff_weekly_bilans WHERE staff_id = ? AND school_id = ? ORDER BY week_start DESC LIMIT 5",
            (staff_id, school_id),
        ).fetchall()
        active_contrat = conn.execute(
            "SELECT * FROM hr_contracts WHERE staff_id = ? AND school_id = ? AND status = 'actif' ORDER BY created_at DESC LIMIT 1",
            (staff_id, school_id)
        ).fetchone()
        contrats = conn.execute(
            "SELECT * FROM hr_contracts WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        formations = conn.execute(
            "SELECT * FROM hr_trainings WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        disciplines = conn.execute(
            "SELECT * FROM hr_discipline WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        docs = conn.execute(
            "SELECT * FROM hr_documents WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        solde = conn.execute(
            "SELECT * FROM hr_leave_balances WHERE staff_id = ? AND school_id = ? ORDER BY annee DESC LIMIT 1",
            (staff_id, school_id)
        ).fetchone()
        absences = conn.execute(
            "SELECT * FROM hr_absences WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC LIMIT 10",
            (staff_id, school_id)
        ).fetchall()
        retards = conn.execute(
            "SELECT * FROM hr_lateness WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC LIMIT 10",
            (staff_id, school_id)
        ).fetchall()
        competences = conn.execute(
            "SELECT * FROM hr_competences WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        certifications = conn.execute(
            "SELECT * FROM hr_certifications WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        carrieres = conn.execute(
            "SELECT * FROM hr_career_plans WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        objectifs = conn.execute(
            "SELECT * FROM hr_objectives WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        entretiens = conn.execute(
            "SELECT * FROM hr_performance_reviews WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        primes = conn.execute(
            "SELECT * FROM hr_bonuses WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        recompenses = conn.execute(
            "SELECT * FROM hr_rewards WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        onboards = conn.execute(
            "SELECT * FROM hr_onboarding WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
            (staff_id, school_id)
        ).fetchall()
        parsed_onboards = []
        for ob in onboards:
            d = dict(ob)
            items = []
            try:
                raw = json.loads(d.get('checklist') or '[]')
            except (TypeError, ValueError):
                raw = []
            for it in raw:
                if isinstance(it, dict) and it.get('t'):
                    items.append({'t': it['t'], 'done': 1 if it.get('done') else 0})
            total = len(items)
            done = sum(1 for i in items if i['done'])
            d['checklist_items'] = items
            d['checklist_total'] = total
            d['checklist_done'] = done
            d['checklist_pct'] = round(done / total * 100) if total else 0
            parsed_onboards.append(d)
        onboards = parsed_onboards
        total_absences = conn.execute(
            "SELECT COUNT(*) FROM hr_absences WHERE staff_id = ? AND school_id = ?", (staff_id, school_id)
        ).fetchone()[0]
        total_retards = conn.execute(
            "SELECT COUNT(*) FROM hr_lateness WHERE staff_id = ? AND school_id = ?", (staff_id, school_id)
        ).fetchone()[0]
        total_formations = conn.execute(
            "SELECT COUNT(*) FROM hr_trainings WHERE staff_id = ? AND school_id = ?", (staff_id, school_id)
        ).fetchone()[0]
        total_recompenses = conn.execute(
            "SELECT COUNT(*) FROM hr_rewards WHERE staff_id = ? AND school_id = ?", (staff_id, school_id)
        ).fetchone()[0]

    communications = []
    if member:
        communications = conn.execute(
            "SELECT * FROM communications WHERE school_id = ? AND target_type = 'staff' AND (target = 'all' OR staff_id = ?) ORDER BY created_at DESC",
            (school_id, staff_id),
        ).fetchall()

    return render_template('staff_space.html',
        page_title='Espace personnel',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        member=dict(member) if member else None,
        evaluations=evaluations,
        permissions=[dict(p) for p in permissions],
        pointages=[dict(p) for p in pointages],
        weekly_bilans=[dict(b) for b in weekly_bilans],
        communications=[dict(c) for c in communications] if communications else [],
        active_contrat=dict(active_contrat) if active_contrat else None,
        contrats=[dict(c) for c in contrats],
        formations=[dict(f) for f in formations],
        disciplines=[dict(d) for d in disciplines],
        docs=[dict(d) for d in docs],
        solde=dict(solde) if solde else None,
        absences=[dict(a) for a in absences],
        retards=[dict(r) for r in retards],
        competences=[dict(c) for c in competences],
        certifications=[dict(c) for c in certifications],
        carrieres=[dict(c) for c in carrieres],
        objectifs=[dict(o) for o in objectifs],
        entretiens=[dict(e) for e in entretiens],
        primes=[dict(p) for p in primes],
        recompenses=[dict(r) for r in recompenses],
        onboards=[dict(o) for o in onboards],
        total_absences=total_absences,
        total_retards=total_retards,
        total_formations=total_formations,
        total_recompenses=total_recompenses,
    )

@staff_space_bp.route('/staff-space/messages', methods=['GET', 'POST'])
@login_required
def staff_messages():
    user = session['user']
    if user['role'] != 'staff':
        flash('Acces reserve au personnel.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    linked_staff_id = user.get('linked_staff_id')
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        subject = request.form.get('subject', '').strip()
        body = request.form.get('body', '').strip()
        if not subject or not body:
            flash('Sujet et message sont requis.', 'error')
            return redirect(url_for('staff_space.staff_messages'))

        cur = conn.execute("""
            INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role, is_draft, archived)
            VALUES (?, ?, ?, ?, 'staff', 0, 0)
        """, (school_id, linked_staff_id, subject, body))
        msg_id = cur.lastrowid
        fichier = request.files.get('fichier')
        if fichier and fichier.filename:
            from app.helpers import validate_upload_file
            ok, err = validate_upload_file(fichier)
            if not ok:
                flash(err, 'error')
                return redirect(url_for('staff_space.staff_messages'))
            from werkzeug.utils import secure_filename
            import os, time
            folder = str(config.UPLOADS_DIR / 'messages')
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
                "INSERT INTO message_attachments(staff_message_id, school_id, filename, original_name, file_size, file_type, uploaded_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (msg_id, school_id, filename, original_name, size, ext, user['id']),
            )
        msg = f"Nouveau message de {user['full_name']}: {subject}"
        conn.execute(
            "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
            ('message', msg, '/messaging/staff', school_id),
        )
        send_to_school(conn, school_id, f"Nouveau message du personnel", subject, '/messaging/staff')
        conn.commit()
        flash('Message envoye. L\'ecole vous repondra bientot.', 'success')
        return redirect(url_for('staff_space.staff_messages'))

    messages = conn.execute("""
        SELECT * FROM staff_messages WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC
    """, (linked_staff_id, school_id)).fetchall()

    conn.execute("UPDATE staff_messages SET is_read = 1, read_at = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE staff_id = ? AND school_id = ? AND sender_role = 'admin'", (linked_staff_id, school_id))
    conn.commit()

    msg_ids = [m['id'] for m in messages]
    attachments = {}
    if msg_ids:
        for row in conn.execute(
            "SELECT * FROM message_attachments WHERE staff_message_id IN ({})".format(','.join('?' * len(msg_ids))),
            msg_ids,
        ).fetchall():
            attachments.setdefault(row['staff_message_id'], []).append(dict(row))

    return render_template('staff_space_messages.html',
        page_title='Messagerie',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        messages=[dict(m) for m in messages],
        attachments=attachments,
    )

@staff_space_bp.route('/staff-space/documents')
@login_required
def staff_documents():
    user = session['user']
    if user['role'] != 'staff':
        flash('Acces reserve au personnel.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff_id = _get_staff_id(conn, user, school_id)
    if not staff_id:
        flash('Profil employe introuvable.', 'error')
        return redirect(url_for('staff_space.index'))

    docs = conn.execute(
        "SELECT * FROM staff_documents WHERE staff_id = ? AND school_id = ? AND is_archived = 0 ORDER BY document_type, version DESC",
        (staff_id, school_id),
    ).fetchall()
    current_docs = {}
    for d in docs:
        t = d['document_type']
        if t not in current_docs or d['is_current']:
            current_docs[t] = dict(d)

    return render_template('staff_space_documents.html',
        page_title='Mes documents',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        documents=current_docs,
        doc_types=DOC_TYPES,
        now=datetime.now().strftime('%Y-%m-%d'),
    )


@staff_space_bp.route('/staff-space/documents/<int:id>/download')
@login_required
def download_document(id):
    user = session['user']
    if user['role'] != 'staff':
        flash('Acces reserve au personnel.', 'error')
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    staff_id = _get_staff_id(conn, user, school_id)
    if not staff_id:
        flash('Profil employe introuvable.', 'error')
        return redirect(url_for('staff_space.index'))

    doc = conn.execute(
        "SELECT * FROM staff_documents WHERE id = ? AND staff_id = ? AND school_id = ?",
        (id, staff_id, school_id),
    ).fetchone()
    if not doc:
        abort(404)
    folder = config.UPLOADS_DIR / 'hr_documents' / f"{doc['school_id']}_{doc['staff_id']}_{doc['document_type']}"
    path = os.path.join(folder, doc['file_name'])
    if not os.path.exists(path):
        flash('Fichier introuvable sur le disque.', 'error')
        return redirect(url_for('staff_space.staff_documents'))
    return send_file(path, as_attachment=True, download_name=doc['original_name'] or doc['file_name'])


@staff_space_bp.route('/staff-space/permissions/<int:perm_id>/accept', methods=['POST'])
@login_required
def accept_permission_proposal(perm_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    staff_id = _get_staff_id(conn, user, school_id)
    perm = conn.execute(
        "SELECT * FROM staff_permissions WHERE id=? AND school_id=? AND staff_id=?",
        (perm_id, school_id, staff_id),
    ).fetchone()
    if perm and perm['proposed_start_date']:
        conn.execute("""
            UPDATE staff_permissions
            SET status='approved', start_date=?, end_date=?, proposed_start_date=NULL,
                proposed_end_date=NULL, admin_message=NULL,
                responded_at=strftime('%Y-%m-%d %H:%M:%S', 'now')
            WHERE id=?
        """, (perm['proposed_start_date'], perm['proposed_end_date'], perm_id))
        conn.commit()
        flash('Nouvelle date acceptee. Permission approuvee.', 'success')
    else:
        flash('Proposition introuvable.', 'error')
    return redirect(url_for('staff_space.index'))


@staff_space_bp.route('/staff-space/permissions/<int:perm_id>/decline', methods=['POST'])
@login_required
def decline_permission_proposal(perm_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    staff_id = _get_staff_id(conn, user, school_id)
    perm = conn.execute(
        "SELECT * FROM staff_permissions WHERE id=? AND school_id=? AND staff_id=?",
        (perm_id, school_id, staff_id),
    ).fetchone()
    if perm and perm['proposed_start_date']:
        conn.execute("""
            UPDATE staff_permissions
            SET proposed_start_date=NULL, proposed_end_date=NULL, admin_message=NULL,
                responded_at=strftime('%Y-%m-%d %H:%M:%S', 'now')
            WHERE id=?
        """, (perm_id,))
        conn.commit()
        flash("Proposition refusee. La demande reste en attente avec les dates d'origine.", 'success')
    else:
        flash('Proposition introuvable.', 'error')
    return redirect(url_for('staff_space.index'))


# ---------------------------------------------------------------------------
# Fiche de recueil des besoins  (section "BESOINS & STOCK")
# Workflow : brouillon -> soumise -> validee_responsable -> approuvee -> cloturee
#            refusee / retournee possibles aux etapes de validation
# ---------------------------------------------------------------------------

NEEDS_SERVICES = [
    'Creche', 'Garderie', 'Petite Section', 'Prescolaire', 'Education specialisee',
    'Comptabilite', 'Cuisine', 'Transport', 'Periscolaire', 'Autre',
]

NEEDS_PERIODES = ['Mensuelle', 'Trimestrielle', 'Semestrielle', 'Annuelle', 'Ponctuelle']

NEEDS_PRIORITES = ['Urgent', 'Normal', 'Previsionnel']

NEEDS_UNITES = ['Unite', 'Piece', 'Paquet', 'Boite', 'Bidon', 'Carton', 'Rame', 'Kilogramme', 'Litre', 'Metre', 'Autre']

NEEDS_STATUS_LABELS = {
    'brouillon': 'Brouillon',
    'soumise': 'En attente (responsable)',
    'validee_responsable': 'En attente (direction)',
    'approuvee': 'Approuvee / traitement stock',
    'cloturee': 'Cloturee',
    'refusee': 'Refusee',
    'retournee': 'Retournee au demandeur',
}

NEEDS_STATUS_COLORS = {
    'brouillon': 'secondary',
    'soumise': 'info',
    'validee_responsable': 'warning',
    'approuvee': 'success',
    'cloturee': 'dark',
    'refusee': 'danger',
    'retournee': 'warning',
}

NEEDS_WORKFLOW = ['brouillon', 'soumise', 'validee_responsable', 'approuvee', 'cloturee']


def _current_annee_scolaire():
    now = datetime.now()
    y, m = now.year, now.month
    if m >= 9:
        return f"{y}-{y + 1}"
    return f"{y - 1}-{y}"


def _is_direction(user):
    return user.get('role') in ('superadmin', 'admin', 'director')


def _gen_need_numero(conn, school_id, annee_scolaire):
    y = (annee_scolaire or '').split('-')[0] or str(datetime.now().year)
    row = conn.execute(
        "SELECT COUNT(*) c FROM needs_requests WHERE school_id = ? AND numero LIKE ?",
        (school_id, f"BD-{y}-%"),
    ).fetchone()
    seq = (row['c'] if row else 0) + 1
    return f"BD-{y}-{seq:03d}"


def _stock_for_designation(conn, school_id, designation):
    dsn = (designation or '').strip().lower()
    if not dsn:
        return None
    row = conn.execute(
        "SELECT quantity, unit FROM stock_products WHERE school_id = ? AND lower(trim(name)) = ? LIMIT 1",
        (school_id, dsn),
    ).fetchone()
    if row:
        return int(row['quantity'] or 0) if row['unit'] not in ('kg', 'l') else float(row['quantity'] or 0)
    return None


def _load_need(conn, school_id, need_id):
    fiche = conn.execute(
        "SELECT * FROM needs_requests WHERE id = ? AND school_id = ?", (need_id, school_id)
    ).fetchone()
    if not fiche:
        return None, []
    items = conn.execute(
        "SELECT * FROM needs_items WHERE request_id = ? ORDER BY ligne ASC", (need_id,)
    ).fetchall()
    return dict(fiche), [dict(i) for i in items]


def _can_edit_need(user, fiche):
    if user.get('role') == 'parent':
        return False
    if fiche['staff_id'] is not None and fiche['staff_id'] == user.get('linked_staff_id'):
        return True
    return fiche.get('staff_name') == user.get('full_name')


def _need_total_demandee(items):
    return sum(int(i.get('qte_demandee') or 0) for i in items)


def _need_total_accorde(items):
    return sum(int(i.get('qte_accorde') or 0) for i in items)


@staff_space_bp.route('/staff-space/besoins', methods=['GET'])
@login_required
def besoins_index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    is_dir = _is_direction(user)
    staff_id = _get_staff_id(conn, user, school_id)

    base_q = "SELECT * FROM needs_requests WHERE school_id = ?"
    args = [school_id]
    if user.get('role') == 'staff' and not is_dir:
        base_q += " AND (staff_id = ? OR staff_name = ?)"
        args += [staff_id, user['full_name']]

    rows = conn.execute(base_q + " ORDER BY id DESC", args).fetchall()
    fiches = [dict(r) for r in rows]

    my_fiches = [f for f in fiches if f['staff_id'] == staff_id]

    counts = {'total': len(fiches), 'brouillon': 0, 'en_cours': 0, 'approuvee': 0, 'cloturee': 0, 'refusee': 0}
    for f in fiches:
        if f['statut'] == 'brouillon':
            counts['brouillon'] += 1
        elif f['statut'] in ('soumise', 'validee_responsable', 'retournee'):
            counts['en_cours'] += 1
        elif f['statut'] == 'approuvee':
            counts['approuvee'] += 1
        elif f['statut'] == 'cloturee':
            counts['cloturee'] += 1
        elif f['statut'] == 'refusee':
            counts['refusee'] += 1

    en_attente = [f for f in fiches if f['statut'] in ('soumise', 'validee_responsable')]

    return render_template('staff_space_besoins/index.html',
        page_title='Besoins & Stock',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        fiches=fiches[:5],
        my_fiches=my_fiches[:5],
        en_attente=en_attente[:5],
        counts=counts,
        is_dir=is_dir,
        status_labels=NEEDS_STATUS_LABELS,
        status_colors=NEEDS_STATUS_COLORS,
    )


@staff_space_bp.route('/staff-space/besoins/stock', methods=['GET'])
@login_required
def besoins_stock():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    q = request.args.get('q', '').strip()
    nf = request.args.get('niveau', '').strip()

    query = "SELECT * FROM stock_products WHERE school_id = ?"
    args = [school_id]
    if q:
        query += " AND lower(name) LIKE ?"
        args.append(f"%{q.lower()}%")
    rows = conn.execute(query + " ORDER BY name", args).fetchall()
    products = [dict(r) for r in rows]

    if nf == 'rupture':
        products = [p for p in products if float(p['quantity'] or 0) <= 0]
    elif nf == 'faible':
        products = [p for p in products if 0 < float(p['quantity'] or 0) <= float(p['alert_threshold'] or 5)]
    elif nf == 'ok':
        products = [p for p in products if float(p['quantity'] or 0) > float(p['alert_threshold'] or 5)]

    total_valeur = sum(float(p['quantity'] or 0) * float(p['price'] or 0) for p in products)
    n_rupture = sum(1 for p in products if float(p['quantity'] or 0) <= 0)
    n_sous_seuil = sum(1 for p in products if 0 < float(p['quantity'] or 0) <= float(p['alert_threshold'] or 5))
    return render_template('staff_space_besoins/stock.html',
        page_title='Stock disponible',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        products=products,
        total_valeur=total_valeur,
        n_rupture=n_rupture,
        n_sous_seuil=n_sous_seuil,
        q=q, nf=nf,
    )


@staff_space_bp.route('/staff-space/besoins/mes-demandes', methods=['GET'])
@login_required
def besoins_mine():
    return _besoins_list('mes-demandes')


@staff_space_bp.route('/staff-space/besoins/en-attente', methods=['GET'])
@login_required
def besoins_pending():
    return _besoins_list('en-attente')


@staff_space_bp.route('/staff-space/besoins/historique', methods=['GET'])
@login_required
def besoins_history():
    return _besoins_list('historique')


def _besoins_list(scope):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    is_dir = _is_direction(user)
    staff_id = _get_staff_id(conn, user, school_id)

    statut = request.args.get('statut', '').strip()
    service = request.args.get('service', '').strip()
    q = request.args.get('q', '').strip()

    query = "SELECT * FROM needs_requests WHERE school_id = ?"
    args = [school_id]

    if scope == 'mes-demandes':
        if user.get('role') == 'staff':
            query += " AND (staff_id = ? OR staff_name = ?)"
            args += [staff_id, user['full_name']]
    elif scope == 'en-attente':
        query += " AND statut IN ('soumise', 'validee_responsable')"
    else:
        if user.get('role') == 'staff' and not is_dir:
            query += " AND (staff_id = ? OR staff_name = ?)"
            args += [staff_id, user['full_name']]

    if statut:
        query += " AND statut = ?"
        args.append(statut)
    if service:
        query += " AND service = ?"
        args.append(service)
    if q:
        query += " AND (numero LIKE ? OR motif LIKE ? OR staff_name LIKE ?)"
        args += [f"%{q}%", f"%{q}%", f"%{q}%"]

    rows = conn.execute(query + " ORDER BY id DESC", args).fetchall()
    fiches = [dict(r) for r in rows]

    total_qte = 0
    for f in fiches:
        its = conn.execute("SELECT * FROM needs_items WHERE request_id = ?", (f['id'],)).fetchall()
        qte = _need_total_demandee(its)
        f['qte_sum'] = qte
        total_qte += qte

    counts = {'brouillon': 0, 'soumise': 0, 'validee_responsable': 0, 'approuvee': 0, 'cloturee': 0, 'refusee': 0, 'retournee': 0}
    for f in fiches:
        counts[f['statut']] = counts.get(f['statut'], 0) + 1

    titles = {
        'mes-demandes': 'Mes demandes',
        'en-attente': 'Fiches en attente de validation',
        'historique': 'Historique des fiches de besoins',
    }

    return render_template('staff_space_besoins/list.html',
        page_title=titles[scope],
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        fiches=fiches,
        counts=counts,
        scope=scope,
        statut=statut, service=service, q=q,
        is_dir=is_dir,
        total_qte=total_qte,
        status_labels=NEEDS_STATUS_LABELS,
        status_colors=NEEDS_STATUS_COLORS,
        services=NEEDS_SERVICES,
    )


@staff_space_bp.route('/staff-space/besoins/nouvelle', methods=['GET', 'POST'])
@login_required
def besoins_new():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff_id = _get_staff_id(conn, user, school_id)

    if request.method == 'POST':
        service = request.form.get('service', '').strip()
        periode = request.form.get('periode', '').strip()
        motif = request.form.get('motif', '').strip()
        priorite = request.form.get('priorite', 'Normal').strip()
        date_demande = request.form.get('date_demande', '').strip() or datetime.now().strftime('%Y-%m-%d')

        designations = request.form.getlist('items_designation')
        unites = request.form.getlist('items_unite')
        qtes = request.form.getlist('items_qte')

        lignes = []
        for i, dsn in enumerate(designations):
            dsn = dsn.strip()
            qte = 0
            try:
                qte = int(float(qtes[i] or 0))
            except (ValueError, IndexError):
                qte = 0
            if not dsn and qte <= 0:
                continue
            if qte < 0:
                qte = 0
            if not dsn:
                flash("Chaque ligne de besoin doit avoir une designation.", 'error')
                return redirect(url_for('staff_space.besoins_new'))
            lignes.append({
                'designation': dsn,
                'unite': (unites[i] if i < len(unites) else 'Unite').strip() or 'Unite',
                'qte': qte,
                'stock': _stock_for_designation(conn, school_id, dsn),
            })

        if not service:
            flash("Le service demandeur est obligatoire.", 'error')
            return redirect(url_for('staff_space.besoins_new'))
        if priorite not in NEEDS_PRIORITES:
            priorite = 'Normal'
        if not lignes:
            flash("Ajoutez au moins un article au besoin.", 'error')
            return redirect(url_for('staff_space.besoins_new'))

        if not motif:
            motif = request.form.get('motif', '') or 'Besoin en materiel / consommable'

        annee = _current_annee_scolaire()
        staff_name = user['full_name']
        cur = conn.execute("""
            INSERT INTO needs_requests (school_id, annee_scolaire, date_demande, staff_id, staff_name,
                                        service, periode, motif, priorite, statut)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'brouillon')
        """, (school_id, annee, date_demande, staff_id, staff_name, service, periode, motif, priorite))
        need_id = cur.lastrowid
        numero = _gen_need_numero(conn, school_id, annee)
        conn.execute("UPDATE needs_requests SET numero = ? WHERE id = ?", (numero, need_id))
        for idx, ligne in enumerate(lignes, start=1):
            conn.execute("""
                INSERT INTO needs_items (request_id, ligne, designation, unite, stock_dispo, qte_demandee)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (need_id, idx, ligne['designation'], ligne['unite'], ligne['stock'] if ligne['stock'] is not None else '', ligne['qte']))
        conn.commit()
        flash(f'Fiche de besoin {numero} enregistree en brouillon.', 'success')
        return redirect(url_for('staff_space.besoins_detail', id=need_id))

    member = None
    if staff_id:
        member = conn.execute("SELECT * FROM staff WHERE id = ? AND school_id = ?", (staff_id, school_id)).fetchone()
    return render_template('staff_space_besoins/form.html',
        page_title='Nouvelle fiche de besoin',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        fiche=None, items=[],
        services=NEEDS_SERVICES,
        periodes=NEEDS_PERIODES,
        priorites=NEEDS_PRIORITES,
        unites=NEEDS_UNITES,
        default_service=(member['department'] if member and member['department'] else request.args.get('service', '')),
    )


@staff_space_bp.route('/staff-space/besoins/<int:id>', methods=['GET'])
@login_required
def besoins_detail(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    fiche, items = _load_need(conn, school_id, id)
    if not fiche:
        abort(404)
    is_dir = _is_direction(user)
    can_edit = _can_edit_need(user, fiche)
    step = NEEDS_WORKFLOW.index(fiche['statut']) if fiche['statut'] in NEEDS_WORKFLOW else None
    total_demande = _need_total_demandee(items)
    total_accorde = _need_total_accorde(items)
    return render_template('staff_space_besoins/detail.html',
        page_title=f"Fiche {fiche['numero']}",
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        fiche=fiche, items=items,
        is_dir=is_dir, can_edit=can_edit,
        step=step, workflow=NEEDS_WORKFLOW,
        status_labels=NEEDS_STATUS_LABELS,
        status_colors=NEEDS_STATUS_COLORS,
        total_demande=total_demande,
        total_accorde=total_accorde,
    )


@staff_space_bp.route('/staff-space/besoins/<int:id>/modifier', methods=['GET', 'POST'])
@login_required
def besoins_edit(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    fiche, items = _load_need(conn, school_id, id)
    if not fiche:
        abort(404)
    if fiche['statut'] not in ('brouillon', 'retournee') or not _can_edit_need(user, fiche):
        flash("Cette fiche ne peut plus etre modifiee.", 'error')
        return redirect(url_for('staff_space.besoins_detail', id=id))

    if request.method == 'POST':
        service = request.form.get('service', '').strip()
        periode = request.form.get('periode', '').strip()
        motif = request.form.get('motif', '').strip()
        priorite = request.form.get('priorite', 'Normal').strip()
        date_demande = request.form.get('date_demande', '').strip() or datetime.now().strftime('%Y-%m-%d')
        if priorite not in NEEDS_PRIORITES:
            priorite = 'Normal'

        designations = request.form.getlist('items_designation')
        unites = request.form.getlist('items_unite')
        qtes = request.form.getlist('items_qte')

        lignes = []
        for i, dsn in enumerate(designations):
            dsn = dsn.strip()
            qte = 0
            try:
                qte = int(float(qtes[i] or 0))
            except (ValueError, IndexError):
                qte = 0
            if not dsn and qte <= 0:
                continue
            if qte < 0:
                qte = 0
            if not dsn:
                flash("Chaque ligne de besoin doit avoir une designation.", 'error')
                return redirect(url_for('staff_space.besoins_edit', id=id))
            lignes.append({
                'designation': dsn,
                'unite': (unites[i] if i < len(unites) else 'Unite').strip() or 'Unite',
                'qte': qte,
                'stock': _stock_for_designation(conn, school_id, dsn),
            })

        if not service:
            flash("Le service demandeur est obligatoire.", 'error')
            return redirect(url_for('staff_space.besoins_edit', id=id))
        if not lignes:
            flash("Ajoutez au moins un article au besoin.", 'error')
            return redirect(url_for('staff_space.besoins_edit', id=id))

        conn.execute("""
            UPDATE needs_requests SET service = ?, periode = ?, motif = ?, priorite = ?, date_demande = ?,
                responsable_observation = NULL,
                updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
            WHERE id = ?
        """, (service, periode, motif, priorite, date_demande, id))
        conn.execute("DELETE FROM needs_items WHERE request_id = ?", (id,))
        for idx, ligne in enumerate(lignes, start=1):
            conn.execute("""
                INSERT INTO needs_items (request_id, ligne, designation, unite, stock_dispo, qte_demandee)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (id, idx, ligne['designation'], ligne['unite'], ligne['stock'] if ligne['stock'] is not None else '', ligne['qte']))
        conn.commit()
        flash('Fiche mise a jour.', 'success')
        return redirect(url_for('staff_space.besoins_detail', id=id))

    return render_template('staff_space_besoins/form.html',
        page_title=f"Modifier {fiche['numero']}",
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        fiche=fiche, items=items,
        services=NEEDS_SERVICES,
        periodes=NEEDS_PERIODES,
        priorites=NEEDS_PRIORITES,
        unites=NEEDS_UNITES,
        default_service=fiche['service'],
    )


@staff_space_bp.route('/staff-space/besoins/<int:id>/soumettre', methods=['POST'])
@login_required
def besoins_submit(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    fiche, _ = _load_need(conn, school_id, id)
    if not fiche:
        abort(404)
    if fiche['statut'] not in ('brouillon', 'retournee') or not _can_edit_need(user, fiche):
        flash("Seul le demandeur peut soumettre une fiche en brouillon.", 'error')
        return redirect(url_for('staff_space.besoins_detail', id=id))
    items = conn.execute("SELECT * FROM needs_items WHERE request_id = ?", (id,)).fetchall()
    if not items or not any(i['qte_demandee'] for i in items):
        flash("Ajoutez au moins un article avec une quantite avant de soumettre.", 'error')
        return redirect(url_for('staff_space.besoins_detail', id=id))
    conn.execute("""
        UPDATE needs_requests SET statut = 'soumise', responsable_name = NULL, responsable_date = NULL,
            responsable_observation = NULL,
            updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
        WHERE id = ?
    """, (id,))
    msg = f"Nouvelle fiche de besoin {fiche['numero']} de {user['full_name']} a valider"
    conn.execute("INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
                 ('info', msg, '/staff-space/besoins/en-attente', school_id))
    conn.commit()
    flash(f"Fiche {fiche['numero']} soumise pour validation.", 'success')
    return redirect(url_for('staff_space.besoins_detail', id=id))


@staff_space_bp.route('/staff-space/besoins/<int:id>/responsable', methods=['POST'])
@login_required
def besoins_responsable(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    fiche, items = _load_need(conn, school_id, id)
    if not fiche:
        abort(404)
    if not _is_direction(user):
        flash('Action reservee a la direction.', 'error')
        return redirect(url_for('staff_space.besoins_detail', id=id))
    if fiche['statut'] != 'soumise':
        flash('Cette fiche n\'est pas en attente de validation responsable.', 'error')
        return redirect(url_for('staff_space.besoins_detail', id=id))

    action = request.form.get('action', '').strip()
    observation = request.form.get('observation', '').strip() or None

    if action == 'valider':
        for it in items:
            accorde = 0
            if request.form.get(f'accorde_{it["id"]}') == 'on':
                try:
                    accorde = max(0, int(float(request.form.get(f'qte_accorde_{it["id"]}', '0') or 0)))
                except ValueError:
                    accorde = int(it['qte_demandee'] or 0)
            conn.execute("UPDATE needs_items SET qte_accorde = ?, observation = ? WHERE id = ?",
                         (accorde, (request.form.get(f'item_obs_{it["id"]}', '').strip() or None), it['id']))
        conn.execute("""
            UPDATE needs_requests SET statut = 'validee_responsable',
                responsable_name = ?, responsable_date = strftime('%Y-%m-%d %H:%M:%S', 'now'),
                responsable_observation = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
            WHERE id = ?
        """, (user['full_name'], observation, id))
        conn.commit()
        flash(f"Fiche {fiche['numero']} validee par le responsable, en attente de la direction.", 'success')
    elif action in ('rejeter', 'retourner'):
        refus_motif = request.form.get('refus_motif', '').strip()
        if action == 'rejeter' and not refus_motif:
            flash("Le motif de refus est obligatoire.", 'error')
            return redirect(url_for('staff_space.besoins_detail', id=id))
        new_statut = 'refusee' if action == 'rejeter' else 'retournee'
        conn.execute("""
            UPDATE needs_requests SET statut = ?, responsable_name = ?, responsable_date = strftime('%Y-%m-%d %H:%M:%S', 'now'),
                responsable_observation = ?, refus_motif = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
            WHERE id = ?
        """, (new_statut, user['full_name'], observation or refus_motif or None, refus_motif or None, id))
        conn.commit()
        msg = f"Fiche {fiche['numero']} {('refusee' if new_statut == 'refusee' else 'retournee')} par {user['full_name']}"
        flash(msg.capitalize() + '.', 'success' if new_statut == 'retournee' else 'error')
    else:
        flash('Action inconnue.', 'error')
    return redirect(url_for('staff_space.besoins_detail', id=id))


@staff_space_bp.route('/staff-space/besoins/<int:id>/direction', methods=['POST'])
@login_required
def besoins_direction(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    fiche, _ = _load_need(conn, school_id, id)
    if not fiche:
        abort(404)
    if not _is_direction(user):
        flash('Action reservee a la direction.', 'error')
        return redirect(url_for('staff_space.besoins_detail', id=id))
    if fiche['statut'] != 'validee_responsable':
        flash('Cette fiche n\'est pas en attente de validation direction.', 'error')
        return redirect(url_for('staff_space.besoins_detail', id=id))

    action = request.form.get('action', '').strip()
    observation = request.form.get('observation', '').strip() or None

    if action == 'approuver':
        conn.execute("""
            UPDATE needs_requests SET statut = 'approuvee',
                direction_name = ?, direction_date = strftime('%Y-%m-%d %H:%M:%S', 'now'),
                direction_observation = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
            WHERE id = ?
        """, (user['full_name'], observation, id))
        msg = f"Fiche {fiche['numero']} approuvee par la direction"
        conn.execute("INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
                     ('info', msg, '/stock', school_id))
        conn.commit()
        flash(f"Fiche {fiche['numero']} approuvee par la direction. Traitement stock en cours.", 'success')
    elif action in ('rejeter', 'retourner'):
        refus_motif = request.form.get('refus_motif', '').strip()
        if action == 'rejeter' and not refus_motif:
            flash("Le motif de refus est obligatoire.", 'error')
            return redirect(url_for('staff_space.besoins_detail', id=id))
        new_statut = 'refusee' if action == 'rejeter' else 'retournee'
        conn.execute("""
            UPDATE needs_requests SET statut = ?, direction_name = ?, direction_date = strftime('%Y-%m-%d %H:%M:%S', 'now'),
                direction_observation = ?, refus_motif = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
            WHERE id = ?
        """, (new_statut, user['full_name'], observation or refus_motif or None, refus_motif or None, id))
        conn.commit()
        flash(f"Fiche {fiche['numero']} {('refusee' if new_statut == 'refusee' else 'retournee au demandeur')}.", 'error' if new_statut == 'refusee' else 'success')
    else:
        flash('Action inconnue.', 'error')
    return redirect(url_for('staff_space.besoins_detail', id=id))


@staff_space_bp.route('/staff-space/besoins/<int:id>/cloturer', methods=['POST'])
@login_required
def besoins_cloture(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    fiche, items = _load_need(conn, school_id, id)
    if not fiche:
        abort(404)
    if not _is_direction(user):
        flash('Action reservee a la direction.', 'error')
        return redirect(url_for('staff_space.besoins_detail', id=id))
    if fiche['statut'] != 'approuvee':
        flash('Seule une fiche approuvee peut etre cloturee.', 'error')
        return redirect(url_for('staff_space.besoins_detail', id=id))

    for it in items:
        qte = int(it.get('qte_accorde') or 0)
        if qte <= 0:
            continue
        prod = conn.execute(
            "SELECT * FROM stock_products WHERE school_id = ? AND lower(trim(name)) = ? LIMIT 1",
            (school_id, (it['designation'] or '').strip().lower()),
        ).fetchone()
        if not prod:
            continue
        try:
            conn.execute("""
                INSERT INTO stock_movements (school_id, product_id, movement_type, quantity, reference, notes)
                VALUES (?, ?, 'out', ?, ?, ?)
            """, (school_id, prod['id'], qte, fiche['numero'], f"Fiche de besoins {fiche['numero']} — {it['designation']} (cloture)"))
            conn.execute(
                "UPDATE stock_products SET quantity = MAX(0, quantity - ?) WHERE id = ?",
                (qte, prod['id']),
            )
        except Exception:
            pass

    conn.execute("""
        UPDATE needs_requests SET statut = 'cloturee', updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
        WHERE id = ?
    """, (id,))
    conn.commit()
    flash(f"Fiche {fiche['numero']} cloturee. Le stock a ete mis a jour.", 'success')
    return redirect(url_for('staff_space.besoins_detail', id=id))


@staff_space_bp.route('/staff-space/besoins/<int:id>/imprimer', methods=['GET'])
@login_required
def besoins_print(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    fiche, items = _load_need(conn, school_id, id)
    if not fiche:
        abort(404)
    is_dir = _is_direction(user)
    if user.get('role') == 'staff' and not is_dir and fiche['staff_id'] != user.get('linked_staff_id'):
        abort(404)
    total_demande = _need_total_demandee(items)
    total_accorde = _need_total_accorde(items)
    return render_template('staff_space_besoins/print.html',
        page_title=f"Fiche {fiche['numero']}",
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        fiche=fiche, items=items,
        total_demande=total_demande,
        total_accorde=total_accorde,
        status_labels=NEEDS_STATUS_LABELS,
    )


# ═══════════════════════════════════════════════
# MES BULLETINS DE PAIE (Espace Employe)
# ═══════════════════════════════════════════════

def _bulletins_query(conn, school_id, staff_id):
    return [dict(r) for r in conn.execute(
        """SELECT p.*, s.position, s.department FROM payroll p
           JOIN staff s ON s.id = p.staff_id
           WHERE p.school_id = ? AND p.staff_id = ?
           ORDER BY p.month DESC, p.id DESC""",
        (school_id, staff_id),
    ).fetchall()]


@staff_space_bp.route('/staff-space/bulletins', methods=['GET'])
@login_required
def bulletins():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff_id = _get_staff_id(conn, user, school_id)
    if not staff_id:
        flash('Aucun profil employe lie a votre compte.', 'danger')
        return redirect(url_for('staff_space.index'))

    rows = _bulletins_query(conn, school_id, staff_id)
    years = {}
    total_net = 0
    total_brut = 0
    for b in rows:
        b['month_label'] = _paie_month_label(b['month'])
        b['year'] = (b['month'] or '')[:4]
        years.setdefault(b['year'], []).append(b)
        total_net += _float(b.get('net_salary'))
        total_brut += _float(b.get('base_salary')) + _float(b.get('bonuses'))
    years_sorted = sorted(years.items(), key=lambda kv: kv[0], reverse=True)
    cumul_annee = total_net
    stats = {
        'total': len(rows),
        'paye': sum(1 for b in rows if b.get('status') == 'paid'),
        'en_attente': sum(1 for b in rows if b.get('status') == 'pending'),
        'total_net': total_net,
        'total_brut': total_brut,
        'cumul_annee': cumul_annee,
    }
    return render_template('staff_space_bulletins/list.html',
        years=years_sorted, bulletins=rows, stats=stats,
        paie_status_labels=PAIE_STATUS_LABELS,
        paie_status_colors=PAIE_STATUS_COLORS,
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
    )


@staff_space_bp.route('/staff-space/bulletins/<int:id>', methods=['GET'])
@login_required
def bulletin_detail(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff_id = _get_staff_id(conn, user, school_id)
    if not staff_id:
        abort(404)
    b = _paie_bulletin_get(conn, school_id, id)
    if not b or b['staff_id'] != staff_id:
        abort(404)
    items = _paie_items(conn, school_id, id)
    if any(items.values()):
        out, synth = _paie_synthese(items)
        b['base_salary'] = synth['brut']
        b['bonuses'] = synth['ni_extra']
        b['deductions'] = synth['cot_sal']
        b['net_salary'] = synth['net_a_payer']
        b['impot'] = synth['impot']
        b['net_imposable'] = synth['net_imposable']
        b['total_patronal'] = synth['total_patronal']
    else:
        out = {'remuneration': [], 'cotisations': [], 'non_imposable': []}
        synth = None
    return render_template('staff_space_bulletins/detail.html',
        b=b, sections=out, synth=synth,
        month_label=_paie_month_label(b['month']),
        anciennete=_paie_anciennete(b.get('hire_date')),
        paie_status_labels=PAIE_STATUS_LABELS,
        paie_status_colors=PAIE_STATUS_COLORS,
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
    )


@staff_space_bp.route('/staff-space/bulletins/<int:id>/imprimer', methods=['GET'])
@login_required
def bulletin_print(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff_id = _get_staff_id(conn, user, school_id)
    if not staff_id:
        abort(404)
    b = _paie_bulletin_get(conn, school_id, id)
    if not b or b['staff_id'] != staff_id:
        abort(404)
    items = _paie_items(conn, school_id, id)
    if any(items.values()):
        out, synth = _paie_synthese(items)
        b['base_salary'] = synth['brut']
        b['bonuses'] = synth['ni_extra']
        b['deductions'] = synth['cot_sal']
        b['net_salary'] = synth['net_a_payer']
        b['impot'] = synth['impot']
        b['net_imposable'] = synth['net_imposable']
        b['total_patronal'] = synth['total_patronal']
    else:
        out = {'remuneration': [], 'cotisations': [], 'non_imposable': []}
        synth = None
    return render_template('staff_space_bulletins/print.html',
        b=b, sections=out, synth=synth,
        month_label=_paie_month_label(b['month']),
        anciennete=_paie_anciennete(b.get('hire_date')),
        paie_status_labels=PAIE_STATUS_LABELS,
        paie_status_colors=PAIE_STATUS_COLORS,
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
    )


@staff_space_bp.route('/staff-space/bulletins/<int:id>/pdf', methods=['GET'])
@login_required
def bulletin_pdf(id):
    from io import BytesIO
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    staff_id = _get_staff_id(conn, user, school_id)
    if not staff_id:
        abort(404)
    b = _paie_bulletin_get(conn, school_id, id)
    if not b or b['staff_id'] != staff_id:
        abort(404)
    month_label = _paie_month_label(b['month'])
    items = _paie_items(conn, school_id, id)
    if any(items.values()):
        out, synth = _paie_synthese(items)
    else:
        out = {'remuneration': [], 'cotisations': [], 'non_imposable': []}
        synth = {
            'brut': _float(b.get('base_salary')) + _float(b.get('bonuses')),
            'cot_sal': _float(b.get('deductions')), 'cot_sal_social': _float(b.get('deductions')),
            'cot_pat': 0, 'ni_extra': _float(b.get('bonuses') or 0),
            'impot': _float(b.get('impot') or 0),
            'net_imposable': _float(b.get('gross_salary') or 0),
            'net_a_payer': _float(b.get('net_salary')),
            'total_patronal': _float(b.get('gross_salary') or 0),
        }

    settings = fetch_settings(school_id)

    def money(v):
        return f"{int(round(_float(v))):,}"

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    margin = 18 * mm
    y = h - 18 * mm
    c.setTitle(f"Bulletin de paie - {b['full_name']} - {month_label}")

    def line(yy=-1):
        yy = y if yy < 0 else yy
        c.setStrokeColor(colors.HexColor('#d1d5db'))
        c.line(margin, yy, w - margin, yy)

    def section_title(title, yy):
        c.setFillColor(colors.HexColor('#000000'))
        c.setFont('Helvetica-Bold', 12)
        c.drawString(margin, yy, title)
        c.setStrokeColor(colors.HexColor('#000000'))
        c.line(margin, yy - 3, w - margin, yy - 3)
        return yy - 12

    c.setFont('Helvetica-Bold', 16)
    c.setFillColor(colors.HexColor('#111827'))
    c.drawString(margin, y, settings.get('school_name') or 'Maison Pakken')
    y -= 16
    c.setFont('Helvetica', 9.5)
    c.setFillColor(colors.HexColor('#6b7280'))
    c.drawString(margin, y, "BULLETIN DE PAIE")
    c.setFont('Helvetica-Bold', 12)
    c.setFillColor(colors.HexColor('#111827'))
    c.drawRightString(w - margin, y + 4, month_label)
    y -= 14
    line()
    y -= 14

    c.setFont('Helvetica-Bold', 10)
    c.setFillColor(colors.HexColor('#111827'))
    c.drawString(margin, y, "Renseignements sur l'employe")
    y -= 14
    c.setFont('Helvetica', 9.5)
    c.setFillColor(colors.HexColor('#111827'))
    ri = [
        ('Nom et prenoms', b['full_name']), ('Matricule', b.get('matricule') or '-'),
        ('Poste', b.get('position') or '-'), ("Niveau / Echelon", b.get('niveau') or '-'),
        ('Coefficient', str(b.get('coefficient') or '-')), ('Indice', str(b.get('indice') or '-')),
        ('Categorie', b.get('categorie') or '-'), ('Horaire', b.get('horaire') or '-'),
        ('Convention', b.get('convention_collective') or '-'), ('N° CNPS', b.get('social_security') or '-'),
        ('Date entrec e', b.get('hire_date') or '-'),
        ('Anciennete', f"{anciennete['years']} an(s) {anciennete['months']} mois(s)" if (anciennete := _paie_anciennete(b.get('hire_date'))) else '-'),
        ('Mode de paiement', b.get('mode_paiement') or '-'),
        ('Statut', PAIE_STATUS_LABELS.get(b.get('status'), b.get('status') or '-')),
    ]
    left_items = ri[:7]
    right_items = ri[7:]
    c.setFont('Helvetica', 9)
    c.setFillColor(colors.HexColor('#6b7280'))
    for i, (k, v) in enumerate(left_items):
        c.drawString(margin, y - i * 12, k)
    c.setFillColor(colors.HexColor('#111827'))
    c.setFont('Helvetica-Bold', 9)
    for i, (k, v) in enumerate(left_items):
        c.drawString(margin + 70, y - i * 12, str(v))
    c.setFillColor(colors.HexColor('#6b7280'))
    c.setFont('Helvetica', 9)
    for i, (k, v) in enumerate(right_items):
        c.drawString(w / 2, y - i * 12, k)
    c.setFillColor(colors.HexColor('#111827'))
    c.setFont('Helvetica-Bold', 9)
    for i, (k, v) in enumerate(right_items):
        c.drawString(w / 2 + 100, y - i * 12, str(v))
    y -= max(len(left_items), len(right_items)) * 12 + 6
    line()
    y -= 12

    rows_data = []
    c.setFont('Helvetica-Bold', 7.5)
    headers_rem = ['N°', 'Designation', 'Base', 'Taux %', 'Gain']
    widths_rem = [20, w - margin * 2 - 150, 50, 50, 80]
    col_rem = []
    xx = margin
    for i, hh in enumerate(headers_rem):
        col_rem.append((xx, hh))
        xx += widths_rem[i]
    y = section_title("REMUNERATION", y)
    for (xx, hh), wd in zip(col_rem, widths_rem):
        c.drawString(xx, y, hh)
    c.setStrokeColor(colors.HexColor('#9ca3af'))
    c.line(margin, y - 3, w - margin, y - 3)
    y -= 10
    c.setFont('Helvetica', 8.5)
    c.setFillColor(colors.HexColor('#111827'))
    for it in out['remuneration']:
        vals = [str(it.get('numero') or ''), it['designation'], money(it.get('base') or 0), str(int(_float(it.get('taux')))), money(it.get('gain') or 0)]
        for (xx, hh), vv in zip(col_rem, vals):
            c.drawString(xx, y, vv)
        y -= 10
    c.setStrokeColor(colors.HexColor('#d1d5db'))
    c.line(margin, y + 2, w - margin, y + 2)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(w - margin - 130, y, "Total brut")
    c.drawRightString(w - margin, y, money(synth['brut']))
    y -= 16

    c.setFont('Helvetica-Bold', 7.5)
    headers_cot = ['Code', 'Designation', 'Base', 'Tx sal %', 'Retenue', 'Tx pat %', 'Part patronale']
    widths_cot = [70, 150, 55, 50, 70, 50, 70]
    col_cot = []
    xx = margin
    for i, hh in enumerate(headers_cot):
        col_cot.append((xx, hh))
        xx += widths_cot[i]
    y = section_title("COTISATIONS & RETENUES", y)
    for (xx, hh), wd in zip(col_cot, widths_cot):
        c.drawString(xx, y, hh)
    c.setStrokeColor(colors.HexColor('#9ca3af'))
    c.line(margin, y - 3, w - margin, y - 3)
    y -= 10
    c.setFont('Helvetica', 8.5)
    c.setFillColor(colors.HexColor('#111827'))
    for it in out['cotisations']:
        vals = [str(it.get('code') or ''), it['designation'], money(it.get('base') or 0),
                str(int(_float(it.get('taux')))), money(it.get('retenue') or 0),
                str(int(_float(it.get('taux_pat') or it.get('taux') or 0))), money(it.get('charge_patronale') or 0)]
        for (xx, hh), vv in zip(col_cot, vals):
            c.drawString(xx, y, vv)
        y -= 10
    c.setStrokeColor(colors.HexColor('#d1d5db'))
    c.line(margin, y + 2, w - margin, y + 2)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(margin, y, "Total retenues salariales")
    c.drawRightString(margin + 360, y, money(synth['cot_sal']))
    c.drawString(w / 2 + 100, y, "Total part patronale")
    c.drawRightString(w - margin, y, money(synth['cot_pat']))
    y -= 16

    c.setFont('Helvetica-Bold', 7.5)
    headers_ni = ['Designation', 'Montant']
    widths_ni = [w - margin * 2 - 90, 90]
    col_ni = []
    xx = margin
    for i, hh in enumerate(headers_ni):
        col_ni.append((xx, hh))
        xx += widths_ni[i]
    y = section_title("ELEMENTS NON IMPOSABLES", y)
    for (xx, hh), wd in zip(col_ni, widths_ni):
        c.drawString(xx, y, hh)
    c.setStrokeColor(colors.HexColor('#9ca3af'))
    c.line(margin, y - 3, w - margin, y - 3)
    y -= 10
    c.setFont('Helvetica', 8.5)
    c.setFillColor(colors.HexColor('#111827'))
    for it in out['non_imposable']:
        c.drawString(margin, y, it['designation'])
        c.drawRightString(w - margin, y, money(it.get('gain') or 0))
        y -= 10
    if not out['non_imposable']:
        c.setFillColor(colors.HexColor('#9ca3af'))
        c.drawString(margin, y, 'Aucun element non imposable')
        y -= 10
    c.setStrokeColor(colors.HexColor('#d1d5db'))
    c.line(margin, y + 2, w - margin, y + 2)
    y -= 6

    y = max(y, 40 * mm)
    c.setFillColor(colors.HexColor('#111827'))
    c.setFont('Helvetica-Bold', 9.5)
    c.drawString(margin, y, "Cumul")
    c.drawString(margin + 120, y, "Salaire brut")
    c.drawRightString(w - margin - 170, y, money(synth['brut']))
    c.drawString(margin + 120, y + 12, "Elements non imposables")
    c.drawRightString(w - margin - 170, y + 12, money(synth['ni_extra']))
    c.drawString(margin + 120, y + 24, "Cotisations salariales")
    c.drawRightString(w - margin - 170, y + 24, "- " + money(synth['cot_sal']))
    c.drawString(margin + 120, y + 36, "Impot sur le salaire")
    c.drawRightString(w - margin - 170, y + 36, "- " + money(synth['impot']))
    c.drawString(margin + 120, y + 48, "Cotisations patronales")
    c.drawRightString(w - margin - 170, y + 48, money(synth['cot_pat']))

    box_y = y - 78
    c.setFillColor(colors.HexColor('#16a34a'))
    c.rect(margin, box_y, w - margin * 2, 28, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont('Helvetica-Bold', 14)
    c.drawString(margin + 14, box_y + 8, f"NET A PAYER")
    c.drawRightString(w - margin - 14, box_y + 8, f"{money(synth['net_a_payer'])} FCFA")
    box_y -= 14
    c.setFillColor(colors.HexColor('#111827'))
    c.setFont('Helvetica', 8.5)
    c.drawString(margin, box_y, f"Net imposable : {money(synth['net_imposable'])} FCFA")
    c.drawRightString(w - margin, box_y, f"Total patronal : {money(synth['total_patronal'])} FCFA")

    if b.get('commentaire') or b.get('notes'):
        box_y -= 22
        c.setFont('Helvetica-Oblique', 8.5)
        c.setFillColor(colors.HexColor('#6b7280'))
        c.drawString(margin, box_y, "Commentaire : " + (b.get('commentaire') or b.get('notes') or ''))

    c.setFont('Helvetica', 7.5)
    c.setFillColor(colors.HexColor('#9ca3af'))
    c.drawString(margin, 14 * mm, f"Document genere le {datetime.now().strftime('%d/%m/%Y %H:%M')} — gestion scolaire")
    c.drawRightString(w - margin, 14 * mm, f"Bulletin de paie — {month_label}")

    c.save()
    buf.seek(0)
    safe_name = "".join(ch for ch in f"{b['full_name']} {month_label}" if ch.isalnum() or ch in ' -_') or f"bulletin_{id}"
    return send_file(buf, mimetype='application/pdf', as_attachment=True,
                     download_name=f"Bulletin_Paie_{safe_name}.pdf")

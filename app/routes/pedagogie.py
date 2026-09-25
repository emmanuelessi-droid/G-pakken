import os
import secrets
import time
from flask import Blueprint, render_template, session, request, redirect, url_for, flash, send_from_directory
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import notify_deletion
import config

pedagogie_bp = Blueprint('pedagogie', __name__, url_prefix='/pedagogie')

LEVELS = ['Creche', 'Garderie', 'Petite Section', 'Moyenne Section', 'Grande Section', 'CP1']
SUBJECTS = ['Francais', 'Mathematiques', 'Anglais', 'Informatique', 'Decouverte du monde', 'Sciences', 'Musique', 'Arts plastiques', 'Sport']

IDE_DOMAINS = [
    ("Langage", ["S'exprime clairement", "Reconnait les lettres", "Raconte une histoire"]),
    ("Motricite", ["Tient correctement un crayon", "Decoupe avec precision", "Coordonne ses mouvements"]),
    ("Vie sociale", ["Respecte les consignes", "Travaille en groupe", "Partage avec les autres"]),
    ("Creativite", ["Imagine et invente", "Exprime ses idees", "Realise une creation"]),
    ("Autonomie", ["S'habille seul", "Range ses affaires", "Attend son tour"]),
    ("Numerique", ["Utilise un ordinateur", "Explore les applications", "Resout un petit exercice"]),
    ("Anglais", ["Comprend des mots simples", "Prononce des mots", "Chante en anglais"]),
]

NIVEAU_LABELS = {'acquis': 'Acquis', 'en_cours': 'En cours d acquisition', 'a_renforcer': 'A renforcer'}
NIVEAU_SCORES = {'acquis': 100, 'en_cours': 60, 'a_renforcer': 30}
NIVEAU_BADGES = {'acquis': 'badge-success', 'en_cours': 'badge-warning', 'a_renforcer': 'badge-danger'}

ACTIVITE_LABELS = {
    'lecture': 'Lecture', 'anglais': 'Anglais', 'informatique': 'Informatique',
    'musique': 'Musique', 'arts_plastiques': 'Arts plastiques', 'sport': 'Sport',
    'sciences': 'Sciences', 'autre': 'Autre',
}

PORTFOLIO_LABELS = {'photo': 'Photo', 'travail': 'Travail', 'dessin': 'Dessin', 'video': 'Video', 'attestation': 'Attestation', 'evaluation': 'Evaluation'}

PERIODES = ['Periode 1', 'Periode 2', 'Periode 3']
TRIMESTRES = ['Trimestre 1', 'Trimestre 2', 'Trimestre 3']

CAHIER_LEVELS = ['Creche', 'Garderie', 'Petite Section', 'Moyenne Section', 'Grande Section', 'CP1', 'CP2', 'CE1', 'CE2', 'CM1', 'CM2']
CAHIER_SUBJECTS = ['Francais', 'Mathematiques', 'Anglais', 'Informatique', 'Histoire-Geographie', 'Decouverte du monde', 'Sciences', 'Musique', 'Arts plastiques', 'Sport']
CAHIER_DOMAINS_CRECHE = ['Motricite', 'Langage', 'Eveil sensoriel', 'Socialisation', 'Autonomie', 'Activite artistique']
CAHIER_DOMAINS_PRECO = ['Langage et communication', 'Motricite', 'Eveil', 'Activites artistiques', 'Vie pratique', 'Socialisation', 'Comptines et chants', 'Numerique']
CAHIER_EVAL_LABELS = {'atteint': 'Objectif atteint', 'partiel': 'Partiellement atteint', 'non_atteint': 'Non atteint'}
CAHIER_EVAL_ICONS = {'atteint': '🟢', 'partiel': '🟡', 'non_atteint': '🔴'}
CAHIER_STATUS_LABELS = {'brouillon': 'Brouillon', 'soumis': 'A verifier', 'valide': 'Valide'}
CAHIER_STATUS_BADGES = {'brouillon': 'badge-secondary', 'soumis': 'badge-warning', 'valide': 'badge-success'}

def _cahier_category(level):
    if level in ('Creche', 'Garderie'):
        return 'creche'
    if level in ('Petite Section', 'Moyenne Section', 'Grande Section'):
        return 'preco'
    return 'primaire'


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _compute_duration(time_start, time_end):
    try:
        h1, m1 = map(int, time_start.split(':'))
        h2, m2 = map(int, time_end.split(':'))
        return max((h2 * 60 + m2) - (h1 * 60 + m1), 0)
    except (ValueError, AttributeError):
        return None


def _save_cahier_attachment(fileobj):
    if not fileobj or not getattr(fileobj, 'filename', ''):
        return None, None
    from app.helpers import validate_upload_file
    ok, err = validate_upload_file(fileobj)
    if not ok:
        flash(err, 'error')
        return None, None
    ext = os.path.splitext(fileobj.filename)[1].lower()
    folder = config.UPLOADS_DIR / 'cahier_textes'
    os.makedirs(folder, exist_ok=True)
    name = 'cahier_{}_{}_{}{}'.format(session['user']['school_id'], int(time.time()), secrets.token_hex(4), ext)
    fileobj.save(os.path.join(str(folder), name))
    return name, fileobj.filename


def _common(page_title="Pedagogie"):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    return dict(
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title=page_title,
        levels=LEVELS, subjects=SUBJECTS,
        ide_domains=IDE_DOMAINS,
        niveau_labels=NIVEAU_LABELS, niveau_badges=NIVEAU_BADGES,
        activite_labels=ACTIVITE_LABELS,
        portfolio_labels=PORTFOLIO_LABELS,
        item_labels=PORTFOLIO_LABELS,
        domains=IDE_DOMAINS,
        periodes=PERIODES, trimestres=TRIMESTRES,
    )


def _compute_ide(conn, student_id, school_id):
    rows = conn.execute(
        "SELECT domain, skill, niveau FROM pg_eval_competences WHERE school_id=? AND student_id=?",
        (school_id, student_id),
    ).fetchall()
    domain_scores = {}
    domain_details = {}
    for d in IDE_DOMAINS:
        domain_details[d[0]] = {s: None for s in d[1]}
    for r in rows:
        if r['domain'] in domain_details and r['skill'] in domain_details[r['domain']]:
            domain_details[r['domain']][r['skill']] = NIVEAU_SCORES.get(r['niveau'], 60)
    for domain, skills in domain_details.items():
        vals = [v for v in skills.values() if v is not None]
        if vals:
            domain_scores[domain] = round(sum(vals) / len(vals))
    if domain_scores:
        global_ide = round(sum(domain_scores.values()) / len(domain_scores))
    else:
        global_ide = None
    if global_ide is None:
        label = 'Non evalue'
    elif global_ide >= 75:
        label = 'Acquis'
    elif global_ide >= 50:
        label = 'En cours d acquisition'
    else:
        label = 'A renforcer'
    return {
        'domains': domain_scores,
        'details': domain_details,
        'global': global_ide,
        'label': label,
    }


def _save_photos(files, folder, prefix):
    upload_dir = config.UPLOADS_DIR / folder
    os.makedirs(upload_dir, exist_ok=True)
    saved = []
    for f in files:
        if f and f.filename:
            ext = os.path.splitext(f.filename)[1].lower()
            if ext in config.ALLOWED_IMAGE_EXTENSIONS or ext in config.ALLOWED_VIDEO_EXTENSIONS:
                filename = secure_filename(f"{prefix}_{int(time.time())}_{len(saved)}{ext}")
                f.save(os.path.join(upload_dir, filename))
                saved.append(f'/static/uploads/{folder}/' + filename)
    return '\n'.join(saved) if saved else None


# ═══════════════════════════════════════════════
# 1. PROGRAMMES SCOLAIRES
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/programmes')
@login_required
@permission_required('pedagogy.view')
def programmes():
    conn = get_db()
    school_id = session['user']['school_id']
    level = request.args.get('level', '')
    query = "SELECT * FROM pg_programmes WHERE school_id=? "
    params = [school_id]
    if level:
        query += "AND level=? "
        params.append(level)
    query += "ORDER BY level, subject, periode"
    items = conn.execute(query, params).fetchall()
    count = conn.execute("SELECT COUNT(*) FROM pg_programmes WHERE school_id=?", (school_id,)).fetchone()[0]
    subjects_done = conn.execute("SELECT COUNT(DISTINCT subject) FROM pg_programmes WHERE school_id=?", (school_id,)).fetchone()[0]
    return render_template('pedagogie/programmes.html',
        items=[dict(i) for i in items], count=count, subjects_done=subjects_done,
        level_filter=level, **_common("Programmes scolaires"))

@pedagogie_bp.route('/programmes/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_programme():
    conn = get_db()
    school_id = session['user']['school_id']
    if request.method == 'POST':
        level = request.form.get('level', '').strip()
        subject = request.form.get('subject', '').strip()
        periode = request.form.get('periode', '').strip()
        objectifs = request.form.get('objectifs', '').strip()
        notions = request.form.get('notions', '').strip()
        activites = request.form.get('activites', '').strip()
        competences = request.form.get('competences', '').strip()
        if not level or not subject:
            flash('Niveau et matiere sont obligatoires.', 'error')
            return redirect(url_for('pedagogie.add_programme'))
        conn.execute(
            "INSERT INTO pg_programmes(school_id, level, subject, periode, objectifs, notions, activites, competences) VALUES (?,?,?,?,?,?,?,?)",
            (school_id, level, subject, periode or None, objectifs or None, notions or None, activites or None, competences or None),
        )
        conn.commit()
        flash('Programme enregistre.', 'success')
        return redirect(url_for('pedagogie.programmes'))
    return render_template('pedagogie/programme_form.html', item=None, **_common("Nouveau programme"))

@pedagogie_bp.route('/programmes/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_programme(id):
    conn = get_db()
    school_id = session['user']['school_id']
    item = conn.execute("SELECT * FROM pg_programmes WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Programme introuvable.', 'error')
        return redirect(url_for('pedagogie.programmes'))
    if request.method == 'POST':
        level = request.form.get('level', '').strip()
        subject = request.form.get('subject', '').strip()
        periode = request.form.get('periode', '').strip()
        objectifs = request.form.get('objectifs', '').strip()
        notions = request.form.get('notions', '').strip()
        activites = request.form.get('activites', '').strip()
        competences = request.form.get('competences', '').strip()
        if not level or not subject:
            flash('Niveau et matiere sont obligatoires.', 'error')
            return redirect(url_for('pedagogie.edit_programme', id=id))
        conn.execute(
            "UPDATE pg_programmes SET level=?, subject=?, periode=?, objectifs=?, notions=?, activites=?, competences=? WHERE id=?",
            (level, subject, periode or None, objectifs or None, notions or None, activites or None, competences or None, id),
        )
        conn.commit()
        flash('Programme mis a jour.', 'success')
        return redirect(url_for('pedagogie.programmes'))
    return render_template('pedagogie/programme_form.html', item=dict(item), **_common("Modifier le programme"))

@pedagogie_bp.route('/programmes/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_programme(id):
    conn = get_db()
    conn.execute("DELETE FROM pg_programmes WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "un programme scolaire", url_for('pedagogie.programmes'), session['user']['school_id'])
    conn.commit()
    flash('Programme supprime.', 'success')
    return redirect(url_for('pedagogie.programmes'))


# ═══════════════════════════════════════════════
# 2. PROGRESSION PEDAGOGIQUE
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/progression')
@login_required
@permission_required('pedagogy.view')
def progression():
    conn = get_db()
    school_id = session['user']['school_id']
    level = request.args.get('level', '')
    rows = conn.execute(
        "SELECT * FROM pg_progression WHERE school_id=? ORDER BY level, subject",
        (school_id,),
    ).fetchall()
    avg_total = 0
    if rows:
        avg_total = round(sum(r['progression'] for r in rows) / len(rows))
    by_level = {}
    for r in rows:
        by_level.setdefault(r['level'], []).append(dict(r))
    return render_template('pedagogie/progression.html',
        rows=[dict(r) for r in rows], by_level=by_level, avg_total=avg_total,
        level_filter=level, **_common("Progression pedagogique"))

@pedagogie_bp.route('/progression/update', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def update_progression():
    conn = get_db()
    school_id = session['user']['school_id']
    level = request.form.get('level', '').strip()
    subject = request.form.get('subject', '').strip()
    value = request.form.get('value', '0').strip()
    try:
        value = min(100, max(0, int(value)))
    except ValueError:
        value = 0
    if not level or not subject:
        flash('Niveau et matiere obligatoires.', 'error')
        return redirect(url_for('pedagogie.progression'))
    exists = conn.execute(
        "SELECT id FROM pg_progression WHERE school_id=? AND level=? AND subject=?",
        (school_id, level, subject),
    ).fetchone()
    if exists:
        conn.execute(
            "UPDATE pg_progression SET progression=?, updated_at=strftime('%Y-%m-%d %H:%M:%S','now') WHERE id=?",
            (value, exists['id']),
        )
    else:
        conn.execute(
            "INSERT INTO pg_progression(school_id, level, subject, progression) VALUES (?,?,?,?)",
            (school_id, level, subject, value),
        )
    conn.commit()
    flash(f'Progression {subject} ({level}) mise a jour.', 'success')
    return redirect(url_for('pedagogie.progression', level=level))


# ═══════════════════════════════════════════════
# 3. CAHIER DE TEXTES NUMERIQUE
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/cahier-textes')
@login_required
@permission_required('pedagogy.view')
def cahier_textes():
    conn = get_db()
    school_id = session['user']['school_id']
    f_level = request.args.get('level', '')
    f_teacher = request.args.get('teacher', '')
    f_subject = request.args.get('subject', '')
    f_status = request.args.get('status', '')
    f_from = request.args.get('date_from', '')
    f_to = request.args.get('date_to', '')
    where = ['school_id=?']
    params = [school_id]
    if f_level:
        where.append('level=?')
        params.append(f_level)
    if f_teacher:
        where.append('teacher_name=?')
        params.append(f_teacher)
    if f_subject:
        where.append('subject=?')
        params.append(f_subject)
    if f_status:
        where.append('status=?')
        params.append(f_status)
    if f_from:
        where.append('date_seance>=?')
        params.append(f_from)
    if f_to:
        where.append('date_seance<=?')
        params.append(f_to)
    items = conn.execute(
        "SELECT * FROM pg_cahier_textes WHERE " + " AND ".join(where) + " ORDER BY date_seance DESC, id DESC",
        params,
    ).fetchall()
    teachers = [r[0] for r in conn.execute(
        "SELECT DISTINCT teacher_name FROM pg_cahier_textes WHERE school_id=? AND teacher_name IS NOT NULL AND teacher_name!='' ORDER BY teacher_name",
        (school_id,),
    ).fetchall()]
    subjects_used = [r[0] for r in conn.execute(
        "SELECT DISTINCT subject FROM pg_cahier_textes WHERE school_id=? AND subject IS NOT NULL AND subject!='' ORDER BY subject",
        (school_id,),
    ).fetchall()]
    stats = conn.execute(
        "SELECT status, evaluation, COUNT(*) AS n FROM pg_cahier_textes WHERE school_id=? GROUP BY status, evaluation",
        (school_id,),
    ).fetchall()
    total = sum(r['n'] for r in stats)
    soumis = sum(r['n'] for r in stats if r['status'] == 'soumis')
    brouillons = sum(r['n'] for r in stats if r['status'] == 'brouillon')
    valides = sum(r['n'] for r in stats if r['status'] == 'valide')
    atteint = sum(r['n'] for r in stats if r['evaluation'] == 'atteint')
    eval_done = sum(r['n'] for r in stats if r['evaluation'])
    taux = round(atteint * 100 / eval_done) if eval_done else 0
    suivis = conn.execute(
        "SELECT COALESCE(SUM(present_count),0) AS presents, COALESCE(SUM(success_count),0) AS success, COALESCE(SUM(followup_count),0) AS followup FROM pg_cahier_textes WHERE school_id=?",
        (school_id,),
    ).fetchone()
    return render_template('pedagogie/cahier_textes.html',
        items=[dict(i) for i in items], total=total, soumis=soumis, brouillons=brouillons,
        valides=valides, atteint=atteint, eval_done=eval_done, taux=taux, suivis=dict(suivis),
        teachers=teachers, subjects_used=subjects_used,
        f_level=f_level, f_teacher=f_teacher, f_subject=f_subject, f_status=f_status, f_from=f_from, f_to=f_to,
        cahier_levels=CAHIER_LEVELS, eval_labels=CAHIER_EVAL_LABELS, eval_icons=CAHIER_EVAL_ICONS,
        status_labels=CAHIER_STATUS_LABELS, status_badges=CAHIER_STATUS_BADGES,
        **_common("Cahier de textes"))

@pedagogie_bp.route('/cahier-textes/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_cahier_texte():
    conn = get_db()
    school_id = session['user']['school_id']
    if request.method == 'POST':
        data = request.form
        level = data.get('level', '').strip()
        date_seance = data.get('date_seance', '').strip()
        subject = data.get('subject', '').strip()
        if not level or not date_seance or not subject:
            flash('Classe, date et matiere/domaine sont obligatoires.', 'error')
            return redirect(url_for('pedagogie.add_cahier_texte'))
        status = 'soumis' if data.get('action') == 'soumis' else 'brouillon'
        attachment_path, attachment_original = _save_cahier_attachment(request.files.get('attachment'))
        conn.execute(
            """INSERT INTO pg_cahier_textes
               (school_id, level, date_seance, subject, teacher_name, time_start, time_end, duration,
                lecon, objective, competence, activites, supports,
                evaluation, present_count, success_count, followup_count,
                devoirs, homework_due, observations, attachment_path, attachment_original, status)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (school_id, level, date_seance, subject, session['user']['full_name'],
             data.get('time_start', '') or None, data.get('time_end', '') or None,
             _compute_duration(data.get('time_start', ''), data.get('time_end', '')),
             data.get('lecon', '') or None, data.get('objective', '') or None,
             data.get('competence', '') or None, data.get('activites', '') or None,
             data.get('supports', '') or None,
             data.get('evaluation', '') or None,
             _int_or_none(data.get('present_count')), _int_or_none(data.get('success_count')),
             _int_or_none(data.get('followup_count')),
             data.get('devoirs', '') or None, data.get('homework_due', '') or None,
             data.get('observations', '') or None, attachment_path, attachment_original, status),
        )
        conn.commit()
        flash('Seance enregistree comme brouillon.' if status == 'brouillon' else 'Seance soumise a la direction.', 'success')
        return redirect(url_for('pedagogie.cahier_textes'))
    return render_template('pedagogie/cahier_texte_form.html', item=None,
        today=time.strftime('%Y-%m-%d'), cat='primaire',
        cahier_levels=CAHIER_LEVELS, cahier_subjects=CAHIER_SUBJECTS,
        creche_domains=CAHIER_DOMAINS_CRECHE, preco_domains=CAHIER_DOMAINS_PRECO,
        eval_labels=CAHIER_EVAL_LABELS, eval_icons=CAHIER_EVAL_ICONS,
        **_common("Ajouter une seance"))

@pedagogie_bp.route('/cahier-textes/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_cahier_texte(id):
    conn = get_db()
    school_id = session['user']['school_id']
    item = conn.execute("SELECT * FROM pg_cahier_textes WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Seance introuvable.', 'error')
        return redirect(url_for('pedagogie.cahier_textes'))
    if request.method == 'POST':
        data = request.form
        level = data.get('level', '').strip()
        date_seance = data.get('date_seance', '').strip()
        subject = data.get('subject', '').strip()
        if not level or not date_seance or not subject:
            flash('Classe, date et matiere/domaine sont obligatoires.', 'error')
            return redirect(url_for('pedagogie.edit_cahier_texte', id=id))
        status = 'soumis' if data.get('action') == 'soumis' else data.get('status', 'brouillon')
        attachment_path, attachment_original = _save_cahier_attachment(request.files.get('attachment'))
        if data.get('remove_attachment') == '1' and item['attachment_path']:
            old = os.path.join(str(config.UPLOADS_DIR / 'cahier_textes'), item['attachment_path'])
            if os.path.exists(old):
                os.remove(old)
            attachment_path, attachment_original = None, None
        if not attachment_path:
            attachment_path, attachment_original = item['attachment_path'], item['attachment_original']
        conn.execute(
            """UPDATE pg_cahier_textes SET
               level=?, date_seance=?, subject=?, time_start=?, time_end=?, duration=?,
               lecon=?, objective=?, competence=?, activites=?, supports=?,
               evaluation=?, present_count=?, success_count=?, followup_count=?,
               devoirs=?, homework_due=?, observations=?, attachment_path=?, attachment_original=?, status=?
               WHERE id=?""",
            (level, date_seance, subject,
             data.get('time_start', '') or None, data.get('time_end', '') or None,
             _compute_duration(data.get('time_start', ''), data.get('time_end', '')),
             data.get('lecon', '') or None, data.get('objective', '') or None,
             data.get('competence', '') or None, data.get('activites', '') or None,
             data.get('supports', '') or None,
             data.get('evaluation', '') or None,
             _int_or_none(data.get('present_count')), _int_or_none(data.get('success_count')),
             _int_or_none(data.get('followup_count')),
             data.get('devoirs', '') or None, data.get('homework_due', '') or None,
             data.get('observations', '') or None, attachment_path, attachment_original, status, id),
        )
        conn.commit()
        flash('Seance mise a jour.', 'success')
        return redirect(url_for('pedagogie.cahier_textes'))
    return render_template('pedagogie/cahier_texte_form.html', item=dict(item),
        today=time.strftime('%Y-%m-%d'), cat=_cahier_category(item['level']),
        cahier_levels=CAHIER_LEVELS, cahier_subjects=CAHIER_SUBJECTS,
        creche_domains=CAHIER_DOMAINS_CRECHE, preco_domains=CAHIER_DOMAINS_PRECO,
        eval_labels=CAHIER_EVAL_LABELS, eval_icons=CAHIER_EVAL_ICONS,
        **_common("Modifier la seance"))

@pedagogie_bp.route('/cahier-textes/<int:id>')
@login_required
@permission_required('pedagogy.view')
def detail_cahier_texte(id):
    conn = get_db()
    item = conn.execute("SELECT * FROM pg_cahier_textes WHERE id=? AND school_id=?", (id, session['user']['school_id'])).fetchone()
    if not item:
        flash('Seance introuvable.', 'error')
        return redirect(url_for('pedagogie.cahier_textes'))
    return render_template('pedagogie/cahier_texte_detail.html', item=dict(item),
        cat=_cahier_category(item['level']),
        eval_labels=CAHIER_EVAL_LABELS, eval_icons=CAHIER_EVAL_ICONS,
        status_labels=CAHIER_STATUS_LABELS, status_badges=CAHIER_STATUS_BADGES,
        **_common("Detail de la seance"))

@pedagogie_bp.route('/cahier-textes/<int:id>/attachment')
@login_required
@permission_required('pedagogy.view')
def download_cahier_attachment(id):
    conn = get_db()
    row = conn.execute(
        "SELECT attachment_path, attachment_original FROM pg_cahier_textes WHERE id=? AND school_id=?",
        (id, session['user']['school_id']),
    ).fetchone()
    if not row or not row['attachment_path']:
        flash('Aucune piece jointe.', 'error')
        return redirect(url_for('pedagogie.cahier_textes'))
    return send_from_directory(str(config.UPLOADS_DIR / 'cahier_textes'), row['attachment_path'],
        as_attachment=True, download_name=row['attachment_original'] or row['attachment_path'])

@pedagogie_bp.route('/cahier-textes/valider/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def valider_cahier_texte(id):
    conn = get_db()
    conn.execute("UPDATE pg_cahier_textes SET status='valide' WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    conn.commit()
    flash('Seance validee.', 'success')
    return redirect(url_for('pedagogie.cahier_textes'))

@pedagogie_bp.route('/cahier-textes/rejeter/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def rejeter_cahier_texte(id):
    conn = get_db()
    conn.execute("UPDATE pg_cahier_textes SET status='brouillon' WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    conn.commit()
    flash('Seance retournee en brouillon pour reprise.', 'error')
    return redirect(url_for('pedagogie.cahier_textes'))

@pedagogie_bp.route('/cahier-textes/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_cahier_texte(id):
    conn = get_db()
    row = conn.execute("SELECT attachment_path FROM pg_cahier_textes WHERE id=? AND school_id=?", (id, session['user']['school_id'])).fetchone()
    if row and row['attachment_path']:
        old = os.path.join(str(config.UPLOADS_DIR / 'cahier_textes'), row['attachment_path'])
        if os.path.exists(old):
            os.remove(old)
    conn.execute("DELETE FROM pg_cahier_textes WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "une seance du cahier de textes", url_for('pedagogie.cahier_textes'), session['user']['school_id'])
    conn.commit()
    flash('Seance supprimee.', 'success')
    return redirect(url_for('pedagogie.cahier_textes'))


# ═══════════════════════════════════════════════
# 4. EVALUATION PAR COMPETENCES
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/competences')
@login_required
@permission_required('pedagogy.view')
def competences():
    conn = get_db()
    school_id = session['user']['school_id']
    student_id = request.args.get('student_id', '')
    if student_id:
        evals = conn.execute(
            "SELECT * FROM pg_eval_competences WHERE school_id=? AND student_id=? ORDER BY eval_date DESC, id DESC",
            (school_id, student_id),
        ).fetchall()
    else:
        evals = conn.execute(
            "SELECT e.*, s.full_name as student_name, s.class_name FROM pg_eval_competences e LEFT JOIN students s ON e.student_id=s.id WHERE e.school_id=? ORDER BY e.eval_date DESC, e.id DESC LIMIT 200",
            (school_id,),
        ).fetchall()
    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('pedagogie/competences.html',
        evals=[dict(e) for e in evals], students=[dict(s) for s in students],
        student_filter=student_id, **_common("Evaluation par competences"))

@pedagogie_bp.route('/competences/evaluer', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def evaluer_competences():
    conn = get_db()
    school_id = session['user']['school_id']
    if request.method == 'POST':
        student_id = request.form.get('student_id', '').strip()
        domain = request.form.get('domain', '').strip()
        eval_date = request.form.get('eval_date', '').strip()
        if not student_id or not domain or not eval_date:
            flash('Eleve, domaine et date sont obligatoires.', 'error')
            return redirect(url_for('pedagogie.evaluer_competences'))
        conn.execute(
            "DELETE FROM pg_eval_competences WHERE school_id=? AND student_id=? AND domain=? AND eval_date=?",
            (school_id, student_id, domain, eval_date),
        )
        skills = next((d[1] for d in IDE_DOMAINS if d[0] == domain), [])
        inserted = 0
        for skill in skills:
            niveau = request.form.get(f'skill_{skill}', '').strip()
            if niveau in NIVEAU_SCORES:
                conn.execute(
                    "INSERT INTO pg_eval_competences(school_id, student_id, domain, skill, niveau, eval_date, teacher_name) VALUES (?,?,?,?,?,?,?)",
                    (school_id, student_id, domain, skill, niveau, eval_date, session['user']['full_name']),
                )
                inserted += 1
        conn.commit()
        flash(f'Evaluation {domain} enregistree ({inserted} competences).', 'success')
        return redirect(url_for('pedagogie.competences', student_id=student_id))
    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('pedagogie/evaluer.html',
        students=[dict(s) for s in students], today=time.strftime('%Y-%m-%d'),
        **_common("Evaluer par competences"))

@pedagogie_bp.route('/competences/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_eval_competence(id):
    conn = get_db()
    conn.execute("DELETE FROM pg_eval_competences WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    conn.commit()
    flash('Evaluation supprimee.', 'success')
    return redirect(url_for('pedagogie.competences'))


# ═══════════════════════════════════════════════
# 5. SUIVI INDIVIDUEL
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/suivi')
@login_required
@permission_required('pedagogy.view')
def suivi():
    conn = get_db()
    school_id = session['user']['school_id']
    student_id = request.args.get('student_id', '')
    query = "SELECT s.*, st.full_name as student_name, st.class_name FROM pg_suivi s JOIN students st ON s.student_id=st.id WHERE s.school_id=? "
    params = [school_id]
    if student_id:
        query += "AND s.student_id=? "
        params.append(student_id)
    query += "ORDER BY s.suivi_date DESC, s.id DESC"
    items = conn.execute(query, params).fetchall()
    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('pedagogie/suivi.html',
        items=[dict(i) for i in items], students=[dict(s) for s in students],
        student_filter=student_id, **_common("Suivi individuel"))

@pedagogie_bp.route('/suivi/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_suivi():
    conn = get_db()
    school_id = session['user']['school_id']
    if request.method == 'POST':
        student_id = request.form.get('student_id', '').strip()
        suivi_date = request.form.get('suivi_date', '').strip()
        forces = request.form.get('forces', '').strip()
        difficultes = request.form.get('difficultes', '').strip()
        evolution = request.form.get('evolution', '').strip()
        observations = request.form.get('observations', '').strip()
        if not student_id or not suivi_date:
            flash('Eleve et date sont obligatoires.', 'error')
            return redirect(url_for('pedagogie.add_suivi'))
        photos = _save_photos(request.files.getlist('photos'), 'pedagogie/suivi', 'suivi')
        conn.execute(
            "INSERT INTO pg_suivi(school_id, student_id, suivi_date, forces, difficultes, evolution, observations, photos, teacher_name) VALUES (?,?,?,?,?,?,?,?,?)",
            (school_id, student_id, suivi_date, forces or None, difficultes or None, evolution or None, observations or None, photos, session['user']['full_name']),
        )
        conn.commit()
        flash('Suivi enregistre.', 'success')
        return redirect(url_for('pedagogie.suivi', student_id=student_id))
    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('pedagogie/suivi_form.html', item=None, students=[dict(s) for s in students],
        today=time.strftime('%Y-%m-%d'), **_common("Ajouter un suivi"))

@pedagogie_bp.route('/suivi/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_suivi(id):
    conn = get_db()
    school_id = session['user']['school_id']
    item = conn.execute("SELECT * FROM pg_suivi WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Suivi introuvable.', 'error')
        return redirect(url_for('pedagogie.suivi'))
    if request.method == 'POST':
        suivi_date = request.form.get('suivi_date', '').strip()
        forces = request.form.get('forces', '').strip()
        difficultes = request.form.get('difficultes', '').strip()
        evolution = request.form.get('evolution', '').strip()
        observations = request.form.get('observations', '').strip()
        if not suivi_date:
            flash('La date est obligatoire.', 'error')
            return redirect(url_for('pedagogie.edit_suivi', id=id))
        new_photos = _save_photos(request.files.getlist('photos'), 'pedagogie/suivi', 'suivi')
        keep_raw = request.form.get('keep_photos', '')
        keep = [p for p in keep_raw.split('\n') if p] if keep_raw else []
        photos = None
        if keep or new_photos:
            photos = '\n'.join(keep + new_photos.split('\n') if new_photos else keep)
        conn.execute(
            "UPDATE pg_suivi SET suivi_date=?, forces=?, difficultes=?, evolution=?, observations=?, photos=? WHERE id=?",
            (suivi_date, forces or None, difficultes or None, evolution or None, observations or None, photos, id),
        )
        conn.commit()
        flash('Suivi mis a jour.', 'success')
        return redirect(url_for('pedagogie.suivi', student_id=item['student_id']))
    return render_template('pedagogie/suivi_form.html', item=dict(item), students=[],
        today=time.strftime('%Y-%m-%d'), **_common("Modifier le suivi"))

@pedagogie_bp.route('/suivi/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_suivi(id):
    conn = get_db()
    conn.execute("DELETE FROM pg_suivi WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "un suivi individuel", url_for('pedagogie.suivi'), session['user']['school_id'])
    conn.commit()
    flash('Suivi supprime.', 'success')
    return redirect(url_for('pedagogie.suivi'))


# ═══════════════════════════════════════════════
# 6. BULLETINS
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/bulletins')
@login_required
@permission_required('pedagogy.view')
def bulletins():
    conn = get_db()
    school_id = session['user']['school_id']
    class_name = request.args.get('class_name', '')
    if class_name:
        students = conn.execute("SELECT * FROM students WHERE school_id=? AND class_name=? ORDER BY full_name", (school_id, class_name)).fetchall()
    else:
        students = conn.execute("SELECT * FROM students WHERE school_id=? ORDER BY class_name, full_name", (school_id,)).fetchall()
    classes = [r[0] for r in conn.execute("SELECT DISTINCT class_name FROM students WHERE school_id=? ORDER BY class_name", (school_id,)).fetchall()]
    return render_template('pedagogie/bulletins.html',
        students=[dict(s) for s in students], classes=classes, class_filter=class_name,
        **_common("Bulletins"))

@pedagogie_bp.route('/bulletin/<int:student_id>')
@login_required
@permission_required('pedagogy.view')
def bulletin(student_id):
    conn = get_db()
    school_id = session['user']['school_id']
    student = conn.execute("SELECT * FROM students WHERE id=? AND school_id=?", (student_id, school_id)).fetchone()
    if not student:
        flash('Eleve introuvable.', 'error')
        return redirect(url_for('pedagogie.bulletins'))
    ide = _compute_ide(conn, student_id, school_id)
    notes = conn.execute(
        "SELECT subject, note, max_note FROM student_notes WHERE student_id=? AND school_id=? ORDER BY subject",
        (student_id, school_id),
    ).fetchall()
    suivi_rows = conn.execute(
        "SELECT * FROM pg_suivi WHERE student_id=? AND school_id=? ORDER BY suivi_date DESC",
        (student_id, school_id),
    ).fetchall()
    portfolio = conn.execute(
        "SELECT * FROM pg_portfolio WHERE student_id=? AND school_id=? ORDER BY created_at DESC",
        (student_id, school_id),
    ).fetchall()
    bulletin = conn.execute(
        "SELECT * FROM pg_bulletins WHERE student_id=? AND school_id=? ORDER BY id DESC LIMIT 1",
        (student_id, school_id),
    ).fetchone()
    return render_template('pedagogie/bulletin.html',
        student=dict(student), ide=ide,
        notes=[dict(n) for n in notes],
        suivi=[dict(s) for s in suivi_rows],
        portfolio=[dict(p) for p in portfolio],
        bulletin=dict(bulletin) if bulletin else None,
        **_common("Bulletin de " + student['full_name']))

@pedagogie_bp.route('/bulletin/<int:student_id>/generer', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def generer_bulletin(student_id):
    conn = get_db()
    school_id = session['user']['school_id']
    trimestre = request.form.get('trimestre', 'Trimestre 1').strip()
    commentaire = request.form.get('commentaire', '').strip()
    conseils = request.form.get('conseils', '').strip()
    existing = conn.execute(
        "SELECT id FROM pg_bulletins WHERE student_id=? AND school_id=? AND trimestre=?",
        (student_id, school_id, trimestre),
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE pg_bulletins SET commentaire=?, conseils=? WHERE id=?",
            (commentaire or None, conseils or None, existing['id']),
        )
    else:
        conn.execute(
            "INSERT INTO pg_bulletins(school_id, student_id, trimestre, commentaire, conseils) VALUES (?,?,?,?,?)",
            (school_id, student_id, trimestre, commentaire or None, conseils or None),
        )
    conn.commit()
    flash('Bulletin genere.', 'success')
    return redirect(url_for('pedagogie.bulletin', student_id=student_id))


# ═══════════════════════════════════════════════
# 7. ACTIVITES PEDAGOGIQUES
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/activites')
@login_required
@permission_required('pedagogy.view')
def activites():
    conn = get_db()
    school_id = session['user']['school_id']
    type_f = request.args.get('type', '')
    query = "SELECT * FROM pg_activites WHERE school_id=? "
    params = [school_id]
    if type_f:
        query += "AND type=? "
        params.append(type_f)
    query += "ORDER BY date_activite DESC, id DESC"
    items = conn.execute(query, params).fetchall()
    count = conn.execute("SELECT COUNT(*) FROM pg_activites WHERE school_id=?", (school_id,)).fetchone()[0]
    return render_template('pedagogie/activites.html',
        items=[dict(i) for i in items], count=count, type_filter=type_f, **_common("Activites pedagogiques"))

@pedagogie_bp.route('/activites/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_activite():
    conn = get_db()
    school_id = session['user']['school_id']
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        type_a = request.form.get('type', 'lecture').strip()
        level = request.form.get('level', '').strip()
        date_activite = request.form.get('date_activite', '').strip()
        description = request.form.get('description', '').strip()
        if not title or not level or not date_activite:
            flash('Titre, niveau et date sont obligatoires.', 'error')
            return redirect(url_for('pedagogie.add_activite'))
        photos = _save_photos(request.files.getlist('photos'), 'pedagogie/activites', 'act')
        videos = _save_photos(request.files.getlist('videos'), 'pedagogie/activites', 'vid')
        conn.execute(
            "INSERT INTO pg_activites(school_id, title, type, level, date_activite, description, photos, videos, teacher_name) VALUES (?,?,?,?,?,?,?,?,?)",
            (school_id, title, type_a, level, date_activite, description or None, photos, videos, session['user']['full_name']),
        )
        conn.commit()
        flash('Activite enregistree.', 'success')
        return redirect(url_for('pedagogie.activites'))
    return render_template('pedagogie/activite_form.html', item=None,
        today=time.strftime('%Y-%m-%d'), **_common("Nouvelle activite"))

@pedagogie_bp.route('/activites/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_activite(id):
    conn = get_db()
    school_id = session['user']['school_id']
    item = conn.execute("SELECT * FROM pg_activites WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Activite introuvable.', 'error')
        return redirect(url_for('pedagogie.activites'))
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        type_a = request.form.get('type', 'lecture').strip()
        level = request.form.get('level', '').strip()
        date_activite = request.form.get('date_activite', '').strip()
        description = request.form.get('description', '').strip()
        if not title or not level or not date_activite:
            flash('Titre, niveau et date sont obligatoires.', 'error')
            return redirect(url_for('pedagogie.edit_activite', id=id))
        new_photos = _save_photos(request.files.getlist('photos'), 'pedagogie/activites', 'act')
        new_videos = _save_photos(request.files.getlist('videos'), 'pedagogie/activites', 'vid')
        photos = item['photos']
        if new_photos:
            photos = (item['photos'] + '\n' + new_photos).strip() if item['photos'] else new_photos
        videos = item['videos']
        if new_videos:
            videos = (item['videos'] + '\n' + new_videos).strip() if item['videos'] else new_videos
        conn.execute(
            "UPDATE pg_activites SET title=?, type=?, level=?, date_activite=?, description=?, photos=?, videos=? WHERE id=?",
            (title, type_a, level, date_activite, description or None, photos, videos, id),
        )
        conn.commit()
        flash('Activite mise a jour.', 'success')
        return redirect(url_for('pedagogie.activites'))
    return render_template('pedagogie/activite_form.html', item=dict(item),
        today=time.strftime('%Y-%m-%d'), **_common("Modifier l'activite"))

@pedagogie_bp.route('/activites/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_activite(id):
    conn = get_db()
    conn.execute("DELETE FROM pg_activites WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "une activite pedagogique", url_for('pedagogie.activites'), session['user']['school_id'])
    conn.commit()
    flash('Activite supprimee.', 'success')
    return redirect(url_for('pedagogie.activites'))


# ═══════════════════════════════════════════════
# 8. PORTFOLIO NUMERIQUE
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/portfolio')
@login_required
@permission_required('pedagogy.view')
def portfolio():
    conn = get_db()
    school_id = session['user']['school_id']
    class_filter = request.args.get('class_name', '')
    type_filter = request.args.get('type', '')
    query = """
        SELECT p.*, s.full_name as student_name, s.class_name
        FROM pg_portfolio p JOIN students s ON p.student_id=s.id
        WHERE p.school_id=?
    """
    params = [school_id]
    if class_filter:
        query += " AND s.class_name=?"
        params.append(class_filter)
    if type_filter:
        query += " AND p.item_type=?"
        params.append(type_filter)
    query += " ORDER BY p.created_at DESC"
    items = conn.execute(query, params).fetchall()

    by_class = {}
    for it in items:
        row = dict(it)
        cls = row['class_name'] or 'Sans classe'
        entries = by_class.setdefault(cls, [])
        entry = next((e for e in entries if e['full_name'] == row['student_name']), None)
        if entry is None:
            entry = {'full_name': row['student_name'], 'items': []}
            entries.append(entry)
        entry['items'].append(row)

    classes = [r[0] for r in conn.execute("SELECT DISTINCT class_name FROM students WHERE school_id=? ORDER BY class_name", (school_id,)).fetchall()]
    return render_template('pedagogie/portfolio.html',
        by_class=by_class, classes=classes, class_filter=class_filter,
        type_filter=type_filter, **_common("Portfolio numerique"))

@pedagogie_bp.route('/portfolio/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_portfolio_item():
    conn = get_db()
    school_id = session['user']['school_id']
    if request.method == 'POST':
        student_id = request.form.get('student_id', '').strip()
        item_type = request.form.get('item_type', 'photo').strip()
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        item_date = request.form.get('item_date', '').strip()
        fichier = request.files.get('fichier')
        if not student_id:
            flash('Eleve obligatoire.', 'error')
            return redirect(url_for('pedagogie.add_portfolio_item'))
        file_url = None
        if fichier and fichier.filename:
            ext = os.path.splitext(fichier.filename)[1].lower()
            if ext in config.ALLOWED_IMAGE_EXTENSIONS or ext in config.ALLOWED_VIDEO_EXTENSIONS or ext in config.ALLOWED_DOC_EXTENSIONS:
                upload_dir = config.UPLOADS_DIR / 'pedagogie/portfolio'
                os.makedirs(upload_dir, exist_ok=True)
                filename = secure_filename(f"pf_{school_id}_{int(time.time())}{ext}")
                fichier.save(os.path.join(upload_dir, filename))
                file_url = '/static/uploads/pedagogie/portfolio/' + filename
        conn.execute(
            "INSERT INTO pg_portfolio(school_id, student_id, item_type, title, file_url, description, item_date) VALUES (?,?,?,?,?,?,?)",
            (school_id, student_id, item_type, title or None, file_url, description or None, item_date or None),
        )
        conn.commit()
        flash('Element ajoute au portfolio.', 'success')
        return redirect(url_for('pedagogie.portfolio', student_id=student_id))
    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('pedagogie/portfolio_form.html', students=[dict(s) for s in students],
        today=time.strftime('%Y-%m-%d'), **_common("Ajouter au portfolio"))

@pedagogie_bp.route('/portfolio/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_portfolio_item(id):
    conn = get_db()
    conn.execute("DELETE FROM pg_portfolio WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    conn.commit()
    flash('Element du portfolio supprime.', 'success')
    return redirect(url_for('pedagogie.portfolio'))

@pedagogie_bp.route('/portfolio/download/<int:id>')
@login_required
@permission_required('pedagogy.view')
def download_portfolio(id):
    conn = get_db()
    item = conn.execute("SELECT * FROM pg_portfolio WHERE id=? AND school_id=?", (id, session['user']['school_id'])).fetchone()
    if not item or not item['file_url']:
        flash('Fichier introuvable.', 'error')
        return redirect(url_for('pedagogie.portfolio'))
    directory = os.path.join(config.STATIC_DIR, 'uploads', 'pedagogie', 'portfolio')
    filename = os.path.basename(item['file_url'])
    return send_from_directory(directory, filename, as_attachment=True)


# ═══════════════════════════════════════════════
# 9. INDICE DE DEVELOPPEMENT DE L'ENFANT (IDE)
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/ide')
@login_required
@permission_required('pedagogy.view')
def ide():
    conn = get_db()
    school_id = session['user']['school_id']
    class_filter = request.args.get('class_name', '')
    trimestre = request.args.get('trimestre', 'Trimestre 1')
    if trimestre not in TRIMESTRES:
        trimestre = 'Trimestre 1'
    query = "SELECT * FROM students WHERE school_id=?"
    params = [school_id]
    if class_filter:
        query += " AND class_name=?"
        params.append(class_filter)
    query += " ORDER BY full_name"
    students = conn.execute(query, params).fetchall()
    results = []
    for s in students:
        calc = _compute_ide(conn, s['id'], school_id)
        results.append({
            'id': s['id'],
            'full_name': s['full_name'],
            'class_name': s['class_name'],
            'score': calc['global'],
            'domains': calc['domains'],
        })
    classes = [r[0] for r in conn.execute("SELECT DISTINCT class_name FROM students WHERE school_id=? ORDER BY class_name", (school_id,)).fetchall()]
    return render_template('pedagogie/ide.html',
        results=results, classes=classes, class_filter=class_filter,
        trimestre=trimestre, **_common("Indice de developpement de l'enfant (IDE)"))


# ═══════════════════════════════════════════════
# 10. RAPPORTS PEDAGOGIQUES
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/rapports')
@login_required
@permission_required('pedagogy.view')
def rapports():
    conn = get_db()
    school_id = session['user']['school_id']

    students = conn.execute("SELECT * FROM students WHERE school_id=?", (school_id,)).fetchall()
    this_month = time.strftime('%Y-%m')
    activites_month = conn.execute(
        "SELECT COUNT(*) FROM pg_activites WHERE school_id=? AND date_activite LIKE ?",
        (school_id, this_month + '%'),
    ).fetchone()[0]

    class_data = {}
    evaluated_count = 0
    ide_sum = 0
    for s in students:
        calc = _compute_ide(conn, s['id'], school_id)
        cd = class_data.setdefault(s['class_name'], {'total': 0, 'evalues': 0, 'ide_sum': 0})
        cd['total'] += 1
        if calc['global'] is not None:
            cd['evalues'] += 1
            cd['ide_sum'] += calc['global']
            evaluated_count += 1
            ide_sum += calc['global']

    par_classe = []
    for cls, cd in class_data.items():
        par_classe.append({
            'class_name': cls,
            'total': cd['total'],
            'evalues': cd['evalues'],
            'taux': round(100 * cd['evalues'] / cd['total']) if cd['total'] else 0,
            'ide_moyen': round(cd['ide_sum'] / cd['evalues']) if cd['evalues'] else 0,
        })
    par_classe.sort(key=lambda c: c['class_name'])

    stats = {
        'total_eleves': len(students),
        'ide_moyen': round(ide_sum / evaluated_count) if evaluated_count else 0,
        'evalues': evaluated_count,
        'activites': activites_month,
        'par_classe': par_classe,
    }

    return render_template('pedagogie/rapports.html',
        stats=stats, **_common("Rapports pedagogiques"))


# ═══════════════════════════════════════════════
# 11. PARTENARIAT ECOLE-PARENTS
# ═══════════════════════════════════════════════

@pedagogie_bp.route('/partenariat')
@login_required
@permission_required('pedagogy.view')
def partenariat():
    return redirect('/parent-educateur')

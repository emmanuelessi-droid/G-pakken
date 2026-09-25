import os
import json
import time
from flask import Blueprint, render_template, session, request, redirect, url_for, flash, send_from_directory, jsonify
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import create_notification, notify_deletion
import config

pedagogy_bp = Blueprint('pedagogy', __name__)

@pedagogy_bp.route('/pedagogie')
@login_required
@permission_required('pedagogy.view')
def index():
    conn = get_db()
    school_id = session['user']['school_id']
    count_programmes = conn.execute("SELECT COUNT(*) FROM pg_programmes WHERE school_id=?", (school_id,)).fetchone()[0]
    count_cahier = conn.execute("SELECT COUNT(*) FROM pg_cahier_textes WHERE school_id=?", (school_id,)).fetchone()[0]
    count_activites = conn.execute("SELECT COUNT(*) FROM pg_activites WHERE school_id=?", (school_id,)).fetchone()[0]
    count_portfolio = conn.execute("SELECT COUNT(*) FROM pg_portfolio WHERE school_id=?", (school_id,)).fetchone()[0]
    count_eval = conn.execute("SELECT COUNT(*) FROM pg_eval_competences WHERE school_id=?", (school_id,)).fetchone()[0]

    prog_rows = conn.execute("SELECT * FROM pg_progression WHERE school_id=?", (school_id,)).fetchall()
    prog_avg = round(sum(r['progression'] for r in prog_rows) / len(prog_rows)) if prog_rows else 0
    prog_by_subject = {}
    for r in prog_rows:
        prog_by_subject.setdefault(r['subject'], []).append(r['progression'])
    progression_par_matiere = [{'subject': s, 'value': round(sum(v) / len(v))} for s, v in prog_by_subject.items()]
    progression_labels = [p['subject'] for p in progression_par_matiere]
    progression_values = [p['value'] for p in progression_par_matiere]

    students = conn.execute("SELECT * FROM students WHERE school_id=?", (school_id,)).fetchall()
    from app.routes.pedagogie import _compute_ide
    ide_scores = []
    for s in students:
        calc = _compute_ide(conn, s['id'], school_id)
        if calc['global'] is not None:
            ide_scores.append({'name': s['full_name'], 'class': s['class_name'], 'ide': calc['global']})
    avg_ide = round(sum(x['ide'] for x in ide_scores) / len(ide_scores)) if ide_scores else None

    a_renforcer = conn.execute(
        "SELECT COUNT(DISTINCT student_id) FROM pg_eval_competences WHERE school_id=? AND niveau='a_renforcer'",
        (school_id,),
    ).fetchone()[0]

    recent_activites = conn.execute("SELECT * FROM pg_activites WHERE school_id=? ORDER BY date_activite DESC LIMIT 5", (school_id,)).fetchall()
    recent_cahier = conn.execute("SELECT * FROM pg_cahier_textes WHERE school_id=? ORDER BY date_seance DESC LIMIT 5", (school_id,)).fetchall()

    return render_template('pedagogie/dashboard.html',
        count_programmes=count_programmes, count_cahier=count_cahier,
        count_activites=count_activites, count_portfolio=count_portfolio,
        count_eval=count_eval, prog_avg=prog_avg,
        progression_labels=progression_labels, progression_values=progression_values,
        ide_scores=ide_scores, avg_ide=avg_ide, a_renforcer=a_renforcer,
        recent_activites=[dict(a) for a in recent_activites],
        recent_cahier=[dict(c) for c in recent_cahier],
        **get_common("Pedagogie"))

@pedagogy_bp.route('/pedagogie/normale')
@login_required
@permission_required('pedagogy.view')
def normale():
    conn = get_db()
    items = conn.execute("SELECT * FROM pedagogie_normal WHERE school_id = ? ORDER BY title", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/normale.html', items=[dict(i) for i in items], **get_common("Enseignement général"))

@pedagogy_bp.route('/pedagogie/normale/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_normale():
    school_id = session['user']['school_id']
    conn = get_db()

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        subject = request.form.get('subject', '').strip()
        level = request.form.get('level', '').strip()
        description = request.form.get('description', '').strip()
        status = request.form.get('status', 'active')

        if not title:
            flash('Le titre est obligatoire.', 'error')
            return redirect(url_for('pedagogy.add_normale'))

        conn.execute(
            "INSERT INTO pedagogie_normal (school_id, title, subject, level, description, status) VALUES (?, ?, ?, ?, ?, ?)",
            (school_id, title, subject or None, level or None, description or None, status)
        )
        conn.commit()
        flash('Element d\'enseignement normal ajoute.', 'success')
        return redirect(url_for('pedagogy.normale'))

    return render_template('pedagogy/normale_form.html', item=None, **get_common("Ajouter - Enseignement général"))

@pedagogy_bp.route('/pedagogie/normale/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_normale(id):
    school_id = session['user']['school_id']
    conn = get_db()

    item = conn.execute("SELECT * FROM pedagogie_normal WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not item:
        flash('Element introuvable.', 'error')
        return redirect(url_for('pedagogy.normale'))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        subject = request.form.get('subject', '').strip()
        level = request.form.get('level', '').strip()
        description = request.form.get('description', '').strip()
        status = request.form.get('status', 'active')

        if not title:
            flash('Le titre est obligatoire.', 'error')
            return redirect(url_for('pedagogy.edit_normale', id=id))

        conn.execute(
            "UPDATE pedagogie_normal SET title=?, subject=?, level=?, description=?, status=? WHERE id=?",
            (title, subject or None, level or None, description or None, status, id)
        )
        conn.commit()
        flash('Element mis a jour.', 'success')
        return redirect(url_for('pedagogy.normale'))

    return render_template('pedagogy/normale_form.html', item=dict(item), **get_common("Modifier - Enseignement général"))

@pedagogy_bp.route('/pedagogie/normale/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_normale(id):
    conn = get_db()
    conn.execute("DELETE FROM pedagogie_normal WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    conn.commit()
    flash('Element supprime.', 'success')
    return redirect(url_for('pedagogy.normale'))

@pedagogy_bp.route('/pedagogie/specialisee')
@login_required
@permission_required('pedagogy.view')
def specialisee():
    conn = get_db()
    items = conn.execute("SELECT * FROM pedagogie_special WHERE school_id = ? ORDER BY title", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/specialisee.html', items=[dict(i) for i in items], **get_common("Enseignement spécialisé"))

@pedagogy_bp.route('/pedagogie/specialisee/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_specialisee():
    school_id = session['user']['school_id']
    conn = get_db()

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        type_ = request.form.get('type', '').strip()
        level = request.form.get('level', '').strip()
        description = request.form.get('description', '').strip()
        status = request.form.get('status', 'active')

        if not title:
            flash('Le titre est obligatoire.', 'error')
            return redirect(url_for('pedagogy.add_specialisee'))

        conn.execute(
            "INSERT INTO pedagogie_special (school_id, title, type, level, description, status) VALUES (?, ?, ?, ?, ?, ?)",
            (school_id, title, type_ or None, level or None, description or None, status)
        )
        conn.commit()
        flash('Element d\'enseignement specialise ajoute.', 'success')
        return redirect(url_for('pedagogy.specialisee'))

    return render_template('pedagogy/specialisee_form.html', item=None, **get_common("Ajouter - Enseignement spécialisé"))

@pedagogy_bp.route('/pedagogie/specialisee/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_specialisee(id):
    school_id = session['user']['school_id']
    conn = get_db()

    item = conn.execute("SELECT * FROM pedagogie_special WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not item:
        flash('Element introuvable.', 'error')
        return redirect(url_for('pedagogy.specialisee'))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        type_ = request.form.get('type', '').strip()
        level = request.form.get('level', '').strip()
        description = request.form.get('description', '').strip()
        status = request.form.get('status', 'active')

        if not title:
            flash('Le titre est obligatoire.', 'error')
            return redirect(url_for('pedagogy.edit_specialisee', id=id))

        conn.execute(
            "UPDATE pedagogie_special SET title=?, type=?, level=?, description=?, status=? WHERE id=?",
            (title, type_ or None, level or None, description or None, status, id)
        )
        conn.commit()
        flash('Element mis a jour.', 'success')
        return redirect(url_for('pedagogy.specialisee'))

    return render_template('pedagogy/specialisee_form.html', item=dict(item), **get_common("Modifier - Enseignement spécialisé"))

@pedagogy_bp.route('/pedagogie/specialisee/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_specialisee(id):
    conn = get_db()
    conn.execute("DELETE FROM pedagogie_special WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    conn.commit()
    flash('Element supprime.', 'success')
    return redirect(url_for('pedagogy.specialisee'))

@pedagogy_bp.route('/pedagogie/bilan')
@login_required
@permission_required('pedagogy.view')
def bilan():
    return redirect(url_for('bilans.index'))

@pedagogy_bp.route('/pedagogie/bilan/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_bilan():
    return redirect(url_for('bilans.add'))

@pedagogy_bp.route('/pedagogie/bilan/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_bilan(id):
    return redirect(url_for('bilans.edit', id=id))

@pedagogy_bp.route('/pedagogie/bilan/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_bilan(id):
    return redirect(url_for('bilans.delete', id=id))

@pedagogy_bp.route('/pedagogie/notes')
@login_required
@permission_required('pedagogy.view')
def notes():
    conn = get_db()
    items = conn.execute("SELECT * FROM student_notes WHERE school_id = ? ORDER BY created_at DESC", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/notes.html', items=[dict(i) for i in items], **get_common("Notes"))

@pedagogy_bp.route('/pedagogie/notes/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_note():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        student_id = request.form.get('student_id')
        subject = request.form.get('subject', '').strip()
        note = request.form.get('note', '').strip()
        max_note = request.form.get('max_note', '20').strip()
        appreciation = request.form.get('appreciation', '').strip()

        if not student_id or not subject or not note:
            flash('L\'eleve, la matiere et la note sont obligatoires.', 'error')
            return redirect(url_for('pedagogy.add_note'))

        student = conn.execute("SELECT id, full_name, class_name FROM students WHERE id = ? AND school_id = ?", (student_id, school_id)).fetchone()
        if not student:
            flash('Eleve introuvable.', 'error')
            return redirect(url_for('pedagogy.add_note'))

        conn.execute(
            "INSERT INTO student_notes(school_id, student_id, student_name, class_name, subject, note, max_note, appreciation) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, student_id, student['full_name'], student['class_name'], subject, float(note), float(max_note), appreciation or None),
        )
        conn.commit()
        flash('Note ajoutee.', 'success')
        return redirect(url_for('pedagogy.notes'))

    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('pedagogy/note_form.html',
        note_item=None,
        students=[dict(s) for s in students],
        **get_common("Ajouter une note"),
    )

@pedagogy_bp.route('/pedagogie/notes/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_note(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    note_item = conn.execute("SELECT * FROM student_notes WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not note_item:
        flash('Note introuvable.', 'error')
        return redirect(url_for('pedagogy.notes'))

    if request.method == 'POST':
        subject = request.form.get('subject', '').strip()
        note = request.form.get('note', '').strip()
        max_note = request.form.get('max_note', '20').strip()
        appreciation = request.form.get('appreciation', '').strip()

        if not subject or not note:
            flash('La matiere et la note sont obligatoires.', 'error')
            return redirect(url_for('pedagogy.edit_note', id=id))

        conn.execute(
            "UPDATE student_notes SET subject=?, note=?, max_note=?, appreciation=? WHERE id=?",
            (subject, float(note), float(max_note), appreciation or None, id),
        )
        conn.commit()
        flash('Note mise a jour.', 'success')
        return redirect(url_for('pedagogy.notes'))

    return render_template('pedagogy/note_form.html',
        note_item=dict(note_item),
        students=[],
        **get_common("Modifier la note"),
    )

@pedagogy_bp.route('/pedagogie/notes/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_note(id):
    conn = get_db()
    conn.execute("DELETE FROM student_notes WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "une note", url_for('pedagogy.notes'), session['user']['school_id'])
    conn.commit()
    flash('Note supprimee.', 'success')
    return redirect(url_for('pedagogy.notes'))

@pedagogy_bp.route('/pedagogie/exercices')
@login_required
@permission_required('pedagogy.view')
def exercices():
    conn = get_db()
    items = conn.execute("SELECT * FROM exercices WHERE school_id = ? ORDER BY created_at DESC", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/exercices.html', items=[dict(i) for i in items], **get_common("Espace exercices"))

@pedagogy_bp.route('/pedagogie/exercices/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_exercice():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        class_name = request.form.get('class_name', '').strip()
        subject = request.form.get('subject', '').strip()
        description = request.form.get('description', '').strip()
        fichier = request.files.get('fichier')

        if not title or not class_name:
            flash('Le titre et la classe sont obligatoires.', 'error')
            return redirect(url_for('pedagogy.add_exercice'))

        file_url = None
        if fichier and fichier.filename:
            ext = os.path.splitext(fichier.filename)[1].lower()
            if ext not in config.ALLOWED_EXERCICE_EXTENSIONS or ext in config.BLOCKED_EXTENSIONS:
                flash('Type de fichier non autorise.', 'error')
                return redirect(url_for('pedagogy.add_exercice'))
            upload_dir = config.UPLOADS_DIR / 'exercices'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"exo_{school_id}_{int(time.time())}{ext}")
            fichier.save(os.path.join(upload_dir, filename))
            file_url = '/static/uploads/exercices/' + filename

        conn.execute(
            "INSERT INTO exercices(school_id, title, class_name, subject, description, file_url) VALUES (?, ?, ?, ?, ?, ?)",
            (school_id, title, class_name, subject or None, description or None, file_url),
        )
        conn.commit()
        flash('Exercice ajoute.', 'success')
        return redirect(url_for('pedagogy.exercices'))

    return render_template('pedagogy/exercice_form.html',
        exercice=None,
        **get_common("Ajouter un exercice"),
    )

@pedagogy_bp.route('/pedagogie/exercices/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_exercice(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    item = conn.execute("SELECT * FROM exercices WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not item:
        flash('Exercice introuvable.', 'error')
        return redirect(url_for('pedagogy.exercices'))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        class_name = request.form.get('class_name', '').strip()
        subject = request.form.get('subject', '').strip()
        description = request.form.get('description', '').strip()
        fichier = request.files.get('fichier')

        if not title or not class_name:
            flash('Le titre et la classe sont obligatoires.', 'error')
            return redirect(url_for('pedagogy.edit_exercice', id=id))

        file_url = item['file_url']
        if fichier and fichier.filename:
            ext = os.path.splitext(fichier.filename)[1].lower()
            if ext not in config.ALLOWED_EXERCICE_EXTENSIONS or ext in config.BLOCKED_EXTENSIONS:
                flash('Type de fichier non autorise.', 'error')
                return redirect(url_for('pedagogy.edit_exercice', id=id))
            upload_dir = config.UPLOADS_DIR / 'exercices'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"exo_{school_id}_{int(time.time())}{ext}")
            fichier.save(os.path.join(upload_dir, filename))
            file_url = '/static/uploads/exercices/' + filename

        conn.execute(
            "UPDATE exercices SET title=?, class_name=?, subject=?, description=?, file_url=? WHERE id=?",
            (title, class_name, subject or None, description or None, file_url, id),
        )
        conn.commit()
        flash('Exercice mis a jour.', 'success')
        return redirect(url_for('pedagogy.exercices'))

    return render_template('pedagogy/exercice_form.html',
        exercice=dict(item),
        **get_common("Modifier l'exercice"),
    )

@pedagogy_bp.route('/pedagogie/exercices/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_exercice(id):
    conn = get_db()
    item = conn.execute("SELECT * FROM exercices WHERE id = ? AND school_id = ?", (id, session['user']['school_id'])).fetchone()
    if item and item['file_url']:
        path = os.path.join(config.STATIC_DIR, 'uploads', 'exercices', os.path.basename(item['file_url']))
        if os.path.exists(path):
            os.remove(path)
    conn.execute("DELETE FROM exercices WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "un exercice", url_for('pedagogy.exercices'), session['user']['school_id'])
    conn.commit()
    flash('Exercice supprime.', 'success')
    return redirect(url_for('pedagogy.exercices'))

@pedagogy_bp.route('/pedagogie/exercices/download/<int:id>')
@login_required
@permission_required('pedagogy.view')
def download_exercice(id):
    conn = get_db()
    item = conn.execute("SELECT * FROM exercices WHERE id = ? AND school_id = ?", (id, session['user']['school_id'])).fetchone()
    if not item or not item['file_url']:
        flash('Fichier introuvable.', 'error')
        return redirect(url_for('pedagogy.exercices'))
    directory = os.path.join(config.STATIC_DIR, 'uploads', 'exercices')
    filename = os.path.basename(item['file_url'])
    return send_from_directory(directory, filename, as_attachment=True)

@pedagogy_bp.route('/pedagogie/procedures')
@login_required
@permission_required('pedagogy.view')
def procedures():
    conn = get_db()
    items = conn.execute("SELECT * FROM procedures WHERE school_id = ? ORDER BY title", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/procedures.html', items=[dict(i) for i in items], **get_common("Procedures"))

@pedagogy_bp.route('/pedagogie/procedures/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_procedure():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        category = request.form.get('category', '').strip()
        content = request.form.get('content', '').strip()
        status = request.form.get('status', 'active')
        fichier = request.files.get('fichier')

        if not title or not category:
            flash('Le titre et la categorie sont obligatoires.', 'error')
            return redirect(url_for('pedagogy.add_procedure'))

        attachment_url = None
        attachment_name = None
        if fichier and fichier.filename:
            ext = os.path.splitext(fichier.filename)[1].lower()
            if ext not in config.ALLOWED_DOC_EXTENSIONS or ext in config.BLOCKED_EXTENSIONS:
                flash('Type de fichier non autorise.', 'error')
                return redirect(url_for('pedagogy.add_procedure'))
            upload_dir = config.UPLOADS_DIR / 'procedures'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"proc_{school_id}_{int(time.time())}{ext}")
            fichier.save(os.path.join(upload_dir, filename))
            attachment_url = '/static/uploads/procedures/' + filename
            attachment_name = fichier.filename

        conn.execute(
            "INSERT INTO procedures(school_id, title, category, content, status, attachment_url, attachment_name) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (school_id, title, category, content or '', status, attachment_url, attachment_name),
        )
        conn.commit()
        flash('Procedure ajoutee.', 'success')
        return redirect(url_for('pedagogy.procedures'))

    return render_template('pedagogy/procedure_form.html',
        proc=None,
        **get_common("Ajouter une procedure"),
    )

@pedagogy_bp.route('/pedagogie/procedures/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_procedure(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    proc = conn.execute("SELECT * FROM procedures WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not proc:
        flash('Procedure introuvable.', 'error')
        return redirect(url_for('pedagogy.procedures'))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        category = request.form.get('category', '').strip()
        content = request.form.get('content', '').strip()
        status = request.form.get('status', 'active')
        fichier = request.files.get('fichier')

        if not title or not category:
            flash('Le titre et la categorie sont obligatoires.', 'error')
            return redirect(url_for('pedagogy.edit_procedure', id=id))

        attachment_url = proc['attachment_url']
        attachment_name = proc['attachment_name']
        if fichier and fichier.filename:
            ext = os.path.splitext(fichier.filename)[1].lower()
            if ext not in config.ALLOWED_DOC_EXTENSIONS or ext in config.BLOCKED_EXTENSIONS:
                flash('Type de fichier non autorise.', 'error')
                return redirect(url_for('pedagogy.edit_procedure', id=id))
            upload_dir = config.UPLOADS_DIR / 'procedures'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"proc_{school_id}_{int(time.time())}{ext}")
            fichier.save(os.path.join(upload_dir, filename))
            attachment_url = '/static/uploads/procedures/' + filename
            attachment_name = fichier.filename

        conn.execute(
            "UPDATE procedures SET title=?, category=?, content=?, status=?, attachment_url=?, attachment_name=?, updated_at=strftime('%Y-%m-%d %H:%M:%S','now') WHERE id=?",
            (title, category, content or '', status, attachment_url, attachment_name, id),
        )
        conn.commit()
        flash('Procedure mise a jour.', 'success')
        return redirect(url_for('pedagogy.procedures'))

    return render_template('pedagogy/procedure_form.html',
        proc=dict(proc),
        **get_common("Modifier la procedure"),
    )

@pedagogy_bp.route('/pedagogie/procedures/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_procedure(id):
    conn = get_db()
    item = conn.execute("SELECT * FROM procedures WHERE id = ? AND school_id = ?", (id, session['user']['school_id'])).fetchone()
    if item and item['attachment_url']:
        path = os.path.join(config.STATIC_DIR, 'uploads', 'procedures', os.path.basename(item['attachment_url']))
        if os.path.exists(path):
            os.remove(path)
    conn.execute("DELETE FROM procedures WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "une procedure", url_for('pedagogy.procedures'), session['user']['school_id'])
    conn.commit()
    flash('Procedure supprimee.', 'success')
    return redirect(url_for('pedagogy.procedures'))

@pedagogy_bp.route('/pedagogie/procedures/download/<int:id>')
@login_required
@permission_required('pedagogy.view')
def download_procedure(id):
    conn = get_db()
    item = conn.execute("SELECT * FROM procedures WHERE id = ? AND school_id = ?", (id, session['user']['school_id'])).fetchone()
    if not item or not item['attachment_url']:
        flash('Fichier introuvable.', 'error')
        return redirect(url_for('pedagogy.procedures'))
    directory = os.path.join(config.STATIC_DIR, 'uploads', 'procedures')
    filename = os.path.basename(item['attachment_url'])
    return send_from_directory(directory, filename, as_attachment=True, download_name=item['attachment_name'] or filename)

@pedagogy_bp.route('/pedagogie/cantine')
@login_required
@permission_required('cantine.view')
def cantine():
    return redirect(url_for('cantine.index'))

@pedagogy_bp.route('/pedagogie/cantine/add', methods=['GET', 'POST'])
@login_required
@permission_required('cantine.manage')
def add_cantine():
    return redirect(url_for('cantine.add_menu'))

@pedagogy_bp.route('/pedagogie/cantine/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('cantine.manage')
def edit_cantine(id):
    return redirect(url_for('cantine.edit_menu', id=id))

@pedagogy_bp.route('/pedagogie/cantine/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('cantine.manage')
def delete_cantine(id):
    return redirect(url_for('cantine.delete_menu', id=id))

@pedagogy_bp.route('/pedagogie/tarifs')
@login_required
@permission_required('cantine.view')
def tarifs():
    return redirect(url_for('accounting.tarifs'))

@pedagogy_bp.route('/pedagogie/tarifs/add', methods=['GET', 'POST'])
@login_required
@permission_required('cantine.manage')
def add_tarif():
    return redirect(url_for('accounting.add_tarif'))

@pedagogy_bp.route('/pedagogie/tarifs/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('cantine.manage')
def edit_tarif(id):
    return redirect(url_for('accounting.edit_tarif', id=id))

@pedagogy_bp.route('/pedagogie/tarifs/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('cantine.manage')
def delete_tarif(id):
    return redirect(url_for('accounting.delete_tarif', id=id))

@pedagogy_bp.route('/pedagogie/dossiers')
@login_required
@permission_required('pedagogy.view')
def dossiers():
    return redirect(url_for('admissions.dossiers'))

@pedagogy_bp.route('/pedagogie/dossiers/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_dossier():
    return redirect(url_for('admissions.add_dossier'))

@pedagogy_bp.route('/pedagogie/dossiers/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_dossier(id):
    return redirect(url_for('admissions.edit_dossier', id=id))

@pedagogy_bp.route('/pedagogie/dossiers/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_dossier(id):
    return redirect(url_for('admissions.delete_dossier', id=id))

@pedagogy_bp.route('/pedagogie/medical')
@login_required
@permission_required('pedagogy.view')
def medical():
    conn = get_db()
    school_id = session['user']['school_id']
    rows = conn.execute("""
        SELECT id, student_name, class_name, blood_type, allergies,
               chronic_conditions, emergency_contact_name, emergency_contact_phone
        FROM student_medical_dossiers
        WHERE school_id = ?
        ORDER BY class_name, student_name
    """, (school_id,)).fetchall()
    items = [dict(r) for r in rows]
    return render_template('pedagogy/medical.html', items=items, **get_common("Dossiers medicaux"))

@pedagogy_bp.route('/pedagogie/medical/admission-data/<int:student_id>')
@login_required
@permission_required('pedagogy.view')
def admission_medical_data(student_id):
    conn = get_db()
    school_id = session['user']['school_id']
    row = conn.execute("""
        SELECT medical_weight, medical_height, has_allergies, allergies_details,
               has_health_problems, health_problems_details, has_medications,
               medications_details, doctor_name, doctor_phone, emergency_contacts, notes
        FROM admissions
        WHERE school_id = ? AND student_name = (
            SELECT full_name FROM students WHERE id = ? AND school_id = ?
        )
        ORDER BY id DESC LIMIT 1
    """, (school_id, student_id, school_id)).fetchone()
    if not row:
        return jsonify({})
    a = dict(row)
    data = {
        'weight_kg': a.get('medical_weight') or '',
        'height_cm': a.get('medical_height') or '',
        'allergies': a.get('allergies_details') or '' if a.get('has_allergies') == 'OUI' else '',
        'chronic_conditions': a.get('health_problems_details') or '' if a.get('has_health_problems') == 'OUI' else '',
        'medications': a.get('medications_details') or '' if a.get('has_medications') == 'OUI' else '',
        'vaccinations': '',
        'doctor_name': a.get('doctor_name') or '',
        'doctor_phone': a.get('doctor_phone') or '',
        'notes': a.get('notes') or '',
    }
    try:
        contacts = json.loads(a.get('emergency_contacts') or '[]')
        if contacts and isinstance(contacts, list):
            first = contacts[0] if isinstance(contacts[0], dict) else {}
            data['emergency_contact_name'] = first.get('name') or first.get('nom') or ''
            data['emergency_contact_phone'] = first.get('phone') or first.get('telephone') or ''
    except Exception:
        pass
    return jsonify(data)

@pedagogy_bp.route('/pedagogie/medical/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_medical():
    conn = get_db()
    school_id = session['user']['school_id']
    if request.method == 'POST':
        student_id = request.form.get('student_id', '').strip()
        if not student_id:
            flash('Selectionnez un eleve.', 'error')
            return redirect(url_for('pedagogy.add_medical'))
        stu = conn.execute("SELECT id, full_name, class_name FROM students WHERE id = ? AND school_id = ?",
                           (student_id, school_id)).fetchone()
        if not stu:
            flash('Eleve introuvable.', 'error')
            return redirect(url_for('pedagogy.add_medical'))
        existing = conn.execute("SELECT id FROM student_medical_dossiers WHERE school_id = ? AND student_id = ?",
                                (school_id, student_id)).fetchone()
        if existing:
            flash('Un dossier medical existe deja pour cet eleve.', 'error')
            return redirect(url_for('pedagogy.edit_medical', id=existing['id']))
        conn.execute("""
            INSERT INTO student_medical_dossiers
                (school_id, student_id, student_name, class_name, blood_type, weight_kg, height_cm,
                 allergies, chronic_conditions, medications, vaccinations,
                 emergency_contact_name, emergency_contact_phone, doctor_name, doctor_phone, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (school_id, stu['id'], stu['full_name'], stu['class_name'],
              request.form.get('blood_type', '').strip() or None,
              request.form.get('weight_kg', '').strip() or None,
              request.form.get('height_cm', '').strip() or None,
              request.form.get('allergies', '').strip() or None,
              request.form.get('chronic_conditions', '').strip() or None,
              request.form.get('medications', '').strip() or None,
              request.form.get('vaccinations', '').strip() or None,
              request.form.get('emergency_contact_name', '').strip() or None,
              request.form.get('emergency_contact_phone', '').strip() or None,
              request.form.get('doctor_name', '').strip() or None,
              request.form.get('doctor_phone', '').strip() or None,
              request.form.get('notes', '').strip() or None))
        conn.commit()
        flash('Dossier medical ajoute.', 'success')
        return redirect(url_for('pedagogy.medical'))
    students = conn.execute("""
        SELECT id, full_name, class_name FROM students WHERE school_id = ? ORDER BY full_name
    """, (school_id,)).fetchall()
    return render_template('pedagogy/medical_form.html',
                           dossier=None, students=students, **get_common("Ajouter un dossier medical"))

@pedagogy_bp.route('/pedagogie/medical/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_medical(id):
    conn = get_db()
    school_id = session['user']['school_id']
    dossier = conn.execute("SELECT * FROM student_medical_dossiers WHERE id = ? AND school_id = ?",
                           (id, school_id)).fetchone()
    if not dossier:
        flash('Dossier medical introuvable.', 'error')
        return redirect(url_for('pedagogy.medical'))
    if request.method == 'POST':
        conn.execute("""
            UPDATE student_medical_dossiers SET
                blood_type = ?, weight_kg = ?, height_cm = ?, allergies = ?,
                chronic_conditions = ?, medications = ?, vaccinations = ?,
                emergency_contact_name = ?, emergency_contact_phone = ?,
                doctor_name = ?, doctor_phone = ?, notes = ?,
                updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
            WHERE id = ? AND school_id = ?
        """, (request.form.get('blood_type', '').strip() or None,
              request.form.get('weight_kg', '').strip() or None,
              request.form.get('height_cm', '').strip() or None,
              request.form.get('allergies', '').strip() or None,
              request.form.get('chronic_conditions', '').strip() or None,
              request.form.get('medications', '').strip() or None,
              request.form.get('vaccinations', '').strip() or None,
              request.form.get('emergency_contact_name', '').strip() or None,
              request.form.get('emergency_contact_phone', '').strip() or None,
              request.form.get('doctor_name', '').strip() or None,
              request.form.get('doctor_phone', '').strip() or None,
              request.form.get('notes', '').strip() or None,
              id, school_id))
        conn.commit()
        flash('Dossier medical mis a jour.', 'success')
        return redirect(url_for('pedagogy.medical'))
    return render_template('pedagogy/medical_form.html',
                           dossier=dict(dossier), students=[], **get_common("Modifier le dossier medical"))

@pedagogy_bp.route('/pedagogie/medical/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_medical(id):
    conn = get_db()
    school_id = session['user']['school_id']
    dossier = conn.execute("SELECT * FROM student_medical_dossiers WHERE id = ? AND school_id = ?",
                           (id, school_id)).fetchone()
    if dossier:
        conn.execute("DELETE FROM student_medical_dossiers WHERE id = ? AND school_id = ?", (id, school_id))
        conn.commit()
        flash('Dossier medical supprime.', 'success')
    else:
        flash('Dossier medical introuvable.', 'error')
    return redirect(url_for('pedagogy.medical'))

@pedagogy_bp.route('/pedagogie/cahier')
@login_required
@permission_required('pedagogy.view')
def cahier():
    conn = get_db()
    school_id = session['user']['school_id']
    report_type = request.args.get('type', '')
    if report_type not in ('daily', 'weekly', 'monthly', ''):
        report_type = ''
    query = """
        SELECT dr.*, s.photo_url as student_photo
        FROM daily_reports dr
        LEFT JOIN students s ON s.id = dr.student_id
        WHERE dr.school_id = ?
    """
    params = [school_id]
    if report_type:
        query += " AND dr.report_type = ?"
        params.append(report_type)
    query += " ORDER BY dr.report_date DESC, dr.student_name"
    items = conn.execute(query, params).fetchall()
    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('pedagogy/cahier.html',
        items=[dict(i) for i in items],
        students=[dict(s) for s in students],
        current_type=report_type,
        **get_common("Cahier numerique"),
    )

@pedagogy_bp.route('/pedagogie/cahier/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_cahier():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        student_id = request.form.get('student_id', '').strip()
        report_date = request.form.get('report_date', '').strip()
        report_type = request.form.get('report_type', 'daily').strip()
        if report_type not in ('daily', 'weekly', 'monthly'):
            report_type = 'daily'
        week_start = request.form.get('week_start','').strip()
        if not report_date and report_type in ('weekly','monthly'):
            report_date = week_start
        if not student_id or not report_date:
            flash('Eleve et date sont requis.', 'error')
            return redirect(url_for('pedagogy.add_cahier'))

        student = conn.execute("SELECT id, full_name, class_name FROM students WHERE id = ? AND school_id = ?", (student_id, school_id)).fetchone()
        if not student:
            flash('Eleve introuvable.', 'error')
            return redirect(url_for('pedagogy.add_cahier'))

        upload_dir = config.UPLOADS_DIR / 'cahier'
        os.makedirs(upload_dir, exist_ok=True)
        photos = []
        for f in request.files.getlist('photos'):
            if f and f.filename:
                ext = os.path.splitext(f.filename)[1].lower()
                if ext in config.ALLOWED_IMAGE_EXTENSIONS or ext in config.ALLOWED_VIDEO_EXTENSIONS:
                    filename = secure_filename(f"cahier_{school_id}_{int(time.time())}_{len(photos)}{ext}")
                    f.save(os.path.join(upload_dir, filename))
                    photos.append('/static/uploads/cahier/' + filename)
        photos_str = '\n'.join(photos) if photos else None

        if report_type in ('weekly', 'monthly'):
            days = ['lundi','mardi','mercredi','jeudi','vendredi']
            weekly_data = {}
            for section in ('repas','sieste','humeur'):
                weekly_data[section] = {}
                for d in days:
                    val = request.form.get(f'w_{section}_{d}')
                    if val:
                        weekly_data[section][d] = val

            menu_week = {}
            for d in days:
                dej = request.form.get(f'menu_dejeuner_{d}','').strip()
                gou = request.form.get(f'menu_gouter_{d}','').strip()
                if dej or gou:
                    menu_week[d] = {'dejeuner': dej, 'gouter': gou}

            activities_week = {}
            for act in ('comptines','coloriage','jeux_educatifs','lecture','motricite','atelier_creatif'):
                if request.form.get(f'act_{act}'):
                    activities_week[act] = True

            teacher_name = request.form.get('teacher_name','').strip()
            week_start = request.form.get('week_start','').strip()
            week_end = request.form.get('week_end','').strip()
            observations = request.form.get('observations','').strip()
            parent_message = request.form.get('parent_message','').strip()

            conn.execute("""
                INSERT INTO daily_reports (
                    school_id, student_id, student_name, class_name, report_type, report_date,
                    teacher_name, week_start, week_end,
                    weekly_data, menu_week, activities_week,
                    observations, parent_message, photos
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                school_id, int(student_id), student['full_name'], student['class_name'],
                report_type, report_date,
                teacher_name or None, week_start or None, week_end or None,
                json.dumps(weekly_data, ensure_ascii=False),
                json.dumps(menu_week, ensure_ascii=False),
                json.dumps(activities_week, ensure_ascii=False),
                observations or None, parent_message or None,
                photos_str,
            ))
        else:
            conn.execute("""
                INSERT INTO daily_reports (
                    school_id, student_id, student_name, class_name, report_type, report_date,
                    heure_arrivee, heure_depart, presence, humeur, activites, comportement,
                    petit_dejeuner, dejeuner, gouter, quantite_mangee,
                    sieste, heure_sieste, duree_sommeil,
                    temperature, medicaments, allergies, incident, blessure,
                    passage_toilettes, changement_couche, communication_parents, photos
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                school_id, int(student_id), student['full_name'], student['class_name'], report_type, report_date,
                request.form.get('heure_arrivee') or None,
                request.form.get('heure_depart') or None,
                1 if request.form.get('presence') else 0,
                request.form.get('humeur') or None,
                request.form.get('activites') or None,
                request.form.get('comportement') or None,
                1 if request.form.get('petit_dejeuner') else 0,
                1 if request.form.get('dejeuner') else 0,
                1 if request.form.get('gouter') else 0,
                request.form.get('quantite_mangee') or None,
                1 if request.form.get('sieste') else 0,
                request.form.get('heure_sieste') or None,
                request.form.get('duree_sommeil') or None,
                request.form.get('temperature') or None,
                request.form.get('medicaments') or None,
                request.form.get('allergies') or None,
                request.form.get('incident') or None,
                request.form.get('blessure') or None,
                request.form.get('passage_toilettes') or None,
                1 if request.form.get('changement_couche') else 0,
                request.form.get('communication_parents') or None,
                photos_str,
            ))
        conn.commit()
        flash('Rapport ajoute.', 'success')
        return redirect(url_for('pedagogy.cahier'))

    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('pedagogy/cahier_form.html',
        report=None,
        students=[dict(s) for s in students],
        weekly_data=None, menu_week=None, activities_week=None,
        **get_common("Ajouter un rapport"),
    )

@pedagogy_bp.route('/pedagogie/cahier/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_cahier(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    report = conn.execute("SELECT * FROM daily_reports WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not report:
        flash('Rapport introuvable.', 'error')
        return redirect(url_for('pedagogy.cahier'))

    if request.method == 'POST':
        student_id = request.form.get('student_id', '').strip()
        report_date = request.form.get('report_date', '').strip()
        report_type = request.form.get('report_type', 'daily').strip()
        if report_type not in ('daily', 'weekly', 'monthly'):
            report_type = 'daily'
        week_start = request.form.get('week_start','').strip()
        if not report_date and report_type in ('weekly','monthly'):
            report_date = week_start
        if not student_id or not report_date:
            flash('Eleve et date sont requis.', 'error')
            return redirect(url_for('pedagogy.edit_cahier', id=id))

        student = conn.execute("SELECT id, full_name, class_name FROM students WHERE id = ? AND school_id = ?", (student_id, school_id)).fetchone()
        if not student:
            flash('Eleve introuvable.', 'error')
            return redirect(url_for('pedagogy.edit_cahier', id=id))

        upload_dir = config.UPLOADS_DIR / 'cahier'
        os.makedirs(upload_dir, exist_ok=True)
        existing_photos = (report['photos'] or '').split('\n') if report['photos'] else []
        new_photos = []
        for f in request.files.getlist('photos'):
            if f and f.filename:
                ext = os.path.splitext(f.filename)[1].lower()
                if ext in config.ALLOWED_IMAGE_EXTENSIONS or ext in config.ALLOWED_VIDEO_EXTENSIONS:
                    filename = secure_filename(f"cahier_{school_id}_{int(time.time())}_{len(new_photos)}{ext}")
                    f.save(os.path.join(upload_dir, filename))
                    new_photos.append('/static/uploads/cahier/' + filename)
        keep_photos_raw = request.form.get('keep_photos', '')
        keep_photos = [p for p in keep_photos_raw.split('\n') if p] if keep_photos_raw else []
        photos_str = '\n'.join(keep_photos + new_photos) if (keep_photos or new_photos) else None

        if report_type in ('weekly', 'monthly'):
            days = ['lundi','mardi','mercredi','jeudi','vendredi']
            weekly_data = {}
            for section in ('repas','sieste','humeur'):
                weekly_data[section] = {}
                for d in days:
                    val = request.form.get(f'w_{section}_{d}')
                    if val:
                        weekly_data[section][d] = val

            menu_week = {}
            for d in days:
                dej = request.form.get(f'menu_dejeuner_{d}','').strip()
                gou = request.form.get(f'menu_gouter_{d}','').strip()
                if dej or gou:
                    menu_week[d] = {'dejeuner': dej, 'gouter': gou}

            activities_week = {}
            for act in ('comptines','coloriage','jeux_educatifs','lecture','motricite','atelier_creatif'):
                if request.form.get(f'act_{act}'):
                    activities_week[act] = True

            teacher_name = request.form.get('teacher_name','').strip()
            week_start = request.form.get('week_start','').strip()
            week_end = request.form.get('week_end','').strip()
            observations = request.form.get('observations','').strip()
            parent_message = request.form.get('parent_message','').strip()

            conn.execute("""
                UPDATE daily_reports SET
                    student_id=?, student_name=?, class_name=?, report_type=?, report_date=?,
                    teacher_name=?, week_start=?, week_end=?,
                    weekly_data=?, menu_week=?, activities_week=?,
                    observations=?, parent_message=?, photos=?
                WHERE id=?
            """, (
                int(student_id), student['full_name'], student['class_name'],
                report_type, report_date,
                teacher_name or None, week_start or None, week_end or None,
                json.dumps(weekly_data, ensure_ascii=False),
                json.dumps(menu_week, ensure_ascii=False),
                json.dumps(activities_week, ensure_ascii=False),
                observations or None, parent_message or None,
                photos_str, id,
            ))
        else:
            conn.execute("""
                UPDATE daily_reports SET
                    student_id=?, student_name=?, class_name=?, report_type=?, report_date=?,
                    heure_arrivee=?, heure_depart=?, presence=?, humeur=?, activites=?, comportement=?,
                    petit_dejeuner=?, dejeuner=?, gouter=?, quantite_mangee=?,
                    sieste=?, heure_sieste=?, duree_sommeil=?,
                    temperature=?, medicaments=?, allergies=?, incident=?, blessure=?,
                    passage_toilettes=?, changement_couche=?, communication_parents=?, photos=?
                WHERE id=?
            """, (
                int(student_id), student['full_name'], student['class_name'],
                report_type, report_date,
                request.form.get('heure_arrivee') or None,
                request.form.get('heure_depart') or None,
                1 if request.form.get('presence') else 0,
                request.form.get('humeur') or None,
                request.form.get('activites') or None,
                request.form.get('comportement') or None,
                1 if request.form.get('petit_dejeuner') else 0,
                1 if request.form.get('dejeuner') else 0,
                1 if request.form.get('gouter') else 0,
                request.form.get('quantite_mangee') or None,
                1 if request.form.get('sieste') else 0,
                request.form.get('heure_sieste') or None,
                request.form.get('duree_sommeil') or None,
                request.form.get('temperature') or None,
                request.form.get('medicaments') or None,
                request.form.get('allergies') or None,
                request.form.get('incident') or None,
                request.form.get('blessure') or None,
                request.form.get('passage_toilettes') or None,
                1 if request.form.get('changement_couche') else 0,
                request.form.get('communication_parents') or None,
                photos_str,
                id,
            ))
        conn.commit()
        flash('Rapport mis a jour.', 'success')
        return redirect(url_for('pedagogy.cahier'))

    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    report_dict = dict(report)
    parsed_weekly = None
    parsed_menu = None
    parsed_activities = None
    if report_dict.get('weekly_data'):
        try: parsed_weekly = json.loads(report_dict['weekly_data'])
        except: pass
    if report_dict.get('menu_week'):
        try: parsed_menu = json.loads(report_dict['menu_week'])
        except: pass
    if report_dict.get('activities_week'):
        try: parsed_activities = json.loads(report_dict['activities_week'])
        except: pass
    return render_template('pedagogy/cahier_form.html',
        report=report_dict,
        students=[dict(s) for s in students],
        weekly_data=parsed_weekly,
        menu_week=parsed_menu,
        activities_week=parsed_activities,
        **get_common("Modifier le rapport"),
    )

@pedagogy_bp.route('/pedagogie/cahier/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_cahier(id):
    conn = get_db()
    conn.execute("DELETE FROM daily_reports WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "un rapport du cahier numerique", url_for('pedagogy.cahier'), session['user']['school_id'])
    conn.commit()
    flash('Rapport supprime.', 'success')
    return redirect(url_for('pedagogy.cahier'))

def get_common(page_title="Pedagogie"):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    initials = get_user_initials(user['full_name'])
    return dict(user=user, settings=settings, initials=initials, page_title=page_title)

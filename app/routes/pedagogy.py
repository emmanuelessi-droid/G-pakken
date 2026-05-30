import os
import json
from flask import Blueprint, render_template, session, request, redirect, url_for, flash, send_from_directory, jsonify
from werkzeug.utils import secure_filename
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import create_notification, notify_deletion
import config

pedagogy_bp = Blueprint('pedagogy', __name__)

@pedagogy_bp.route('/pedagogie')
@login_required
def index():
    return render_template('pedagogy/index.html', **get_common("Pedagogie"))

@pedagogy_bp.route('/pedagogie/normale')
@login_required
def normale():
    conn = get_db()
    items = conn.execute("SELECT * FROM pedagogie_normal WHERE school_id = ? ORDER BY title", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/normale.html', items=[dict(i) for i in items], **get_common("Enseignement normal"))

@pedagogy_bp.route('/pedagogie/specialisee')
@login_required
def specialisee():
    conn = get_db()
    items = conn.execute("SELECT * FROM pedagogie_special WHERE school_id = ? ORDER BY title", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/specialisee.html', items=[dict(i) for i in items], **get_common("Enseignement specialise"))

@pedagogy_bp.route('/pedagogie/bilan')
@login_required
def bilan():
    conn = get_db()
    rows = conn.execute("""
        SELECT b.*, s.photo_url as student_photo
        FROM bilans_competences b
        LEFT JOIN students s ON b.student_id = s.id
        WHERE b.school_id = ? ORDER BY b.created_at DESC
    """, (session['user']['school_id'],)).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        if d.get('competences'):
            try:
                d['skills'] = json.loads(d['competences'])
            except Exception:
                d['skills'] = []
        else:
            d['skills'] = []
        items.append(d)
    return render_template('pedagogy/bilan.html', items=items, **get_common("Bilan des competences"))

@pedagogy_bp.route('/pedagogie/bilan/add', methods=['GET', 'POST'])
@login_required
def add_bilan():
    school_id = session['user']['school_id']
    conn = get_db()

    if request.method == 'POST':
        student_id = request.form.get('student_id', '').strip()
        period_type = request.form.get('period_type', '').strip()
        period_label = request.form.get('period_label', '').strip()
        teacher_name = request.form.get('teacher_name', '').strip()
        comments = request.form.get('comments', '').strip()
        comportement = request.form.get('comportement', '').strip()
        evolution = request.form.get('evolution', '').strip()
        niveaux_progression = request.form.get('niveaux_progression', '').strip()

        skills = []
        i = 0
        while request.form.get(f'skill_name_{i}'):
            name = request.form.get(f'skill_name_{i}').strip()
            level = request.form.get(f'skill_level_{i}').strip()
            if name:
                skills.append({'skill': name, 'level': level or 'En acquisition'})
            i += 1

        if not student_id or not period_type or not period_label or not skills:
            flash('Eleve, type de periode, libelle et au moins une competence sont requis.', 'error')
            return redirect(url_for('pedagogy.add_bilan'))

        student = conn.execute("SELECT id, full_name, class_name FROM students WHERE id = ? AND school_id = ?", (student_id, school_id)).fetchone()
        if not student:
            flash('Eleve introuvable.', 'error')
            return redirect(url_for('pedagogy.add_bilan'))

        conn.execute("""
            INSERT INTO bilans_competences (school_id, student_id, student_name, class_name, period_type, period_label, competences, comportement, evolution, niveaux_progression, teacher_name, comments)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            school_id, int(student_id), student['full_name'], student['class_name'],
            period_type, period_label, json.dumps(skills, ensure_ascii=False),
            comportement or None, evolution or None, niveaux_progression or None,
            teacher_name or None, comments or None,
        ))
        conn.commit()
        flash('Bilan ajoute.', 'success')
        return redirect(url_for('pedagogy.bilan'))

    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('pedagogy/bilan_form.html',
        students=[dict(s) for s in students],
        **get_common("Ajouter un bilan"),
    )

@pedagogy_bp.route('/pedagogie/bilan/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_bilan(id):
    school_id = session['user']['school_id']
    conn = get_db()
    bilan = conn.execute("SELECT * FROM bilans_competences WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not bilan:
        flash('Bilan introuvable.', 'error')
        return redirect(url_for('pedagogy.bilan'))

    if request.method == 'POST':
        student_id = request.form.get('student_id', '').strip()
        period_type = request.form.get('period_type', '').strip()
        period_label = request.form.get('period_label', '').strip()
        teacher_name = request.form.get('teacher_name', '').strip()
        comments = request.form.get('comments', '').strip()
        comportement = request.form.get('comportement', '').strip()
        evolution = request.form.get('evolution', '').strip()
        niveaux_progression = request.form.get('niveaux_progression', '').strip()

        skills = []
        i = 0
        while request.form.get(f'skill_name_{i}'):
            name = request.form.get(f'skill_name_{i}').strip()
            level = request.form.get(f'skill_level_{i}').strip()
            if name:
                skills.append({'skill': name, 'level': level or 'En acquisition'})
            i += 1

        if not student_id or not period_type or not period_label or not skills:
            flash('Eleve, type de periode, libelle et au moins une competence sont requis.', 'error')
            return redirect(url_for('pedagogy.edit_bilan', id=id))

        student = conn.execute("SELECT id, full_name, class_name FROM students WHERE id = ? AND school_id = ?", (student_id, school_id)).fetchone()
        if not student:
            flash('Eleve introuvable.', 'error')
            return redirect(url_for('pedagogy.edit_bilan', id=id))

        conn.execute("""
            UPDATE bilans_competences SET
                student_id=?, student_name=?, class_name=?, period_type=?, period_label=?,
                competences=?, comportement=?, evolution=?, niveaux_progression=?,
                teacher_name=?, comments=?
            WHERE id=?
        """, (
            int(student_id), student['full_name'], student['class_name'],
            period_type, period_label, json.dumps(skills, ensure_ascii=False),
            comportement or None, evolution or None, niveaux_progression or None,
            teacher_name or None, comments or None, id,
        ))
        conn.commit()
        flash('Bilan mis a jour.', 'success')
        return redirect(url_for('pedagogy.bilan'))

    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    competences = json.loads(bilan['competences']) if bilan.get('competences') else []
    return render_template('pedagogy/bilan_form.html',
        bilan=dict(bilan), students=[dict(s) for s in students], competences=competences,
        **get_common("Modifier le bilan"),
    )

@pedagogy_bp.route('/pedagogie/bilan/delete/<int:id>', methods=['POST'])
@login_required
def delete_bilan(id):
    conn = get_db()
    conn.execute("DELETE FROM bilans_competences WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "un bilan de competences", url_for('pedagogy.bilan'), session['user']['school_id'])
    conn.commit()
    flash('Bilan supprime.', 'success')
    return redirect(url_for('pedagogy.bilan'))

@pedagogy_bp.route('/pedagogie/notes')
@login_required
def notes():
    conn = get_db()
    items = conn.execute("SELECT * FROM student_notes WHERE school_id = ? ORDER BY created_at DESC", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/notes.html', items=[dict(i) for i in items], **get_common("Notes"))

@pedagogy_bp.route('/pedagogie/notes/add', methods=['GET', 'POST'])
@login_required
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
def delete_note(id):
    conn = get_db()
    conn.execute("DELETE FROM student_notes WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "une note", url_for('pedagogy.notes'), session['user']['school_id'])
    conn.commit()
    flash('Note supprimee.', 'success')
    return redirect(url_for('pedagogy.notes'))

@pedagogy_bp.route('/pedagogie/exercices')
@login_required
def exercices():
    conn = get_db()
    items = conn.execute("SELECT * FROM exercices WHERE school_id = ? ORDER BY created_at DESC", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/exercices.html', items=[dict(i) for i in items], **get_common("Espace exercices"))

@pedagogy_bp.route('/pedagogie/exercices/add', methods=['GET', 'POST'])
@login_required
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
            filename = secure_filename(f"exo_{school_id}_{int(__import__('time').time())}{ext}")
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
            filename = secure_filename(f"exo_{school_id}_{int(__import__('time').time())}{ext}")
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
def procedures():
    conn = get_db()
    items = conn.execute("SELECT * FROM procedures WHERE school_id = ? ORDER BY title", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/procedures.html', items=[dict(i) for i in items], **get_common("Procedures"))

@pedagogy_bp.route('/pedagogie/procedures/add', methods=['GET', 'POST'])
@login_required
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
            filename = secure_filename(f"proc_{school_id}_{int(__import__('time').time())}{ext}")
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
            filename = secure_filename(f"proc_{school_id}_{int(__import__('time').time())}{ext}")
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
def cantine():
    conn = get_db()
    items = conn.execute("SELECT * FROM cantine_menus WHERE school_id = ? ORDER BY menu_date DESC, menu_type", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/cantine.html', items=[dict(i) for i in items], **get_common("Cantine"))

@pedagogy_bp.route('/pedagogie/cantine/add', methods=['GET', 'POST'])
@login_required
def add_cantine():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        menu_date = request.form.get('menu_date', '').strip()
        menu_type = request.form.get('menu_type', '')
        entree = request.form.get('entree', '').strip()
        plat_principal = request.form.get('plat_principal', '').strip()
        accompagnement = request.form.get('accompagnement', '').strip()
        dessert = request.form.get('dessert', '').strip()
        notes = request.form.get('notes', '').strip()

        if not menu_date or not plat_principal or not menu_type:
            flash('La date, le type de repas et le plat principal sont obligatoires.', 'error')
            return redirect(url_for('pedagogy.add_cantine'))

        conn.execute(
            "INSERT INTO cantine_menus(school_id, menu_date, menu_type, entree, plat_principal, accompagnement, dessert, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, menu_date, menu_type, entree or None, plat_principal, accompagnement or None, dessert or None, notes or None),
        )
        conn.commit()
        flash('Menu ajoute.', 'success')
        return redirect(url_for('pedagogy.cantine'))

    return render_template('pedagogy/cantine_form.html',
        menu=None,
        **get_common("Ajouter un menu"),
    )

@pedagogy_bp.route('/pedagogie/cantine/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_cantine(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    menu = conn.execute("SELECT * FROM cantine_menus WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not menu:
        flash('Menu introuvable.', 'error')
        return redirect(url_for('pedagogy.cantine'))

    if request.method == 'POST':
        menu_date = request.form.get('menu_date', '').strip()
        menu_type = request.form.get('menu_type', '')
        entree = request.form.get('entree', '').strip()
        plat_principal = request.form.get('plat_principal', '').strip()
        accompagnement = request.form.get('accompagnement', '').strip()
        dessert = request.form.get('dessert', '').strip()
        notes = request.form.get('notes', '').strip()

        if not menu_date or not plat_principal or not menu_type:
            flash('La date, le type de repas et le plat principal sont obligatoires.', 'error')
            return redirect(url_for('pedagogy.edit_cantine', id=id))

        conn.execute(
            "UPDATE cantine_menus SET menu_date=?, menu_type=?, entree=?, plat_principal=?, accompagnement=?, dessert=?, notes=? WHERE id=?",
            (menu_date, menu_type, entree or None, plat_principal, accompagnement or None, dessert or None, notes or None, id),
        )
        conn.commit()
        flash('Menu mis a jour.', 'success')
        return redirect(url_for('pedagogy.cantine'))

    return render_template('pedagogy/cantine_form.html',
        menu=dict(menu),
        **get_common("Modifier le menu"),
    )

@pedagogy_bp.route('/pedagogie/cantine/delete/<int:id>', methods=['POST'])
@login_required
def delete_cantine(id):
    conn = get_db()
    conn.execute("DELETE FROM cantine_menus WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "un menu cantine", url_for('pedagogy.cantine'), session['user']['school_id'])
    conn.commit()
    flash('Menu supprime.', 'success')
    return redirect(url_for('pedagogy.cantine'))

@pedagogy_bp.route('/pedagogie/tarifs')
@login_required
def tarifs():
    conn = get_db()
    items = conn.execute("SELECT * FROM school_tariffs WHERE school_id = ? ORDER BY category, label", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/tarifs.html', items=[dict(i) for i in items], **get_common("Tarifs"))

@pedagogy_bp.route('/pedagogie/tarifs/add', methods=['GET', 'POST'])
@login_required
def add_tarif():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        category = request.form.get('category', '').strip()
        label = request.form.get('label', '').strip()
        amount = request.form.get('amount', '0')
        period = request.form.get('period', 'annuel')
        description = request.form.get('description', '').strip()

        if not category or not label:
            flash('La categorie et le libelle sont requis.', 'error')
            return redirect(url_for('pedagogy.add_tarif'))

        try:
            amount = float(amount) if amount else 0
        except ValueError:
            amount = 0

        conn.execute(
            "INSERT INTO school_tariffs(school_id, category, label, amount, period, description) VALUES (?, ?, ?, ?, ?, ?)",
            (school_id, category, label, amount, period, description or None),
        )
        conn.commit()
        flash('Tarif ajoute avec succes.', 'success')
        return redirect(url_for('pedagogy.tarifs'))

    return render_template('pedagogy/tarif_form.html',
        item=None,
        **get_common("Ajouter un tarif"),
    )

@pedagogy_bp.route('/pedagogie/tarifs/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_tarif(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    item = conn.execute("SELECT * FROM school_tariffs WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not item:
        flash('Tarif introuvable.', 'error')
        return redirect(url_for('pedagogy.tarifs'))

    if request.method == 'POST':
        category = request.form.get('category', '').strip()
        label = request.form.get('label', '').strip()
        amount = request.form.get('amount', '0')
        period = request.form.get('period', 'annuel')
        description = request.form.get('description', '').strip()

        if not category or not label:
            flash('La categorie et le libelle sont requis.', 'error')
            return redirect(url_for('pedagogy.edit_tarif', id=id))

        try:
            amount = float(amount) if amount else 0
        except ValueError:
            amount = 0

        conn.execute(
            "UPDATE school_tariffs SET category=?, label=?, amount=?, period=?, description=? WHERE id=?",
            (category, label, amount, period, description or None, id),
        )
        conn.commit()
        flash('Tarif mis a jour.', 'success')
        return redirect(url_for('pedagogy.tarifs'))

    return render_template('pedagogy/tarif_form.html',
        item=dict(item),
        **get_common("Modifier le tarif"),
    )

@pedagogy_bp.route('/pedagogie/tarifs/delete/<int:id>', methods=['POST'])
@login_required
def delete_tarif(id):
    conn = get_db()
    conn.execute("DELETE FROM school_tariffs WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "un tarif", url_for('pedagogy.tarifs'), session['user']['school_id'])
    conn.commit()
    flash('Tarif supprime.', 'success')
    return redirect(url_for('pedagogy.tarifs'))

@pedagogy_bp.route('/pedagogie/dossiers')
@login_required
def dossiers():
    conn = get_db()
    items = conn.execute("SELECT * FROM admission_dossiers WHERE school_id = ? ORDER BY order_index", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/dossiers.html', items=[dict(i) for i in items], **get_common("Documents d'inscription"))

@pedagogy_bp.route('/pedagogie/dossiers/add', methods=['GET', 'POST'])
@login_required
def add_dossier():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        document_name = request.form.get('document_name', '').strip()
        category = request.form.get('category', '').strip()
        description = request.form.get('description', '').strip()
        is_required = 1 if request.form.get('is_required') else 0
        order_index = request.form.get('order_index', 0)
        notes = request.form.get('notes', '').strip()

        if not document_name or not category:
            flash('Le nom du document et la categorie sont requis.', 'error')
            return redirect(url_for('pedagogy.add_dossier'))

        conn.execute(
            "INSERT INTO admission_dossiers(school_id, document_name, category, description, is_required, order_index, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (school_id, document_name, category, description, is_required, order_index, notes or None),
        )
        conn.commit()
        flash('Document ajoute avec succes.', 'success')
        return redirect(url_for('pedagogy.dossiers'))

    return render_template('pedagogy/dossier_form.html',
        item=None,
        **get_common("Ajouter un document"),
    )

@pedagogy_bp.route('/pedagogie/dossiers/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_dossier(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    item = conn.execute("SELECT * FROM admission_dossiers WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not item:
        flash('Document introuvable.', 'error')
        return redirect(url_for('pedagogy.dossiers'))

    if request.method == 'POST':
        document_name = request.form.get('document_name', '').strip()
        category = request.form.get('category', '').strip()
        description = request.form.get('description', '').strip()
        is_required = 1 if request.form.get('is_required') else 0
        order_index = request.form.get('order_index', 0)
        notes = request.form.get('notes', '').strip()

        if not document_name or not category:
            flash('Le nom du document et la categorie sont requis.', 'error')
            return redirect(url_for('pedagogy.edit_dossier', id=id))

        conn.execute(
            "UPDATE admission_dossiers SET document_name=?, category=?, description=?, is_required=?, order_index=?, notes=? WHERE id=?",
            (document_name, category, description, is_required, order_index, notes or None, id),
        )
        conn.commit()
        flash('Document mis a jour.', 'success')
        return redirect(url_for('pedagogy.dossiers'))

    return render_template('pedagogy/dossier_form.html',
        item=dict(item),
        **get_common("Modifier le document"),
    )

@pedagogy_bp.route('/pedagogie/dossiers/delete/<int:id>', methods=['POST'])
@login_required
def delete_dossier(id):
    conn = get_db()
    conn.execute("DELETE FROM admission_dossiers WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "un document d'inscription", url_for('pedagogy.dossiers'), session['user']['school_id'])
    conn.commit()
    flash('Document supprime.', 'success')
    return redirect(url_for('pedagogy.dossiers'))

@pedagogy_bp.route('/pedagogie/medical')
@login_required
def medical():
    conn = get_db()
    items = conn.execute("SELECT * FROM student_medical_dossiers WHERE school_id = ? ORDER BY student_name", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/medical.html', items=[dict(i) for i in items], **get_common("Dossiers medicaux"))

@pedagogy_bp.route('/pedagogie/medical/admission-data/<int:student_id>')
@login_required
def admission_medical_data(student_id):
    conn = get_db()
    school_id = session['user']['school_id']
    student = conn.execute("SELECT full_name, class_name FROM students WHERE id=? AND school_id=?", (student_id, school_id)).fetchone()
    if not student:
        return jsonify({})

    admission = conn.execute(
        "SELECT * FROM admissions WHERE student_name=? AND class_name=? AND school_id=? AND status='approved' ORDER BY created_at DESC LIMIT 1",
        (student['full_name'], student['class_name'], school_id),
    ).fetchone()
    if not admission:
        return jsonify({})

    emergency_name = ''
    emergency_phone = ''
    try:
        ec = json.loads(admission['emergency_contacts']) if admission['emergency_contacts'] else []
        if ec and isinstance(ec, list) and len(ec) > 0:
            emergency_name = ec[0].get('name', '')
            emergency_phone = ec[0].get('contact', '')
    except (json.JSONDecodeError, TypeError, IndexError):
        pass

    vaccinations = []
    if admission['vaccines_obligatory']:
        vaccinations.append(f"Vaccins obligatoires: {admission['vaccines_obligatory']}")
    if admission['vaccines_uptodate']:
        vaccinations.append(f"A jour: {admission['vaccines_uptodate']}")

    notes_parts = []
    if admission['medications_side_effects']:
        notes_parts.append(f"Effets secondaires: {admission['medications_side_effects']}")
    if admission['has_medical_dispositions']:
        notes_parts.append(f"Dispositions: {admission['medical_dispositions_details']}")
    if admission['other_health_issues']:
        notes_parts.append(f"Autres: {admission['other_health_issues']}")

    data = {
        'weight_kg': admission['medical_weight'],
        'height_cm': admission['medical_height'],
        'allergies': admission['allergies_details'],
        'chronic_conditions': admission['health_problems_details'],
        'medications': admission['medications_details'],
        'vaccinations': '; '.join(vaccinations) if vaccinations else '',
        'emergency_contact_name': emergency_name,
        'emergency_contact_phone': emergency_phone,
        'doctor_name': admission['doctor_name'],
        'doctor_phone': admission['doctor_phone'],
        'notes': '; '.join(n for n in notes_parts if n),
    }
    return jsonify(data)

@pedagogy_bp.route('/pedagogie/medical/add', methods=['GET', 'POST'])
@login_required
def add_medical():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        student_id = request.form.get('student_id')
        blood_type = request.form.get('blood_type', '').strip()
        weight_kg = request.form.get('weight_kg', '').strip()
        height_cm = request.form.get('height_cm', '').strip()
        allergies = request.form.get('allergies', '').strip()
        chronic_conditions = request.form.get('chronic_conditions', '').strip()
        medications = request.form.get('medications', '').strip()
        vaccinations = request.form.get('vaccinations', '').strip()
        emergency_contact_name = request.form.get('emergency_contact_name', '').strip()
        emergency_contact_phone = request.form.get('emergency_contact_phone', '').strip()
        doctor_name = request.form.get('doctor_name', '').strip()
        doctor_phone = request.form.get('doctor_phone', '').strip()
        notes = request.form.get('notes', '').strip()

        if not student_id:
            flash('Veuillez selectionner un eleve.', 'error')
            return redirect(url_for('pedagogy.add_medical'))

        student = conn.execute("SELECT id, full_name, class_name, birth_date FROM students WHERE id = ? AND school_id = ?", (student_id, school_id)).fetchone()
        if not student:
            flash('Eleve introuvable.', 'error')
            return redirect(url_for('pedagogy.add_medical'))

        existing = conn.execute("SELECT id FROM student_medical_dossiers WHERE student_id = ? AND school_id = ?", (student_id, school_id)).fetchone()
        if existing:
            flash('Cet eleve a deja un dossier medical. Modifiez-le plutot.', 'error')
            return redirect(url_for('pedagogy.edit_medical', id=existing['id']))

        conn.execute("""
            INSERT INTO student_medical_dossiers(school_id, student_id, student_name, class_name, birth_date,
                blood_type, weight_kg, height_cm, allergies, chronic_conditions, medications, vaccinations,
                emergency_contact_name, emergency_contact_phone, doctor_name, doctor_phone, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            school_id, student_id, student['full_name'], student['class_name'], student['birth_date'],
            blood_type or None, float(weight_kg) if weight_kg else None, float(height_cm) if height_cm else None,
            allergies or None, chronic_conditions or None, medications or None, vaccinations or None,
            emergency_contact_name or None, emergency_contact_phone or None, doctor_name or None, doctor_phone or None,
            notes or None,
        ))
        conn.commit()
        flash('Dossier medical ajoute.', 'success')
        return redirect(url_for('pedagogy.medical'))

    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('pedagogy/medical_form.html',
        dossier=None,
        students=[dict(s) for s in students],
        **get_common("Ajouter un dossier medical"),
    )

@pedagogy_bp.route('/pedagogie/medical/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_medical(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    dossier = conn.execute("SELECT * FROM student_medical_dossiers WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not dossier:
        flash('Dossier medical introuvable.', 'error')
        return redirect(url_for('pedagogy.medical'))

    if request.method == 'POST':
        blood_type = request.form.get('blood_type', '').strip()
        weight_kg = request.form.get('weight_kg', '').strip()
        height_cm = request.form.get('height_cm', '').strip()
        allergies = request.form.get('allergies', '').strip()
        chronic_conditions = request.form.get('chronic_conditions', '').strip()
        medications = request.form.get('medications', '').strip()
        vaccinations = request.form.get('vaccinations', '').strip()
        emergency_contact_name = request.form.get('emergency_contact_name', '').strip()
        emergency_contact_phone = request.form.get('emergency_contact_phone', '').strip()
        doctor_name = request.form.get('doctor_name', '').strip()
        doctor_phone = request.form.get('doctor_phone', '').strip()
        notes = request.form.get('notes', '').strip()

        conn.execute("""
            UPDATE student_medical_dossiers SET
                blood_type=?, weight_kg=?, height_cm=?, allergies=?, chronic_conditions=?,
                medications=?, vaccinations=?, emergency_contact_name=?, emergency_contact_phone=?,
                doctor_name=?, doctor_phone=?, notes=?, updated_at=strftime('%Y-%m-%d %H:%M:%S','now')
            WHERE id=?
        """, (
            blood_type or None, float(weight_kg) if weight_kg else None, float(height_cm) if height_cm else None,
            allergies or None, chronic_conditions or None, medications or None, vaccinations or None,
            emergency_contact_name or None, emergency_contact_phone or None, doctor_name or None,
            doctor_phone or None, notes or None, id,
        ))
        conn.commit()
        flash('Dossier medical mis a jour.', 'success')
        return redirect(url_for('pedagogy.medical'))

    return render_template('pedagogy/medical_form.html',
        dossier=dict(dossier),
        students=[],
        **get_common("Modifier le dossier medical"),
    )

@pedagogy_bp.route('/pedagogie/medical/delete/<int:id>', methods=['POST'])
@login_required
def delete_medical(id):
    conn = get_db()
    conn.execute("DELETE FROM student_medical_dossiers WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "un dossier medical", url_for('pedagogy.medical'), session['user']['school_id'])
    conn.commit()
    flash('Dossier medical supprime.', 'success')
    return redirect(url_for('pedagogy.medical'))

@pedagogy_bp.route('/pedagogie/cahier')
@login_required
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
                    filename = secure_filename(f"cahier_{school_id}_{int(__import__('time').time())}_{len(photos)}{ext}")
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
                    filename = secure_filename(f"cahier_{school_id}_{int(__import__('time').time())}_{len(new_photos)}{ext}")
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

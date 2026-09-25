import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, send_from_directory
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from app.helpers import generate_matricule
from helpers import notify_deletion
import config

students_bp = Blueprint('students', __name__)

def _classify_student(class_name):
    cn = (class_name or '').lower().strip()
    if not cn:
        return 'Autres'
    # Creche
    if any(k in cn for k in ('creche', 'crèche', 'nourisson', 'nourrisson', 'baby')):
        return 'Creche'
    # Garderie
    if 'garderie' in cn:
        return 'Garderie'
    # Education specialisee
    if any(k in cn for k in ('special', 'spécial', 'specialise')):
        return 'Education specialisee'
    # Prescolaire
    if cn in ('ps', 'petite section') or cn.startswith('ps'):
        return 'Prescolaire - PS'
    if cn in ('ms', 'moyenne section') or cn.startswith('ms'):
        return 'Prescolaire - MS'
    if cn in ('gs', 'grande section') or cn.startswith('gs'):
        return 'Prescolaire - GS'
    # Primaire
    if any(k in cn for k in ('cp', 'ce1', 'ce2', 'cm1', 'cm2', 'ci', 'primaire', 'cours preparatoire', 'cours elementaire', 'cours moyen', '11', 'ce', 'cm')):
        return 'Primaire'
    return 'Autres'

@students_bp.route('/students')
@login_required
@permission_required('students.view')
def list_students():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    students = conn.execute(
        "SELECT s.*, p.full_name as parent_name FROM students s LEFT JOIN parents p ON s.parent_id = p.id WHERE s.school_id = ? ORDER BY s.full_name",
        (school_id,),
    ).fetchall()
    students = [dict(s) for s in students]
    # Group by category
    groups = {}
    category_order = ['Creche', 'Garderie', 'Prescolaire - PS', 'Prescolaire - MS', 'Prescolaire - GS', 'Primaire', 'Education specialisee', 'Autres']
    for cat in category_order:
        groups[cat] = []
    for s in students:
        cat = _classify_student(s.get('class_name', ''))
        groups.setdefault(cat, []).append(s)
    # Filter out empty groups
    groups = {k: v for k, v in groups.items() if v}
    return render_template('students/list.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Enfants',
        students=students,
        students_by_category=groups,
    )

@students_bp.route('/students/add', methods=['GET', 'POST'])
@login_required
@permission_required('students.manage')
def add_student():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        class_name = request.form.get('class_name', '').strip()
        birth_date = request.form.get('birth_date', '').strip()
        gender = request.form.get('gender', '').strip()
        parent_id = request.form.get('parent_id', '')
        education_type = request.form.get('education_type', 'normal').strip()
        cur = conn.execute(
            "INSERT INTO students(school_id, full_name, class_name, birth_date, gender, parent_id, education_type) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (school_id, full_name, class_name, birth_date, gender or None, int(parent_id) if parent_id.isdigit() else 1, education_type),
        )
        student_id = cur.lastrowid
        matricule = generate_matricule(conn, school_id, class_name)
        if matricule:
            conn.execute("UPDATE students SET matricule=? WHERE id=?", (matricule, student_id))

        photo = request.files.get('photo')
        if photo and photo.filename:
            upload_dir = config.UPLOADS_DIR / 'students'
            os.makedirs(upload_dir, exist_ok=True)
            ext = os.path.splitext(photo.filename)[1].lower()
            if ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
                filename = secure_filename(f"student_{student_id}{ext}")
                photo.save(os.path.join(upload_dir, filename))
                conn.execute("UPDATE students SET photo_url=? WHERE id=?", ('/static/uploads/students/' + filename, student_id))

        conn.commit()
        flash('Eleve ajoute avec succes.', 'success')
        return redirect(url_for('students.list_students'))

    parents = conn.execute("SELECT id, full_name FROM parents WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('students/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Ajouter un eleve',
        parents=[dict(p) for p in parents],
        student=None,
    )

@students_bp.route('/students/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('students.manage')
def edit_student(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        class_name = request.form.get('class_name', '').strip()
        birth_date = request.form.get('birth_date', '').strip()
        gender = request.form.get('gender', '').strip()
        parent_id = request.form.get('parent_id', '')

        photo = request.files.get('photo')
        photo_url = None
        if photo and photo.filename:
            upload_dir = config.UPLOADS_DIR / 'students'
            os.makedirs(upload_dir, exist_ok=True)
            ext = os.path.splitext(photo.filename)[1].lower()
            if ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
                filename = secure_filename(f"student_{id}{ext}")
                photo.save(os.path.join(upload_dir, filename))
                photo_url = '/static/uploads/students/' + filename

        education_type = request.form.get('education_type', 'normal').strip()
        if photo_url:
            conn.execute(
                "UPDATE students SET full_name=?, class_name=?, birth_date=?, gender=?, parent_id=?, education_type=?, photo_url=? WHERE id=? AND school_id=?",
                (full_name, class_name, birth_date, gender or None, int(parent_id) if parent_id.isdigit() else 1, education_type, photo_url, id, school_id),
            )
        else:
            conn.execute(
                "UPDATE students SET full_name=?, class_name=?, birth_date=?, gender=?, parent_id=?, education_type=? WHERE id=? AND school_id=?",
                (full_name, class_name, birth_date, gender or None, int(parent_id) if parent_id.isdigit() else 1, education_type, id, school_id),
            )
        conn.commit()
        flash('Eleve modifie avec succes.', 'success')
        return redirect(url_for('students.list_students'))

    student = conn.execute("SELECT * FROM students WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not student:
        flash('Eleve introuvable.', 'error')
        return redirect(url_for('students.list_students'))
    parents = conn.execute("SELECT id, full_name FROM parents WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('students/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Modifier un eleve',
        student=dict(student),
        parents=[dict(p) for p in parents],
    )

@students_bp.route('/students/profile/<int:id>')
@login_required
@permission_required('students.view')
def profile(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    student = conn.execute(
        "SELECT s.*, p.full_name as parent_name, p.phone as parent_phone, p.email as parent_email, p.address as parent_address FROM students s LEFT JOIN parents p ON s.parent_id = p.id WHERE s.id = ? AND s.school_id = ?",
        (id, school_id),
    ).fetchone()
    if not student:
        flash('Eleve introuvable.', 'error')
        return redirect(url_for('students.list_students'))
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
        page_title='Profil eleve',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        student=dict(student),
        payments=[dict(p) for p in payments],
        medical=dict(medical) if medical else None,
        documents=[dict(d) for d in documents],
        notes=[dict(n) for n in notes],
        csrf_token=session.get('_csrf_token', ''),
    )

@students_bp.route('/students/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('students.manage')
def delete_student(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM students WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "un eleve", url_for('students.list_students'), session['user']['school_id'])
    conn.commit()
    flash('Eleve supprime.', 'success')
    return redirect(url_for('students.list_students'))

@students_bp.route('/students/documents/upload/<int:student_id>', methods=['POST'])
@login_required
@permission_required('students.manage')
def upload_document(student_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    student = conn.execute("SELECT * FROM students WHERE id = ? AND school_id = ?", (student_id, school_id)).fetchone()
    if not student:
        flash('Eleve introuvable.', 'error')
        return redirect(url_for('students.list_students'))

    file = request.files.get('file')
    if not file or not file.filename:
        flash('Aucun fichier selectionne.', 'error')
        return redirect(url_for('students.profile', id=student_id))

    category = request.form.get('category', 'autre').strip()
    description = request.form.get('description', '').strip()
    ext = os.path.splitext(file.filename)[1].lower()
    allowed = {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.jpg', '.jpeg', '.png', '.gif', '.webp', '.txt', '.csv', '.zip'}
    if ext not in allowed:
        flash('Type de fichier non autorise.', 'error')
        return redirect(url_for('students.profile', id=student_id))

    upload_dir = config.UPLOADS_DIR / 'student_documents'
    os.makedirs(upload_dir, exist_ok=True)
    safe_name = secure_filename(f"student_{student_id}_{int(__import__('time').time())}{ext}")
    file.save(os.path.join(upload_dir, safe_name))

    file_size = os.path.getsize(os.path.join(upload_dir, safe_name))
    conn.execute(
        "INSERT INTO student_documents (school_id, student_id, file_name, file_path, file_size, category, description, uploaded_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (school_id, student_id, file.filename, '/static/uploads/student_documents/' + safe_name, file_size, category, description, user['full_name']),
    )
    conn.commit()
    flash('Document ajoute avec succes.', 'success')
    return redirect(url_for('students.profile', id=student_id))

@students_bp.route('/students/documents/edit/<int:doc_id>', methods=['POST'])
@login_required
@permission_required('students.manage')
def edit_document(doc_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    doc = conn.execute("SELECT * FROM student_documents WHERE id = ? AND school_id = ?", (doc_id, school_id)).fetchone()
    if not doc:
        flash('Document introuvable.', 'error')
        return redirect(url_for('students.list_students'))
    category = request.form.get('category', 'autre').strip()
    description = request.form.get('description', '').strip()
    conn.execute("UPDATE student_documents SET category=?, description=? WHERE id=?", (category, description, doc_id))
    conn.commit()
    flash('Document modifie.', 'success')
    return redirect(url_for('students.profile', id=doc['student_id']))

@students_bp.route('/students/documents/delete/<int:doc_id>', methods=['POST'])
@login_required
@permission_required('students.manage')
def delete_document(doc_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    doc = conn.execute("SELECT * FROM student_documents WHERE id = ? AND school_id = ?", (doc_id, school_id)).fetchone()
    if not doc:
        flash('Document introuvable.', 'error')
        return redirect(url_for('students.list_students'))
    file_path = os.path.join(config.UPLOADS_DIR, 'student_documents', os.path.basename(doc['file_path']))
    if os.path.exists(file_path):
        os.remove(file_path)
    conn.execute("DELETE FROM student_documents WHERE id = ?", (doc_id,))
    conn.commit()
    flash('Document supprime.', 'success')
    return redirect(url_for('students.profile', id=doc['student_id']))

@students_bp.route('/students/documents/download/<int:doc_id>')
@login_required
def download_document(doc_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    doc = conn.execute("SELECT * FROM student_documents WHERE id = ? AND school_id = ?", (doc_id, school_id)).fetchone()
    if not doc:
        flash('Document introuvable.', 'error')
        return redirect(url_for('students.list_students'))
    if user['role'] == 'parent':
        child = conn.execute(
            "SELECT 1 FROM students s JOIN parents p ON s.parent_id=p.id WHERE s.id=? AND p.id=?",
            (doc['student_id'], user.get('linked_parent_id'))).fetchone()
        if not child:
            flash('Acces refuse.', 'error')
            return redirect(url_for('parents_space.index'))
    directory = config.UPLOADS_DIR / 'student_documents'
    return send_from_directory(directory, os.path.basename(doc['file_path']), as_attachment=True, download_name=doc['file_name'])

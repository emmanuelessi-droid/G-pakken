import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.utils import secure_filename
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from app.helpers import esc, generate_matricule
from helpers import notify_deletion
import config

students_bp = Blueprint('students', __name__)

@students_bp.route('/students')
@login_required
def list_students():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    students = conn.execute(
        "SELECT s.*, p.full_name as parent_name FROM students s LEFT JOIN parents p ON s.parent_id = p.id WHERE s.school_id = ? ORDER BY s.full_name",
        (school_id,),
    ).fetchall()
    return render_template('students/list.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Enfants',
        students=[dict(s) for s in students],
    )

@students_bp.route('/students/add', methods=['GET', 'POST'])
@login_required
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
        cur = conn.execute(
            "INSERT INTO students(school_id, full_name, class_name, birth_date, gender, parent_id) VALUES (?, ?, ?, ?, ?, ?)",
            (school_id, full_name, class_name, birth_date, gender or None, int(parent_id) if parent_id.isdigit() else 1),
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
                filename = f"student_{student_id}{ext}"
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
                filename = f"student_{id}{ext}"
                photo.save(os.path.join(upload_dir, filename))
                photo_url = '/static/uploads/students/' + filename

        if photo_url:
            conn.execute(
                "UPDATE students SET full_name=?, class_name=?, birth_date=?, gender=?, parent_id=?, photo_url=? WHERE id=? AND school_id=?",
                (full_name, class_name, birth_date, gender or None, int(parent_id) if parent_id.isdigit() else 1, photo_url, id, school_id),
            )
        else:
            conn.execute(
                "UPDATE students SET full_name=?, class_name=?, birth_date=?, gender=?, parent_id=? WHERE id=? AND school_id=?",
                (full_name, class_name, birth_date, gender or None, int(parent_id) if parent_id.isdigit() else 1, id, school_id),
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
    return render_template('students/profile.html',
        page_title='Profil eleve',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        student=dict(student),
        payments=[dict(p) for p in payments],
        medical=dict(medical) if medical else None,
    )

@students_bp.route('/students/delete/<int:id>', methods=['POST'])
@login_required
def delete_student(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM students WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "un eleve", url_for('students.list_students'), session['user']['school_id'])
    conn.commit()
    flash('Eleve supprime.', 'success')
    return redirect(url_for('students.list_students'))

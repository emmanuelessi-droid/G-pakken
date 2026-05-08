from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from app.helpers import esc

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
        parent_id = request.form.get('parent_id', '')
        conn.execute(
            "INSERT INTO students(school_id, full_name, class_name, birth_date, parent_id) VALUES (?, ?, ?, ?, ?)",
            (school_id, full_name, class_name, birth_date, int(parent_id) if parent_id.isdigit() else 1),
        )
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
        parent_id = request.form.get('parent_id', '')
        conn.execute(
            "UPDATE students SET full_name=?, class_name=?, birth_date=?, parent_id=? WHERE id=? AND school_id=?",
            (full_name, class_name, birth_date, int(parent_id) if parent_id.isdigit() else 1, id, school_id),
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

@students_bp.route('/students/delete/<int:id>', methods=['POST'])
@login_required
def delete_student(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM students WHERE id = ? AND school_id = ?", (id, school_id))
    conn.commit()
    flash('Eleve supprime.', 'success')
    return redirect(url_for('students.list_students'))

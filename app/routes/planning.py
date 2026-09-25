import os
import time
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import notify_deletion
import config

planning_bp = Blueprint('planning', __name__)

@planning_bp.route('/planning-activites')
@login_required
@permission_required('planning.view')
def index():
    return render_template('planning/index.html', **get_common("Planning et activites"))

@planning_bp.route('/planning')
@login_required
@permission_required('planning.view')
def planning():
    conn = get_db()
    items = conn.execute("SELECT * FROM planning WHERE school_id = ? ORDER BY day_of_week, time_start", (session['user']['school_id'],)).fetchall()
    return render_template('planning/planning.html', items=[dict(i) for i in items], **get_common("Planning"))

@planning_bp.route('/planning/add', methods=['GET', 'POST'])
@login_required
@permission_required('planning.manage')
def add_planning():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    initials = get_user_initials(user['full_name'])
    conn = get_db()

    if request.method == 'POST':
        day_of_week = request.form.get('day_of_week', '').strip()
        time_start = request.form.get('time_start', '').strip()
        time_end = request.form.get('time_end', '').strip()
        subject = request.form.get('subject', '').strip()
        class_name = request.form.get('class_name', '').strip()
        teacher_name = request.form.get('teacher_name', '').strip()

        if not all([day_of_week, time_start, time_end, subject, class_name]):
            flash('Tous les champs sauf professeur sont obligatoires.', 'error')
            return redirect(url_for('planning.add_planning'))

        conn.execute(
            "INSERT INTO planning(school_id, day_of_week, time_start, time_end, subject, class_name, teacher_name) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (school_id, day_of_week, time_start, time_end, subject, class_name, teacher_name or None),
        )
        conn.commit()
        flash('Cours ajoute au planning.', 'success')
        return redirect(url_for('planning.planning'))

    staff_list = conn.execute(
        "SELECT id, full_name FROM staff WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    return render_template('planning/form.html',
        page_title='Ajouter un cours',
        user=user, settings=settings,
        initials=initials,
        staff_list=[dict(s) for s in staff_list],
    )

@planning_bp.route('/activities')
@login_required
@permission_required('planning.view')
def activities():
    conn = get_db()
    items = conn.execute("SELECT * FROM activities WHERE school_id = ? ORDER BY date DESC", (session['user']['school_id'],)).fetchall()
    return render_template('planning/activities.html', items=[dict(i) for i in items], **get_common("Activites"))

@planning_bp.route('/activities/add', methods=['GET', 'POST'])
@login_required
@permission_required('planning.manage')
def add_activity():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        date = request.form.get('date', '').strip()
        activity_type = request.form.get('activity_type', '').strip()
        photo = request.files.get('photo')

        if not all([title, date]):
            flash('Le titre et la date sont obligatoires.', 'error')
            return redirect(url_for('planning.add_activity'))

        image_url = None
        if photo and photo.filename:
            ext = os.path.splitext(photo.filename)[1].lower()
            if ext not in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
                flash('Format non autorise. Utilisez JPG, PNG, GIF ou WebP.', 'error')
                return redirect(url_for('planning.add_activity'))
            upload_dir = config.UPLOADS_DIR / 'activities'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"activity_{school_id}_{int(time.time())}{ext}")
            photo.save(os.path.join(upload_dir, filename))
            image_url = '/static/uploads/activities/' + filename

        conn.execute(
            "INSERT INTO activities(school_id, title, description, date, activity_type, image_url) VALUES (?, ?, ?, ?, ?, ?)",
            (school_id, title, description, date, activity_type or None, image_url),
        )
        conn.commit()
        flash('Activite ajoutee.', 'success')
        return redirect(url_for('planning.activities'))

    return render_template('planning/activity_form.html',
        activity=None,
        **get_common("Ajouter une activite"),
    )

@planning_bp.route('/activities/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('planning.manage')
def edit_activity(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    activity = conn.execute(
        "SELECT * FROM activities WHERE id = ? AND school_id = ?",
        (id, school_id),
    ).fetchone()

    if not activity:
        flash('Activite introuvable.', 'error')
        return redirect(url_for('planning.activities'))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        date = request.form.get('date', '').strip()
        activity_type = request.form.get('activity_type', '').strip()
        photo = request.files.get('photo')

        if not all([title, date]):
            flash('Le titre et la date sont obligatoires.', 'error')
            return redirect(url_for('planning.edit_activity', id=id))

        image_url = activity['image_url']
        if photo and photo.filename:
            ext = os.path.splitext(photo.filename)[1].lower()
            if ext not in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
                flash('Format non autorise. Utilisez JPG, PNG, GIF ou WebP.', 'error')
                return redirect(url_for('planning.edit_activity', id=id))
            upload_dir = config.UPLOADS_DIR / 'activities'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"activity_{school_id}_{int(time.time())}{ext}")
            photo.save(os.path.join(upload_dir, filename))
            image_url = '/static/uploads/activities/' + filename

        conn.execute(
            "UPDATE activities SET title=?, description=?, date=?, activity_type=?, image_url=? WHERE id=?",
            (title, description, date, activity_type or None, image_url, id),
        )
        conn.commit()
        flash('Activite mise a jour.', 'success')
        return redirect(url_for('planning.activities'))

    return render_template('planning/activity_form.html',
        activity=dict(activity),
        **get_common("Modifier l'activite"),
    )

@planning_bp.route('/activities/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('planning.manage')
def delete_activity(id):
    conn = get_db()
    item = conn.execute("SELECT * FROM activities WHERE id = ? AND school_id = ?", (id, session['user']['school_id'])).fetchone()
    if item and item['image_url']:
        image_path = os.path.join(config.STATIC_DIR, 'uploads', 'activities', os.path.basename(item['image_url']))
        if os.path.exists(image_path):
            os.remove(image_path)
    conn.execute("DELETE FROM activities WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "une activite", url_for('planning.activities'), session['user']['school_id'])
    conn.commit()
    flash('Activite supprimee.', 'success')
    return redirect(url_for('planning.activities'))

def get_common(page_title="Planning et activites"):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    initials = get_user_initials(user['full_name'])
    return dict(user=user, settings=settings, initials=initials, page_title=page_title)

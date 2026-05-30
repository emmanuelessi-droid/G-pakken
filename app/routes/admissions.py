import os
import shutil
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.utils import secure_filename
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from app.helpers import generate_matricule
from helpers import notify_deletion
import config

admissions_bp = Blueprint('admissions', __name__)
UPLOAD_FOLDER = str(config.UPLOADS_DIR / 'admissions')

@admissions_bp.route('/admissions')
@login_required
def list_admissions():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("SELECT * FROM admissions WHERE school_id = ? ORDER BY created_at DESC", (school_id,)).fetchall()
    return render_template('admissions/list.html',
        page_title='Inscriptions',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        admissions=[dict(a) for a in items],
    )

@admissions_bp.route('/admissions/add', methods=['GET', 'POST'])
@login_required
def add_admission():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        student_name = request.form.get('student_name', '').strip()
        class_name = request.form.get('class_name', '').strip()
        birth_date = request.form.get('birth_date', '').strip()
        gender = request.form.get('gender', '').strip()
        languages = request.form.get('languages', '').strip()
        admission_date = request.form.get('admission_date', '').strip()
        attendance_days = ','.join(request.form.getlist('attendance_days'))
        father_name = request.form.get('father_name', '').strip()
        father_address = request.form.get('father_address', '').strip()
        father_email = request.form.get('father_email', '').strip()
        father_mobile = request.form.get('father_mobile', '').strip()
        father_phone = request.form.get('father_phone', '').strip()
        father_job = request.form.get('father_job', '').strip()
        father_employer = request.form.get('father_employer', '').strip()
        father_employer_phone = request.form.get('father_employer_phone', '').strip()
        father_spouse_name = request.form.get('father_spouse_name', '').strip()
        mother_married_name = request.form.get('mother_married_name', '').strip()
        mother_firstname = request.form.get('mother_firstname', '').strip()
        mother_maiden_name = request.form.get('mother_maiden_name', '').strip()
        mother_address = request.form.get('mother_address', '').strip()
        mother_mobile = request.form.get('mother_mobile', '').strip()
        mother_phone = request.form.get('mother_phone', '').strip()
        mother_email = request.form.get('mother_email', '').strip()
        mother_job = request.form.get('mother_job', '').strip()
        mother_employer = request.form.get('mother_employer', '').strip()
        mother_employer_phone = request.form.get('mother_employer_phone', '').strip()
        mother_spouse_name = request.form.get('mother_spouse_name', '').strip()
        guardian_name = request.form.get('guardian_name', '').strip()
        guardian_address = request.form.get('guardian_address', '').strip()
        guardian_phone = request.form.get('guardian_phone', '').strip()
        guardian_job = request.form.get('guardian_job', '').strip()
        guardian_mobile = request.form.get('guardian_mobile', '').strip()
        previous_school = request.form.get('previous_school', '').strip()
        lives_with = request.form.get('lives_with', '').strip()
        authorized_persons = request.form.get('authorized_persons', '[]').strip()
        emergency_contacts = request.form.get('emergency_contacts', '[]').strip()
        invoice_address = request.form.get('invoice_address', '').strip()
        medical_age = request.form.get('medical_age', '').strip()
        medical_height = request.form.get('medical_height', '').strip()
        medical_weight = request.form.get('medical_weight', '').strip()
        vaccines_obligatory = request.form.get('vaccines_obligatory', '').strip()
        vaccines_uptodate = request.form.get('vaccines_uptodate', '').strip()
        has_allergies = request.form.get('has_allergies', '').strip()
        allergies_details = request.form.get('allergies_details', '').strip()
        has_health_problems = request.form.get('has_health_problems', '').strip()
        health_problems_details = request.form.get('health_problems_details', '').strip()
        has_medications = request.form.get('has_medications', '').strip()
        medications_details = request.form.get('medications_details', '').strip()
        medications_side_effects = request.form.get('medications_side_effects', '').strip()
        has_medical_dispositions = request.form.get('has_medical_dispositions', '').strip()
        medical_dispositions_details = request.form.get('medical_dispositions_details', '').strip()
        eats_well = request.form.get('eats_well', '').strip()
        preferred_foods = request.form.get('preferred_foods', '').strip()
        other_health_issues = request.form.get('other_health_issues', '').strip()
        doctor_name = request.form.get('doctor_name', '').strip()
        doctor_address = request.form.get('doctor_address', '').strip()
        doctor_phone = request.form.get('doctor_phone', '').strip()
        consent_activities = request.form.get('consent_activities', '').strip()
        consent_photos = request.form.get('consent_photos', '').strip()
        consent_emergency = request.form.get('consent_emergency', '').strip()
        consent_commitment = request.form.get('consent_commitment', '').strip()
        signature_date = request.form.get('signature_date', '').strip()
        signature = request.form.get('signature', '').strip()
        notes = request.form.get('notes', '').strip()

        parent_name = father_name or mother_married_name or guardian_name or student_name
        parent_phone = father_mobile or mother_mobile or guardian_mobile or ''
        parent_email = father_email or mother_email or ''
        parent_address = father_address or mother_address or guardian_address or ''

        if not student_name or not class_name:
            flash('Nom de l\'eleve et classe sont obligatoires.', 'error')
            return render_template('admissions/form.html',
                page_title='Nouvelle inscription',
                user=user, settings=settings,
                initials=get_user_initials(user['full_name']),
                admission=None,
            )

        cur = conn.execute(
            "INSERT INTO admissions(school_id, student_name, class_name, birth_date, gender, languages, admission_date, attendance_days, parent_name, parent_phone, parent_email, parent_address, father_name, father_address, father_email, father_mobile, father_phone, father_job, father_employer, father_employer_phone, father_spouse_name, mother_married_name, mother_firstname, mother_maiden_name, mother_address, mother_mobile, mother_phone, mother_email, mother_job, mother_employer, mother_employer_phone, mother_spouse_name, guardian_name, guardian_address, guardian_phone, guardian_job, guardian_mobile, previous_school, lives_with, authorized_persons, emergency_contacts, invoice_address, medical_age, medical_height, medical_weight, vaccines_obligatory, vaccines_uptodate, has_allergies, allergies_details, has_health_problems, health_problems_details, has_medications, medications_details, medications_side_effects, has_medical_dispositions, medical_dispositions_details, eats_well, preferred_foods, other_health_issues, doctor_name, doctor_address, doctor_phone, consent_activities, consent_photos, consent_emergency, consent_commitment, signature_date, signature, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, student_name, class_name, birth_date or None, gender or None, languages or None, admission_date or None, attendance_days or None, parent_name, parent_phone or None, parent_email or None, parent_address or None, father_name or None, father_address or None, father_email or None, father_mobile or None, father_phone or None, father_job or None, father_employer or None, father_employer_phone or None, father_spouse_name or None, mother_married_name or None, mother_firstname or None, mother_maiden_name or None, mother_address or None, mother_mobile or None, mother_phone or None, mother_email or None, mother_job or None, mother_employer or None, mother_employer_phone or None, mother_spouse_name or None, guardian_name or None, guardian_address or None, guardian_phone or None, guardian_job or None, guardian_mobile or None, previous_school or None, lives_with or None, authorized_persons or None, emergency_contacts or None, invoice_address or None, medical_age or None, medical_height or None, medical_weight or None, vaccines_obligatory or None, vaccines_uptodate or None, has_allergies or None, allergies_details or None, has_health_problems or None, health_problems_details or None, has_medications or None, medications_details or None, medications_side_effects or None, has_medical_dispositions or None, medical_dispositions_details or None, eats_well or None, preferred_foods or None, other_health_issues or None, doctor_name or None, doctor_address or None, doctor_phone or None, consent_activities or None, consent_photos or None, consent_emergency or None, consent_commitment or None, signature_date or None, signature or None, notes or None),
        )
        admission_id = cur.lastrowid

        photo = request.files.get('photo')
        if photo and photo.filename:
            os.makedirs(UPLOAD_FOLDER, exist_ok=True)
            ext = os.path.splitext(photo.filename)[1].lower()
            if ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
                filename = f"admission_{admission_id}{ext}"
                photo.save(os.path.join(UPLOAD_FOLDER, filename))
                conn.execute("UPDATE admissions SET documents=? WHERE id=?", (filename, admission_id))

        conn.commit()
        flash('Demande d\'inscription enregistrée.', 'success')
        return redirect(url_for('admissions.list_admissions'))

    return render_template('admissions/form.html',
        page_title='Nouvelle inscription',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        admission=None,
    )

@admissions_bp.route('/admissions/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_admission(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    a = conn.execute("SELECT * FROM admissions WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not a:
        flash('Inscription introuvable.', 'error')
        return redirect(url_for('admissions.list_admissions'))

    if request.method == 'POST':
        student_name = request.form.get('student_name', '').strip()
        class_name = request.form.get('class_name', '').strip()
        if not student_name or not class_name:
            flash('Nom de l\'eleve et classe sont obligatoires.', 'error')
            return render_template('admissions/form.html', page_title='Modifier inscription', user=user, settings=settings, initials=get_user_initials(user['full_name']), admission=dict(a))

        conn.execute("""
            UPDATE admissions SET student_name=?, class_name=?, birth_date=?, gender=?, languages=?,
                admission_date=?, attendance_days=?,
                father_name=?, father_address=?, father_email=?, father_mobile=?, father_phone=?,
                father_job=?, father_employer=?, father_employer_phone=?, father_spouse_name=?,
                mother_married_name=?, mother_firstname=?, mother_maiden_name=?, mother_address=?,
                mother_mobile=?, mother_phone=?, mother_email=?, mother_job=?, mother_employer=?,
                mother_employer_phone=?, mother_spouse_name=?,
                guardian_name=?, guardian_address=?, guardian_phone=?, guardian_job=?, guardian_mobile=?,
                previous_school=?, lives_with=?, invoice_address=?,
                medical_age=?, medical_height=?, medical_weight=?,
                vaccines_obligatory=?, vaccines_uptodate=?,
                has_allergies=?, allergies_details=?, has_health_problems=?, health_problems_details=?,
                has_medications=?, medications_details=?, medications_side_effects=?,
                has_medical_dispositions=?, medical_dispositions_details=?,
                eats_well=?, preferred_foods=?, other_health_issues=?,
                doctor_name=?, doctor_address=?, doctor_phone=?,
                consent_activities=?, consent_photos=?, consent_emergency=?, consent_commitment=?,
                signature_date=?, signature=?, notes=?
            WHERE id=? AND school_id=?
        """, (
            student_name, class_name, request.form.get('birth_date','').strip() or None,
            request.form.get('gender','').strip() or None, request.form.get('languages','').strip() or None,
            request.form.get('admission_date','').strip() or None,
            ','.join(request.form.getlist('attendance_days')) or None,
            request.form.get('father_name','').strip() or None, request.form.get('father_address','').strip() or None,
            request.form.get('father_email','').strip() or None, request.form.get('father_mobile','').strip() or None,
            request.form.get('father_phone','').strip() or None, request.form.get('father_job','').strip() or None,
            request.form.get('father_employer','').strip() or None, request.form.get('father_employer_phone','').strip() or None,
            request.form.get('father_spouse_name','').strip() or None,
            request.form.get('mother_married_name','').strip() or None, request.form.get('mother_firstname','').strip() or None,
            request.form.get('mother_maiden_name','').strip() or None, request.form.get('mother_address','').strip() or None,
            request.form.get('mother_mobile','').strip() or None, request.form.get('mother_phone','').strip() or None,
            request.form.get('mother_email','').strip() or None, request.form.get('mother_job','').strip() or None,
            request.form.get('mother_employer','').strip() or None, request.form.get('mother_employer_phone','').strip() or None,
            request.form.get('mother_spouse_name','').strip() or None,
            request.form.get('guardian_name','').strip() or None, request.form.get('guardian_address','').strip() or None,
            request.form.get('guardian_phone','').strip() or None, request.form.get('guardian_job','').strip() or None,
            request.form.get('guardian_mobile','').strip() or None,
            request.form.get('previous_school','').strip() or None, request.form.get('lives_with','').strip() or None,
            request.form.get('invoice_address','').strip() or None,
            request.form.get('medical_age','').strip() or None, request.form.get('medical_height','').strip() or None,
            request.form.get('medical_weight','').strip() or None,
            request.form.get('vaccines_obligatory','').strip() or None, request.form.get('vaccines_uptodate','').strip() or None,
            request.form.get('has_allergies','').strip() or None, request.form.get('allergies_details','').strip() or None,
            request.form.get('has_health_problems','').strip() or None, request.form.get('health_problems_details','').strip() or None,
            request.form.get('has_medications','').strip() or None, request.form.get('medications_details','').strip() or None,
            request.form.get('medications_side_effects','').strip() or None,
            request.form.get('has_medical_dispositions','').strip() or None, request.form.get('medical_dispositions_details','').strip() or None,
            request.form.get('eats_well','').strip() or None, request.form.get('preferred_foods','').strip() or None,
            request.form.get('other_health_issues','').strip() or None,
            request.form.get('doctor_name','').strip() or None, request.form.get('doctor_address','').strip() or None,
            request.form.get('doctor_phone','').strip() or None,
            request.form.get('consent_activities','').strip() or None, request.form.get('consent_photos','').strip() or None,
            request.form.get('consent_emergency','').strip() or None, request.form.get('consent_commitment','').strip() or None,
            request.form.get('signature_date','').strip() or None, request.form.get('signature','').strip() or None,
            request.form.get('notes','').strip() or None,
            id, school_id,
        ))

        photo = request.files.get('photo')
        if photo and photo.filename:
            os.makedirs(UPLOAD_FOLDER, exist_ok=True)
            ext = os.path.splitext(photo.filename)[1].lower()
            if ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
                old = conn.execute("SELECT documents FROM admissions WHERE id=?", (id,)).fetchone()['documents']
                if old:
                    old_path = os.path.join(UPLOAD_FOLDER, old)
                    if os.path.exists(old_path):
                        os.remove(old_path)
                filename = f"admission_{id}{ext}"
                photo.save(os.path.join(UPLOAD_FOLDER, filename))
                conn.execute("UPDATE admissions SET documents=? WHERE id=?", (filename, id))

        conn.commit()
        flash('Demande d\'inscription modifiee.', 'success')
        return redirect(url_for('admissions.list_admissions'))

    return render_template('admissions/form.html',
        page_title='Modifier inscription',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        admission=dict(a),
    )

@admissions_bp.route('/admissions/approve/<int:id>', methods=['POST'])
@login_required
def approve(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    a = conn.execute("SELECT * FROM admissions WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not a:
        flash('Inscription introuvable.', 'error')
        return redirect(url_for('admissions.list_admissions'))

    parent_name = a['father_name'] or a['mother_married_name'] or a['guardian_name'] or ''
    parent_phone = a['father_mobile'] or a['mother_mobile'] or a['guardian_mobile'] or ''
    parent_email = a['father_email'] or a['mother_email'] or ''
    parent_address = a['father_address'] or a['mother_address'] or a['guardian_address'] or ''

    if parent_name:
        cur = conn.execute(
            "INSERT INTO parents(school_id, full_name, phone, email, address) VALUES (?, ?, ?, ?, ?)",
            (school_id, parent_name, parent_phone or None, parent_email or None, parent_address or None),
        )
        parent_id = cur.lastrowid
    else:
        parent_id = 1

    photo_url = None
    if a['documents']:
        src = os.path.join(UPLOAD_FOLDER, a['documents'])
        if os.path.exists(src):
            student_upload_dir = config.UPLOADS_DIR / 'students'
            os.makedirs(student_upload_dir, exist_ok=True)
            ext = os.path.splitext(a['documents'])[1]
            dest = f"from_admission_{id}{ext}"
            shutil.copy2(src, os.path.join(student_upload_dir, dest))
            photo_url = '/static/uploads/students/' + dest

    cur = conn.execute(
        "INSERT INTO students(school_id, full_name, class_name, birth_date, gender, parent_id, photo_url) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (school_id, a['student_name'], a['class_name'], a['birth_date'], a['gender'], parent_id, photo_url),
    )
    student_id = cur.lastrowid
    matricule = generate_matricule(conn, school_id, a['class_name'])
    if matricule:
        conn.execute("UPDATE students SET matricule=? WHERE id=?", (matricule, student_id))

    conn.execute("UPDATE admissions SET status='approved' WHERE id=?", (id,))
    conn.commit()
    flash(f'Inscription approuvee et profil de {a["student_name"]} cree dans Enfants.', 'success')
    return redirect(url_for('admissions.list_admissions'))

@admissions_bp.route('/admissions/reject/<int:id>', methods=['POST'])
@login_required
def reject(id):
    user = session['user']
    conn = get_db()
    conn.execute("UPDATE admissions SET status='rejected' WHERE id=? AND school_id=?", (id, user['school_id']))
    conn.commit()
    flash('Inscription rejetee.', 'success')
    return redirect(url_for('admissions.list_admissions'))

@admissions_bp.route('/admissions/delete/<int:id>', methods=['POST'])
@login_required
def delete_admission(id):
    user = session['user']
    conn = get_db()
    a = conn.execute("SELECT * FROM admissions WHERE id=? AND school_id=?", (id, user['school_id'])).fetchone()
    if not a:
        flash('Inscription introuvable.', 'error')
        return redirect(url_for('admissions.list_admissions'))
    if a['documents']:
        path = os.path.join(config.STATIC_DIR, 'uploads', 'admissions', a['documents'])
        if os.path.exists(path):
            os.remove(path)
    conn.execute("DELETE FROM admissions WHERE id=? AND school_id=?", (id, user['school_id']))
    notify_deletion(conn, user, "une demande d'inscription", url_for('admissions.list_admissions'), user['school_id'])
    conn.commit()
    flash('Demande d\'inscription supprimee.', 'success')
    return redirect(url_for('admissions.list_admissions'))

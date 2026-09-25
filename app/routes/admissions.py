import os
import json
import shutil
import time
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, send_from_directory
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from app.helpers import generate_matricule
from helpers import notify_deletion
import app.billing as billing
import config

admissions_bp = Blueprint('admissions', __name__)
UPLOAD_FOLDER = str(config.UPLOADS_DIR / 'admissions')
DOCUMENTS_FOLDER = str(config.UPLOADS_DIR / 'admissions' / 'documents')

@admissions_bp.route('/admissions')
@login_required
@permission_required('admissions.view')
def list_admissions():
    user = session['user']
    if user['role'] == 'parent':
        return redirect(url_for('parents_space.index'))
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    admission_type = request.args.get('type', '')
    sort = request.args.get('sort', 'created_at')
    if admission_type in ('normal', 'specialise'):
        items = conn.execute("SELECT *, strftime('%Y', created_at) as year FROM admissions WHERE school_id = ? AND type = ? ORDER BY created_at DESC", (school_id, admission_type)).fetchall()
    else:
        items = conn.execute("SELECT *, strftime('%Y', created_at) as year FROM admissions WHERE school_id = ? ORDER BY created_at DESC", (school_id,)).fetchall()
        admission_type = ''
    items = [dict(a) for a in items]
    for a in items:
        a['doc_count'] = conn.execute("SELECT COUNT(*) FROM admission_files WHERE admission_id=?", (a['id'],)).fetchone()[0]
    # Group by year
    by_year = {}
    for a in items:
        y = a.get('year') or 'Inconnue'
        by_year.setdefault(y, []).append(a)
    return render_template('admissions/list.html',
        page_title='Inscriptions',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        admissions=items,
        admissions_by_year=by_year,
        current_type=admission_type,
    )

@admissions_bp.route('/admissions/add', methods=['GET', 'POST'])
@login_required
@permission_required('admissions.manage')
def add_admission():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    admission_type = request.args.get('type', 'normal')

    if request.method == 'POST':
        admission_type = request.form.get('type', 'normal')
        student_name = request.form.get('student_name', '').strip()
        birth_date = request.form.get('birth_date', '').strip()
        gender = request.form.get('gender', '').strip()
        father_name = request.form.get('father_name', '').strip()
        father_mobile = request.form.get('father_mobile', '').strip()
        father_email = request.form.get('father_email', '').strip()
        father_address = request.form.get('father_address', '').strip()
        signature = request.form.get('signature', '').strip()
        signature_date = request.form.get('signature_date', '').strip()

        if not student_name:
            flash('Nom de l\'eleve est obligatoire.', 'error')
            tpl = 'admissions/form_specialise.html' if admission_type == 'specialise' else 'admissions/form.html'
            return render_template(tpl,
                page_title='Nouvelle inscription',
                user=user, settings=settings,
                initials=get_user_initials(user['full_name']),
                admission=None,
                admission_type=admission_type,
                admission_docs=[],
            )

        if admission_type == 'specialise':
            class_name = request.form.get('class_name', '').strip()
            medical_age = request.form.get('medical_age', '').strip() or request.form.get('age', '').strip()
            lives_with = ','.join(request.form.getlist('lives_with'))
            lives_with_other = request.form.get('lives_with_other', '').strip()
            scolarise = request.form.get('scolarise', '').strip()
            etablissement_type = request.form.get('etablissement_type', '').strip()
            etablissement_autre = request.form.get('etablissement_autre', '').strip()
            difficultes_scolaires = request.form.getlist('difficultes_scolaires')
            difficultes_scolaires_autre = request.form.get('difficultes_scolaires_autre', '').strip()
            points_forts = request.form.get('points_forts', '').strip()
            langage = request.form.getlist('langage')
            relations_sociales = request.form.getlist('relations_sociales')
            attention_comportement = request.form.getlist('attention_comportement')
            crise_declencheurs = request.form.get('crise_declencheurs', '').strip()
            crise_aide = request.form.get('crise_aide', '').strip()
            autonomie = {}
            for i in range(1, 9):
                val = request.form.get(f'auto_{i}', '').strip()
                if val:
                    autonomie[f'auto_{i}'] = val
            motricite = request.form.getlist('motricite')
            sensorialite = request.form.getlist('sensorialite')
            recherche_sensoriel = request.form.getlist('recherche_sensoriel')
            recherche_sensoriel_autre = request.form.get('recherche_sensoriel_autre', '').strip()
            diagnostic = request.form.getlist('diagnostic')
            diagnostic_autre = request.form.get('diagnostic_autre', '').strip()
            diagnostic_precise = request.form.get('diagnostic_precise', '').strip()
            bilans = request.form.getlist('bilans')
            bilans_autre = request.form.get('bilans_autre', '').strip()
            professionnels_suivi = request.form.get('professionnels_suivi', '').strip()
            traitements = request.form.get('traitements', '').strip()
            centres_interet = request.form.get('centres_interet', '').strip()
            qualites = request.form.get('qualites', '').strip()
            motivation = request.form.get('motivation', '').strip()
            preoccupations = request.form.get('preoccupations', '').strip()
            objectifs = request.form.getlist('objectifs')
            objectifs_autre = request.form.get('objectifs_autre', '').strip()
            infos_complementaires = request.form.get('infos_complementaires', '').strip()

            specialise_data = {
                'age': medical_age,
                'lives_with': lives_with,
                'lives_with_other': lives_with_other,
                'scolarise': scolarise,
                'etablissement_type': etablissement_type,
                'etablissement_autre': etablissement_autre,
                'difficultes_scolaires': difficultes_scolaires,
                'difficultes_scolaires_autre': difficultes_scolaires_autre,
                'points_forts': points_forts,
                'langage': langage,
                'relations_sociales': relations_sociales,
                'attention_comportement': attention_comportement,
                'crise_declencheurs': crise_declencheurs,
                'crise_aide': crise_aide,
                'autonomie': autonomie,
                'motricite': motricite,
                'sensorialite': sensorialite,
                'recherche_sensoriel': recherche_sensoriel,
                'recherche_sensoriel_autre': recherche_sensoriel_autre,
                'diagnostic': diagnostic,
                'diagnostic_autre': diagnostic_autre,
                'diagnostic_precise': diagnostic_precise,
                'bilans': bilans,
                'bilans_autre': bilans_autre,
                'professionnels_suivi': professionnels_suivi,
                'traitements': traitements,
                'centres_interet': centres_interet,
                'qualites': qualites,
                'motivation': motivation,
                'preoccupations': preoccupations,
                'objectifs': objectifs,
                'objectifs_autre': objectifs_autre,
                'infos_complementaires': infos_complementaires,
            }
            specialise_json = json.dumps(specialise_data, ensure_ascii=False)

            parent_name = father_name or student_name
            parent_phone = father_mobile or ''
            parent_email = father_email or ''
            parent_address = father_address or ''

            cur = conn.execute(
                "INSERT INTO admissions(school_id, type, student_name, class_name, birth_date, gender, parent_name, parent_phone, parent_email, parent_address, father_name, father_mobile, father_email, father_address, signature, signature_date, specialise_data, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (school_id, admission_type, student_name, class_name or None, birth_date or None, gender or None, parent_name, parent_phone or None, parent_email or None, parent_address or None, father_name or None, father_mobile or None, father_email or None, father_address or None, signature or None, signature_date or None, specialise_json, None),
            )
        else:
            class_name = request.form.get('class_name', '').strip()
            languages = request.form.get('languages', '').strip()
            admission_date = request.form.get('admission_date', '').strip()
            attendance_days = ','.join(request.form.getlist('attendance_days'))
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
            notes = request.form.get('notes', '').strip()

            parent_name = father_name or mother_married_name or guardian_name or student_name
            parent_phone = father_mobile or mother_mobile or guardian_mobile or ''
            parent_email = father_email or mother_email or ''
            parent_address = father_address or mother_address or guardian_address or ''

            if not class_name:
                flash('Classe est obligatoire.', 'error')
                return render_template('admissions/form.html',
                    page_title='Nouvelle inscription',
                    user=user, settings=settings,
                    initials=get_user_initials(user['full_name']),
                    admission=None,
                    admission_type=admission_type,
                    admission_docs=[],
                )

            cur = conn.execute(
                "INSERT INTO admissions(school_id, type, student_name, class_name, birth_date, gender, languages, admission_date, attendance_days, parent_name, parent_phone, parent_email, parent_address, father_name, father_address, father_email, father_mobile, father_phone, father_job, father_employer, father_employer_phone, father_spouse_name, mother_married_name, mother_firstname, mother_maiden_name, mother_address, mother_mobile, mother_phone, mother_email, mother_job, mother_employer, mother_employer_phone, mother_spouse_name, guardian_name, guardian_address, guardian_phone, guardian_job, guardian_mobile, previous_school, lives_with, authorized_persons, emergency_contacts, invoice_address, medical_age, medical_height, medical_weight, vaccines_obligatory, vaccines_uptodate, has_allergies, allergies_details, has_health_problems, health_problems_details, has_medications, medications_details, medications_side_effects, has_medical_dispositions, medical_dispositions_details, eats_well, preferred_foods, other_health_issues, doctor_name, doctor_address, doctor_phone, consent_activities, consent_photos, consent_emergency, consent_commitment, signature_date, signature, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (school_id, admission_type, student_name, class_name, birth_date or None, gender or None, languages or None, admission_date or None, attendance_days or None, parent_name, parent_phone or None, parent_email or None, parent_address or None, father_name or None, father_address or None, father_email or None, father_mobile or None, father_phone or None, father_job or None, father_employer or None, father_employer_phone or None, father_spouse_name or None, mother_married_name or None, mother_firstname or None, mother_maiden_name or None, mother_address or None, mother_mobile or None, mother_phone or None, mother_email or None, mother_job or None, mother_employer or None, mother_employer_phone or None, mother_spouse_name or None, guardian_name or None, guardian_address or None, guardian_phone or None, guardian_job or None, guardian_mobile or None, previous_school or None, lives_with or None, authorized_persons or None, emergency_contacts or None, invoice_address or None, medical_age or None, medical_height or None, medical_weight or None, vaccines_obligatory or None, vaccines_uptodate or None, has_allergies or None, allergies_details or None, has_health_problems or None, health_problems_details or None, has_medications or None, medications_details or None, medications_side_effects or None, has_medical_dispositions or None, medical_dispositions_details or None, eats_well or None, preferred_foods or None, other_health_issues or None, doctor_name or None, doctor_address or None, doctor_phone or None, consent_activities or None, consent_photos or None, consent_emergency or None, consent_commitment or None, signature_date or None, signature or None, notes or None),
            )

        admission_id = cur.lastrowid

        photo = request.files.get('photo')
        if photo and photo.filename:
            os.makedirs(UPLOAD_FOLDER, exist_ok=True)
            ext = os.path.splitext(photo.filename)[1].lower()
            if ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
                filename = secure_filename(f"admission_{admission_id}{ext}")
                photo.save(os.path.join(UPLOAD_FOLDER, filename))
                conn.execute("UPDATE admissions SET documents=? WHERE id=?", (filename, admission_id))

        conn.commit()
        flash('Demande d\'inscription enregistrée.', 'success')
        return redirect(url_for('admissions.list_admissions'))

    tpl = 'admissions/form_specialise.html' if admission_type == 'specialise' else 'admissions/form.html'
    return render_template(tpl,
        page_title='Nouvelle inscription',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        admission=None,
        admission_type=admission_type,
        admission_docs=[],
    )

@admissions_bp.route('/admissions/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('admissions.manage')
def edit_admission(id):
    user = session['user']
    if user['role'] == 'parent':
        return redirect(url_for('parents_space.index'))
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    a = conn.execute("SELECT * FROM admissions WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not a:
        flash('Inscription introuvable.', 'error')
        return redirect(url_for('admissions.list_admissions'))

    is_specialise = a['type'] == 'specialise'

    if request.method == 'POST':
        student_name = request.form.get('student_name', '').strip()
        birth_date = request.form.get('birth_date', '').strip()
        gender = request.form.get('gender', '').strip()
        father_name = request.form.get('father_name', '').strip()
        father_mobile = request.form.get('father_mobile', '').strip()
        father_email = request.form.get('father_email', '').strip()
        father_address = request.form.get('father_address', '').strip()
        signature = request.form.get('signature', '').strip()
        signature_date = request.form.get('signature_date', '').strip()

        if not student_name:
            flash('Nom de l\'eleve est obligatoire.', 'error')
            tpl = 'admissions/form_specialise.html' if a['type'] == 'specialise' else 'admissions/form.html'
            return render_template(tpl, page_title='Modifier inscription', user=user, settings=settings, initials=get_user_initials(user['full_name']), admission=dict(a), admission_type=a['type'])

        if is_specialise:
            class_name = request.form.get('class_name', '').strip()
            medical_age = request.form.get('medical_age', '').strip() or request.form.get('age', '').strip()
            lives_with = ','.join(request.form.getlist('lives_with'))
            lives_with_other = request.form.get('lives_with_other', '').strip()
            scolarise = request.form.get('scolarise', '').strip()
            etablissement_type = request.form.get('etablissement_type', '').strip()
            etablissement_autre = request.form.get('etablissement_autre', '').strip()
            difficultes_scolaires = request.form.getlist('difficultes_scolaires')
            difficultes_scolaires_autre = request.form.get('difficultes_scolaires_autre', '').strip()
            points_forts = request.form.get('points_forts', '').strip()
            langage = request.form.getlist('langage')
            relations_sociales = request.form.getlist('relations_sociales')
            attention_comportement = request.form.getlist('attention_comportement')
            crise_declencheurs = request.form.get('crise_declencheurs', '').strip()
            crise_aide = request.form.get('crise_aide', '').strip()
            autonomie = {}
            for i in range(1, 9):
                val = request.form.get(f'auto_{i}', '').strip()
                if val:
                    autonomie[f'auto_{i}'] = val
            motricite = request.form.getlist('motricite')
            sensorialite = request.form.getlist('sensorialite')
            recherche_sensoriel = request.form.getlist('recherche_sensoriel')
            recherche_sensoriel_autre = request.form.get('recherche_sensoriel_autre', '').strip()
            diagnostic = request.form.getlist('diagnostic')
            diagnostic_autre = request.form.get('diagnostic_autre', '').strip()
            diagnostic_precise = request.form.get('diagnostic_precise', '').strip()
            bilans = request.form.getlist('bilans')
            bilans_autre = request.form.get('bilans_autre', '').strip()
            professionnels_suivi = request.form.get('professionnels_suivi', '').strip()
            traitements = request.form.get('traitements', '').strip()
            centres_interet = request.form.get('centres_interet', '').strip()
            qualites = request.form.get('qualites', '').strip()
            motivation = request.form.get('motivation', '').strip()
            preoccupations = request.form.get('preoccupations', '').strip()
            objectifs = request.form.getlist('objectifs')
            objectifs_autre = request.form.get('objectifs_autre', '').strip()
            infos_complementaires = request.form.get('infos_complementaires', '').strip()

            parent_name = father_name or student_name
            parent_phone = father_mobile or ''
            parent_email = father_email or ''
            parent_address = father_address or ''

            specialise_data = {
                'age': medical_age, 'lives_with': lives_with, 'lives_with_other': lives_with_other,
                'scolarise': scolarise, 'etablissement_type': etablissement_type, 'etablissement_autre': etablissement_autre,
                'difficultes_scolaires': difficultes_scolaires, 'difficultes_scolaires_autre': difficultes_scolaires_autre,
                'points_forts': points_forts, 'langage': langage, 'relations_sociales': relations_sociales,
                'attention_comportement': attention_comportement, 'crise_declencheurs': crise_declencheurs, 'crise_aide': crise_aide,
                'autonomie': autonomie, 'motricite': motricite, 'sensorialite': sensorialite,
                'recherche_sensoriel': recherche_sensoriel, 'recherche_sensoriel_autre': recherche_sensoriel_autre,
                'diagnostic': diagnostic, 'diagnostic_autre': diagnostic_autre, 'diagnostic_precise': diagnostic_precise,
                'bilans': bilans, 'bilans_autre': bilans_autre, 'professionnels_suivi': professionnels_suivi,
                'traitements': traitements, 'centres_interet': centres_interet, 'qualites': qualites,
                'motivation': motivation, 'preoccupations': preoccupations, 'objectifs': objectifs,
                'objectifs_autre': objectifs_autre, 'infos_complementaires': infos_complementaires,
            }
            specialise_json = json.dumps(specialise_data, ensure_ascii=False)

            conn.execute("""
                UPDATE admissions SET student_name=?, class_name=?, birth_date=?, gender=?,
                    parent_name=?, parent_phone=?, parent_email=?, parent_address=?,
                    father_name=?, father_mobile=?, father_email=?, father_address=?,
                    signature=?, signature_date=?, specialise_data=?
                WHERE id=? AND school_id=?
            """, (student_name, class_name or None, birth_date or None, gender or None,
                  parent_name, parent_phone or None, parent_email or None, parent_address or None,
                  father_name or None, father_mobile or None, father_email or None, father_address or None,
                  signature or None, signature_date or None, specialise_json,
                  id, school_id))
        else:
            class_name = request.form.get('class_name', '').strip()
            if not class_name:
                flash('Classe est obligatoire.', 'error')
                return render_template('admissions/form.html', page_title='Modifier inscription', user=user, settings=settings, initials=get_user_initials(user['full_name']), admission=dict(a), admission_type=a['type'])

            conn.execute("""
                UPDATE admissions SET type=?, student_name=?, class_name=?, birth_date=?, gender=?, languages=?,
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
                a['type'], student_name, class_name, request.form.get('birth_date','').strip() or None,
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
                filename = secure_filename(f"admission_{id}{ext}")
                photo.save(os.path.join(UPLOAD_FOLDER, filename))
                conn.execute("UPDATE admissions SET documents=? WHERE id=?", (filename, id))

        conn.commit()
        flash('Demande d\'inscription modifiee.', 'success')
        return redirect(url_for('admissions.list_admissions'))

    tpl = 'admissions/form_specialise.html' if a['type'] == 'specialise' else 'admissions/form.html'
    docs = conn.execute("SELECT * FROM admission_files WHERE admission_id=? ORDER BY uploaded_at DESC", (id,)).fetchall()
    return render_template(tpl,
        page_title='Modifier inscription',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        admission=dict(a),
        admission_type=a['type'],
        admission_docs=[dict(d) for d in docs],
    )

@admissions_bp.route('/admissions/<int:id>/upload', methods=['POST'])
@login_required
@permission_required('admissions.manage')
def upload_document(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    a = conn.execute("SELECT id FROM admissions WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not a:
        flash('Inscription introuvable.', 'error')
        return redirect(request.referrer or url_for('admissions.list_admissions'))
    fichier = request.files.get('fichier')
    if not fichier or not fichier.filename:
        flash('Aucun fichier selectionne.', 'error')
        return redirect(request.referrer)
    from app.helpers import validate_upload_file
    ok, err = validate_upload_file(fichier)
    if not ok:
        flash(err, 'error')
        return redirect(request.referrer)
    category = request.form.get('category', '').strip() or 'document'
    os.makedirs(DOCUMENTS_FOLDER, exist_ok=True)
    original_name = secure_filename(fichier.filename) or fichier.filename
    ext = os.path.splitext(original_name)[1].lower()
    filename = secure_filename(f"admission_{id}_{int(__import__('time').time())}{ext}")
    fichier.save(os.path.join(DOCUMENTS_FOLDER, filename))
    size = os.path.getsize(os.path.join(DOCUMENTS_FOLDER, filename))
    conn.execute(
        "INSERT INTO admission_files(admission_id, school_id, filename, original_name, file_size, file_type, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (id, school_id, filename, original_name, size, ext, category),
    )
    conn.commit()
    flash('Document ajoute.', 'success')
    return redirect(request.referrer or url_for('admissions.list_admissions'))

@admissions_bp.route('/admissions/<int:id>/documents')
@login_required
@permission_required('admissions.view')
def view_documents(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    a = conn.execute("SELECT * FROM admissions WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not a:
        flash('Inscription introuvable.', 'error')
        return redirect(url_for('admissions.list_admissions'))
    docs = conn.execute("SELECT * FROM admission_files WHERE admission_id=? ORDER BY uploaded_at DESC", (id,)).fetchall()
    dossiers = conn.execute(
        "SELECT * FROM admission_dossiers WHERE school_id=? ORDER BY order_index", (school_id,)
    ).fetchall()
    uploaded_categories = {d['category'] for d in docs if d['category']}
    dossiers_list = []
    for d in dossiers:
        item = dict(d)
        item['provided'] = any(f['category'] == d['document_name'] for f in docs)
        dossiers_list.append(item)
    return render_template('admissions/documents.html',
        page_title='Documents - ' + a['student_name'],
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        admission=dict(a),
        admission_docs=[dict(d) for d in docs],
        dossiers=dossiers_list,
        doc_count=len(docs),
        csrf_token=session.get('_csrf_token', ''),
    )

@admissions_bp.route('/admissions/documents/<int:id>/download')
@login_required
@permission_required('admissions.view')
def download_document(id):
    user = session['user']
    conn = get_db()
    doc = conn.execute("SELECT * FROM admission_files WHERE id=? AND school_id=?", (id, user['school_id'])).fetchone()
    if not doc:
        flash('Document introuvable.', 'error')
        return redirect(url_for('admissions.list_admissions'))
    return send_from_directory(DOCUMENTS_FOLDER, doc['filename'], as_attachment=True, download_name=doc['original_name'])

@admissions_bp.route('/admissions/documents/<int:id>/delete', methods=['POST'])
@login_required
@permission_required('admissions.manage')
def delete_document(id):
    user = session['user']
    if user['role'] == 'parent':
        return redirect(url_for('parents_space.index'))
    conn = get_db()
    doc = conn.execute("SELECT * FROM admission_files WHERE id=? AND school_id=?", (id, user['school_id'])).fetchone()
    if not doc:
        flash('Document introuvable.', 'error')
        return redirect(url_for('admissions.list_admissions'))
    path = os.path.join(DOCUMENTS_FOLDER, doc['filename'])
    if os.path.exists(path):
        os.remove(path)
    conn.execute("DELETE FROM admission_files WHERE id=?", (id,))
    conn.commit()
    flash('Document supprime.', 'success')
    return redirect(request.referrer or url_for('admissions.list_admissions'))

@admissions_bp.route('/admissions/approve/<int:id>', methods=['POST'])
@login_required
@permission_required('admissions.manage')
def approve(id):
    user = session['user']
    if user['role'] == 'parent':
        return redirect(url_for('parents_space.index'))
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

    files = conn.execute("SELECT * FROM admission_files WHERE admission_id=?", (id,)).fetchall()
    student_doc_dir = config.UPLOADS_DIR / 'student_documents'
    os.makedirs(student_doc_dir, exist_ok=True)
    for f in files:
        src_path = os.path.join(DOCUMENTS_FOLDER, f['filename'])
        if os.path.exists(src_path):
            ext = os.path.splitext(f['filename'])[1]
            new_name = f"from_admission_{id}_{f['id']}{ext}"
            shutil.copy2(src_path, os.path.join(student_doc_dir, new_name))
            conn.execute(
                "INSERT INTO student_documents (school_id, student_id, file_name, file_path, file_size, category, description, uploaded_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (school_id, student_id, f['original_name'], '/static/uploads/student_documents/' + new_name, f['file_size'], f['category'] or 'autre', 'Document d\'inscription', user['full_name']),
            )

    conn.execute("UPDATE admissions SET status='approved' WHERE id=?", (id,))
    # Inscription comptable automatique (année scolaire + échéancier) — additif
    eid = billing.create_enrollment(conn, school_id, student_id,
                                    billing.current_annee_scolaire(),
                                    admission_id=id, created_by=user['full_name'],
                                    class_name=a['class_name'])
    billing.generate_installments(conn, school_id, eid,
                                  billing.current_annee_scolaire(), student_id)
    conn.commit()
    flash(f'Inscription approuvee et profil de {a["student_name"]} cree dans Enfants.', 'success')
    return redirect(url_for('admissions.list_admissions'))

@admissions_bp.route('/admissions/reject/<int:id>', methods=['POST'])
@login_required
@permission_required('admissions.manage')
def reject(id):
    user = session['user']
    if user['role'] == 'parent':
        return redirect(url_for('parents_space.index'))
    conn = get_db()
    conn.execute("UPDATE admissions SET status='rejected' WHERE id=? AND school_id=?", (id, user['school_id']))
    conn.commit()
    flash('Inscription rejetee.', 'success')
    return redirect(url_for('admissions.list_admissions'))

@admissions_bp.route('/admissions/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('admissions.manage')
def delete_admission(id):
    user = session['user']
    if user['role'] == 'parent':
        return redirect(url_for('parents_space.index'))
    conn = get_db()
    a = conn.execute("SELECT * FROM admissions WHERE id=? AND school_id=?", (id, user['school_id'])).fetchone()
    if not a:
        flash('Inscription introuvable.', 'error')
        return redirect(url_for('admissions.list_admissions'))
    if a['documents']:
        path = os.path.join(config.STATIC_DIR, 'uploads', 'admissions', a['documents'])
        if os.path.exists(path):
            os.remove(path)
    docs = conn.execute("SELECT filename FROM admission_files WHERE admission_id=?", (id,)).fetchall()
    for d in docs:
        fpath = os.path.join(DOCUMENTS_FOLDER, d['filename'])
        if os.path.exists(fpath):
            os.remove(fpath)
    conn.execute("DELETE FROM admission_files WHERE admission_id=?", (id,))
    conn.execute("DELETE FROM admissions WHERE id=? AND school_id=?", (id, user['school_id']))
    notify_deletion(conn, user, "une demande d'inscription", url_for('admissions.list_admissions'), user['school_id'])
    conn.commit()
    flash('Demande d\'inscription supprimee.', 'success')
    return redirect(url_for('admissions.list_admissions'))

@admissions_bp.route('/admissions/<int:id>')
@login_required
@permission_required('admissions.view')
def view_admission(id):
    user = session['user']
    if user['role'] == 'parent':
        return redirect(url_for('parents_space.index'))
    school_id = user['school_id']
    conn = get_db()
    a = conn.execute("SELECT * FROM admissions WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not a:
        flash('Inscription introuvable.', 'error')
        return redirect(url_for('admissions.list_admissions'))
    docs = conn.execute("SELECT * FROM admission_files WHERE admission_id=? ORDER BY uploaded_at DESC", (id,)).fetchall()
    return render_template('admissions/detail.html',
        page_title=f"Inscription de {a['student_name']}",
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        admission=dict(a),
        admission_docs=[dict(d) for d in docs],
        auto_print=False,
        printed_at=time.strftime('%d/%m/%Y %H:%M'),
    )

@admissions_bp.route('/admissions/<int:id>/print')
@login_required
@permission_required('admissions.view')
def print_admission(id):
    user = session['user']
    if user['role'] == 'parent':
        return redirect(url_for('parents_space.index'))
    school_id = user['school_id']
    conn = get_db()
    a = conn.execute("SELECT * FROM admissions WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not a:
        flash('Inscription introuvable.', 'error')
        return redirect(url_for('admissions.list_admissions'))
    docs = conn.execute("SELECT * FROM admission_files WHERE admission_id=? ORDER BY uploaded_at DESC", (id,)).fetchall()
    return render_template('admissions/detail.html',
        page_title=f"Inscription de {a['student_name']}",
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        admission=dict(a),
        admission_docs=[dict(d) for d in docs],
        auto_print=True,
        printed_at=time.strftime('%d/%m/%Y %H:%M'),
    )

# --- Documents d'inscription (deplace depuis Pedagogie) ---

@admissions_bp.route('/admissions/documents')
@login_required
@permission_required('pedagogy.view')
def dossiers():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    category_filter = request.args.get('category', '')
    required_filter = request.args.get('required', '')

    query = "SELECT * FROM admission_dossiers WHERE school_id=?"
    params = [school_id]
    if category_filter:
        query += " AND category=?"
        params.append(category_filter)
    if required_filter in ('1', '0'):
        query += " AND is_required=?"
        params.append(required_filter)
    query += " ORDER BY order_index, document_name"

    items = conn.execute(query, params).fetchall()

    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM admission_dossiers WHERE school_id=?", (school_id,)).fetchone()[0],
        'obligatoires': conn.execute("SELECT COUNT(*) FROM admission_dossiers WHERE school_id=? AND is_required=1", (school_id,)).fetchone()[0],
        'categories': conn.execute("SELECT COUNT(DISTINCT category) FROM admission_dossiers WHERE school_id=? AND category IS NOT NULL AND category != ''", (school_id,)).fetchone()[0],
    }
    stats['optionnels'] = stats['total'] - stats['obligatoires']

    categories = [r['category'] for r in conn.execute("SELECT DISTINCT category FROM admission_dossiers WHERE school_id=? AND category IS NOT NULL AND category != '' ORDER BY category", (school_id,)).fetchall()]

    return render_template('admissions/dossiers.html',
        items=[dict(i) for i in items], stats=stats, categories=categories,
        category_filter=category_filter, required_filter=required_filter,
        page_title="Documents d'inscription", user=user, settings=settings,
        initials=get_user_initials(user['full_name']))

@admissions_bp.route('/admissions/documents/add', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def add_dossier():
    return _dossier_form(None)

@admissions_bp.route('/admissions/documents/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('pedagogy.manage')
def edit_dossier(id):
    return _dossier_form(id)

def _dossier_form(id=None):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    dossier = None
    if id:
        dossier = conn.execute("SELECT * FROM admission_dossiers WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
        if not dossier:
            flash('Document introuvable.', 'error')
            return redirect(url_for('admissions.dossiers'))

    if request.method == 'POST':
        document_name = request.form.get('document_name', '').strip()
        category = request.form.get('category', '').strip()
        description = request.form.get('description', '').strip()
        is_required = 1 if request.form.get('is_required') else 0
        order_index = request.form.get('order_index', 0)
        notes = request.form.get('notes', '').strip()

        if not document_name or not category:
            flash('Le nom du document et la categorie sont requis.', 'error')
            return redirect(url_for('admissions.add_dossier' if not id else 'admissions.edit_dossier', id=id))

        try:
            order_index = int(order_index)
        except ValueError:
            order_index = 0

        if id:
            conn.execute("UPDATE admission_dossiers SET document_name=?, category=?, description=?, is_required=?, order_index=?, notes=? WHERE id=?",
                (document_name, category, description or None, is_required, order_index, notes or None, id))
            flash('Document mis a jour.', 'success')
        else:
            conn.execute("INSERT INTO admission_dossiers(school_id, document_name, category, description, is_required, order_index, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (school_id, document_name, category, description or None, is_required, order_index, notes or None))
            flash('Document ajoute.', 'success')
        conn.commit()
        return redirect(url_for('admissions.dossiers'))

    return render_template('admissions/dossier_form.html',
        item=dict(dossier) if dossier else None,
        page_title='Modifier le document' if id else 'Ajouter un document',
        user=user,
        settings=__import__('app.db', fromlist=['fetch_settings']).fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
    )

@admissions_bp.route('/admissions/documents/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('pedagogy.manage')
def delete_dossier(id):
    conn = get_db()
    conn.execute("DELETE FROM admission_dossiers WHERE id = ? AND school_id = ?", (id, session['user']['school_id']))
    notify_deletion(conn, session['user'], "un document d'inscription", url_for('admissions.dossiers'), session['user']['school_id'])
    conn.commit()
    flash('Document supprime.', 'success')
    return redirect(url_for('admissions.dossiers'))

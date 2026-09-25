import os
import secrets
import string
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.utils import secure_filename
from auth import hash_password
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from app.helpers import generate_staff_matricule, validate_password
from helpers import notify_deletion
import config

staff_bp = Blueprint('staff', __name__)

@staff_bp.route('/staff')
@login_required
@permission_required('staff.view')
def list_staff():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff = conn.execute("""
        SELECT s.*, u.username as account_username
        FROM staff s
        LEFT JOIN users u ON u.linked_staff_id = s.id AND u.school_id = s.school_id
        WHERE s.school_id = ?
        ORDER BY s.full_name
    """, (school_id,)).fetchall()
    return render_template('staff/list.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Personnel',
        staff=[dict(s) for s in staff],
    )

@staff_bp.route('/staff/add', methods=['GET', 'POST'])
@login_required
@permission_required('staff.manage')
def add_staff():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        last_name = request.form.get('last_name', '').strip()
        first_name = request.form.get('first_name', '').strip()
        full_name = f"{last_name} {first_name}".strip()
        birth_date = request.form.get('birth_date', '').strip()
        phone = request.form.get('phone', '').strip()
        email = request.form.get('email', '').strip()
        address = request.form.get('address', '').strip()
        marital_status = request.form.get('marital_status', '').strip()
        children_count = request.form.get('children_count', '').strip()
        spouse_name = request.form.get('spouse_name', '').strip()
        social_security = request.form.get('social_security', '').strip()
        disability = request.form.get('disability', '').strip()
        disability_details = request.form.get('disability_details', '').strip()
        position = request.form.get('position', '').strip()
        department = request.form.get('department', '').strip()
        hire_date = request.form.get('hire_date', '').strip()
        qualification = request.form.get('qualification', '').strip()
        contract_type = request.form.get('contract_type', '').strip()
        contract_details = request.form.get('contract_details', '').strip()
        monthly_salary = request.form.get('monthly_salary', '').strip()
        last_diploma = request.form.get('last_diploma', '').strip()
        emergency_name = request.form.get('emergency_name', '').strip()
        emergency_contact = request.form.get('emergency_contact', '').strip()
        emergency_relationship = request.form.get('emergency_relationship', '').strip()
        parent_id = request.form.get('parent_id', '').strip()
        niveau = request.form.get('niveau', '').strip()
        coefficient = request.form.get('coefficient', '').strip()
        indice = request.form.get('indice', '').strip()
        categorie = request.form.get('categorie', '').strip()
        convention_collective = request.form.get('convention_collective', '').strip()
        horaire = request.form.get('horaire', '').strip()

        cur = conn.execute("""
            INSERT INTO staff(school_id, full_name, last_name, first_name, birth_date, phone, email, address,
                marital_status, children_count, spouse_name, social_security, disability, disability_details,
                position, department, hire_date, qualification, contract_type, contract_details,
                monthly_salary, last_diploma, emergency_name, emergency_contact, emergency_relationship, parent_id,
                niveau, coefficient, indice, categorie, convention_collective, horaire)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (school_id, full_name, last_name, first_name, birth_date, phone or None, email or None, address or None,
              marital_status or None, int(children_count) if children_count.isdigit() else None, spouse_name or None,
              social_security or None, disability or None, disability_details or None,
              position, department or None, hire_date or None, qualification or None,
              contract_type or None, contract_details or None, monthly_salary or None,
              last_diploma or None, emergency_name or None, emergency_contact or None, emergency_relationship or None,
              int(parent_id) if parent_id.isdigit() else None,
              niveau or None, coefficient or None, indice or None, categorie or None,
              convention_collective or None, horaire or None))
        staff_id = cur.lastrowid
        matricule = generate_staff_matricule(conn, school_id)
        conn.execute("UPDATE staff SET matricule=? WHERE id=?", (matricule, staff_id))

        photo = request.files.get('photo')
        photo_url = None
        if photo and photo.filename:
            upload_dir = config.UPLOADS_DIR / 'staff'
            os.makedirs(upload_dir, exist_ok=True)
            ext = os.path.splitext(photo.filename)[1].lower()
            if ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
                filename = secure_filename(f"staff_{staff_id}{ext}")
                photo.save(os.path.join(upload_dir, filename))
                photo_url = '/static/uploads/staff/' + filename

        if photo_url:
            conn.execute("UPDATE staff SET photo_url=? WHERE id=?", (photo_url, staff_id))

        # Create user account
        base_username = full_name.lower().replace(' ', '.').replace("'", '').replace('-', '')[:20]
        username = base_username
        counter = 1
        while conn.execute("SELECT id FROM users WHERE username = ? AND school_id = ?", (username, school_id)).fetchone():
            username = f"{base_username}{counter}"
            counter += 1
        password = ''.join(secrets.choice(string.ascii_letters + string.digits + "!@#$%^&*") for _ in range(12))
        pid = int(parent_id) if parent_id.isdigit() else None
        conn.execute(
            "INSERT INTO users(school_id, username, full_name, password_hash, role, linked_staff_id, linked_parent_id) VALUES (?, ?, ?, ?, 'staff', ?, ?)",
            (school_id, username, full_name, hash_password(password), staff_id, pid),
        )

        conn.commit()
        flash(f'Membre ajoute avec succes. Identifiant: {username}, Mot de passe: {password}', 'success')
        return redirect(url_for('staff.list_staff'))

    parents_list = conn.execute(
        "SELECT id, full_name, phone FROM parents WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    return render_template('staff/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Ajouter un membre',
        member=None,
        parents_list=[dict(p) for p in parents_list],
    )

@staff_bp.route('/staff/profile/<int:id>')
@login_required
@permission_required('staff.view')
def profile(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    member = conn.execute("SELECT * FROM staff WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not member:
        flash('Membre introuvable.', 'error')
        return redirect(url_for('staff.list_staff'))

    evaluations = conn.execute(
        "SELECT * FROM staff_evaluations WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC",
        (id, school_id),
    ).fetchall()

    permissions = conn.execute(
        "SELECT * FROM staff_permissions WHERE staff_id = ? AND school_id = ? ORDER BY created_at DESC LIMIT 5",
        (id, school_id),
    ).fetchall()

    return render_template('staff/profile.html',
        page_title='Profil personnel',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        member=dict(member),
        evaluations=[dict(e) for e in evaluations],
        permissions=[dict(p) for p in permissions],
    )

@staff_bp.route('/staff/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('staff.manage')
def edit_staff(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        last_name = request.form.get('last_name', '').strip()
        first_name = request.form.get('first_name', '').strip()
        full_name = f"{last_name} {first_name}".strip()
        birth_date = request.form.get('birth_date', '').strip()
        phone = request.form.get('phone', '').strip()
        email = request.form.get('email', '').strip()
        address = request.form.get('address', '').strip()
        marital_status = request.form.get('marital_status', '').strip()
        children_count = request.form.get('children_count', '').strip()
        spouse_name = request.form.get('spouse_name', '').strip()
        social_security = request.form.get('social_security', '').strip()
        disability = request.form.get('disability', '').strip()
        disability_details = request.form.get('disability_details', '').strip()
        position = request.form.get('position', '').strip()
        department = request.form.get('department', '').strip()
        hire_date = request.form.get('hire_date', '').strip()
        qualification = request.form.get('qualification', '').strip()
        contract_type = request.form.get('contract_type', '').strip()
        contract_details = request.form.get('contract_details', '').strip()
        monthly_salary = request.form.get('monthly_salary', '').strip()
        last_diploma = request.form.get('last_diploma', '').strip()
        emergency_name = request.form.get('emergency_name', '').strip()
        emergency_contact = request.form.get('emergency_contact', '').strip()
        emergency_relationship = request.form.get('emergency_relationship', '').strip()
        parent_id = request.form.get('parent_id', '').strip()
        niveau = request.form.get('niveau', '').strip()
        coefficient = request.form.get('coefficient', '').strip()
        indice = request.form.get('indice', '').strip()
        categorie = request.form.get('categorie', '').strip()
        convention_collective = request.form.get('convention_collective', '').strip()
        horaire = request.form.get('horaire', '').strip()

        photo = request.files.get('photo')
        photo_url = None
        if photo and photo.filename:
            upload_dir = config.UPLOADS_DIR / 'staff'
            os.makedirs(upload_dir, exist_ok=True)
            ext = os.path.splitext(photo.filename)[1].lower()
            if ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
                filename = secure_filename(f"staff_{id}{ext}")
                photo.save(os.path.join(upload_dir, filename))
                photo_url = '/static/uploads/staff/' + filename

        pid = int(parent_id) if parent_id.isdigit() else None
        if photo_url:
            conn.execute("""
                UPDATE staff SET full_name=?, last_name=?, first_name=?, birth_date=?, phone=?, email=?, address=?,
                    marital_status=?, children_count=?, spouse_name=?, social_security=?, disability=?, disability_details=?,
                    position=?, department=?, hire_date=?, qualification=?, contract_type=?, contract_details=?,
                    monthly_salary=?, last_diploma=?, emergency_name=?, emergency_contact=?, emergency_relationship=?,
                    parent_id=?, photo_url=?, niveau=?, coefficient=?, indice=?, categorie=?, convention_collective=?, horaire=?
                WHERE id=? AND school_id=?
            """, (full_name, last_name, first_name, birth_date or None, phone or None, email or None, address or None,
                  marital_status or None, int(children_count) if children_count.isdigit() else None, spouse_name or None,
                  social_security or None, disability or None, disability_details or None,
                  position, department or None, hire_date or None, qualification or None,
                  contract_type or None, contract_details or None, monthly_salary or None,
                  last_diploma or None, emergency_name or None, emergency_contact or None, emergency_relationship or None,
                  pid, photo_url, niveau or None, coefficient or None, indice or None, categorie or None,
                  convention_collective or None, horaire or None, id, school_id))
        else:
            conn.execute("""
                UPDATE staff SET full_name=?, last_name=?, first_name=?, birth_date=?, phone=?, email=?, address=?,
                    marital_status=?, children_count=?, spouse_name=?, social_security=?, disability=?, disability_details=?,
                    position=?, department=?, hire_date=?, qualification=?, contract_type=?, contract_details=?,
                    monthly_salary=?, last_diploma=?, emergency_name=?, emergency_contact=?, emergency_relationship=?,
                    parent_id=?, niveau=?, coefficient=?, indice=?, categorie=?, convention_collective=?, horaire=?
                WHERE id=? AND school_id=?
            """, (full_name, last_name, first_name, birth_date or None, phone or None, email or None, address or None,
                  marital_status or None, int(children_count) if children_count.isdigit() else None, spouse_name or None,
                  social_security or None, disability or None, disability_details or None,
                  position, department or None, hire_date or None, qualification or None,
                  contract_type or None, contract_details or None, monthly_salary or None,
                  last_diploma or None, emergency_name or None, emergency_contact or None, emergency_relationship or None,
                  pid, niveau or None, coefficient or None, indice or None, categorie or None,
                  convention_collective or None, horaire or None, id, school_id))

        # Update or create user account
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        if password:
            pw_errors = validate_password(password)
            if pw_errors:
                flash('Mot de passe trop faible : ' + ', '.join(pw_errors), 'error')
                return redirect(url_for('staff.edit_staff', id=id))
        existing_user = conn.execute(
            "SELECT id, username FROM users WHERE linked_staff_id = ? AND school_id = ?",
            (id, school_id),
        ).fetchone()
        to_update = {}
        if username:
            to_update['username'] = username
        if password:
            to_update['password_hash'] = hash_password(password)
        if pid is not None:
            to_update['linked_parent_id'] = pid
        if existing_user:
            if to_update:
                sets = ', '.join(f"{k}=?" for k in to_update)
                vals = list(to_update.values()) + [existing_user['id']]
                conn.execute(f"UPDATE users SET {sets} WHERE id=?", vals)
        else:
            base_username = username or full_name.lower().replace(' ', '.').replace("'", '').replace('-', '')[:20]
            uname = base_username
            counter = 1
            while conn.execute("SELECT id FROM users WHERE username = ? AND school_id = ?", (uname, school_id)).fetchone():
                uname = f"{base_username}{counter}"
                counter += 1
            if not password:
                password = ''.join(secrets.choice(string.ascii_letters + string.digits + "!@#$%^&*") for _ in range(12))
            conn.execute(
                "INSERT INTO users(school_id, username, full_name, password_hash, role, linked_staff_id, linked_parent_id) VALUES (?, ?, ?, ?, 'staff', ?, ?)",
                (school_id, uname, full_name, hash_password(password), id, pid),
            )
            flash(f'Compte cree. Identifiant: {uname}, Mot de passe: {password}', 'success')

        conn.commit()
        flash('Membre modifie avec succes.', 'success')
        return redirect(url_for('staff.list_staff'))

    member = conn.execute("""
        SELECT s.*, u.username as account_username
        FROM staff s
        LEFT JOIN users u ON u.linked_staff_id = s.id AND u.school_id = s.school_id
        WHERE s.id = ? AND s.school_id = ?
    """, (id, school_id)).fetchone()
    if not member:
        flash('Membre introuvable.', 'error')
        return redirect(url_for('staff.list_staff'))
    parents_list = conn.execute(
        "SELECT id, full_name, phone FROM parents WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    return render_template('staff/form.html',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Modifier un membre',
        member=dict(member),
        parents_list=[dict(p) for p in parents_list],
    )

@staff_bp.route('/staff/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('staff.manage')
def delete_staff(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM staff_evaluations WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM staff_weekly_bilans WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM staff_pointage WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM staff_permissions WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM staff_messages WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM payroll WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM hr_contracts WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM hr_leave_balances WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM hr_trainings WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM hr_discipline WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM hr_documents WHERE staff_id = ?", (id,))
    conn.execute("DELETE FROM users WHERE linked_staff_id = ? AND school_id = ?", (id, school_id))
    conn.execute("DELETE FROM staff WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "un membre du personnel", url_for('staff.list_staff'), session['user']['school_id'])
    conn.commit()
    flash('Membre supprime.', 'success')
    return redirect(url_for('staff.list_staff'))

@staff_bp.route('/staff/evaluations')
@login_required
@permission_required('staff.view')
def evaluations():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("""
        SELECT se.*, s.full_name as staff_name, s.position
        FROM staff_evaluations se
        JOIN staff s ON se.staff_id = s.id
        WHERE se.school_id = ?
        ORDER BY se.created_at DESC
    """, (school_id,)).fetchall()
    staff_list = conn.execute(
        "SELECT id, full_name, position FROM staff WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    return render_template('staff/evaluations.html',
        page_title='Evaluations',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        evaluations=[dict(i) for i in items],
        staff_list=[dict(s) for s in staff_list],
    )

@staff_bp.route('/staff/evaluations/add', methods=['GET', 'POST'])
@login_required
@permission_required('staff.manage')
def add_evaluation():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        evaluation_date = request.form.get('evaluation_date', '').strip()
        cycle = request.form.get('cycle', 'Maternelle').strip()
        classes = request.form.get('classes', '').strip()
        school_year = request.form.get('school_year', '').strip()
        evaluator_name = request.form.get('evaluator_name', user['full_name']).strip()
        evaluator_function = request.form.get('evaluator_function', '').strip()

        all_criteria_keys = [
            'maitrise_programmes', 'preparation_lecons', 'methodes_pedagogiques',
            'differenciation', 'evaluation_apprentissages',
            'organisation_discipline', 'gestion_temps', 'climat_securisant',
            'prevention_conflits', 'respect_regles',
            'relation_eleves', 'communication_parents', 'travail_equipe',
            'ethique_professionnelle', 'attitude_professionnelle',
            'connaissance_developpement', 'stimulation_langage',
            'organisation_ludique', 'hygiene_securite',
            'enseignement_lecture', 'enseignement_mathematiques',
            'suivi_progres', 'preparation_evaluations',
        ]

        criteria = {}
        observations = {}
        total = 0
        count = 0

        for key in all_criteria_keys:
            val = request.form.get('criteria_' + key, '')
            if val:
                try:
                    int_val = min(max(int(val), 1), 5)
                except (ValueError, TypeError):
                    int_val = 3
                criteria[key] = int_val
                total += int_val
                count += 1
            obs = request.form.get('obs_' + key, '').strip()
            if obs:
                observations['obs_' + key] = obs

        avg = round(total / count, 1) if count > 0 else 0
        total_score = f"{total}/{count * 5}" if count > 0 else "0/0"
        avg_score = f"{avg}/5" if count > 0 else "0/5"

        if avg >= 4.5:
            appreciation = 'Excellent'
        elif avg >= 3.5:
            appreciation = 'Tres bon'
        elif avg >= 2.5:
            appreciation = 'Bon'
        elif avg >= 1.5:
            appreciation = 'Moyen'
        else:
            appreciation = 'Insuffisant'

        strengths = request.form.get('strengths', '').strip()
        improvements = request.form.get('improvements', '').strip()
        recommendations = request.form.getlist('recommendations')
        recommandation_autre = request.form.get('recommandation_autre', '').strip()
        niveau_global = request.form.get('niveau_global', '').strip()
        evaluator_signature = request.form.get('evaluator_signature', evaluator_name).strip()
        staff_signature = request.form.get('staff_signature', '').strip()
        evaluator_date = request.form.get('evaluator_date', '').strip()
        staff_date = request.form.get('staff_date', '').strip()

        # Plan de developpement
        dev_axes = request.form.getlist('dev_axe[]')
        dev_actions = request.form.getlist('dev_action[]')
        dev_responsables = request.form.getlist('dev_responsable[]')
        dev_echeances = request.form.getlist('dev_echeance[]')
        plan_developpement = []
        for i in range(len(dev_axes)):
            if dev_axes[i].strip():
                plan_developpement.append({
                    'axe': dev_axes[i].strip(),
                    'action': dev_actions[i].strip() if i < len(dev_actions) else '',
                    'responsable': dev_responsables[i].strip() if i < len(dev_responsables) else '',
                    'echeance': dev_echeances[i].strip() if i < len(dev_echeances) else '',
                })

        import json
        conn.execute("""
            INSERT INTO staff_evaluations
            (school_id, staff_id, evaluation_date, cycle, classes, school_year,
             evaluator_function, criteria_json, observations_json, total_score,
             average_score, appreciation, strengths, improvement_areas,
             objectives, plan_developpement, niveau_global, recommandation_autre,
             evaluator_signature, staff_signature, evaluator_date, staff_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            school_id, staff_id, evaluation_date, cycle, classes or None,
            school_year or None, evaluator_function or None,
            json.dumps(criteria), json.dumps(observations) if observations else None,
            total_score, avg_score, appreciation,
            strengths or None, improvements or None,
            json.dumps(recommendations), json.dumps(plan_developpement) if plan_developpement else None,
            niveau_global or None, recommandation_autre or None,
            evaluator_signature or None, staff_signature or None,
            evaluator_date or None, staff_date or None,
        ))
        conn.commit()
        flash('Evaluation enregistree avec succes.', 'success')
        return redirect(url_for('staff.evaluations'))

    staff_list = conn.execute(
        "SELECT id, full_name, position FROM staff WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    return render_template('staff/evaluation_form.html',
        page_title='Nouvelle evaluation',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        evaluation=None,
    )

@staff_bp.route('/staff/permissions', methods=['GET', 'POST'])
@login_required
@permission_required('staff.manage')
def permissions():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        staff_id = request.form.get('staff_id')
        permission_type = request.form.get('permission_type')
        start_date = request.form.get('start_date')
        end_date = request.form.get('end_date') or None
        start_time = request.form.get('start_time') or None
        end_time = request.form.get('end_time') or None
        reason = request.form.get('reason') or None
        status = request.form.get('status', 'pending')
        conn.execute("""
            INSERT INTO staff_permissions (school_id, staff_id, permission_type, start_date, end_date, start_time, end_time, reason, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (school_id, staff_id, permission_type, start_date, end_date, start_time, end_time, reason, status))
        conn.commit()
        flash('Permission ajoutee avec succes', 'success')
        return redirect('/staff/permissions')

    items = conn.execute("""
        SELECT sp.*, s.full_name as staff_name, s.position
        FROM staff_permissions sp
        JOIN staff s ON sp.staff_id = s.id
        WHERE sp.school_id = ?
        ORDER BY sp.created_at DESC
    """, (school_id,)).fetchall()
    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('staff/permissions.html',
        page_title='Permissions',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        permissions=[dict(i) for i in items],
        staff_list=[dict(s) for s in staff_list],
    )

@staff_bp.route('/staff/permissions/delete/<int:perm_id>', methods=['POST'])
@login_required
@permission_required('staff.manage')
def delete_permission(perm_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM staff_permissions WHERE id = ? AND school_id = ?", (perm_id, school_id))
    notify_deletion(conn, session['user'], "une permission", url_for('staff.permissions'), session['user']['school_id'])
    conn.commit()
    flash('Permission supprimee', 'success')
    return redirect('/staff/permissions')

@staff_bp.route('/staff/permissions/approve/<int:perm_id>', methods=['POST'])
@login_required
@permission_required('staff.manage')
def approve_permission(perm_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    perm = conn.execute("""
        SELECT sp.*, s.full_name as staff_name
        FROM staff_permissions sp
        JOIN staff s ON sp.staff_id = s.id
        WHERE sp.id = ? AND sp.school_id = ?
    """, (perm_id, school_id)).fetchone()
    if perm:
        conn.execute("UPDATE staff_permissions SET status='approved' WHERE id=?", (perm_id,))
        conn.execute(
            "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
            ('info', f"Permission {perm['permission_type']} approuvee pour {perm['staff_name']}", '/staff/permissions', school_id),
        )
        conn.commit()
        flash('Permission approuvee.', 'success')
    return redirect('/staff/permissions')

@staff_bp.route('/staff/permissions/reject/<int:perm_id>', methods=['POST'])
@login_required
@permission_required('staff.manage')
def reject_permission(perm_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    perm = conn.execute("""
        SELECT sp.*, s.full_name as staff_name
        FROM staff_permissions sp
        JOIN staff s ON sp.staff_id = s.id
        WHERE sp.id = ? AND sp.school_id = ?
    """, (perm_id, school_id)).fetchone()
    if perm:
        conn.execute("UPDATE staff_permissions SET status='rejected' WHERE id=?", (perm_id,))
        conn.execute(
            "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
            ('info', f"Permission {perm['permission_type']} refusee pour {perm['staff_name']}", '/staff/permissions', school_id),
        )
        conn.commit()
        flash('Permission refusee.', 'success')
    return redirect('/staff/permissions')

@staff_bp.route('/staff/permissions/propose/<int:perm_id>', methods=['POST'])
@login_required
@permission_required('staff.manage')
def propose_permission(perm_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    perm = conn.execute("""
        SELECT sp.*, s.full_name as staff_name
        FROM staff_permissions sp
        JOIN staff s ON sp.staff_id = s.id
        WHERE sp.id = ? AND sp.school_id = ?
    """, (perm_id, school_id)).fetchone()
    proposed_start = request.form.get('proposed_start_date', '').strip()
    proposed_end = request.form.get('proposed_end_date', '').strip() or None
    message = request.form.get('message', '').strip() or None
    if not perm:
        flash('Demande introuvable.', 'error')
    elif not proposed_start:
        flash('La nouvelle date de debut est obligatoire.', 'error')
    else:
        conn.execute("""
            UPDATE staff_permissions
            SET proposed_start_date=?, proposed_end_date=?, admin_message=?, responded_at=NULL
            WHERE id=?
        """, (proposed_start, proposed_end, message, perm_id))
        conn.execute(
            "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
            ('info', f"Nouvelle date proposee pour {perm['permission_type']} de {perm['staff_name']} : {proposed_start}", '/staff-space', school_id),
        )
        conn.commit()
        flash('Nouvelle date proposee au personnel.', 'success')
    return redirect('/staff/permissions')

@staff_bp.route('/staff/bilan-hebdo')
@login_required
@permission_required('staff.view')
def bilan_hebdo():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("""
        SELECT swb.*, s.full_name as staff_name, s.position
        FROM staff_weekly_bilans swb
        JOIN staff s ON swb.staff_id = s.id
        WHERE swb.school_id = ?
        ORDER BY swb.week_start DESC, swb.created_at DESC
    """, (school_id,)).fetchall()
    return render_template('staff/bilan_hebdo.html',
        page_title='Bilans hebdomadaires',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        bilans=[dict(i) for i in items],
    )

@staff_bp.route('/staff/bilan-hebdo/add', methods=['GET', 'POST'])
@login_required
@permission_required('staff.manage')
def add_bilan_hebdo():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        week_start = request.form.get('week_start', '').strip()
        week_end = request.form.get('week_end', '').strip()
        ponctualite = request.form.get('ponctualite', '').strip()
        absences = request.form.get('absences', '').strip()
        tâches_realisees = request.form.get('tâches_realisees', '').strip()
        performances = request.form.get('performances', '').strip()
        observations_direction = request.form.get('observations_direction', '').strip()
        performance_score = request.form.get('performance_score', '').strip()

        if not staff_id or not week_start or not week_end:
            flash('Membre, debut et fin de semaine sont requis.', 'error')
            return redirect(url_for('staff.add_bilan_hebdo'))

        score = int(performance_score) if performance_score.isdigit() and 1 <= int(performance_score) <= 5 else None

        conn.execute("""
            INSERT INTO staff_weekly_bilans (school_id, staff_id, week_start, week_end, ponctualite, absences, tâches_realisees, performances, observations_direction, performance_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (school_id, staff_id, week_start, week_end, ponctualite or None, absences or None, tâches_realisees or None, performances or None, observations_direction or None, score))
        conn.commit()
        flash('Bilan hebdomadaire enregistre.', 'success')
        return redirect(url_for('staff.bilan_hebdo'))

    staff_list = conn.execute(
        "SELECT id, full_name, position FROM staff WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    return render_template('staff/bilan_hebdo_form.html',
        page_title='Ajouter un bilan hebdo',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        bilan=None,
    )

@staff_bp.route('/staff/bilan-hebdo/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('staff.manage')
def edit_bilan_hebdo(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        week_start = request.form.get('week_start', '').strip()
        week_end = request.form.get('week_end', '').strip()
        ponctualite = request.form.get('ponctualite', '').strip()
        absences = request.form.get('absences', '').strip()
        tâches_realisees = request.form.get('tâches_realisees', '').strip()
        performances = request.form.get('performances', '').strip()
        observations_direction = request.form.get('observations_direction', '').strip()
        performance_score = request.form.get('performance_score', '').strip()

        score = int(performance_score) if performance_score.isdigit() and 1 <= int(performance_score) <= 5 else None

        conn.execute("""
            UPDATE staff_weekly_bilans SET staff_id=?, week_start=?, week_end=?, ponctualite=?, absences=?, tâches_realisees=?, performances=?, observations_direction=?, performance_score=?
            WHERE id=? AND school_id=?
        """, (staff_id, week_start, week_end, ponctualite or None, absences or None, tâches_realisees or None, performances or None, observations_direction or None, score, id, school_id))
        conn.commit()
        flash('Bilan hebdomadaire modifie.', 'success')
        return redirect(url_for('staff.bilan_hebdo'))

    bilan = conn.execute("SELECT * FROM staff_weekly_bilans WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not bilan:
        flash('Bilan introuvable.', 'error')
        return redirect(url_for('staff.bilan_hebdo'))
    staff_list = conn.execute(
        "SELECT id, full_name, position FROM staff WHERE school_id = ? ORDER BY full_name",
        (school_id,),
    ).fetchall()
    return render_template('staff/bilan_hebdo_form.html',
        page_title='Modifier un bilan hebdo',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        bilan=dict(bilan),
    )

@staff_bp.route('/staff/bilan-hebdo/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('staff.manage')
def delete_bilan_hebdo(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM staff_weekly_bilans WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "un bilan hebdomadaire", url_for('staff.bilan_hebdo'), session['user']['school_id'])
    conn.commit()
    flash('Bilan hebdomadaire supprime.', 'success')
    return redirect(url_for('staff.bilan_hebdo'))

import os, time, json
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, send_file
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
import config

sirh_bp = Blueprint('sirh', __name__)

MONTHS_FR = ['Janvier','Fevrier','Mars','Avril','Mai','Juin','Juillet','Aout','Septembre','Octobre','Novembre','Decembre']

def _staff_stats(conn, school_id):
    total = conn.execute("SELECT COUNT(*) FROM staff WHERE school_id=?", (school_id,)).fetchone()[0]
    teachers = conn.execute("SELECT COUNT(*) FROM staff WHERE school_id=? AND position LIKE '%enseignant%' OR position LIKE '%instituteur%' OR position LIKE '%professeur%'", (school_id,)).fetchone()[0]
    admin = conn.execute("SELECT COUNT(*) FROM staff WHERE school_id=? AND (position LIKE '%administratif%' OR position LIKE '%comptable%' OR position LIKE '%secretaire%' OR position LIKE '%directeur%' OR position LIKE '%gestion%')", (school_id,)).fetchone()[0]
    cantine = conn.execute("SELECT COUNT(*) FROM staff WHERE school_id=? AND position LIKE '%cantine%' OR position LIKE '%cuisinier%'", (school_id,)).fetchone()[0]
    chauffeurs = conn.execute("SELECT COUNT(*) FROM staff WHERE school_id=? AND position LIKE '%chauffeur%' OR position LIKE '%conducteur%'", (school_id,)).fetchone()[0]
    securite = conn.execute("SELECT COUNT(*) FROM staff WHERE school_id=? AND position LIKE '%securite%' OR position LIKE '%gardien%' OR position LIKE '%vigile%'", (school_id,)).fetchone()[0]
    return {'total': total, 'teachers': teachers, 'admin': admin, 'cantine': cantine, 'chauffeurs': chauffeurs, 'securite': securite}

def _calculate_ipp(conn, school_id, staff_id):
    score = 0
    max_score = 100

    # Attendance (max 30 points)
    total_days = conn.execute("SELECT COUNT(*) FROM staff_pointage WHERE staff_id=? AND school_id=?", (staff_id, school_id)).fetchone()[0]
    on_time = conn.execute("SELECT COUNT(*) FROM staff_pointage WHERE staff_id=? AND school_id=? AND status='present'", (staff_id, school_id)).fetchone()[0]
    if total_days > 0:
        score += min(30, (on_time / total_days) * 30)

    # Punctuality via lateness (max 20 points)
    late_count = conn.execute("SELECT COUNT(*) FROM hr_lateness WHERE staff_id=? AND school_id=?", (staff_id, school_id)).fetchone()[0]
    score += max(0, 20 - late_count * 2)

    # Evaluations (max 30 points)
    evals = conn.execute("SELECT total_score FROM staff_evaluations WHERE staff_id=? AND school_id=? ORDER BY created_at DESC LIMIT 3", (staff_id, school_id)).fetchall()
    if evals:
        scores = []
        for e in evals:
            try:
                val = e['total_score']
                if val is None:
                    continue
                if isinstance(val, str) and '/' in val:
                    try:
                        num, den = val.split('/')
                        val = float(num) / float(den) * 20
                    except (ValueError, ZeroDivisionError):
                        continue
                scores.append(float(val))
            except (ValueError, TypeError):
                continue
        if scores:
            avg = sum(scores) / len(scores)
            score += min(30, (avg / 20) * 30)

    # Discipline (max 10 points)
    disc = conn.execute("SELECT COUNT(*) FROM hr_discipline WHERE staff_id=? AND school_id=?", (staff_id, school_id)).fetchone()[0]
    score += max(0, 10 - disc * 3)

    # Training participation (max 10 points)
    trainings = conn.execute("SELECT COUNT(*) FROM hr_trainings WHERE staff_id=? AND school_id=?", (staff_id, school_id)).fetchone()[0]
    score += min(10, trainings * 2)

    return round(min(score, 100))


# ═══════════════════════════════════════════════
# 1. TABLEAU DE BORD RH
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh')
@login_required
@permission_required('staff.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    stats = _staff_stats(conn, school_id)

    today = time.strftime('%Y-%m-%d')
    today_absences = conn.execute("""
        SELECT COUNT(*) FROM hr_absences WHERE school_id=? AND ? BETWEEN date_debut AND date_fin
    """, (school_id, today)).fetchone()[0]

    month = time.strftime('%m')
    anniversaries = conn.execute("""
        SELECT s.id, s.full_name, s.position, s.photo_url, s.birth_date FROM staff s
        WHERE s.school_id=? AND substr(s.birth_date,6,2)=?
        ORDER BY substr(s.birth_date,9,2)
    """, (school_id, month)).fetchall()

    expiring_contracts = conn.execute("""
        SELECT s.full_name, s.position, c.end_date, c.type FROM hr_contracts c
        JOIN staff s ON c.staff_id=s.id
        WHERE c.school_id=? AND c.status='actif' AND c.end_date IS NOT NULL
        AND julianday(c.end_date) - julianday(?) BETWEEN 0 AND 30
        ORDER BY c.end_date
    """, (school_id, today)).fetchall()

    presence_rate = 0
    total_pointage = conn.execute("SELECT COUNT(*) FROM staff_pointage WHERE school_id=? AND date=?", (school_id, today)).fetchone()[0]
    if total_pointage > 0:
        present = conn.execute("SELECT COUNT(*) FROM staff_pointage WHERE school_id=? AND date=? AND status='present'", (school_id, today)).fetchone()[0]
        presence_rate = round(present / total_pointage * 100, 1)

    recent_pointage = conn.execute("""
        SELECT p.*, s.full_name, s.position FROM staff_pointage p
        JOIN staff s ON p.staff_id=s.id
        WHERE p.school_id=? ORDER BY p.date DESC, p.check_in DESC LIMIT 10
    """, (school_id,)).fetchall()

    pending_leaves = conn.execute("""
        SELECT p.*, s.full_name, s.position FROM staff_permissions p
        JOIN staff s ON p.staff_id=s.id
        WHERE p.school_id=? AND p.status='pending' ORDER BY p.created_at DESC
    """, (school_id,)).fetchall()

    payroll_total = conn.execute("SELECT COALESCE(SUM(net_salary),0) FROM payroll WHERE school_id=? AND month=?", (school_id, time.strftime('%Y-%m'))).fetchone()[0]

    staff_list = conn.execute("SELECT id, full_name, position, department FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    ipp_data = []
    for s in staff_list:
        ipp = _calculate_ipp(conn, school_id, s['id'])
        ipp_data.append({'name': s['full_name'], 'position': s['position'], 'ipp': ipp})

    ipp_data_sorted = sorted(ipp_data, key=lambda x: x['ipp'], reverse=True)

    return render_template('sirh/index.html',
        page_title='Tableau de bord RH', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        stats=stats, today_absences=today_absences,
        anniversaries=[dict(a) for a in anniversaries],
        expiring_contracts=[dict(c) for c in expiring_contracts],
        presence_rate=presence_rate,
        recent_pointage=[dict(p) for p in recent_pointage],
        pending_leaves=[dict(l) for l in pending_leaves],
        payroll_total=payroll_total,
        ipp_data=ipp_data_sorted[:10],
    )


# ═══════════════════════════════════════════════
# 2. GESTION DU PERSONNEL
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/personnel')
@login_required
def personnel():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff_list = [dict(s) for s in conn.execute("SELECT * FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()]

    for s in staff_list:
        s['ipp'] = _calculate_ipp(conn, school_id, s['id'])

    return render_template('sirh/personnel.html',
        page_title='Personnel', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        staff_list=staff_list,
    )

@sirh_bp.route('/sirh/personnel/<int:id>')
@login_required
def personnel_profile(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff = conn.execute("SELECT * FROM staff WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not staff:
        flash('Employe introuvable.', 'error')
        return redirect(url_for('sirh.personnel'))

    ipp = _calculate_ipp(conn, school_id, id)
    contracts = conn.execute("SELECT * FROM hr_contracts WHERE staff_id=? AND school_id=? ORDER BY start_date DESC", (id, school_id)).fetchall()
    pointage = conn.execute("SELECT * FROM staff_pointage WHERE staff_id=? AND school_id=? ORDER BY date DESC LIMIT 30", (id, school_id)).fetchall()
    permissions = conn.execute("SELECT * FROM staff_permissions WHERE staff_id=? AND school_id=? ORDER BY created_at DESC", (id, school_id)).fetchall()
    evaluations = conn.execute("SELECT * FROM staff_evaluations WHERE staff_id=? AND school_id=? ORDER BY created_at DESC", (id, school_id)).fetchall()
    documents = conn.execute("SELECT * FROM staff_documents WHERE staff_id=? AND school_id=? AND is_archived=0 ORDER BY created_at DESC", (id, school_id)).fetchall()
    payroll_items = conn.execute("SELECT * FROM payroll WHERE staff_id=? AND school_id=? ORDER BY month DESC", (id, school_id)).fetchall()
    trainings = conn.execute("SELECT * FROM hr_trainings WHERE staff_id=? AND school_id=? ORDER BY start_date DESC", (id, school_id)).fetchall()

    return render_template('sirh/profile.html',
        page_title=staff['full_name'], user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        staff=dict(staff), ipp=ipp,
        contracts=[dict(c) for c in contracts],
        pointage=[dict(p) for p in pointage],
        permissions=[dict(p) for p in permissions],
        evaluations=[dict(e) for e in evaluations],
        documents=[dict(d) for d in documents],
        payroll_items=[dict(p) for p in payroll_items],
        trainings=[dict(t) for t in trainings],
        now=time.strftime('%Y-%m-%d'),
    )


# ═══════════════════════════════════════════════
# 2B. GESTION DES CONTRATS
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/contrats')
@login_required
def contrats():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    status_filter = request.args.get('status', '')
    type_filter = request.args.get('type', '')

    query = """
        SELECT c.*, s.full_name, s.position as staff_position, s.photo_url
        FROM hr_contracts c JOIN staff s ON c.staff_id=s.id
        WHERE c.school_id=?
    """
    params = [school_id]
    if status_filter:
        query += " AND c.status=?"
        params.append(status_filter)
    if type_filter:
        query += " AND c.type=?"
        params.append(type_filter)
    query += " ORDER BY c.start_date DESC"

    items = conn.execute(query, params).fetchall()

    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM hr_contracts WHERE school_id=?", (school_id,)).fetchone()[0],
        'actif': conn.execute("SELECT COUNT(*) FROM hr_contracts WHERE school_id=? AND status='actif'", (school_id,)).fetchone()[0],
        'cdi': conn.execute("SELECT COUNT(*) FROM hr_contracts WHERE school_id=? AND type='CDI' AND status='actif'", (school_id,)).fetchone()[0],
        'cdd': conn.execute("SELECT COUNT(*) FROM hr_contracts WHERE school_id=? AND type='CDD' AND status='actif'", (school_id,)).fetchone()[0],
        'stage': conn.execute("SELECT COUNT(*) FROM hr_contracts WHERE school_id=? AND type='Stage' AND status='actif'", (school_id,)).fetchone()[0],
        'expire': conn.execute("SELECT COUNT(*) FROM hr_contracts WHERE school_id=? AND status='actif' AND end_date IS NOT NULL AND date(end_date) < date('now')", (school_id,)).fetchone()[0],
    }

    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    return render_template('sirh/contrats.html',
        page_title='Contrats', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=[dict(i) for i in items],
        stats=stats,
        staff_list=[dict(s) for s in staff_list],
        status_filter=status_filter, type_filter=type_filter,
        today=time.strftime('%Y-%m-%d'),
    )

@sirh_bp.route('/sirh/contrats/add', methods=['GET', 'POST'])
@login_required
def add_contrat():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        type_c = request.form.get('type', '').strip()
        start_date = request.form.get('start_date', '').strip()
        end_date = request.form.get('end_date', '').strip()
        monthly_salary = request.form.get('monthly_salary', '0').strip()
        position = request.form.get('position', '').strip()
        department = request.form.get('department', '').strip()
        clause = request.form.get('clause', '').strip()
        signed_by_employer = request.form.get('signed_by_employer', '').strip()
        signed_by_employee = request.form.get('signed_by_employee', '').strip()
        signed_date = request.form.get('signed_date', '').strip()

        if not staff_id or not type_c or not start_date:
            flash('Employe, type et date de debut sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_contrat'))

        # if we don't know the position/department, take them from staff record
        if not position or not department:
            s = conn.execute("SELECT position, department FROM staff WHERE id=? AND school_id=?", (staff_id, school_id)).fetchone()
            if s:
                if not position:
                    position = s['position'] or ''
                if not department:
                    department = s['department'] or ''

        try:
            salary = float(monthly_salary or 0)
        except ValueError:
            salary = 0.0

        document_path = None
        original_name = None
        f = request.files.get('document')
        if f and f.filename:
            try:
                document_path, _, _ = _save_doc_file(f, school_id, staff_id, 'contrat')
                original_name = f.filename
            except ValueError as e:
                flash(str(e), 'error')

        conn.execute("""
            INSERT INTO hr_contracts(school_id, staff_id, type, start_date, end_date, status, monthly_salary,
                                     position, department, clause, signed_by_employer, signed_by_employee, signed_date,
                                     document_path, original_name)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (school_id, staff_id, type_c, start_date, end_date or None, 'actif', salary,
              position or None, department or None, clause or None,
              signed_by_employer or None, signed_by_employee or None, signed_date or None,
              document_path, original_name))
        conn.commit()
        flash('Contrat ajoute.', 'success')
        return redirect(url_for('sirh.contrats'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/contrat_form.html',
        page_title='Nouveau contrat', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        contrat=None,
    )

@sirh_bp.route('/sirh/contrats/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_contrat(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    contrat = conn.execute("SELECT * FROM hr_contracts WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not contrat:
        flash('Contrat introuvable.', 'error')
        return redirect(url_for('sirh.contrats'))

    if request.method == 'POST':
        type_c = request.form.get('type', '').strip()
        start_date = request.form.get('start_date', '').strip()
        end_date = request.form.get('end_date', '').strip()
        monthly_salary = request.form.get('monthly_salary', '0').strip()
        position = request.form.get('position', '').strip()
        department = request.form.get('department', '').strip()
        clause = request.form.get('clause', '').strip()
        status = request.form.get('status', 'actif').strip()
        signed_by_employer = request.form.get('signed_by_employer', '').strip()
        signed_by_employee = request.form.get('signed_by_employee', '').strip()
        signed_date = request.form.get('signed_date', '').strip()

        if not type_c or not start_date:
            flash('Type et date de debut sont obligatoires.', 'error')
            return redirect(url_for('sirh.edit_contrat', id=id))

        try:
            salary = float(monthly_salary or 0)
        except ValueError:
            salary = 0.0

        document_path = contrat['document_path']
        original_name = contrat['original_name']
        f = request.files.get('document')
        if f and f.filename:
            try:
                document_path, _, _ = _save_doc_file(f, school_id, contrat['staff_id'], 'contrat')
                original_name = f.filename
            except ValueError as e:
                flash(str(e), 'error')

        conn.execute("""
            UPDATE hr_contracts SET type=?, start_date=?, end_date=?, status=?, monthly_salary=?,
                   position=?, department=?, clause=?, signed_by_employer=?, signed_by_employee=?, signed_date=?,
                   document_path=?, original_name=?
            WHERE id=? AND school_id=?
        """, (type_c, start_date, end_date or None, status, salary,
              position or None, department or None, clause or None,
              signed_by_employer or None, signed_by_employee or None, signed_date or None,
              document_path, original_name,
              id, school_id))
        conn.commit()
        flash('Contrat mis a jour.', 'success')
        return redirect(url_for('sirh.contrats'))

    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/contrat_form.html',
        page_title='Modifier le contrat', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        contrat=dict(contrat),
    )

@sirh_bp.route('/sirh/contrats/delete/<int:id>', methods=['POST'])
@login_required
def delete_contrat(id):
    conn = get_db()
    contrat = conn.execute("SELECT * FROM hr_contracts WHERE id=?", (id,)).fetchone()
    if contrat and contrat['document_path']:
        folder = config.UPLOADS_DIR / 'hr_documents' / f"{contrat['school_id']}_{contrat['staff_id']}_contrat"
        path = os.path.join(folder, contrat['document_path'])
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
    conn.execute("DELETE FROM hr_contracts WHERE id=?", (id,))
    conn.commit()
    flash('Contrat supprime.', 'success')
    return redirect(url_for('sirh.contrats'))

@sirh_bp.route('/sirh/contrats/renew/<int:id>', methods=['POST'])
@login_required
def renew_contrat(id):
    conn = get_db()
    contrat = conn.execute("SELECT * FROM hr_contracts WHERE id=?", (id,)).fetchone()
    if not contrat:
        flash('Contrat introuvable.', 'error')
        return redirect(url_for('sirh.contrats'))
    new_count = (contrat['renewal_count'] or 0) + 1
    conn.execute("""
        UPDATE hr_contracts SET status='renouvele', renewal_count=? WHERE id=?
    """, (new_count, id))
    conn.commit()
    flash(f'Contrat renouvele ({new_count} renouvellement(s)).', 'success')
    return redirect(url_for('sirh.contrats'))

@sirh_bp.route('/sirh/contrats/<int:id>/status', methods=['POST'])
@login_required
def contrat_status(id):
    conn = get_db()
    status = request.form.get('status', 'actif')
    conn.execute("UPDATE hr_contracts SET status=? WHERE id=?", (status, id))
    conn.commit()
    flash('Statut du contrat mis a jour.', 'success')
    return redirect(url_for('sirh.contrats'))

@sirh_bp.route('/sirh/contrats/<int:id>/download', methods=['GET'])
@login_required
def download_contrat(id):
    user = session['user']
    conn = get_db()
    contrat = conn.execute("SELECT * FROM hr_contracts WHERE id=? AND school_id=?", (id, user['school_id'])).fetchone()
    if not contrat or not contrat['document_path']:
        flash('Contrat ou document introuvable.', 'error')
        return redirect(url_for('sirh.contrats'))
    folder = config.UPLOADS_DIR / 'hr_documents' / f"{contrat['school_id']}_{contrat['staff_id']}_contrat"
    path = os.path.join(folder, contrat['document_path'])
    if not os.path.exists(path):
        flash('Fichier introuvable sur le disque.', 'error')
        return redirect(url_for('sirh.contrats'))
    return send_file(path, as_attachment=True, download_name=contrat['original_name'] or contrat['document_path'])


# ═══════════════════════════════════════════════
# 2C. GESTION DES CARRIERES
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/carrieres')
@login_required
def carrieres():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    statut_filter = request.args.get('statut', '')

    query = """
        SELECT p.*, s.full_name, s.position, s.department, s.photo_url
        FROM hr_career_plans p JOIN staff s ON p.staff_id=s.id
        WHERE p.school_id=?
    """
    params = [school_id]
    if statut_filter:
        query += " AND p.statut=?"
        params.append(statut_filter)
    query += " ORDER BY p.created_at DESC"

    plans = conn.execute(query, params).fetchall()

    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM hr_career_plans WHERE school_id=?", (school_id,)).fetchone()[0],
        'en_cours': conn.execute("SELECT COUNT(*) FROM hr_career_plans WHERE school_id=? AND statut='en_cours'", (school_id,)).fetchone()[0],
        'atteint': conn.execute("SELECT COUNT(*) FROM hr_career_plans WHERE school_id=? AND statut='atteint'", (school_id,)).fetchone()[0],
        'abandonne': conn.execute("SELECT COUNT(*) FROM hr_career_plans WHERE school_id=? AND statut='abandonne'", (school_id,)).fetchone()[0],
        'promotions': conn.execute("SELECT COUNT(*) FROM hr_career_moves WHERE school_id=? AND type='promotion'", (school_id,)).fetchone()[0],
        'moves_total': conn.execute("SELECT COUNT(*) FROM hr_career_moves WHERE school_id=?", (school_id,)).fetchone()[0],
    }

    recent_moves = conn.execute("""
        SELECT m.*, s.full_name FROM hr_career_moves m
        JOIN staff s ON m.staff_id=s.id
        WHERE m.school_id=? ORDER BY m.date_mouvement DESC LIMIT 10
    """, (school_id,)).fetchall()

    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    return render_template('sirh/carrieres.html',
        page_title='Carrieres', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        plans=[dict(p) for p in plans],
        stats=stats,
        recent_moves=[dict(m) for m in recent_moves],
        staff_list=[dict(s) for s in staff_list],
        statut_filter=statut_filter,
    )

@sirh_bp.route('/sirh/carrieres/plans/add', methods=['GET', 'POST'])
@login_required
def add_plan():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        poste_actuel = request.form.get('poste_actuel', '').strip()
        poste_souhaite = request.form.get('poste_souhaite', '').strip()
        competences_requises = request.form.get('competences_requises', '').strip()
        actions = request.form.get('actions', '').strip()
        echeance = request.form.get('echeance', '').strip()

        if not staff_id or not poste_souhaite:
            flash('Employe et poste souhaite sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_plan'))

        if not poste_actuel:
            s = conn.execute("SELECT position FROM staff WHERE id=? AND school_id=?", (staff_id, school_id)).fetchone()
            if s and s['position']:
                poste_actuel = s['position']

        conn.execute("""
            INSERT INTO hr_career_plans(school_id, staff_id, poste_actuel, poste_souhaite, competences_requises, actions, echeance)
            VALUES (?,?,?,?,?,?,?)
        """, (school_id, staff_id, poste_actuel or None, poste_souhaite,
              competences_requises or None, actions or None, echeance or None))
        conn.commit()
        flash('Plan de carriere ajoute.', 'success')
        return redirect(url_for('sirh.carrieres'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/plan_form.html',
        page_title='Nouveau plan de carriere', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        plan=None,
    )

@sirh_bp.route('/sirh/carrieres/plans/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_plan(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    plan = conn.execute("SELECT * FROM hr_career_plans WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not plan:
        flash('Plan introuvable.', 'error')
        return redirect(url_for('sirh.carrieres'))

    if request.method == 'POST':
        poste_actuel = request.form.get('poste_actuel', '').strip()
        poste_souhaite = request.form.get('poste_souhaite', '').strip()
        competences_requises = request.form.get('competences_requises', '').strip()
        actions = request.form.get('actions', '').strip()
        echeance = request.form.get('echeance', '').strip()
        statut = request.form.get('statut', 'en_cours').strip()

        if not poste_souhaite:
            flash('Poste souhaite est obligatoire.', 'error')
            return redirect(url_for('sirh.edit_plan', id=id))

        conn.execute("""
            UPDATE hr_career_plans SET poste_actuel=?, poste_souhaite=?, competences_requises=?,
                   actions=?, echeance=?, statut=? WHERE id=? AND school_id=?
        """, (poste_actuel or None, poste_souhaite, competences_requises or None,
              actions or None, echeance or None, statut, id, school_id))
        conn.commit()
        flash('Plan mis a jour.', 'success')
        return redirect(url_for('sirh.carrieres'))

    return render_template('sirh/plan_form.html',
        page_title='Modifier le plan de carriere', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[],
        plan=dict(plan),
    )

@sirh_bp.route('/sirh/carrieres/plans/delete/<int:id>', methods=['POST'])
@login_required
def delete_plan(id):
    conn = get_db()
    conn.execute("DELETE FROM hr_career_plans WHERE id=?", (id,))
    conn.commit()
    flash('Plan supprime.', 'success')
    return redirect(url_for('sirh.carrieres'))

@sirh_bp.route('/sirh/carrieres/plans/<int:id>/status', methods=['POST'])
@login_required
def plan_status(id):
    conn = get_db()
    statut = request.form.get('statut', 'en_cours')
    conn.execute("UPDATE hr_career_plans SET statut=? WHERE id=?", (statut, id))
    conn.commit()
    flash('Statut du plan mis a jour.', 'success')
    return redirect(url_for('sirh.carrieres'))

@sirh_bp.route('/sirh/carrieres/mouvements')
@login_required
def carrieres_mouvements():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    moves = conn.execute("""
        SELECT m.*, s.full_name, s.photo_url FROM hr_career_moves m
        JOIN staff s ON m.staff_id=s.id
        WHERE m.school_id=? ORDER BY m.date_mouvement DESC
    """, (school_id,)).fetchall()
    return render_template('sirh/mouvements.html',
        page_title='Mouvements de carriere', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        moves=[dict(m) for m in moves],
    )

@sirh_bp.route('/sirh/carrieres/mouvements/add', methods=['GET', 'POST'])
@login_required
def add_mouvement():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        type_m = request.form.get('type', 'promotion').strip()
        poste_avant = request.form.get('poste_avant', '').strip()
        poste_apres = request.form.get('poste_apres', '').strip()
        date_mouvement = request.form.get('date_mouvement', '').strip()
        motif = request.form.get('motif', '').strip()

        if not staff_id or not date_mouvement:
            flash('Employe et date sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_mouvement'))

        conn.execute("""
            INSERT INTO hr_career_moves(school_id, staff_id, type, poste_avant, poste_apres, date_mouvement, motif)
            VALUES (?,?,?,?,?,?,?)
        """, (school_id, staff_id, type_m, poste_avant or None, poste_apres or None,
              date_mouvement, motif or None))

        # update staff position if it's a promotion/affectation with a new poste
        if poste_apres and type_m in ('promotion', 'mutation', 'affectation', 'titularisation'):
            conn.execute("UPDATE staff SET position=? WHERE id=? AND school_id=?", (poste_apres, staff_id, school_id))

        conn.commit()
        flash('Mouvement enregistre.', 'success')
        return redirect(url_for('sirh.carrieres_mouvements'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/mouvement_form.html',
        page_title='Nouveau mouvement', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
    )

@sirh_bp.route('/sirh/carrieres/mouvements/delete/<int:id>', methods=['POST'])
@login_required
def delete_mouvement(id):
    conn = get_db()
    conn.execute("DELETE FROM hr_career_moves WHERE id=?", (id,))
    conn.commit()
    flash('Mouvement supprime.', 'success')
    return redirect(url_for('sirh.carrieres_mouvements'))


# ═══════════════════════════════════════════════
# 2D. GESTION DE LA DISCIPLINE
# ═══════════════════════════════════════════════

DISCIPLINE_TYPES = ['avertissement_oral', 'avertissement_ecrit', 'avertissement', 'blame', 'retenue_salariale', 'suspension', 'mise_a_pied', 'licenciement']
DISCIPLINE_LABELS = {
    'avertissement_oral': 'Avertissement oral',
    'avertissement_ecrit': 'Avertissement ecrit',
    'avertissement': 'Avertissement',
    'blame': 'Blame',
    'retenue_salariale': 'Retenue salariale',
    'suspension': 'Suspension',
    'mise_a_pied': 'Mise a pied',
    'licenciement': 'Licenciement',
}

@sirh_bp.route('/sirh/discipline')
@login_required
def discipline():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    type_filter = request.args.get('type', '')
    statut_filter = request.args.get('statut', '')

    query = """
        SELECT d.*, s.full_name, s.position, s.photo_url
        FROM hr_discipline d JOIN staff s ON d.staff_id=s.id
        WHERE d.school_id=?
    """
    params = [school_id]
    if type_filter:
        query += " AND d.type=?"
        params.append(type_filter)
    if statut_filter:
        query += " AND d.statut=?"
        params.append(statut_filter)
    query += " ORDER BY d.created_at DESC"

    items = conn.execute(query, params).fetchall()

    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM hr_discipline WHERE school_id=?", (school_id,)).fetchone()[0],
        'actif': conn.execute("SELECT COUNT(*) FROM hr_discipline WHERE school_id=? AND statut='actif'", (school_id,)).fetchone()[0],
        'cloture': conn.execute("SELECT COUNT(*) FROM hr_discipline WHERE school_id=? AND statut='cloture'", (school_id,)).fetchone()[0],
        'licenciement': conn.execute("SELECT COUNT(*) FROM hr_discipline WHERE school_id=? AND type='licenciement'", (school_id,)).fetchone()[0],
        'suspension': conn.execute("SELECT COUNT(*) FROM hr_discipline WHERE school_id=? AND type='suspension'", (school_id,)).fetchone()[0],
        'avertissement': conn.execute("SELECT COUNT(*) FROM hr_discipline WHERE school_id=? AND (type='avertissement' OR type='avertissement_ecrit' OR type='avertissement_oral')", (school_id,)).fetchone()[0],
    }

    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    return render_template('sirh/discipline.html',
        page_title='Discipline', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=[dict(i) for i in items],
        stats=stats,
        staff_list=[dict(s) for s in staff_list],
        type_filter=type_filter, statut_filter=statut_filter,
        type_labels=DISCIPLINE_LABELS,
    )

@sirh_bp.route('/sirh/discipline/add', methods=['GET', 'POST'])
@login_required
def add_discipline():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        type_d = request.form.get('type', '').strip()
        motif = request.form.get('motif', '').strip()
        description = request.form.get('description', '').strip()
        date_faits = request.form.get('date_faits', '').strip()
        date_notification = request.form.get('date_notification', '').strip()
        sanction = request.form.get('sanction', '').strip()
        duree = request.form.get('duree', '').strip()
        pieces = request.form.get('pieces', '').strip()

        if not staff_id or not type_d or not motif:
            flash('Employe, type et motif sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_discipline'))

        conn.execute("""
            INSERT INTO hr_discipline(school_id, staff_id, type, motif, description, date_faits,
                                      date_notification, sanction, duree, pieces)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (school_id, staff_id, type_d, motif, description or None, date_faits or None,
              date_notification or None, sanction or None, duree or None, pieces or None))
        conn.commit()
        flash('Sanction enregistree.', 'success')
        return redirect(url_for('sirh.discipline'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/discipline_form.html',
        page_title='Nouvelle sanction', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        item=None,
        type_labels=DISCIPLINE_LABELS,
    )

@sirh_bp.route('/sirh/discipline/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_discipline(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    item = conn.execute("SELECT * FROM hr_discipline WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Sanction introuvable.', 'error')
        return redirect(url_for('sirh.discipline'))

    if request.method == 'POST':
        type_d = request.form.get('type', '').strip()
        motif = request.form.get('motif', '').strip()
        description = request.form.get('description', '').strip()
        date_faits = request.form.get('date_faits', '').strip()
        date_notification = request.form.get('date_notification', '').strip()
        sanction = request.form.get('sanction', '').strip()
        duree = request.form.get('duree', '').strip()
        pieces = request.form.get('pieces', '').strip()
        statut = request.form.get('statut', 'actif').strip()

        if not type_d or not motif:
            flash('Type et motif sont obligatoires.', 'error')
            return redirect(url_for('sirh.edit_discipline', id=id))

        conn.execute("""
            UPDATE hr_discipline SET type=?, motif=?, description=?, date_faits=?, date_notification=?,
                   sanction=?, duree=?, pieces=?, statut=? WHERE id=? AND school_id=?
        """, (type_d, motif, description or None, date_faits or None, date_notification or None,
              sanction or None, duree or None, pieces or None, statut, id, school_id))
        conn.commit()
        flash('Sanction mise a jour.', 'success')
        return redirect(url_for('sirh.discipline'))

    return render_template('sirh/discipline_form.html',
        page_title='Modifier la sanction', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[],
        item=dict(item),
        type_labels=DISCIPLINE_LABELS,
    )

@sirh_bp.route('/sirh/discipline/delete/<int:id>', methods=['POST'])
@login_required
def delete_discipline(id):
    conn = get_db()
    conn.execute("DELETE FROM hr_discipline WHERE id=?", (id,))
    conn.commit()
    flash('Sanction supprimee.', 'success')
    return redirect(url_for('sirh.discipline'))

@sirh_bp.route('/sirh/discipline/<int:id>/status', methods=['POST'])
@login_required
def discipline_status(id):
    conn = get_db()
    statut = request.form.get('statut', 'actif')
    conn.execute("UPDATE hr_discipline SET statut=? WHERE id=?", (statut, id))
    conn.commit()
    flash('Statut mis a jour.', 'success')
    return redirect(url_for('sirh.discipline'))


# ═══════════════════════════════════════════════
# 2E. GESTION DES PRIMES & BONUS
# ═══════════════════════════════════════════════

BONUS_LABELS = {
    'primes': 'Primes',
    'gratification': 'Gratification',
    'commission': 'Commission',
    '13e_mois': '13e mois',
    'interessement': 'Interessement',
}

@sirh_bp.route('/sirh/primes')
@login_required
def primes():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    type_filter = request.args.get('type', '')
    mois_filter = request.args.get('mois', time.strftime('%Y-%m'))

    query = """
        SELECT b.*, s.full_name, s.position, s.photo_url
        FROM hr_bonuses b JOIN staff s ON b.staff_id=s.id
        WHERE b.school_id=?
    """
    params = [school_id]
    if type_filter:
        query += " AND b.type=?"
        params.append(type_filter)
    if mois_filter:
        query += " AND b.mois=?"
        params.append(mois_filter)
    query += " ORDER BY b.created_at DESC"

    items = conn.execute(query, params).fetchall()

    stats = {
        'total': conn.execute("SELECT COALESCE(SUM(montant),0) FROM hr_bonuses WHERE school_id=?", (school_id,)).fetchone()[0],
        'count': conn.execute("SELECT COUNT(*) FROM hr_bonuses WHERE school_id=?", (school_id,)).fetchone()[0],
        'mois_total': conn.execute("SELECT COALESCE(SUM(montant),0) FROM hr_bonuses WHERE school_id=? AND mois=?", (school_id, mois_filter)).fetchone()[0],
        'mois_count': conn.execute("SELECT COUNT(*) FROM hr_bonuses WHERE school_id=? AND mois=?", (school_id, mois_filter)).fetchone()[0],
    }

    by_type = conn.execute("""
        SELECT type, COUNT(*) as count, COALESCE(SUM(montant),0) as total
        FROM hr_bonuses WHERE school_id=? GROUP BY type ORDER BY total DESC
    """, (school_id,)).fetchall()

    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    months = []
    for row in conn.execute("SELECT DISTINCT mois FROM hr_bonuses WHERE school_id=? ORDER BY mois DESC", (school_id,)).fetchall():
        months.append(row['mois'])

    return render_template('sirh/primes.html',
        page_title='Primes & Bonus', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=[dict(i) for i in items],
        stats=stats,
        by_type=[dict(t) for t in by_type],
        staff_list=[dict(s) for s in staff_list],
        type_filter=type_filter, mois_filter=mois_filter,
        months=months,
        bonus_labels=BONUS_LABELS,
    )

@sirh_bp.route('/sirh/primes/add', methods=['GET', 'POST'])
@login_required
def add_prime():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        type_b = request.form.get('type', '').strip()
        montant = request.form.get('montant', '').strip()
        mois = request.form.get('mois', '').strip()
        motif = request.form.get('motif', '').strip()

        if not staff_id or not type_b or not montant or not mois:
            flash('Employe, type, montant et mois sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_prime'))

        try:
            montant_f = float(montant)
        except ValueError:
            montant_f = 0
        if montant_f <= 0:
            flash('Montant invalide.', 'error')
            return redirect(url_for('sirh.add_prime'))

        conn.execute("""
            INSERT INTO hr_bonuses(school_id, staff_id, type, montant, mois, motif, valide_par)
            VALUES (?,?,?,?,?,?,?)
        """, (school_id, staff_id, type_b, montant_f, mois, motif or None, user['id']))
        conn.commit()
        flash('Prime enregistree.', 'success')
        return redirect(url_for('sirh.primes'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/prime_form.html',
        page_title='Nouvelle prime', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        item=None,
        bonus_labels=BONUS_LABELS,
        default_mois=time.strftime('%Y-%m'),
    )

@sirh_bp.route('/sirh/primes/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_prime(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    item = conn.execute("SELECT * FROM hr_bonuses WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Prime introuvable.', 'error')
        return redirect(url_for('sirh.primes'))

    if request.method == 'POST':
        type_b = request.form.get('type', '').strip()
        montant = request.form.get('montant', '').strip()
        mois = request.form.get('mois', '').strip()
        motif = request.form.get('motif', '').strip()

        if not type_b or not montant or not mois:
            flash('Type, montant et mois sont obligatoires.', 'error')
            return redirect(url_for('sirh.edit_prime', id=id))

        try:
            montant_f = float(montant)
        except ValueError:
            montant_f = 0

        conn.execute("""
            UPDATE hr_bonuses SET type=?, montant=?, mois=?, motif=? WHERE id=? AND school_id=?
        """, (type_b, montant_f, mois, motif or None, id, school_id))
        conn.commit()
        flash('Prime mise a jour.', 'success')
        return redirect(url_for('sirh.primes'))

    return render_template('sirh/prime_form.html',
        page_title='Modifier la prime', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[],
        item=dict(item),
        bonus_labels=BONUS_LABELS,
        default_mois=time.strftime('%Y-%m'),
    )

@sirh_bp.route('/sirh/primes/delete/<int:id>', methods=['POST'])
@login_required
def delete_prime(id):
    conn = get_db()
    conn.execute("DELETE FROM hr_bonuses WHERE id=?", (id,))
    conn.commit()
    flash('Prime supprimee.', 'success')
    return redirect(url_for('sirh.primes'))


# ═══════════════════════════════════════════════
# 2F. GESTION DES OBJECTIFS
# ═══════════════════════════════════════════════

OBJECTIF_STATUT_LABELS = {
    'en_cours': 'En cours',
    'atteint': 'Atteint',
    'depasse': 'Depasse',
    'abandonne': 'Abandonne',
}

@sirh_bp.route('/sirh/objectifs')
@login_required
def objectifs():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    statut_filter = request.args.get('statut', '')
    staff_filter = request.args.get('staff_id', '')

    query = """
        SELECT o.*, s.full_name, s.position, s.photo_url
        FROM hr_objectives o JOIN staff s ON o.staff_id=s.id
        WHERE o.school_id=?
    """
    params = [school_id]
    if statut_filter:
        query += " AND o.statut=?"
        params.append(statut_filter)
    if staff_filter:
        query += " AND o.staff_id=?"
        params.append(staff_filter)
    query += " ORDER BY o.created_at DESC"

    items = conn.execute(query, params).fetchall()

    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM hr_objectives WHERE school_id=?", (school_id,)).fetchone()[0],
        'en_cours': conn.execute("SELECT COUNT(*) FROM hr_objectives WHERE school_id=? AND statut='en_cours'", (school_id,)).fetchone()[0],
        'atteints': conn.execute("SELECT COUNT(*) FROM hr_objectives WHERE school_id=? AND statut IN ('atteint','depasse')", (school_id,)).fetchone()[0],
        'abandonnes': conn.execute("SELECT COUNT(*) FROM hr_objectives WHERE school_id=? AND statut='abandonne'", (school_id,)).fetchone()[0],
        'progression_moyenne': conn.execute("SELECT COALESCE(AVG(progression),0) FROM hr_objectives WHERE school_id=?", (school_id,)).fetchone()[0],
    }

    by_staff = conn.execute("""
        SELECT s.id as staff_id, s.full_name, COUNT(o.id) as nb,
               COALESCE(AVG(o.progression),0) as moy
        FROM staff s LEFT JOIN hr_objectives o ON o.staff_id=s.id AND o.school_id=?
        WHERE s.school_id=?
        GROUP BY s.id ORDER BY nb DESC
    """, (school_id, school_id)).fetchall()

    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    return render_template('sirh/objectifs.html',
        page_title='Objectifs', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=[dict(i) for i in items],
        stats=stats,
        by_staff=[dict(b) for b in by_staff],
        staff_list=[dict(s) for s in staff_list],
        statut_filter=statut_filter, staff_filter=staff_filter,
        objectif_statut_labels=OBJECTIF_STATUT_LABELS,
    )

@sirh_bp.route('/sirh/objectifs/add', methods=['GET', 'POST'])
@login_required
def add_objectif():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        periode_debut = request.form.get('periode_debut', '').strip()
        periode_fin = request.form.get('periode_fin', '').strip()
        indicateurs = request.form.get('indicateurs', '').strip()
        progression = request.form.get('progression', '').strip() or '0'

        if not staff_id or not title:
            flash('Employe et titre sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_objectif'))

        try:
            progression_i = min(100, max(0, int(progression)))
        except ValueError:
            progression_i = 0

        conn.execute("""
            INSERT INTO hr_objectives(school_id, staff_id, title, description, periode_debut, periode_fin, indicateurs, progression)
            VALUES (?,?,?,?,?,?,?,?)
        """, (school_id, staff_id, title, description or None, periode_debut or None, periode_fin or None, indicateurs or None, progression_i))
        conn.commit()
        flash('Objectif enregistre.', 'success')
        return redirect(url_for('sirh.objectifs'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/objectif_form.html',
        page_title='Nouvel objectif', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        item=None,
        objectif_statut_labels=OBJECTIF_STATUT_LABELS,
    )

@sirh_bp.route('/sirh/objectifs/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_objectif(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    item = conn.execute("SELECT * FROM hr_objectives WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Objectif introuvable.', 'error')
        return redirect(url_for('sirh.objectifs'))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        periode_debut = request.form.get('periode_debut', '').strip()
        periode_fin = request.form.get('periode_fin', '').strip()
        indicateurs = request.form.get('indicateurs', '').strip()
        progression = request.form.get('progression', '').strip() or '0'
        statut = request.form.get('statut', 'en_cours').strip()

        if not title:
            flash('Titre obligatoire.', 'error')
            return redirect(url_for('sirh.edit_objectif', id=id))

        try:
            progression_i = min(100, max(0, int(progression)))
        except ValueError:
            progression_i = 0

        if statut in ('atteint', 'depasse') and progression_i < 100:
            progression_i = 100
        if statut == 'abandonne':
            progression_i = 0

        conn.execute("""
            UPDATE hr_objectives SET title=?, description=?, periode_debut=?, periode_fin=?,
                   indicateurs=?, progression=?, statut=? WHERE id=? AND school_id=?
        """, (title, description or None, periode_debut or None, periode_fin or None, indicateurs or None, progression_i, statut, id, school_id))
        conn.commit()
        flash('Objectif mis a jour.', 'success')
        return redirect(url_for('sirh.objectifs'))

    return render_template('sirh/objectif_form.html',
        page_title='Modifier l\'objectif', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[],
        item=dict(item),
        objectif_statut_labels=OBJECTIF_STATUT_LABELS,
    )

@sirh_bp.route('/sirh/objectifs/delete/<int:id>', methods=['POST'])
@login_required
def delete_objectif(id):
    conn = get_db()
    conn.execute("DELETE FROM hr_objectives WHERE id=?", (id,))
    conn.commit()
    flash('Objectif supprime.', 'success')
    return redirect(url_for('sirh.objectifs'))

@sirh_bp.route('/sirh/objectifs/<int:id>/progression', methods=['POST'])
@login_required
def objectif_progression(id):
    conn = get_db()
    progression = request.form.get('progression', '').strip() or '0'
    try:
        progression_i = min(100, max(0, int(progression)))
    except ValueError:
        progression_i = 0
    conn.execute("UPDATE hr_objectives SET progression=? WHERE id=?", (progression_i, id))
    conn.commit()
    return redirect(url_for('sirh.objectifs'))


# ═══════════════════════════════════════════════
# 3. GESTION DES PRESENCES
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/presences')
@login_required
def presences():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    date_filter = request.args.get('date', time.strftime('%Y-%m-%d'))
    staff_id = request.args.get('staff_id', '')

    query = "SELECT p.*, s.full_name, s.position, s.department FROM staff_pointage p JOIN staff s ON p.staff_id=s.id WHERE p.school_id=?"
    params = [school_id]
    if staff_id:
        query += " AND p.staff_id=?"
        params.append(staff_id)
    if date_filter:
        query += " AND p.date=?"
        params.append(date_filter)
    query += " ORDER BY p.check_in DESC"

    items = conn.execute(query, params).fetchall()

    present = sum(1 for i in items if i['status'] == 'present')
    absent = sum(1 for i in items if i['status'] == 'absent')
    late = sum(1 for i in items if i['status'] == 'late')
    total = len(items)

    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    return render_template('sirh/presences.html',
        page_title='Presences', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=[dict(i) for i in items],
        staff_list=[dict(s) for s in staff_list],
        date_filter=date_filter, selected_staff=staff_id,
        present=present, absent=absent, late=late, total=total,
    )


# ═══════════════════════════════════════════════
# 4. HORAIRES & PERMANENCES
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/horaires')
@login_required
def horaires():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    schedules = conn.execute("""
        SELECT h.*, s.full_name, s.position, s.department FROM hr_schedules h
        JOIN staff s ON h.staff_id=s.id
        WHERE h.school_id=? ORDER BY h.jour_semaine, h.heure_debut
    """, (school_id,)).fetchall()
    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/horaires.html',
        page_title='Horaires', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        schedules=[dict(s) for s in schedules],
        staff_list=[dict(s) for s in staff_list],
        jours=['Lundi','Mardi','Mercredi','Jeudi','Vendredi','Samedi','Dimanche'],
    )

@sirh_bp.route('/sirh/horaires/add', methods=['GET','POST'])
@login_required
def add_horaire():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        staff_id = request.form.get('staff_id')
        jour_semaine = request.form.get('jour_semaine')
        heure_debut = request.form.get('heure_debut')
        heure_fin = request.form.get('heure_fin')
        type_h = request.form.get('type', 'normal')
        if not staff_id or not jour_semaine:
            flash('Employe et jour sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_horaire'))
        conn.execute("INSERT INTO hr_schedules(school_id, staff_id, jour_semaine, heure_debut, heure_fin, type) VALUES (?,?,?,?,?,?)",
                     (school_id, staff_id, jour_semaine, heure_debut, heure_fin, type_h))
        conn.commit()
        flash('Horaire ajoute.', 'success')
        return redirect(url_for('sirh.horaires'))
    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/horaire_form.html',
        page_title='Ajouter un horaire', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
    )

PERMANENCE_TYPE_LABELS = {
    'normale': 'Normale',
    'garde_nuit': 'Garde de nuit',
    'weekend': 'Week-end',
    'ferie': 'Jours feries',
}
PERMANENCE_STATUT_LABELS = {
    'planifiee': 'Planifiee',
    'effectuee': 'Effectuee',
    'annulee': 'Annulee',
}
PERMANENCE_JOURS = {
    1: 'Lundi', 2: 'Mardi', 3: 'Mercredi', 4: 'Jeudi',
    5: 'Vendredi', 6: 'Samedi', 7: 'Dimanche',
}

@sirh_bp.route('/sirh/permanences')
@login_required
def permanences():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    staff_filter = request.args.get('staff_id', '')
    type_filter = request.args.get('type', '')
    statut_filter = request.args.get('statut', '')
    mois_filter = request.args.get('mois', '')  # YYYY-MM

    query = """
        SELECT p.*, s.full_name, s.position, s.photo_url FROM hr_permanences p
        JOIN staff s ON p.staff_id=s.id
        WHERE p.school_id=?
    """
    params = [school_id]
    if staff_filter:
        query += " AND p.staff_id=?"
        params.append(staff_filter)
    if type_filter:
        query += " AND p.type_permanence=?"
        params.append(type_filter)
    if statut_filter:
        query += " AND p.statut=?"
        params.append(statut_filter)
    if mois_filter:
        query += " AND substr(p.date_permanence,1,7)=?"
        params.append(mois_filter)
    query += " ORDER BY p.date_permanence DESC, p.heure_debut"

    rows = conn.execute(query, params).fetchall()
    items = []
    today = time.strftime('%Y-%m-%d')
    for r in rows:
        d = dict(r)
        d['type_label'] = PERMANENCE_TYPE_LABELS.get(d['type_permanence'], d['type_permanence'])
        d['statut_label'] = PERMANENCE_STATUT_LABELS.get(d['statut'], d['statut'])
        d['jour_label'] = PERMANENCE_JOURS.get(d['jour_semaine'], '')
        d['est_passee'] = bool(d['date_permanence'] and d['date_permanence'] < today)
        items.append(d)

    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM hr_permanences WHERE school_id=?", (school_id,)).fetchone()[0],
        'a_venir': conn.execute("SELECT COUNT(*) FROM hr_permanences WHERE school_id=? AND statut='planifiee' AND (date_permanence IS NULL OR date_permanence >= ?)", (school_id, today)).fetchone()[0],
        'effectuees': conn.execute("SELECT COUNT(*) FROM hr_permanences WHERE school_id=? AND statut='effectuee'", (school_id,)).fetchone()[0],
        'annulees': conn.execute("SELECT COUNT(*) FROM hr_permanences WHERE school_id=? AND statut='annulee'", (school_id,)).fetchone()[0],
        'gardes_nuit': conn.execute("SELECT COUNT(*) FROM hr_permanences WHERE school_id=? AND type_permanence='garde_nuit' AND statut='effectuee'", (school_id,)).fetchone()[0],
        'primes_total': conn.execute("SELECT COALESCE(SUM(prime),0) FROM hr_permanences WHERE school_id=? AND statut='effectuee'", (school_id,)).fetchone()[0],
    }

    by_type = conn.execute(
        "SELECT type_permanence, COUNT(*) AS n FROM hr_permanences WHERE school_id=? GROUP BY type_permanence ORDER BY n DESC",
        (school_id,)).fetchall()
    stats['by_type'] = [{'type': PERMANENCE_TYPE_LABELS.get(r['type_permanence'], r['type_permanence']), 'n': r['n']} for r in by_type]

    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    return render_template('sirh/permanences.html',
        page_title='Permanences', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=items, stats=stats,
        staff_list=[dict(s) for s in staff_list],
        staff_filter=staff_filter, type_filter=type_filter, statut_filter=statut_filter,
        mois_filter=mois_filter, today=today,
        type_labels=PERMANENCE_TYPE_LABELS, statut_labels=PERMANENCE_STATUT_LABELS,
    )


@sirh_bp.route('/sirh/permanences/add', methods=['GET', 'POST'])
@login_required
def add_permanence():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        jour_semaine = request.form.get('jour_semaine', '').strip()
        date_permanence = request.form.get('date_permanence', '').strip()
        heure_debut = request.form.get('heure_debut', '').strip()
        heure_fin = request.form.get('heure_fin', '').strip()
        lieu = request.form.get('lieu', '').strip()
        type_permanence = request.form.get('type_permanence', 'normale').strip()
        statut = request.form.get('statut', 'planifiee').strip()
        prime = request.form.get('prime', '').strip() or '0'
        notes = request.form.get('notes', '').strip()

        if not staff_id or not heure_debut or not heure_fin:
            flash('Employe, heure de debut et heure de fin sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_permanence'))

        if type_permanence not in PERMANENCE_TYPE_LABELS:
            type_permanence = 'normale'
        if statut not in PERMANENCE_STATUT_LABELS:
            statut = 'planifiee'
        try:
            prime_f = max(0.0, float(prime))
        except ValueError:
            prime_f = 0.0

        conn.execute("""
            INSERT INTO hr_permanences(school_id, staff_id, jour_semaine, date_permanence, heure_debut, heure_fin,
                                       lieu, type_permanence, statut, prime, notes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, (school_id, int(staff_id), int(jour_semaine) if jour_semaine.isdigit() and 1 <= int(jour_semaine) <= 7 else 0,
              date_permanence or None, heure_debut, heure_fin, lieu or None,
              type_permanence, statut, prime_f, notes or None))
        conn.commit()
        flash('Permanence ajoutee.', 'success')
        return redirect(url_for('sirh.permanences'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/permanence_form.html',
        page_title='Nouvelle permanence', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        item=None,
        type_labels=PERMANENCE_TYPE_LABELS, statut_labels=PERMANENCE_STATUT_LABELS,
        jours=PERMANENCE_JOURS,
    )


@sirh_bp.route('/sirh/permanences/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_permanence(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    item = conn.execute("SELECT * FROM hr_permanences WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Permanence introuvable.', 'error')
        return redirect(url_for('sirh.permanences'))

    if request.method == 'POST':
        jour_semaine = request.form.get('jour_semaine', '').strip()
        date_permanence = request.form.get('date_permanence', '').strip()
        heure_debut = request.form.get('heure_debut', '').strip()
        heure_fin = request.form.get('heure_fin', '').strip()
        lieu = request.form.get('lieu', '').strip()
        type_permanence = request.form.get('type_permanence', 'normale').strip()
        statut = request.form.get('statut', 'planifiee').strip()
        prime = request.form.get('prime', '').strip() or '0'
        notes = request.form.get('notes', '').strip()

        if not heure_debut or not heure_fin:
            flash('Heure de debut et heure de fin sont obligatoires.', 'error')
            return redirect(url_for('sirh.edit_permanence', id=id))

        if type_permanence not in PERMANENCE_TYPE_LABELS:
            type_permanence = 'normale'
        if statut not in PERMANENCE_STATUT_LABELS:
            statut = 'planifiee'
        try:
            prime_f = max(0.0, float(prime))
        except ValueError:
            prime_f = 0.0

        conn.execute("""
            UPDATE hr_permanences SET jour_semaine=?, date_permanence=?, heure_debut=?, heure_fin=?, lieu=?,
                   type_permanence=?, statut=?, prime=?, notes=? WHERE id=? AND school_id=?
        """, (int(jour_semaine) if jour_semaine.isdigit() and 1 <= int(jour_semaine) <= 7 else 0,
              date_permanence or None, heure_debut, heure_fin, lieu or None,
              type_permanence, statut, prime_f, notes or None, id, school_id))
        conn.commit()
        flash('Permanence mise a jour.', 'success')
        return redirect(url_for('sirh.permanences'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/permanence_form.html',
        page_title='Modifier la permanence', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        item=dict(item),
        type_labels=PERMANENCE_TYPE_LABELS, statut_labels=PERMANENCE_STATUT_LABELS,
        jours=PERMANENCE_JOURS,
    )


@sirh_bp.route('/sirh/permanences/<int:id>/statut', methods=['POST'])
@login_required
def update_permanence_statut(id):
    conn = get_db()
    statut = request.form.get('statut', 'planifiee').strip()
    if statut not in PERMANENCE_STATUT_LABELS:
        statut = 'planifiee'
    conn.execute("UPDATE hr_permanences SET statut=? WHERE id=?", (statut, id))
    conn.commit()
    flash('Statut de la permanence mis a jour.', 'success')
    return redirect(url_for('sirh.permanences'))


@sirh_bp.route('/sirh/permanences/delete/<int:id>', methods=['POST'])
@login_required
def delete_permanence(id):
    conn = get_db()
    conn.execute("DELETE FROM hr_permanences WHERE id=?", (id,))
    conn.commit()
    flash('Permanence supprimee.', 'success')
    return redirect(url_for('sirh.permanences'))


# ═══════════════════════════════════════════════
# 5. CONGES & PERMISSIONS
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/conges')
@login_required
def conges():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("""
        SELECT p.*, s.full_name, s.position FROM staff_permissions p
        JOIN staff s ON p.staff_id=s.id
        WHERE p.school_id=? ORDER BY p.created_at DESC
    """, (school_id,)).fetchall()
    balances = conn.execute("""
        SELECT b.*, s.full_name FROM hr_leave_balances b
        JOIN staff s ON b.staff_id=s.id
        WHERE b.school_id=? ORDER BY s.full_name
    """, (school_id,)).fetchall()
    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/conges.html',
        page_title='Conges & Permissions', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=[dict(i) for i in items],
        balances=[dict(b) for b in balances],
        staff_list=[dict(s) for s in staff_list],
    )

@sirh_bp.route('/sirh/conges/approve/<int:id>', methods=['POST'])
@login_required
def approve_conge(id):
    conn = get_db()
    conn.execute("UPDATE staff_permissions SET status='approved' WHERE id=?", (id,))
    conn.commit()
    flash('Permission approuvee.', 'success')
    return redirect(url_for('sirh.conges'))

@sirh_bp.route('/sirh/conges/reject/<int:id>', methods=['POST'])
@login_required
def reject_conge(id):
    conn = get_db()
    conn.execute("UPDATE staff_permissions SET status='rejected' WHERE id=?", (id,))
    conn.commit()
    flash('Permission rejetee.', 'success')
    return redirect(url_for('sirh.conges'))

@sirh_bp.route('/sirh/conges/propose/<int:id>', methods=['POST'])
@login_required
def propose_conge(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    perm = conn.execute("""
        SELECT sp.*, s.full_name FROM staff_permissions sp
        JOIN staff s ON sp.staff_id=s.id
        WHERE sp.id=? AND sp.school_id=?
    """, (id, school_id)).fetchone()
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
        """, (proposed_start, proposed_end, message, id))
        conn.execute(
            "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
            ('info', f"Nouvelle date proposee pour {perm['permission_type']} de {perm['full_name']} : {proposed_start}", '/staff-space', school_id),
        )
        conn.commit()
        flash('Nouvelle date proposee au personnel.', 'success')
    return redirect(url_for('sirh.conges'))


# ═══════════════════════════════════════════════
# 6. EVALUATIONS DU PERSONNEL
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/evaluations')
@login_required
def evaluations():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("""
        SELECT e.*, s.full_name, s.position FROM staff_evaluations e
        JOIN staff s ON e.staff_id=s.id
        WHERE e.school_id=? ORDER BY e.created_at DESC
    """, (school_id,)).fetchall()
    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/evaluations.html',
        page_title='Evaluations', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=[dict(i) for i in items],
        staff_list=[dict(s) for s in staff_list],
    )


# ═══════════════════════════════════════════════
# 7. RECRUTEMENT
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/recrutement')
@login_required
def recrutement():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("SELECT * FROM hr_recruitment WHERE school_id=? ORDER BY created_at DESC", (school_id,)).fetchall()
    return render_template('sirh/recrutement.html',
        page_title='Recrutement', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=[dict(i) for i in items],
    )

@sirh_bp.route('/sirh/recrutement/add', methods=['GET','POST'])
@login_required
def add_recrutement():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone', '').strip()
        poste = request.form.get('poste', '').strip()
        notes = request.form.get('notes', '').strip()

        if not full_name or not poste:
            flash('Nom et poste sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_recrutement'))

        cv_path = None
        cv = request.files.get('cv')
        if cv and cv.filename:
            from app.helpers import validate_upload_file
            ok, err = validate_upload_file(cv)
            if not ok:
                flash(f"CV : {err}", 'error')
                return redirect(url_for('sirh.add_recrutement'))
            ext = os.path.splitext(cv.filename)[1].lower()
            upload_dir = config.UPLOADS_DIR / 'recruitment'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"cv_{school_id}_{int(time.time())}{ext}")
            cv.save(os.path.join(upload_dir, filename))
            cv_path = '/static/uploads/recruitment/' + filename

        lettre_path = None
        lettre = request.files.get('lettre')
        if lettre and lettre.filename:
            from app.helpers import validate_upload_file
            ok, err = validate_upload_file(lettre)
            if not ok:
                flash(f"Lettre : {err}", 'error')
                return redirect(url_for('sirh.add_recrutement'))
            ext = os.path.splitext(lettre.filename)[1].lower()
            upload_dir = config.UPLOADS_DIR / 'recruitment'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"lettre_{school_id}_{int(time.time())}{ext}")
            lettre.save(os.path.join(upload_dir, filename))
            lettre_path = '/static/uploads/recruitment/' + filename

        conn.execute(
            "INSERT INTO hr_recruitment(school_id, full_name, email, phone, poste, cv_path, lettre_path, notes) VALUES (?,?,?,?,?,?,?,?)",
            (school_id, full_name, email or None, phone or None, poste, cv_path, lettre_path, notes or None),
        )
        conn.commit()
        flash('Candidature ajoutee.', 'success')
        return redirect(url_for('sirh.recrutement'))

    return render_template('sirh/recrutement_form.html',
        page_title='Nouvelle candidature', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
    )

@sirh_bp.route('/sirh/recrutement/<int:id>/status', methods=['POST'])
@login_required
def update_recrutement_status(id):
    conn = get_db()
    status = request.form.get('status', 'nouveau')
    conn.execute("UPDATE hr_recruitment SET statut=? WHERE id=?", (status, id))
    conn.commit()
    flash('Statut mis a jour.', 'success')
    return redirect(url_for('sirh.recrutement'))


# ═══════════════════════════════════════════════
# 7B. GESTION DES ENTRETIENS
# ═══════════════════════════════════════════════

ENTRETIEN_TYPE_LABELS = {
    'physique': 'Physique',
    'visio': 'Visio',
    'telephonique': 'Telephonique',
}

ENTRETIEN_STATUT_LABELS = {
    'planifie': 'Planifie',
    'realise': 'Realise',
    'annule': 'Annule',
}

@sirh_bp.route('/sirh/entretiens')
@login_required
def entretiens():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    statut_filter = request.args.get('statut', '')
    type_filter = request.args.get('type', '')

    query = """
        SELECT i.*, r.poste, r.email, r.phone
        FROM hr_interviews i LEFT JOIN hr_recruitment r ON i.recruitment_id=r.id
        WHERE i.school_id=?
    """
    params = [school_id]
    if statut_filter:
        query += " AND i.statut=?"
        params.append(statut_filter)
    if type_filter:
        query += " AND i.type=?"
        params.append(type_filter)
    query += " ORDER BY i.interview_date DESC"

    items = conn.execute(query, params).fetchall()

    today = time.strftime('%Y-%m-%d')
    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM hr_interviews WHERE school_id=?", (school_id,)).fetchone()[0],
        'planifies': conn.execute("SELECT COUNT(*) FROM hr_interviews WHERE school_id=? AND statut='planifie'", (school_id,)).fetchone()[0],
        'a_venir': conn.execute("SELECT COUNT(*) FROM hr_interviews WHERE school_id=? AND statut='planifie' AND interview_date>=?", (school_id, today)).fetchone()[0],
        'realises': conn.execute("SELECT COUNT(*) FROM hr_interviews WHERE school_id=? AND statut='realise'", (school_id,)).fetchone()[0],
        'annules': conn.execute("SELECT COUNT(*) FROM hr_interviews WHERE school_id=? AND statut='annule'", (school_id,)).fetchone()[0],
    }

    candidates = conn.execute("SELECT id, full_name, poste FROM hr_recruitment WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    return render_template('sirh/entretiens.html',
        page_title='Entretiens', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=[dict(i) for i in items],
        stats=stats,
        candidates=[dict(c) for c in candidates],
        statut_filter=statut_filter, type_filter=type_filter,
        entretien_type_labels=ENTRETIEN_TYPE_LABELS,
        entretien_statut_labels=ENTRETIEN_STATUT_LABELS,
    )

@sirh_bp.route('/sirh/entretiens/add', methods=['GET', 'POST'])
@login_required
def add_entretien():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        recruitment_id = request.form.get('recruitment_id', '').strip()
        candidat_name = request.form.get('candidat_name', '').strip()
        interview_date = request.form.get('interview_date', '').strip()
        heure = request.form.get('heure', '').strip()
        type_i = request.form.get('type', 'physique').strip()
        interviewer = request.form.get('interviewer', '').strip()
        notes = request.form.get('notes', '').strip()

        if recruitment_id:
            cand = conn.execute("SELECT full_name FROM hr_recruitment WHERE id=? AND school_id=?", (recruitment_id, school_id)).fetchone()
            if cand:
                candidat_name = cand['full_name']

        if not candidat_name or not interview_date:
            flash('Candidat et date sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_entretien'))

        conn.execute("""
            INSERT INTO hr_interviews(school_id, recruitment_id, candidat_name, interview_date, heure, type, interviewer, notes)
            VALUES (?,?,?,?,?,?,?,?)
        """, (school_id, int(recruitment_id) if recruitment_id else None, candidat_name,
              interview_date, heure or None, type_i, interviewer or None, notes or None))
        if recruitment_id:
            conn.execute("UPDATE hr_recruitment SET statut='entretien' WHERE id=?", (int(recruitment_id),))
        conn.commit()
        flash('Entretien planifie.', 'success')
        return redirect(url_for('sirh.entretiens'))

    candidates = conn.execute("SELECT id, full_name, poste FROM hr_recruitment WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/entretien_form.html',
        page_title='Nouvel entretien', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        candidates=[dict(c) for c in candidates],
        item=None,
        entretien_type_labels=ENTRETIEN_TYPE_LABELS,
        entretien_statut_labels=ENTRETIEN_STATUT_LABELS,
        today=time.strftime('%Y-%m-%d'),
    )

@sirh_bp.route('/sirh/entretiens/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_entretien(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    item = conn.execute("SELECT * FROM hr_interviews WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Entretien introuvable.', 'error')
        return redirect(url_for('sirh.entretiens'))

    if request.method == 'POST':
        recruitment_id = request.form.get('recruitment_id', '').strip()
        candidat_name = request.form.get('candidat_name', '').strip()
        interview_date = request.form.get('interview_date', '').strip()
        heure = request.form.get('heure', '').strip()
        type_i = request.form.get('type', 'physique').strip()
        interviewer = request.form.get('interviewer', '').strip()
        notes = request.form.get('notes', '').strip()
        evaluation = request.form.get('evaluation', '').strip()
        statut = request.form.get('statut', 'planifie').strip()

        if recruitment_id:
            cand = conn.execute("SELECT full_name FROM hr_recruitment WHERE id=? AND school_id=?", (recruitment_id, school_id)).fetchone()
            if cand:
                candidat_name = cand['full_name']

        if not candidat_name or not interview_date:
            flash('Candidat et date sont obligatoires.', 'error')
            return redirect(url_for('sirh.edit_entretien', id=id))

        try:
            evaluation_i = int(evaluation) if evaluation else None
        except ValueError:
            evaluation_i = None

        conn.execute("""
            UPDATE hr_interviews SET recruitment_id=?, candidat_name=?, interview_date=?, heure=?,
                   type=?, interviewer=?, notes=?, evaluation=?, statut=?
            WHERE id=? AND school_id=?
        """, (int(recruitment_id) if recruitment_id else None, candidat_name, interview_date,
              heure or None, type_i, interviewer or None, notes or None, evaluation_i, statut, id, school_id))
        if recruitment_id:
            conn.execute("UPDATE hr_recruitment SET statut='entretien' WHERE id=?", (int(recruitment_id),))
        conn.commit()
        flash('Entretien mis a jour.', 'success')
        return redirect(url_for('sirh.entretiens'))

    candidates = conn.execute("SELECT id, full_name, poste FROM hr_recruitment WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/entretien_form.html',
        page_title='Modifier l\'entretien', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        candidates=[dict(c) for c in candidates],
        item=dict(item),
        entretien_type_labels=ENTRETIEN_TYPE_LABELS,
        entretien_statut_labels=ENTRETIEN_STATUT_LABELS,
        today=time.strftime('%Y-%m-%d'),
    )

@sirh_bp.route('/sirh/entretiens/delete/<int:id>', methods=['POST'])
@login_required
def delete_entretien(id):
    conn = get_db()
    conn.execute("DELETE FROM hr_interviews WHERE id=?", (id,))
    conn.commit()
    flash('Entretien supprime.', 'success')
    return redirect(url_for('sirh.entretiens'))

@sirh_bp.route('/sirh/entretiens/<int:id>/status', methods=['POST'])
@login_required
def update_entretien_status(id):
    conn = get_db()
    statut = request.form.get('status', 'planifie')
    item = conn.execute("SELECT recruitment_id FROM hr_interviews WHERE id=?", (id,)).fetchone()
    conn.execute("UPDATE hr_interviews SET statut=? WHERE id=?", (statut, id))
    if item and item['recruitment_id'] and statut == 'realise':
        conn.execute("UPDATE hr_recruitment SET statut='retenu' WHERE id=?", (item['recruitment_id'],))
    conn.commit()
    flash('Statut mis a jour.', 'success')
    return redirect(url_for('sirh.entretiens'))


# ═══════════════════════════════════════════════
# 8. FORMATIONS
# ═══════════════════════════════════════════════

FORMATION_TYPE_LABELS = {
    'interne': 'Interne',
    'externe': 'Externe',
    'en_ligne': 'En ligne',
    'certification': 'Certification',
}

FORMATION_STATUT_LABELS = {
    'planifie': 'Planifie',
    'en_cours': 'En cours',
    'termine': 'Termine',
    'annule': 'Annule',
}

FORMATION_FINANCEMENT_LABELS = {
    'employeur': 'Employeur',
    'employe': 'Employe',
    'partage': 'Partage',
    'bourse': 'Bourse',
}

@sirh_bp.route('/sirh/formations')
@login_required
def formations():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    staff_filter = request.args.get('staff_id', '')
    type_filter = request.args.get('type', '')
    statut_filter = request.args.get('statut', '')

    query = """
        SELECT t.*, s.full_name, s.position FROM hr_trainings t
        JOIN staff s ON t.staff_id=s.id
        WHERE t.school_id=?
    """
    params = [school_id]
    if staff_filter:
        query += " AND t.staff_id=?"
        params.append(staff_filter)
    if type_filter:
        query += " AND t.type=?"
        params.append(type_filter)
    if statut_filter:
        query += " AND t.statut=?"
        params.append(statut_filter)
    query += " ORDER BY t.start_date DESC"

    rows = conn.execute(query, params).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d['type_label'] = FORMATION_TYPE_LABELS.get(d['type'], d['type'])
        d['statut_label'] = FORMATION_STATUT_LABELS.get(d['statut'], d['statut'])
        d['financement_label'] = FORMATION_FINANCEMENT_LABELS.get(d['financement'], d['financement'])
        items.append(d)

    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM hr_trainings WHERE school_id=?", (school_id,)).fetchone()[0],
        'planifiees': conn.execute("SELECT COUNT(*) FROM hr_trainings WHERE school_id=? AND statut='planifie'", (school_id,)).fetchone()[0],
        'en_cours': conn.execute("SELECT COUNT(*) FROM hr_trainings WHERE school_id=? AND statut='en_cours'", (school_id,)).fetchone()[0],
        'terminees': conn.execute("SELECT COUNT(*) FROM hr_trainings WHERE school_id=? AND statut='termine'", (school_id,)).fetchone()[0],
        'cout_total': conn.execute("SELECT COALESCE(SUM(cout),0) FROM hr_trainings WHERE school_id=? AND statut IN ('planifie','en_cours','termine')", (school_id,)).fetchone()[0],
        'certifs': conn.execute("SELECT COUNT(*) FROM hr_trainings WHERE school_id=? AND certification IS NOT NULL AND certification != ''", (school_id,)).fetchone()[0],
    }

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    return render_template('sirh/formations.html',
        page_title='Formations', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=items, stats=stats,
        staff_list=[dict(s) for s in staff_list],
        staff_filter=staff_filter, type_filter=type_filter, statut_filter=statut_filter,
        type_labels=FORMATION_TYPE_LABELS, statut_labels=FORMATION_STATUT_LABELS,
    )


@sirh_bp.route('/sirh/formations/add', methods=['GET', 'POST'])
@login_required
@permission_required('staff.manage')
def add_formation():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    pre_staff_id = request.args.get('staff_id', '').strip()

    if request.method == 'POST':
        form = request.form
        staff_val = form.get('staff_id', '').strip()
        titre = form.get('titre', '').strip()
        organisme = form.get('organisme', '').strip()
        ftype = form.get('type', 'interne').strip()
        start_date = form.get('start_date', '').strip()
        end_date = form.get('end_date', '').strip()
        duree = form.get('duree_heures', '').strip() or '0'
        cout = form.get('cout', '').strip() or '0'
        financement = form.get('financement', 'employeur').strip()
        certification = form.get('certification', '').strip()
        statut = form.get('statut', 'planifie').strip()
        description = form.get('description', '').strip()
        notes = form.get('notes', '').strip()

        if not staff_val or not titre:
            flash('Employe et intitule de la formation sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_formation'))

        if ftype not in FORMATION_TYPE_LABELS:
            ftype = 'interne'
        if statut not in FORMATION_STATUT_LABELS:
            statut = 'planifie'
        if financement not in FORMATION_FINANCEMENT_LABELS:
            financement = 'employeur'
        try:
            duree_f = max(0.0, float(duree))
        except ValueError:
            duree_f = 0.0
        try:
            cout_f = max(0.0, float(cout))
        except ValueError:
            cout_f = 0.0

        conn.execute("""
            INSERT INTO hr_trainings(school_id, staff_id, titre, organisme, type, start_date, end_date,
                                     duree_heures, cout, financement, certification, statut, description, notes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (school_id, int(staff_val), titre, organisme or None, ftype,
              start_date or None, end_date or None, duree_f, cout_f, financement,
              certification or None, statut, description or None, notes or None))
        conn.commit()
        flash('Formation ajoutee.', 'success')
        return redirect(url_for('sirh.formations'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/formation_form.html',
        page_title='Nouvelle formation', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        item=None, pre_staff_id=pre_staff_id,
        type_labels=FORMATION_TYPE_LABELS, statut_labels=FORMATION_STATUT_LABELS,
        financement_labels=FORMATION_FINANCEMENT_LABELS,
    )


@sirh_bp.route('/sirh/formations/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('staff.manage')
def edit_formation(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    item = conn.execute("""
        SELECT t.*, s.full_name FROM hr_trainings t
        JOIN staff s ON t.staff_id=s.id
        WHERE t.id=? AND t.school_id=?
    """, (id, school_id)).fetchone()
    if not item:
        flash('Formation introuvable.', 'error')
        return redirect(url_for('sirh.formations'))

    if request.method == 'POST':
        form = request.form
        titre = form.get('titre', '').strip()
        organisme = form.get('organisme', '').strip()
        ftype = form.get('type', 'interne').strip()
        start_date = form.get('start_date', '').strip()
        end_date = form.get('end_date', '').strip()
        duree = form.get('duree_heures', '').strip() or '0'
        cout = form.get('cout', '').strip() or '0'
        financement = form.get('financement', 'employeur').strip()
        certification = form.get('certification', '').strip()
        statut = form.get('statut', 'planifie').strip()
        description = form.get('description', '').strip()
        notes = form.get('notes', '').strip()

        if not titre:
            flash('L intitule de la formation est obligatoire.', 'error')
            return redirect(url_for('sirh.edit_formation', id=id))

        if ftype not in FORMATION_TYPE_LABELS:
            ftype = 'interne'
        if statut not in FORMATION_STATUT_LABELS:
            statut = 'planifie'
        if financement not in FORMATION_FINANCEMENT_LABELS:
            financement = 'employeur'
        try:
            duree_f = max(0.0, float(duree))
        except ValueError:
            duree_f = 0.0
        try:
            cout_f = max(0.0, float(cout))
        except ValueError:
            cout_f = 0.0

        conn.execute("""
            UPDATE hr_trainings SET titre=?, organisme=?, type=?, start_date=?, end_date=?, duree_heures=?,
                   cout=?, financement=?, certification=?, statut=?, description=?, notes=? WHERE id=? AND school_id=?
        """, (titre, organisme or None, ftype, start_date or None, end_date or None, duree_f, cout_f,
              financement, certification or None, statut, description or None, notes or None, id, school_id))
        conn.commit()
        flash('Formation mise a jour.', 'success')
        return redirect(url_for('sirh.formations'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/formation_form.html',
        page_title='Modifier la formation', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        item=dict(item), pre_staff_id='',
        type_labels=FORMATION_TYPE_LABELS, statut_labels=FORMATION_STATUT_LABELS,
        financement_labels=FORMATION_FINANCEMENT_LABELS,
    )


@sirh_bp.route('/sirh/formations/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('staff.manage')
def delete_formation(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM hr_trainings WHERE id=? AND school_id=?", (id, school_id))
    conn.commit()
    flash('Formation supprimee.', 'success')
    return redirect(url_for('sirh.formations'))


# ═══════════════════════════════════════════════
# 9. DOCUMENTS RH
# ═══════════════════════════════════════════════

DOC_TYPES = {
    'contrat': 'Contrat',
    'carte_identite': "Carte d'identite",
    'diplome': 'Diplome',
    'casier_judiciaire': 'Casier judiciaire',
    'certificat_medical': 'Certificat medical',
    'attestation_bancaire': 'Attestation bancaire',
    'cv': 'CV',
    'photo': "Photo d'identite",
    'lettre_nomination': 'Lettre de nomination',
    'evaluation': 'Evaluation',
    'avertissement': 'Avertissement',
}
DOC_TYPES_EXPIRING = ('carte_identite', 'casier_judiciaire', 'certificat_medical', 'contrat', 'attestation_bancaire')


def _doc_file_path(doc_id, filename):
    return os.path.join(config.UPLOADS_DIR, 'hr_documents', doc_id, filename)


def _save_doc_file(f, school_id, staff_id, doc_type):
    from app.helpers import validate_upload_file
    ok, err = validate_upload_file(f)
    if not ok:
        raise ValueError(err)
    ext = os.path.splitext(f.filename)[1].lower() or '.pdf'
    folder = config.UPLOADS_DIR / 'hr_documents' / f"{school_id}_{staff_id}_{doc_type}"
    os.makedirs(folder, exist_ok=True)
    filename = secure_filename(f"{doc_type}_{school_id}_{int(time.time())}_{os.path.splitext(f.filename)[0][:40] or 'doc'}{ext}")
    f.save(os.path.join(folder, filename))
    size = os.path.getsize(os.path.join(folder, filename))
    return filename, '/static/uploads/hr_documents/', size


def _doc_next_version(conn, staff_id, doc_type):
    row = conn.execute(
        "SELECT MAX(version) FROM staff_documents WHERE staff_id=? AND document_type=?",
        (staff_id, doc_type)).fetchone()
    return (row[0] or 0) + 1


@sirh_bp.route('/sirh/documents')
@login_required
@permission_required('staff.view')
def documents():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    staff_filter = request.args.get('staff_id', '')
    type_filter = request.args.get('type', '')
    statut_filter = request.args.get('statut', '')  # courant / archive

    query = """
        SELECT d.*, s.full_name, s.position, s.photo_url FROM staff_documents d
        JOIN staff s ON d.staff_id=s.id
        WHERE d.school_id=?
    """
    params = [school_id]
    if staff_filter:
        query += " AND d.staff_id=?"
        params.append(staff_filter)
    if type_filter:
        query += " AND d.document_type=?"
        params.append(type_filter)
    if statut_filter == 'archive':
        query += " AND d.is_archived=1"
    else:
        query += " AND d.is_archived=0"
    query += " ORDER BY d.created_at DESC"

    items = [dict(i) for i in conn.execute(query, params).fetchall()]

    now = time.strftime('%Y-%m-%d')
    soon = time.strftime('%Y-%m-%d', time.localtime(time.time() + 60 * 86400))
    for d in items:
        d['type_label'] = DOC_TYPES.get(d['document_type'], d['document_type'] or '-')
        if d['expires_at']:
            if d['expires_at'] < now:
                d['expiry_status'] = 'expired'
            elif d['expires_at'] <= soon:
                d['expiry_status'] = 'soon'
            else:
                d['expiry_status'] = 'ok'

    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM staff_documents WHERE school_id=? AND is_archived=0", (school_id,)).fetchone()[0],
        'versions': conn.execute("SELECT COUNT(*) FROM staff_documents WHERE school_id=? AND is_archived=0 AND is_current=0", (school_id,)).fetchone()[0],
        'expire_soon': conn.execute(
            "SELECT COUNT(*) FROM staff_documents WHERE school_id=? AND is_archived=0 AND expires_at IS NOT NULL AND expires_at BETWEEN ? AND ?",
            (school_id, now, soon)).fetchone()[0],
        'expired': conn.execute(
            "SELECT COUNT(*) FROM staff_documents WHERE school_id=? AND is_archived=0 AND expires_at IS NOT NULL AND expires_at < ?",
            (school_id, now)).fetchone()[0],
        'employes_sans_docs': 0,
    }
    total_staff = conn.execute("SELECT COUNT(*) FROM staff WHERE school_id=?", (school_id,)).fetchone()[0]
    staff_avec = conn.execute("SELECT COUNT(DISTINCT staff_id) FROM staff_documents WHERE school_id=? AND is_archived=0", (school_id,)).fetchone()[0]
    stats['employes_sans_docs'] = max(0, total_staff - staff_avec)

    by_type = conn.execute(
        "SELECT document_type, COUNT(*) AS n FROM staff_documents WHERE school_id=? AND is_archived=0 GROUP BY document_type ORDER BY n DESC",
        (school_id,)).fetchall()
    stats['by_type'] = [{'type': DOC_TYPES.get(r['document_type'], r['document_type']), 'n': r['n']} for r in by_type]

    staff_list = [dict(s) for s in conn.execute(
        "SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()]

    return render_template('sirh/documents_rh.html',
        page_title='Documents RH', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=items, stats=stats,
        doc_types=DOC_TYPES, expiring_types=DOC_TYPES_EXPIRING,
        staff_list=staff_list,
        staff_filter=staff_filter, type_filter=type_filter, statut_filter=statut_filter,
        now=now,
    )


@sirh_bp.route('/sirh/documents/add', methods=['GET', 'POST'])
@login_required
@permission_required('staff.manage')
def add_document():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        doc_type = request.form.get('document_type', '').strip()
        description = request.form.get('description', '').strip()
        expires_at = request.form.get('expires_at', '').strip()
        f = request.files.get('file')

        if not staff_id or not doc_type:
            flash('Employe et type de document sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_document'))
        if not f or not f.filename:
            flash('Selectionnez un fichier.', 'error')
            return redirect(url_for('sirh.add_document'))

        try:
            filename, url_prefix, size = _save_doc_file(f, school_id, int(staff_id), doc_type)
        except ValueError as e:
            flash(str(e), 'error')
            return redirect(url_for('sirh.add_document'))
        file_path = url_prefix + f"{school_id}_{staff_id}_{doc_type}/" + filename

        conn.execute(
            "UPDATE staff_documents SET is_current=0 WHERE staff_id=? AND document_type=? AND is_current=1",
            (int(staff_id), doc_type))
        version = _doc_next_version(conn, int(staff_id), doc_type)
        conn.execute(
            """INSERT INTO staff_documents
               (school_id, staff_id, document_type, file_name, file_path, file_size, original_name, description, expires_at, version, is_current, uploaded_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,1,?)""",
            (school_id, int(staff_id), doc_type, filename, file_path, size,
             f.filename, description or None, expires_at or None, version, user['full_name']))
        conn.commit()
        flash('Document ajoute.', 'success')
        return redirect(url_for('sirh.documents'))

    staff_list = [dict(s) for s in conn.execute(
        "SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()]
    return render_template('sirh/documents_form.html',
        page_title='Nouveau document', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=staff_list, doc_types=DOC_TYPES, expiring_types=DOC_TYPES_EXPIRING,
        doc=None, preset_staff_id=request.args.get('staff_id', ''),
    )


@sirh_bp.route('/sirh/documents/<int:id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('staff.manage')
def edit_document(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    doc = conn.execute("SELECT * FROM staff_documents WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not doc:
        flash('Document introuvable.', 'error')
        return redirect(url_for('sirh.documents'))

    if request.method == 'POST':
        description = request.form.get('description', '').strip()
        expires_at = request.form.get('expires_at', '').strip()
        f = request.files.get('file')

        if f and f.filename:
            try:
                filename, url_prefix, size = _save_doc_file(f, school_id, doc['staff_id'], doc['document_type'])
            except ValueError as e:
                flash(str(e), 'error')
                return redirect(url_for('sirh.edit_document', id=id))
            old_path = os.path.join(config.UPLOADS_DIR, 'hr_documents',
                                    f"{doc['school_id']}_{doc['staff_id']}_{doc['document_type']}", doc['file_name'])
            if os.path.exists(old_path):
                try:
                    os.remove(old_path)
                except Exception:
                    pass
            file_path = url_prefix + f"{doc['school_id']}_{doc['staff_id']}_{doc['document_type']}/" + filename
            conn.execute(
                "UPDATE staff_documents SET file_name=?, file_path=?, file_size=?, original_name=?, description=?, expires_at=? WHERE id=?",
                (filename, file_path, size, f.filename, description or None, expires_at or None, id))
        else:
            conn.execute(
                "UPDATE staff_documents SET description=?, expires_at=? WHERE id=?",
                (description or None, expires_at or None, id))
        conn.commit()
        flash('Document mis a jour.', 'success')
        return redirect(url_for('sirh.documents'))

    staff_list = [dict(s) for s in conn.execute(
        "SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()]
    return render_template('sirh/documents_form.html',
        page_title='Modifier le document', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=staff_list, doc_types=DOC_TYPES, expiring_types=DOC_TYPES_EXPIRING,
        doc=dict(doc),
    )


@sirh_bp.route('/sirh/documents/<int:id>/version', methods=['POST'])
@login_required
@permission_required('staff.manage')
def upload_version(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    doc = conn.execute("SELECT * FROM staff_documents WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not doc:
        flash('Document introuvable.', 'error')
        return redirect(url_for('sirh.documents'))

    f = request.files.get('file')
    if not f or not f.filename:
        flash('Selectionnez un fichier.', 'error')
        return redirect(url_for('sirh.documents'))

    try:
        filename, url_prefix, size = _save_doc_file(f, school_id, doc['staff_id'], doc['document_type'])
    except ValueError as e:
        flash(str(e), 'error')
        return redirect(url_for('sirh.documents'))
    file_path = url_prefix + f"{school_id}_{doc['staff_id']}_{doc['document_type']}/" + filename

    conn.execute(
        "UPDATE staff_documents SET is_current=0 WHERE staff_id=? AND document_type=? AND is_current=1",
        (doc['staff_id'], doc['document_type']))
    version = _doc_next_version(conn, doc['staff_id'], doc['document_type'])
    conn.execute(
        """INSERT INTO staff_documents
           (school_id, staff_id, document_type, file_name, file_path, file_size, original_name, description, expires_at, version, is_current, uploaded_by)
           VALUES (?,?,?,?,?,?,?,?,?,?,1,?)""",
        (school_id, doc['staff_id'], doc['document_type'], filename, file_path, size,
         f.filename, doc['description'], doc['expires_at'], version, user['full_name']))
    conn.commit()
    flash(f'Nouvelle version (v{version}) enregistree.', 'success')
    return redirect(url_for('sirh.documents'))


@sirh_bp.route('/sirh/documents/<int:id>/archive', methods=['POST'])
@login_required
@permission_required('staff.manage')
def archive_document(id):
    conn = get_db()
    conn.execute("UPDATE staff_documents SET is_archived=1, archived_at=? WHERE id=?", (time.strftime('%Y-%m-%d %H:%M:%S'), id))
    conn.commit()
    flash('Document archive.', 'success')
    return redirect(url_for('sirh.documents'))


@sirh_bp.route('/sirh/documents/<int:id>/restore', methods=['POST'])
@login_required
@permission_required('staff.manage')
def restore_document(id):
    conn = get_db()
    conn.execute("UPDATE staff_documents SET is_archived=0, archived_at=NULL WHERE id=?", (id,))
    conn.commit()
    flash('Document restaure.', 'success')
    return redirect(url_for('sirh.documents'))


@sirh_bp.route('/sirh/documents/<int:id>/delete', methods=['POST'])
@login_required
@permission_required('staff.manage')
def delete_document(id):
    user = session['user']
    conn = get_db()
    doc = conn.execute("SELECT * FROM staff_documents WHERE id=? AND school_id=?", (id, user['school_id'])).fetchone()
    if doc:
        folder = config.UPLOADS_DIR / 'hr_documents' / f"{doc['school_id']}_{doc['staff_id']}_{doc['document_type']}"
        path = os.path.join(folder, doc['file_name'])
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass
        conn.execute("DELETE FROM staff_documents WHERE id=?", (id,))
        conn.commit()
        flash('Document supprime.', 'success')
    return redirect(url_for('sirh.documents'))


@sirh_bp.route('/sirh/documents/<int:id>/download')
@login_required
@permission_required('staff.view')
def download_document(id):
    user = session['user']
    conn = get_db()
    doc = conn.execute("SELECT * FROM staff_documents WHERE id=? AND school_id=?", (id, user['school_id'])).fetchone()
    if not doc:
        flash('Document introuvable.', 'error')
        return redirect(url_for('sirh.documents'))
    folder = config.UPLOADS_DIR / 'hr_documents' / f"{doc['school_id']}_{doc['staff_id']}_{doc['document_type']}"
    path = os.path.join(folder, doc['file_name'])
    if not os.path.exists(path):
        flash('Fichier introuvable sur le disque.', 'error')
        return redirect(url_for('sirh.documents'))
    return send_file(path, as_attachment=True, download_name=doc['original_name'] or doc['file_name'])


# ═══════════════════════════════════════════════
# 10. COMMUNICATION INTERNE
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/communication', methods=['GET', 'POST'])
@login_required
def communication():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        subject = request.form.get('subject', '').strip()
        body = request.form.get('body', '').strip()
        target_all = request.form.get('target_all') == 'on'

        if not body:
            flash('Le message est obligatoire.', 'error')
            return redirect(url_for('sirh.communication'))

        if target_all:
            all_staff = conn.execute("SELECT id FROM staff WHERE school_id=?", (school_id,)).fetchall()
            for s in all_staff:
                conn.execute(
                    "INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role, is_draft, archived) VALUES (?,?,?,?,'admin',0,0)",
                    (school_id, s['id'], subject or 'Communication officielle', body),
                )
            conn.commit()
            flash('Message envoye a tout le personnel.', 'success')
        elif staff_id and body:
            conn.execute(
                "INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role, is_draft, archived) VALUES (?,?,?,?,'admin',0,0)",
                (school_id, int(staff_id), subject or 'Communication officielle', body),
            )
            conn.commit()
            flash('Message envoye.', 'success')
        else:
            flash('Selectionnez un employe ou cochez "Tout le personnel".', 'error')
        return redirect(url_for('sirh.communication'))

    selected_staff_id = request.args.get('staff_id')
    if selected_staff_id:
        selected_staff_id = int(selected_staff_id)

    # conversations: per employee, last message + unread count
    conversations = conn.execute("""
        SELECT s.id, s.full_name, s.position, s.photo_url,
               (SELECT body FROM staff_messages WHERE staff_id=s.id AND school_id=s.school_id ORDER BY created_at DESC LIMIT 1) as last_message,
               (SELECT substr(created_at,1,16) FROM staff_messages WHERE staff_id=s.id AND school_id=s.school_id ORDER BY created_at DESC LIMIT 1) as last_date,
               (SELECT COUNT(*) FROM staff_messages WHERE staff_id=s.id AND school_id=s.school_id AND sender_role='staff' AND is_read=0) as unread
        FROM staff s WHERE s.school_id=? ORDER BY unread DESC, last_date DESC
    """, (school_id,)).fetchall()

    per_employee = []
    for c in conversations:
        per_employee.append({
            'id': c['id'],
            'full_name': c['full_name'],
            'position': c['position'],
            'photo_url': c['photo_url'],
            'last_message': c['last_message'],
            'last_date': c['last_date'],
            'unread': c['unread'],
        })

    # messages for selected employee
    messages = []
    staff_info = None
    if selected_staff_id:
        staff_info = conn.execute("SELECT id, full_name, position, photo_url FROM staff WHERE id=? AND school_id=?", (selected_staff_id, school_id)).fetchone()
        messages = conn.execute("""
            SELECT * FROM staff_messages WHERE staff_id=? AND school_id=? ORDER BY created_at ASC
        """, (selected_staff_id, school_id)).fetchall()
        # mark messages from staff as read
        conn.execute("UPDATE staff_messages SET is_read=1 WHERE staff_id=? AND school_id=? AND sender_role='staff'", (selected_staff_id, school_id))
        conn.commit()

    staff_list = conn.execute("SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    return render_template('sirh/communication.html',
        page_title='Communication interne', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        conversations=per_employee,
        messages=[dict(m) for m in messages],
        staff_info=dict(staff_info) if staff_info else None,
        selected_staff_id=selected_staff_id,
        staff_list=[dict(s) for s in staff_list],
    )


# ═══════════════════════════════════════════════
# 11. SANTE & SECURITE
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/sante')
@login_required
def sante():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    return render_template('sirh/sante.html',
        page_title='Sante & Securite', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
    )


# ═══════════════════════════════════════════════
# 12. RAPPORTS RH
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/rapports')
@login_required
def rapports():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    report_type = request.args.get('type', 'masse_salariale')

    payroll_total = conn.execute("SELECT COALESCE(SUM(net_salary),0) FROM payroll WHERE school_id=?", (school_id,)).fetchone()[0]
    staff_count = conn.execute("SELECT COUNT(*) FROM staff WHERE school_id=?", (school_id,)).fetchone()[0]

    monthly_payroll = conn.execute("""
        SELECT month, COALESCE(SUM(net_salary),0) as total, COUNT(*) as staff_count
        FROM payroll WHERE school_id=? GROUP BY month ORDER BY month DESC LIMIT 12
    """, (school_id,)).fetchall()

    absences = conn.execute("""
        SELECT a.*, s.full_name, s.position FROM hr_absences a
        JOIN staff s ON a.staff_id=s.id
        WHERE a.school_id=? ORDER BY a.date_debut DESC LIMIT 50
    """, (school_id,)).fetchall()

    return render_template('sirh/rapports.html',
        page_title='Rapports RH', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        report_type=report_type,
        payroll_total=payroll_total, staff_count=staff_count,
        monthly_payroll=[dict(m) for m in monthly_payroll],
        absences=[dict(a) for a in absences],
    )


# ═══════════════════════════════════════════════
# 13. PARAMETRES RH
# ═══════════════════════════════════════════════

@sirh_bp.route('/sirh/parametres')
@login_required
def parametres():
    return render_template('sirh/parametres.html',
        page_title='Parametres RH', user=session['user'],
        settings=fetch_settings(session['user']['school_id']),
        initials=get_user_initials(session['user']['full_name']),
    )


# ═══════════════════════════════════════════════
# 14. ORGANIGRAMME
# ═══════════════════════════════════════════════

def _org_tree(nodes, parent_id=None):
    result = []
    for n in nodes:
        if n['parent_id'] == parent_id:
            child = dict(n)
            child['children'] = _org_tree(nodes, n['id'])
            result.append(child)
    return result

def _org_subtree_ids(conn, school_id, node_id):
    ids = [node_id]
    rows = conn.execute("SELECT id FROM hr_orgchart WHERE school_id=? AND parent_id=?",
                        (school_id, node_id)).fetchall()
    for r in rows:
        ids.extend(_org_subtree_ids(conn, school_id, r['id']))
    return ids

def _org_units(conn, school_id):
    rows = conn.execute("""
        SELECT o.id, o.parent_id, o.title, o.staff_id, o.sort_order, o.color,
               p.title AS parent_title,
               s.full_name AS staff_name, s.position AS staff_position, s.photo_url AS staff_photo
        FROM hr_orgchart o
        LEFT JOIN hr_orgchart p ON o.parent_id = p.id
        LEFT JOIN staff s ON o.staff_id = s.id
        WHERE o.school_id = ?
        ORDER BY o.sort_order, o.id
    """, (school_id,)).fetchall()
    return [dict(r) for r in rows]

@sirh_bp.route('/sirh/organigramme')
@login_required
def organigramme():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    nodes = _org_units(conn, school_id)
    tree = _org_tree(nodes)

    def _depth(children):
        if not children:
            return 0
        return 1 + max(_depth(n['children']) for n in children)

    staff_ids = set(n['staff_id'] for n in nodes if n['staff_id'])
    stats = {
        'total': len(nodes),
        'responsables': len(staff_ids),
        'niveaux': _depth(tree),
        'racines': sum(1 for n in nodes if n['parent_id'] is None),
    }

    staff_list = conn.execute("""
        SELECT id, full_name, position, photo_url FROM staff WHERE school_id=? ORDER BY full_name
    """, (school_id,)).fetchall()

    return render_template('sirh/organigramme.html',
        page_title='Organigramme', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        tree=tree, nodes=nodes, stats=stats,
        staff_list=[dict(s) for s in staff_list],
    )

@sirh_bp.route('/sirh/organigramme/unites/add', methods=['GET', 'POST'])
@login_required
def add_unite():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        parent_id = request.form.get('parent_id', '').strip()
        staff_id = request.form.get('staff_id', '').strip()
        sort_order = request.form.get('sort_order', '').strip()
        color = request.form.get('color', '').strip()
        if not title:
            flash('Le nom de l unite est obligatoire.', 'error')
            return redirect(url_for('sirh.add_unite'))
        conn.execute("""
            INSERT INTO hr_orgchart(school_id, parent_id, title, staff_id, sort_order, color)
            VALUES (?,?,?,?,?,?)
        """, (school_id, parent_id or None, title, staff_id or None,
              sort_order or 0, color or '#0EA5E9'))
        conn.commit()
        flash('Unite ajoutee.', 'success')
        return redirect(url_for('sirh.organigramme'))
    preset_parent = request.args.get('parent', '')
    return _render_unite_form(conn, school_id, user, 'Nouvelle unite', None, preset_parent)

@sirh_bp.route('/sirh/organigramme/unites/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_unite(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    node = conn.execute("SELECT * FROM hr_orgchart WHERE id=? AND school_id=?",
                        (id, school_id)).fetchone()
    if not node:
        flash('Unite introuvable.', 'error')
        return redirect(url_for('sirh.organigramme'))
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        parent_id = request.form.get('parent_id', '').strip()
        staff_id = request.form.get('staff_id', '').strip()
        sort_order = request.form.get('sort_order', '').strip()
        color = request.form.get('color', '').strip()
        if not title:
            flash('Le nom de l unite est obligatoire.', 'error')
            return redirect(url_for('sirh.edit_unite', id=id))
        new_parent = parent_id or None
        if new_parent == str(id):
            flash('Une unite ne peut pas etre son propre parent.', 'error')
            new_parent = node['parent_id']
        elif new_parent:
            descendants = set(_org_subtree_ids(conn, school_id, id))
            if int(new_parent) in descendants:
                flash('Cycle detecte : le parent choisi se trouve dans la sous-hierarchie.', 'error')
                new_parent = node['parent_id']
        conn.execute("""
            UPDATE hr_orgchart SET title=?, parent_id=?, staff_id=?, sort_order=?, color=?
            WHERE id=? AND school_id=?
        """, (title, new_parent, staff_id or None, sort_order or 0, color or '#0EA5E9',
              id, school_id))
        conn.commit()
        flash('Unite mise a jour.', 'success')
        return redirect(url_for('sirh.organigramme'))
    return _render_unite_form(conn, school_id, user, 'Modifier l unite', dict(node))

def _render_unite_form(conn, school_id, user, page_title, node, preset_parent=None):
    units = conn.execute("SELECT id, title, parent_id FROM hr_orgchart WHERE school_id=? ORDER BY title",
                         (school_id,)).fetchall()
    units = [dict(u) for u in units]
    if node:
        units = [u for u in units if u['id'] != node['id']]
    staff_list = conn.execute(
        "SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name",
        (school_id,)).fetchall()
    return render_template('sirh/organigramme_form.html',
        page_title=page_title, user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        node=node, units=units, staff_list=[dict(s) for s in staff_list],
        preset_parent=preset_parent,
    )

@sirh_bp.route('/sirh/organigramme/unites/delete/<int:id>', methods=['POST'])
@login_required
def delete_unite(id):
    conn = get_db()
    school_id = session['user']['school_id']
    node = conn.execute("SELECT id FROM hr_orgchart WHERE id=? AND school_id=?",
                        (id, school_id)).fetchone()
    if not node:
        flash('Unite introuvable.', 'error')
        return redirect(url_for('sirh.organigramme'))
    ids = _org_subtree_ids(conn, school_id, id)
    placeholders = ','.join('?' * len(ids))
    conn.execute(f"DELETE FROM hr_orgchart WHERE id IN ({placeholders}) AND school_id=?",
                 ids + [school_id])
    conn.commit()
    flash('Unite (et ses sous-unites) supprimee.', 'success')
    return redirect(url_for('sirh.organigramme'))

@sirh_bp.route('/sirh/organigramme/unites/<int:id>/move/<direction>', methods=['POST'])
@login_required
def move_unite(id, direction):
    conn = get_db()
    school_id = session['user']['school_id']
    node = conn.execute("SELECT id, parent_id, sort_order FROM hr_orgchart WHERE id=? AND school_id=?",
                        (id, school_id)).fetchone()
    if not node:
        flash('Unite introuvable.', 'error')
        return redirect(url_for('sirh.organigramme'))
    if node['parent_id'] is None:
        siblings = conn.execute(
            "SELECT id, sort_order FROM hr_orgchart WHERE school_id=? AND parent_id IS NULL ORDER BY sort_order, id",
            (school_id,)).fetchall()
    else:
        siblings = conn.execute(
            "SELECT id, sort_order FROM hr_orgchart WHERE school_id=? AND parent_id=? ORDER BY sort_order, id",
            (school_id, node['parent_id'])).fetchall()
    idx = None
    for i, sib in enumerate(siblings):
        if sib['id'] == id:
            idx = i
            break
    if idx is None:
        flash('Unite introuvable.', 'error')
        return redirect(url_for('sirh.organigramme'))
    if direction == 'up' and idx > 0:
        other = siblings[idx - 1]
    elif direction == 'down' and idx < len(siblings) - 1:
        other = siblings[idx + 1]
    else:
        return redirect(url_for('sirh.organigramme'))
    conn.execute("UPDATE hr_orgchart SET sort_order=? WHERE id=? AND school_id=?",
                 (other['sort_order'], node['id'], school_id))
    conn.execute("UPDATE hr_orgchart SET sort_order=? WHERE id=? AND school_id=?",
                 (node['sort_order'], other['id'], school_id))
    conn.commit()
    return redirect(url_for('sirh.organigramme'))


# ═══════════════════════════════════════════════
# PLACEHOLDER ROUTES (for sidebar links not yet implemented)
# ═══════════════════════════════════════════════

def _make_placeholder(title):
    @login_required
    def view():
        return render_template('sirh/placeholder.html',
            page_title=title, user=session['user'],
            settings=fetch_settings(session['user']['school_id']),
            initials=get_user_initials(session['user']['full_name']),
        )
    view.__name__ = 'placeholder_' + title.lower()
    return view

# ═══════════════════════════════════════════════
# 15. INTEGRATION (Onboarding des nouveaux employes)
# ═══════════════════════════════════════════════

ONBOARDING_DEFAULTS = [
    'Remise des documents (contrat, CNI, casier judiciaire)',
    'Creation du compte / identifiants',
    'Visite des locaux',
    'Presentation a l equipe',
    'Briefing du poste et des missions',
    'Installation du poste de travail / materiel',
    'Mise en place du pointage',
    'Point de suivi apres 1 mois',
]

def _parse_checklist(raw):
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        data = []
    items = []
    for d in data:
        if isinstance(d, dict) and d.get('t'):
            items.append({'t': d['t'], 'done': 1 if d.get('done') else 0})
    return items


def _checklist_stats(items):
    total = len(items)
    done = sum(1 for i in items if i['done'])
    return total, done, (round(done / total * 100) if total else 0)


@sirh_bp.route('/sirh/integration')
@login_required
def integration():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    statut_filter = request.args.get('statut', '')

    query = """
        SELECT o.*, s.full_name, s.position, s.photo_url,
               t.full_name AS tuteur_name
        FROM hr_onboarding o
        JOIN staff s ON o.staff_id=s.id
        LEFT JOIN staff t ON o.tuteur=t.id
        WHERE o.school_id=?
    """
    params = [school_id]
    if statut_filter:
        query += " AND o.statut=?"
        params.append(statut_filter)
    query += " ORDER BY o.date_debut DESC, o.created_at DESC"

    rows = conn.execute(query, params).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        checklist = _parse_checklist(d.get('checklist'))
        total, done, pct = _checklist_stats(checklist)
        d['checklist'] = checklist
        d['checklist_total'] = total
        d['checklist_done'] = done
        d['checklist_pct'] = pct
        items.append(d)

    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM hr_onboarding WHERE school_id=?", (school_id,)).fetchone()[0],
        'en_cours': conn.execute("SELECT COUNT(*) FROM hr_onboarding WHERE school_id=? AND statut='en_cours'", (school_id,)).fetchone()[0],
        'termines': conn.execute("SELECT COUNT(*) FROM hr_onboarding WHERE school_id=? AND statut='termine'", (school_id,)).fetchone()[0],
        'sans_tuteur': conn.execute("SELECT COUNT(*) FROM hr_onboarding WHERE school_id=? AND (tuteur IS NULL OR tuteur='')", (school_id,)).fetchone()[0],
    }

    return render_template('sirh/integration.html',
        page_title='Integration', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=items, stats=stats,
        statut_filter=statut_filter,
    )


@sirh_bp.route('/sirh/integration/add', methods=['GET', 'POST'])
@login_required
def add_onboarding():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        date_debut = request.form.get('date_debut', '').strip()
        tuteur = request.form.get('tuteur', '').strip()
        statut = request.form.get('statut', 'en_cours').strip()
        checklist_raw = request.form.get('checklist', '')

        if not staff_id or not date_debut:
            flash('Employe et date de debut sont obligatoires.', 'error')
            return redirect(url_for('sirh.add_onboarding'))

        items = [{'t': line.strip(), 'done': 0}
                 for line in checklist_raw.splitlines() if line.strip()]

        conn.execute(
            "INSERT INTO hr_onboarding(school_id, staff_id, date_debut, tuteur, checklist, statut) VALUES (?,?,?,?,?,?)",
            (school_id, int(staff_id), date_debut,
             int(tuteur) if tuteur.isdigit() else None,
             json.dumps(items, ensure_ascii=False) if items else None,
             statut if statut in ('en_cours', 'termine') else 'en_cours'))
        conn.commit()
        flash('Integration enregistree.', 'success')
        return redirect(url_for('sirh.integration'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('sirh/integration_form.html',
        page_title='Nouvelle integration', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        item=None,
        checklist_default=ONBOARDING_DEFAULTS,
    )


@sirh_bp.route('/sirh/integration/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_onboarding(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    item = conn.execute("SELECT * FROM hr_onboarding WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Integration introuvable.', 'error')
        return redirect(url_for('sirh.integration'))

    if request.method == 'POST':
        date_debut = request.form.get('date_debut', '').strip()
        tuteur = request.form.get('tuteur', '').strip()
        statut = request.form.get('statut', 'en_cours').strip()
        checklist_raw = request.form.get('checklist', '')

        if not date_debut:
            flash('La date de debut est obligatoire.', 'error')
            return redirect(url_for('sirh.edit_onboarding', id=id))

        # preserve done flags for lines that still exist
        old_items = _parse_checklist(item['checklist'])
        old_map = {o['t']: o['done'] for o in old_items}
        items = []
        for line in checklist_raw.splitlines():
            line = line.strip()
            if not line:
                continue
            items.append({'t': line, 'done': 1 if old_map.get(line) else 0})

        conn.execute(
            "UPDATE hr_onboarding SET date_debut=?, tuteur=?, checklist=?, statut=? WHERE id=? AND school_id=?",
            (date_debut, int(tuteur) if tuteur.isdigit() else None,
             json.dumps(items, ensure_ascii=False) if items else None,
             statut if statut in ('en_cours', 'termine') else 'en_cours', id, school_id))
        conn.commit()
        flash('Integration mise a jour.', 'success')
        return redirect(url_for('sirh.integration'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    d = dict(item)
    d['checklist_items'] = _parse_checklist(d.get('checklist'))
    return render_template('sirh/integration_form.html',
        page_title='Modifier l\'integration', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
        item=d,
        checklist_default=ONBOARDING_DEFAULTS,
    )


@sirh_bp.route('/sirh/integration/<int:id>/check/<int:idx>', methods=['POST'])
@login_required
def toggle_onboarding_check(id, idx):
    conn = get_db()
    item = conn.execute("SELECT * FROM hr_onboarding WHERE id=?", (id,)).fetchone()
    if not item:
        flash('Integration introuvable.', 'error')
        return redirect(url_for('sirh.integration'))

    items = _parse_checklist(item['checklist'])
    if 0 <= idx < len(items):
        items[idx]['done'] = 1 - items[idx]['done']
    total, done, pct = _checklist_stats(items)
    statut = 'termine' if total and done == total else 'en_cours'
    conn.execute(
        "UPDATE hr_onboarding SET checklist=?, statut=? WHERE id=?",
        (json.dumps(items, ensure_ascii=False) if items else None, statut, id))
    conn.commit()
    flash(f"Checklist mise a jour ({done}/{total}).", 'success')
    return redirect(url_for('sirh.integration'))


@sirh_bp.route('/sirh/integration/<int:id>/statut', methods=['POST'])
@login_required
def update_onboarding_status(id):
    conn = get_db()
    statut = request.form.get('statut', 'en_cours').strip()
    if statut not in ('en_cours', 'termine'):
        statut = 'en_cours'
    conn.execute("UPDATE hr_onboarding SET statut=? WHERE id=?", (statut, id))
    conn.commit()
    flash('Statut mis a jour.', 'success')
    return redirect(url_for('sirh.integration'))


@sirh_bp.route('/sirh/integration/delete/<int:id>', methods=['POST'])
@login_required
def delete_onboarding(id):
    conn = get_db()
    conn.execute("DELETE FROM hr_onboarding WHERE id=?", (id,))
    conn.commit()
    flash('Integration supprimee.', 'success')
    return redirect(url_for('sirh.integration'))


# ═══════════════════════════════════════════════
# 20. MODULE PAIE — bulletins de paie & grille salariale
# ═══════════════════════════════════════════════
MONTHS_FR_PAIE = [
    'Janvier', 'Fevrier', 'Mars', 'Avril', 'Mai', 'Juin',
    'Juillet', 'Aout', 'Septembre', 'Octobre', 'Novembre', 'Decembre',
]
MONTHS_FR_PAIE_ACCENT = [
    'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
    'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre',
]
PAIE_STATUS_LABELS = {
    'pending': 'En attente', 'paid': 'Paye', 'cancelled': 'Annule',
}
PAIE_STATUS_COLORS = {
    'pending': 'badge-warning', 'paid': 'badge-success', 'cancelled': 'badge-danger',
}
PAIE_MODE_PAIEMENT = ['Especes', 'Virement bancaire', 'Cheque', 'Mobile money', 'Autre']
PAIE_HS = ['0.25', '0.5', '0.75', '1', '1.25', '1.5', '1.75', '2']
PAIE_COT_CODES = [
    {'code': 'IMPOT', 'designation': 'Impot sur le salaire', 'nature': 'impot'},
    {'code': 'CNPS-RE', 'designation': 'CNPS Retraite', 'nature': 'cnps'},
    {'code': 'CNPS-PF', 'designation': 'CNPS Prestations Familiales', 'nature': 'cnps'},
    {'code': 'CNPS-AT', 'designation': 'CNPS Accidents du Travail', 'nature': 'cnps'},
    {'code': 'FDFP-TA', 'designation': 'FDFP Taxe d Apprentissage', 'nature': 'fdfp'},
    {'code': 'FDFP-TFC', 'designation': 'FDFP Taxe sur la Formation Continue', 'nature': 'fdfp'},
    {'code': 'CMU', 'designation': 'CMU Couverture Maladie Universelle', 'nature': 'cmu'},
    {'code': 'AUTRES', 'designation': 'Autres retenues', 'nature': 'autre'},
]
PAIE_DEFAUT_GRATIF = [
    {'code': 'TRANSPORT', 'designation': 'Indemnite de transport', 'nature': 'transport'},
    {'code': 'AUTRES', 'designation': 'Autres avantages', 'nature': 'autre'},
]


def _paie_bulletin_get(conn, school_id, pid):
    b = conn.execute(
        """SELECT p.*, s.full_name, s.position, s.department, s.niveau, s.coefficient, s.indice,
                  s.categorie, s.convention_collective, s.horaire, s.matricule, s.qualification,
                  s.social_security, s.hire_date, s.contract_type, s.monthly_salary
           FROM payroll p JOIN staff s ON p.staff_id = s.id
           WHERE p.id = ? AND p.school_id = ?""",
        (pid, school_id),
    ).fetchone()
    return dict(b) if b else None


def _paie_items(conn, school_id, pid):
    rows = conn.execute(
        "SELECT * FROM payroll_items WHERE payroll_id = ? AND school_id = ? ORDER BY section, numero, id",
        (pid, school_id),
    ).fetchall()
    out = {'remuneration': [], 'cotisations': [], 'non_imposable': []}
    for x in rows:
        out.setdefault(x['section'], []).append(dict(x))
    return out


def _paie_month_label(month):
    try:
        year, mm = month.split('-')
        return f"{MONTHS_FR_PAIE_ACCENT[int(mm) - 1]} {year}"
    except Exception:
        return month or ''


def _paie_anciennete(hire_date):
    if not hire_date:
        return None
    try:
        import datetime as _dt
        d0 = _dt.datetime.strptime(hire_date[:10], '%Y-%m-%d').date()
        d1 = _dt.date.today()
        years = d1.year - d0.year - ((d1.month, d1.day) < (d0.month, d0.day))
        months = (d1.year - d0.year) * 12 + (d1.month - d0.month)
        return {'years': max(years, 0), 'months': months % 12, 'raw': max(months, 0)}
    except Exception:
        return None


def _paie_synthese(sections):
    """Regroupe les items en 3 sections + calcule la synthese auto.
    sections : dict {section: [ {numero, code, designation, base, taux, gain, retenue, charge_patronale} ]}
    Retourne (out, synth) ou synth = brut, ni_extra, cot_sal, cot_pat, impot, net_imposable, net_a_payer, total_patronal.
    """
    out = {'remuneration': sections.get('remuneration', []),
           'cotisations': sections.get('cotisations', []),
           'non_imposable': sections.get('non_imposable', [])}
    brut = sum(_float(x.get('gain') or 0) for x in out['remuneration'])
    ni_extra = sum(_float(x.get('gain') or 0) for x in out['non_imposable'])
    cot_sal = sum(_float(x.get('retenue') or 0) for x in out['cotisations'])
    cot_pat = sum(_float(x.get('charge_patronale') or x.get('patronal') or 0) for x in out['cotisations'])
    impot = 0.0
    for x in out['cotisations']:
        code = (x.get('code') or '').upper()
        desig = (x.get('designation') or '').lower()
        if 'IMPOT' in code or 'IMP' in code or 'impot' in desig or 'imp.' in desig:
            impot = _float(x.get('retenue') or 0)
    cot_sal_social = cot_sal - impot
    net_imposable = brut - cot_sal_social
    net_a_payer = brut - cot_sal + ni_extra
    total_patronal = brut + ni_extra + cot_pat
    return out, {
        'brut': brut, 'cot_sal': cot_sal, 'cot_sal_social': cot_sal_social, 'cot_pat': cot_pat,
        'ni_extra': ni_extra, 'impot': impot, 'net_imposable': net_imposable,
        'net_a_payer': net_a_payer, 'total_patronal': total_patronal,
    }


def _float(v):
    try:
        return float(str(v).replace(' ', '').replace(',', '.') or 0)
    except (TypeError, ValueError):
        return 0.0


def _paie_stats(conn, school_id, month=None):
    month = month or time.strftime('%Y-%m')
    total_ent = conn.execute(
        "SELECT COUNT(*) FROM payroll WHERE school_id=? AND month=?", (school_id, month)
    ).fetchone()[0]
    masse = conn.execute(
        "SELECT COALESCE(SUM(net_salary),0) FROM payroll WHERE school_id=? AND month=?", (school_id, month)
    ).fetchone()[0]
    paye = conn.execute(
        "SELECT COUNT(*) FROM payroll WHERE school_id=? AND month=? AND status='paid'", (school_id, month)
    ).fetchone()[0]
    en_attente = conn.execute(
        "SELECT COUNT(*) FROM payroll WHERE school_id=? AND month=? AND status='pending'", (school_id, month)
    ).fetchone()[0]
    brut_total = conn.execute(
        "SELECT COALESCE(SUM(base_salary + bonuses),0) FROM payroll WHERE school_id=? AND month=?", (school_id, month)
    ).fetchone()[0]
    retenues = conn.execute(
        "SELECT COALESCE(SUM(deductions),0) FROM payroll WHERE school_id=? AND month=?", (school_id, month)
    ).fetchone()[0]
    grille_actifs = conn.execute(
        "SELECT COUNT(*) FROM payroll_grille WHERE school_id=? AND actif=1", (school_id,)
    ).fetchone()[0]
    return {
        'total_ent': total_ent, 'masse': masse, 'paye': paye,
        'en_attente': en_attente, 'brut_total': brut_total,
        'retenues': retenues, 'grille_actifs': grille_actifs,
    }


@sirh_bp.route('/sirh/paie')
@login_required
def paie():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    month = request.args.get('month', time.strftime('%Y-%m'))
    stats = _paie_stats(conn, school_id, month)
    bulletins = [dict(r) for r in conn.execute(
        """SELECT p.*, s.full_name, s.position FROM payroll p
           JOIN staff s ON s.id = p.staff_id
           WHERE p.school_id=? AND p.month=? ORDER BY p.id DESC """,
        (school_id, month),
    ).fetchall()]
    mois_list = []
    rows = conn.execute(
        "SELECT DISTINCT month FROM payroll WHERE school_id=? ORDER BY month DESC LIMIT 12", (school_id,)
    ).fetchall()
    mois_list = [r['month'] for r in rows]
    if month not in mois_list:
        mois_list.insert(0, month)
    cumul_annee = conn.execute(
        "SELECT COALESCE(SUM(net_salary),0) FROM payroll WHERE school_id=? AND substr(month,1,4)=?",
        (school_id, month[:4]),
    ).fetchone()[0]
    return render_template('sirh/paie.html', stats=stats, bulletins=bulletins,
                           month=month, mois_list=mois_list, cumul_annee=cumul_annee,
                           paie_status_labels=PAIE_STATUS_LABELS,
                           paie_status_colors=PAIE_STATUS_COLORS,
                           user=user, settings=settings)


@sirh_bp.route('/sirh/paie/ajouter', methods=['GET', 'POST'])
@login_required
def paie_add():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff_list = [dict(r) for r in conn.execute(
        "SELECT id, full_name, position, COALESCE(monthly_salary,0) AS monthly_salary FROM staff WHERE school_id=? ORDER BY full_name",
        (school_id,),
    ).fetchall()]
    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        month = request.form.get('month', '').strip()
        base_salary = _float(request.form.get('base_salary', '0'))
        bonuses = _float(request.form.get('bonuses', '0'))
        deductions = _float(request.form.get('deductions', '0'))
        notes = request.form.get('notes', '').strip()
        mode_paiement = request.form.get('mode_paiement', '').strip()
        heures_trav = _float(request.form.get('heures_travaillees', '0'))
        heures_supp = _float(request.form.get('heures_supp', '0'))
        avantages = _float(request.form.get('avantages_nature', '0'))
        conges_acquis = _float(request.form.get('conges_acquis', '0'))
        conges_pris = _float(request.form.get('conges_pris', '0'))
        conges_reste = _float(request.form.get('conges_reste', '0'))
        commentaire = request.form.get('commentaire', '').strip()
        if not staff_id or not month:
            flash('Employe et mois sont obligatoires.', 'danger')
            return redirect(url_for('sirh.paie_add'))

        # Sections repetees : remuneration, cotisations, non_imposable
        sections = {'remuneration': [], 'cotisations': [], 'non_imposable': []}
        for sec in sections:
            nums = request.form.getlist(f'{sec}_numero')
            codes = request.form.getlist(f'{sec}_code')
            desigs = request.form.getlist(f'{sec}_designation')
            bases = request.form.getlist(f'{sec}_base')
            tx = request.form.getlist(f'{sec}_taux')
            gains = request.form.getlist(f'{sec}_gain')
            rets = request.form.getlist(f'{sec}_retenue')
            chps = request.form.getlist(f'{sec}_charge_patronale')
            n = max(len(nums), len(codes), len(desigs), len(bases), len(tx), len(gains), len(rets), len(chps))
            for i in range(n):
                desig = (desigs[i] if i < len(desigs) else '').strip()
                if not desig:
                    continue
                sections[sec].append({
                    'numero': (nums[i] if i < len(nums) else '').strip(),
                    'code': (codes[i] if i < len(codes) else '').strip(),
                    'designation': desig,
                    'base': _float(bases[i] if i < len(bases) else ''),
                    'taux': _float(tx[i] if i < len(tx) else ''),
                    'gain': _float(gains[i] if i < len(gains) else ''),
                    'retenue': _float(rets[i] if i < len(rets) else ''),
                    'charge_patronale': _float(chps[i] if i < len(chps) else ''),
                })

        out, synth = _paie_synthese(sections)
        brut = synth['brut']
        ni_extra = synth['ni_extra']
        cot_sal = synth['cot_sal']
        # Lignes sans designation ignorees ; fallback simple si aucune section envoyee
        if not any(out.values()):
            net_simple = base_salary + bonuses - deductions
            conn.execute(
                """INSERT INTO payroll(school_id, staff_id, month, base_salary, bonuses, deductions, net_salary, status, notes)
                   VALUES (?,?,?,?,?,?,?, 'pending', ?)""",
                (school_id, staff_id, month, base_salary, bonuses, deductions, net_simple, notes),
            )
            conn.commit()
            flash('Bulletin de paie cree.', 'success')
            return redirect(url_for('sirh.paie', month=month))

        # Colonnes de compatibilite : base_salary = ligne principale (salaire de base),
        # bonuses = primes, deductions = retenues, net_salary = net a payer.
        rem_main = out['remuneration'][0] if out['remuneration'] else None
        base_for_col = rem_main['gain'] if rem_main else brut
        bonuses_for_col = brut - base_for_col
        deductions_for_col = cot_sal
        net_salary = synth['net_a_payer']

        cur = conn.execute(
            """INSERT INTO payroll(school_id, staff_id, month, base_salary, bonuses, deductions, net_salary, status, notes)
               VALUES (?,?,?,?,?,?,?, 'pending', ?)""",
            (school_id, staff_id, month, base_for_col, bonuses_for_col, deductions_for_col, net_salary, notes or None),
        )
        pid = cur.lastrowid
        for sec, rows in out.items():
            for x in rows:
                conn.execute(
                    """INSERT INTO payroll_items(school_id, payroll_id, section, numero, code, designation, base, taux, gain, retenue, charge_patronale)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (school_id, pid, sec, x['numero'] or None, x['code'] or None, x['designation'],
                     x['base'], x['taux'], x['gain'], x['retenue'], x['charge_patronale']),
                )
        conn.execute(
            """UPDATE payroll SET gross_salary=?, cot_salariales=?, cot_patronales=?, net_imposable=?,
                   total_patronal=?, heures_travaillees=?, heures_supp=?, avantages_nature=?,
                   conges_acquis=?, conges_pris=?, conges_reste=?, mode_paiement=?, impot=?, commentaire=?
               WHERE id=?""",
            (brut, cot_sal, synth['cot_pat'], synth['net_imposable'], synth['total_patronal'],
             heures_trav, heures_supp, avantages, conges_acquis, conges_pris, conges_reste,
             mode_paiement or None, synth['impot'], commentaire or None, pid),
        )
        conn.commit()
        flash('Bulletin de paie cree.', 'success')
        return redirect(url_for('sirh.paie', month=month))
    return render_template('sirh/paie_form.html', staff_list=staff_list,
                           month=time.strftime('%Y-%m'), default_month=time.strftime('%Y-%m'),
                           mode_paiement_list=PAIE_MODE_PAIEMENT, cot_codes=PAIE_COT_CODES,
                           gratuit=PAIE_DEFAUT_GRATIF, hs_choices=PAIE_HS,
                           user=user, settings=settings)


@sirh_bp.route('/sirh/paie/<int:id>')
@login_required
def paie_detail(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    b = conn.execute(
        """SELECT p.*, s.full_name, s.position, s.monthly_salary, s.matricule, s.niveau, s.coefficient,
                  s.indice, s.categorie, s.convention_collective, s.horaire, s.social_security
           FROM payroll p
           JOIN staff s ON s.id = p.staff_id
           WHERE p.id=? AND p.school_id=?""",
        (id, school_id),
    ).fetchone()
    if not b:
        flash('Bulletin introuvable.', 'danger')
        return redirect(url_for('sirh.paie'))
    b = dict(b)
    items = _paie_items(conn, school_id, id)
    if any(items.values()):
        out, synth = _paie_synthese(items)
        b['base_salary'] = synth['brut']
        b['bonuses'] = synth['ni_extra']
        b['deductions'] = synth['cot_sal']
        b['net_salary'] = synth['net_a_payer']
        b['gross_salary'] = synth['brut']
        b['impot'] = synth['impot']
        b['net_imposable'] = synth['net_imposable']
        b['total_patronal'] = synth['total_patronal']
    else:
        out = {'remuneration': [], 'cotisations': [], 'non_imposable': []}
        synth = None
    return render_template('sirh/paie_detail.html', b=b, sections=out, synth=synth,
                           paie_status_labels=PAIE_STATUS_LABELS,
                           paie_status_colors=PAIE_STATUS_COLORS,
                           month_label=_paie_month_label(b['month']),
                           user=user, settings=settings)


@sirh_bp.route('/sirh/paie/<int:id>/valider', methods=['POST'])
@login_required
def paie_validate(id):
    school_id = session['user']['school_id']
    conn = get_db()
    b = conn.execute("SELECT * FROM payroll WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not b:
        flash('Bulletin introuvable.', 'danger')
        return redirect(url_for('sirh.paie'))
    commentaire = request.form.get('commentaire', '').strip()
    conn.execute(
        """UPDATE payroll SET status='paid', paid_date=date('now'),
           valide_par=?, validation_date=strftime('%Y-%m-%d %H:%M:%S','now') WHERE id=? AND school_id=?""",
        (session['user']['full_name'], id, school_id),
    )
    if commentaire:
        conn.execute("UPDATE payroll SET commentaire=? WHERE id=? AND school_id=?", (commentaire, id, school_id))
    conn.commit()
    flash('Bulletin marque comme paye.', 'success')
    return redirect(url_for('sirh.paie_detail', id=id))


@sirh_bp.route('/sirh/paie/<int:id>/supprimer', methods=['POST'])
@login_required
def paie_delete(id):
    school_id = session['user']['school_id']
    conn = get_db()
    conn.execute("DELETE FROM payroll_items WHERE payroll_id=? AND school_id=?", (id, school_id))
    conn.execute("DELETE FROM payroll WHERE id=? AND school_id=?", (id, school_id))
    conn.commit()
    flash('Bulletin supprime.', 'success')
    return redirect(url_for('sirh.paie'))


@sirh_bp.route('/sirh/paie/grille')
@login_required
def paie_grille():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = [dict(r) for r in conn.execute(
        "SELECT * FROM payroll_grille WHERE school_id=? ORDER BY ordre, code", (school_id,)
    ).fetchall()]
    return render_template('sirh/paie_grille.html', items=items, user=user, settings=settings)


@sirh_bp.route('/sirh/paie/grille/ajouter', methods=['GET', 'POST'])
@login_required
def paie_grille_add():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        code = request.form.get('code', '').strip()
        designation = request.form.get('designation', '').strip()
        nature = request.form.get('nature', 'salaire').strip()
        base_type = request.form.get('base_type', 'brut').strip()
        taux_salarial = _float(request.form.get('taux_salarial', '0'))
        taux_patronal = _float(request.form.get('taux_patronal', '0'))
        actif = 1 if request.form.get('actif') == '1' else 0
        if not code:
            flash('Le code est obligatoire.', 'danger')
            return redirect(url_for('sirh.paie_grille_add'))
        max_ord = conn.execute(
            "SELECT COALESCE(MAX(ordre),0) FROM payroll_grille WHERE school_id=?", (school_id,)
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO payroll_grille(school_id, code, designation, nature, base_type, taux_salarial, taux_patronal, actif, ordre)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (school_id, code, designation, nature, base_type, taux_salarial, taux_patronal, actif, max_ord + 1),
        )
        conn.commit()
        flash('Ligne de grille ajoutee.', 'success')
        return redirect(url_for('sirh.paie_grille'))
    return render_template('sirh/paie_grille_form.html', item=None, user=user, settings=settings)


@sirh_bp.route('/sirh/paie/grille/<int:id>/modifier', methods=['GET', 'POST'])
@login_required
def paie_grille_edit(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    item = conn.execute(
        "SELECT * FROM payroll_grille WHERE id=? AND school_id=?", (id, school_id)
    ).fetchone()
    if not item:
        flash('Ligne introuvable.', 'danger')
        return redirect(url_for('sirh.paie_grille'))
    if request.method == 'POST':
        code = request.form.get('code', '').strip()
        designation = request.form.get('designation', '').strip()
        nature = request.form.get('nature', 'salaire').strip()
        base_type = request.form.get('base_type', 'brut').strip()
        taux_salarial = _float(request.form.get('taux_salarial', '0'))
        taux_patronal = _float(request.form.get('taux_patronal', '0'))
        actif = 1 if request.form.get('actif') else 0
        if not code:
            flash('Le code est obligatoire.', 'danger')
            return redirect(url_for('sirh.paie_grille_edit', id=id))
        conn.execute(
            """UPDATE payroll_grille SET code=?, designation=?, nature=?, base_type=?, taux_salarial=?, taux_patronal=?, actif=?
               WHERE id=? AND school_id=?""",
            (code, designation, nature, base_type, taux_salarial, taux_patronal, actif, id, school_id),
        )
        conn.commit()
        flash('Ligne de grille mise a jour.', 'success')
        return redirect(url_for('sirh.paie_grille'))
    return render_template('sirh/paie_grille_form.html', item=dict(item), user=user, settings=settings)


@sirh_bp.route('/sirh/paie/grille/<int:id>/basculer', methods=['POST'])
@login_required
def paie_grille_toggle(id):
    school_id = session['user']['school_id']
    conn = get_db()
    row = conn.execute(
        "SELECT actif FROM payroll_grille WHERE id=? AND school_id=?", (id, school_id)
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE payroll_grille SET actif=? WHERE id=? AND school_id=?",
            (0 if row['actif'] else 1, id, school_id),
        )
        conn.commit()
    return redirect(url_for('sirh.paie_grille'))


@sirh_bp.route('/sirh/paie/grille/<int:id>/supprimer', methods=['POST'])
@login_required
def paie_grille_delete(id):
    school_id = session['user']['school_id']
    conn = get_db()
    conn.execute("DELETE FROM payroll_grille WHERE id=? AND school_id=?", (id, school_id))
    conn.commit()
    flash('Ligne de grille supprimee.', 'success')
    return redirect(url_for('sirh.paie_grille'))

from flask import Blueprint, render_template, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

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
    items = conn.execute("SELECT * FROM bilans_competences WHERE school_id = ? ORDER BY created_at DESC", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/bilan.html', items=[dict(i) for i in items], **get_common("Bilan des competences"))

@pedagogy_bp.route('/pedagogie/exercices')
@login_required
def exercices():
    conn = get_db()
    items = conn.execute("SELECT * FROM exercices WHERE school_id = ? ORDER BY created_at DESC", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/exercices.html', items=[dict(i) for i in items], **get_common("Espace exercices"))

@pedagogy_bp.route('/pedagogie/procedures')
@login_required
def procedures():
    conn = get_db()
    items = conn.execute("SELECT * FROM procedures WHERE school_id = ? ORDER BY title", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/procedures.html', items=[dict(i) for i in items], **get_common("Procedures"))

@pedagogy_bp.route('/pedagogie/cantine')
@login_required
def cantine():
    conn = get_db()
    items = conn.execute("SELECT * FROM cantine_menus WHERE school_id = ? ORDER BY menu_date DESC", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/cantine.html', items=[dict(i) for i in items], **get_common("Cantine"))

@pedagogy_bp.route('/pedagogie/tarifs')
@login_required
def tarifs():
    conn = get_db()
    items = conn.execute("SELECT * FROM school_tariffs WHERE school_id = ? ORDER BY category, label", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/tarifs.html', items=[dict(i) for i in items], **get_common("Tarifs"))

@pedagogy_bp.route('/pedagogie/dossiers')
@login_required
def dossiers():
    conn = get_db()
    items = conn.execute("SELECT * FROM admission_dossiers WHERE school_id = ? ORDER BY order_index", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/dossiers.html', items=[dict(i) for i in items], **get_common("Documents d'inscription"))

@pedagogy_bp.route('/pedagogie/medical')
@login_required
def medical():
    conn = get_db()
    items = conn.execute("SELECT * FROM student_medical_dossiers WHERE school_id = ? ORDER BY student_name", (session['user']['school_id'],)).fetchall()
    return render_template('pedagogy/medical.html', items=[dict(i) for i in items], **get_common("Dossiers medicaux"))

def get_common(page_title="Pedagogie"):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    initials = get_user_initials(user['full_name'])
    return dict(user=user, settings=settings, initials=initials, page_title=page_title)

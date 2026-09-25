from flask import Blueprint, render_template, request, session

from app.auth import login_required, permission_required
from app.db import get_db, fetch_settings
from app.ai_pedagogique import (
    PARCOURS_LABELS, _domain_list, build_student_context, generate,
    classify_parcours, PARCOURS_KEYS,
)

ai_bp = Blueprint('ai_assistant', __name__)


def _context(school_id, conn=None):
    conn = conn or get_db()
    return fetch_settings(school_id)


def _students(conn, school_id):
    return conn.execute(
        "SELECT id, full_name, class_name FROM students "
        "WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()


@ai_bp.route('/ai')
@login_required
@permission_required('pedagogy.view')
def index():
    user = session.get('user', {})
    school_id = user.get('school_id', 1)
    settings = fetch_settings(school_id)
    conn = get_db()
    students = [dict(s) for s in _students(conn, school_id)]
    return render_template(
        'ai_assistant.html',
        user=user, settings=settings, students=students,
        parcours_labels=PARCOURS_LABELS, parcours_keys=sorted(PARCOURS_KEYS),
        domains_by_parcours={p: _domain_list(p) for p in sorted(PARCOURS_KEYS)},
        result=None, result_kind=None, engine=None, context_label=None,
    )


def _get_student(conn, school_id, student_id):
    if not student_id:
        return None
    return conn.execute(
        "SELECT id, full_name, class_name FROM students "
        "WHERE id = ? AND school_id = ?", (student_id, school_id)).fetchone()


@ai_bp.route('/ai/generer', methods=['POST'])
@login_required
@permission_required('pedagogy.view')
def generer():
    user = session.get('user', {})
    school_id = user.get('school_id', 1)
    settings = fetch_settings(school_id)
    form = request.form
    child_id = form.get('student_id') or ''
    student_id = int(child_id) if str(child_id).isdigit() else None
    conn = get_db()
    students = [dict(s) for s in _students(conn, school_id)]
    kind = form.get('action') or form.get('kind') or 'libre'
    params = {'prompt': form.get('prompt', ''), 'theme': form.get('theme', ''),
              'domaine': form.get('domaine', ''), 'matiere': form.get('matiere', ''),
              'duree': form.get('duree', ''), 'difficulte': form.get('difficulte', 'standard'),
              'objectif': form.get('objectif', ''), 'texte': form.get('texte', '')}
    ctx = build_student_context(conn, school_id, student_id) if student_id else None
    if ctx is None:
        # Sans élève : on génère sur un contexte vide (règles générales)
        placeholder = {'student': {'full_name': 'Élève', 'class_name': '', 'matricule': ''},
                       'parcours': classify_parcours(form.get('classe', '')),
                       'parcours_label': PARCOURS_LABELS.get(classify_parcours(form.get('classe', '')), ''),
                       'domain_scores': {}, 'domain_skills': {}, 'evals': [], 'suivi': [],
                       'notes': [], 'progression': [], 'activites': [], 'cahier': [], 'n_portfolio': 0}
        ctx = placeholder
    try:
        out = generate(kind, params, ctx)
        result = out['result']
        result_kind = out['kind']
        engine = out['engine']
        context_label = out.get('context_label', '')
    except Exception as exc:
        result = {'error': 'Erreur lors de la génération : %s' % exc}
        result_kind = kind
        engine = 'erreur'
        context_label = ''
    return render_template(
        'ai_assistant.html',
        user=user, settings=settings, students=students,
        parcours_labels=PARCOURS_LABELS, parcours_keys=sorted(PARCOURS_KEYS),
        domains_by_parcours={p: _domain_list(p) for p in sorted(PARCOURS_KEYS)},
        result=result, result_kind=result_kind, engine=engine, context_label=context_label,
        last_student_id=student_id,
    )
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, superadmin_required, get_user_initials
from app.db import get_db, fetch_settings

schools_bp = Blueprint('schools', __name__)

@schools_bp.route('/schools')
@superadmin_required
def index():
    user = session['user']
    settings = fetch_settings(user['school_id'])
    conn = get_db()
    schools = conn.execute("SELECT * FROM schools ORDER BY name").fetchall()
    return render_template('schools/list.html',
        page_title='Ecoles',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        schools=[dict(s) for s in schools],
    )

@schools_bp.route('/schools/add', methods=['GET', 'POST'])
@superadmin_required
def add():
    user = session['user']
    settings = fetch_settings(user['school_id'])
    conn = get_db()

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        code = request.form.get('code', '').strip()
        contact_email = request.form.get('contact_email', '').strip()
        contact_phone = request.form.get('contact_phone', '').strip()
        address = request.form.get('address', '').strip()

        if not name or not code:
            flash('Le nom et le code sont obligatoires.', 'error')
            return render_template('schools/form.html',
                page_title="Ajouter une ecole",
                user=user, settings=settings,
                initials=get_user_initials(user['full_name']),
            )

        existing = conn.execute("SELECT id FROM schools WHERE code = ?", (code,)).fetchone()
        if existing:
            flash('Ce code est deja utilise par une autre ecole.', 'error')
            return render_template('schools/form.html',
                page_title="Ajouter une ecole",
                user=user, settings=settings,
                initials=get_user_initials(user['full_name']),
            )

        conn.execute(
            "INSERT INTO schools (name, code, contact_email, contact_phone, address) VALUES (?, ?, ?, ?, ?)",
            (name, code.upper(), contact_email or None, contact_phone or None, address or None)
        )
        conn.commit()

        flash(f'Ecole "{name}" creee avec succes.', 'success')
        return redirect(url_for('schools.index'))

    return render_template('schools/form.html',
        page_title="Ajouter une ecole",
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
    )

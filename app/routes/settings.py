from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

settings_bp = Blueprint('settings', __name__)

@settings_bp.route('/settings', methods=['GET', 'POST'])
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        for key in ['school_name', 'school_slogan', 'school_email', 'school_phone', 'school_address', 'school_year']:
            val = request.form.get(key, '').strip()
            if val:
                conn.execute(
                    "INSERT OR REPLACE INTO settings(school_id, key, value) VALUES (?, ?, ?)",
                    (school_id, key, val),
                )
        conn.commit()
        flash('Parametres enregistres.', 'success')
        return redirect(url_for('settings.index'))

    return render_template('settings/index.html',
        page_title='Parametres',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
    )

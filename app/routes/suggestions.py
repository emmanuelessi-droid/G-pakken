from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import notify_deletion

suggestions_bp = Blueprint('suggestions', __name__)

@suggestions_bp.route('/suggestions')
@login_required
@permission_required('communications.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("SELECT * FROM suggestions WHERE school_id = ? ORDER BY created_at DESC", (school_id,)).fetchall()
    return render_template('suggestions/list.html',
        page_title='Suggestions',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        suggestions=[dict(s) for s in items],
    )

@suggestions_bp.route('/suggestions/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('communications.manage')
def delete_suggestion(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM suggestions WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "une suggestion", url_for('suggestions.index'), session['user']['school_id'])
    conn.commit()
    flash('Suggestion supprimee.', 'success')
    return redirect(url_for('suggestions.index'))

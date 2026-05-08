from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

comms_bp = Blueprint('communications', __name__)

@comms_bp.route('/communications')
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    comms = conn.execute("SELECT * FROM communications WHERE school_id = ? ORDER BY created_at DESC", (school_id,)).fetchall()
    return render_template('communications/list.html',
        page_title='Communications',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        communications=[dict(c) for c in comms],
    )

@comms_bp.route('/communications/add', methods=['POST'])
@login_required
def add():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    title = request.form.get('title', '').strip()
    content = request.form.get('content', '').strip()
    target = request.form.get('target', 'all').strip()
    conn.execute(
        "INSERT INTO communications(school_id, title, content, author, target) VALUES (?, ?, ?, ?, ?)",
        (school_id, title, content, user['full_name'], target),
    )
    conn.commit()
    flash('Communication envoyee.', 'success')
    return redirect(url_for('communications.index'))

@comms_bp.route('/communications/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM communications WHERE id = ? AND school_id = ?", (id, school_id))
    conn.commit()
    flash('Communication supprimee.', 'success')
    return redirect(url_for('communications.index'))

from flask import Blueprint, render_template, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

parents_space_bp = Blueprint('parents_space', __name__)

@parents_space_bp.route('/parents-space')
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    linked_parent_id = user.get('linked_parent_id')
    children = []
    if linked_parent_id:
        children = conn.execute(
            "SELECT * FROM students WHERE parent_id = ? ORDER BY full_name",
            (linked_parent_id,),
        ).fetchall()

    communications = conn.execute(
        "SELECT * FROM communications WHERE school_id = ? AND (target = 'all' OR parent_id = ?) ORDER BY created_at DESC LIMIT 10",
        (school_id, linked_parent_id or 0),
    ).fetchall()

    return render_template('parents_space.html',
        page_title='Espace parents',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        children=[dict(c) for c in children],
        communications=[dict(c) for c in communications],
    )

from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

gallery_bp = Blueprint('gallery', __name__)

@gallery_bp.route('/gallery')
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("SELECT * FROM gallery WHERE school_id = ? ORDER BY id DESC", (school_id,)).fetchall()
    return render_template('gallery/index.html',
        page_title='Galerie',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        gallery_items=[dict(i) for i in items],
    )

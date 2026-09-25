from flask import Blueprint, render_template, session
from app.auth import login_required
from app.db import fetch_settings

notes_bp = Blueprint('note', __name__)

@notes_bp.route('/notes')
@login_required
def index():
    user = session.get('user', {})
    settings = fetch_settings(user.get('school_id', 1))
    return render_template('notes/index.html', user=user, settings=settings)

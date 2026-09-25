from flask import Blueprint, render_template, session
from app.auth import login_required
from app.db import fetch_settings

pe_bp = Blueprint('parent_educator', __name__)

@pe_bp.route('/parent-educateur')
@login_required
def index():
    user = session.get('user', {})
    settings = fetch_settings(user.get('school_id', 1))
    return render_template('parent_educator/index.html', user=user, settings=settings)

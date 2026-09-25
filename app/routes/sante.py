from flask import Blueprint, render_template, session
from app.auth import login_required
from app.db import fetch_settings

sante_bp = Blueprint('sante', __name__)

@sante_bp.route('/sante')
@login_required
def index():
    user = session.get('user', {})
    settings = fetch_settings(user.get('school_id', 1))
    return render_template('sante/index.html', user=user, settings=settings)

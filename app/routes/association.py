from flask import Blueprint, render_template, session
from app.auth import login_required
from app.db import fetch_settings

association_bp = Blueprint('association', __name__)

@association_bp.route('/association')
@login_required
def index():
    user = session.get('user', {})
    settings = fetch_settings(user.get('school_id', 1))
    return render_template('association/index.html', user=user, settings=settings)

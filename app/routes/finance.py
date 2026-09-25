from flask import Blueprint, render_template, session
from app.auth import login_required
from app.db import fetch_settings

finance_bp = Blueprint('finance', __name__)

@finance_bp.route('/finance')
@login_required
def index():
    user = session.get('user', {})
    settings = fetch_settings(user.get('school_id', 1))
    return render_template('finance/index.html', user=user, settings=settings)

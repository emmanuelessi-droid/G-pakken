from flask import Blueprint, render_template, session
from app.auth import login_required
from app.db import fetch_settings

staff_docs_bp = Blueprint('staff_documents', __name__)

@staff_docs_bp.route('/staff-docs')
@login_required
def index():
    user = session.get('user', {})
    settings = fetch_settings(user.get('school_id', 1))
    return render_template('staff/list.html', user=user, settings=settings)

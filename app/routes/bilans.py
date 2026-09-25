from flask import Blueprint, render_template, redirect, url_for, session
from app.auth import login_required
from app.db import fetch_settings

bilans_bp = Blueprint('bilans', __name__)

@bilans_bp.route('/bilans')
@login_required
def index():
    user = session.get('user', {})
    settings = fetch_settings(user.get('school_id', 1))
    return render_template('bilans/index.html', user=user, settings=settings)

@bilans_bp.route('/bilans/add', methods=['GET', 'POST'])
@login_required
def add():
    return redirect(url_for('bilans.index'))

@bilans_bp.route('/bilans/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    return redirect(url_for('bilans.index'))

@bilans_bp.route('/bilans/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    return redirect(url_for('bilans.index'))

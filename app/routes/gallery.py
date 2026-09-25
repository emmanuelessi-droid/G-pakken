import os
import time
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import notify_deletion
import config

gallery_bp = Blueprint('gallery', __name__)

CATEGORIES = [
    "Creche", "Garderie", "Education specialisee",
    "Petite Section", "Moyenne Section", "Grande Section",
    "CP", "Primaire",
    "Piscine", "Danse", "Musique", "English Explorers Club",
    "Jeux et loisirs", "Activites sportives",
    "Sorties educatives", "Fetes scolaires",
    "Rentree scolaire", "Arbre de Noel", "Carnaval",
    "Journee sportive", "Kermesse", "Remise de diplomes",
    "Sorties pedagogiques",
]

SCHOOL_YEARS = [
    "2024-2025", "2025-2026", "2026-2027", "2027-2028",
]

@gallery_bp.route('/gallery')
@login_required
@permission_required('gallery.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("SELECT * FROM gallery WHERE school_id = ? ORDER BY id DESC", (school_id,)).fetchall()
    items = [dict(i) for i in items]
    # Group by category, then school_year
    groups = {}
    for item in items:
        cat = item.get('category', 'Autres')
        year = item.get('school_year', '2025-2026')
        groups.setdefault(cat, {}).setdefault(year, []).append(item)
    # Sort categories by predefined order
    ordered = {}
    for cat in CATEGORIES:
        if cat in groups:
            ordered[cat] = groups[cat]
    for cat in sorted(groups.keys()):
        if cat not in ordered:
            ordered[cat] = groups[cat]
    # Precompute counts per category
    category_counts = {cat: sum(len(v) for v in years.values()) for cat, years in ordered.items()}
    return render_template('gallery/index.html',
        page_title='Galerie',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        gallery_by_category=ordered,
        category_counts=category_counts,
        categories=CATEGORIES,
        school_years=SCHOOL_YEARS,
    )

@gallery_bp.route('/gallery/upload', methods=['POST'])
@login_required
@permission_required('gallery.manage')
def upload():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    title = request.form.get('title', '').strip()
    description = request.form.get('description', '').strip()
    category = request.form.get('category', '').strip() or 'Autres'
    school_year = request.form.get('school_year', '').strip() or '2025-2026'
    photo = request.files.get('photo')

    if not title:
        flash('Le titre est obligatoire.', 'error')
        return redirect(url_for('gallery.index'))

    if not photo or not photo.filename:
        flash('Veuillez selectionner une image.', 'error')
        return redirect(url_for('gallery.index'))

    ext = os.path.splitext(photo.filename)[1].lower()
    if ext not in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
        flash('Format non autorise. Utilisez JPG, PNG, GIF ou WebP.', 'error')
        return redirect(url_for('gallery.index'))

    upload_dir = config.UPLOADS_DIR / 'gallery'
    os.makedirs(upload_dir, exist_ok=True)

    filename = secure_filename(f"gallery_{school_id}_{int(time.time())}{ext}")
    photo.save(os.path.join(upload_dir, filename))
    image_url = '/static/uploads/gallery/' + filename

    conn.execute(
        "INSERT INTO gallery(school_id, title, image_url, description, category, school_year) VALUES (?, ?, ?, ?, ?, ?)",
        (school_id, title, image_url, description or None, category, school_year),
    )
    conn.commit()
    flash('Image ajoutee a la galerie.', 'success')
    return redirect(url_for('gallery.index'))

@gallery_bp.route('/gallery/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('gallery.manage')
def delete(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    item = conn.execute("SELECT * FROM gallery WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if item:
        image_path = os.path.join(config.STATIC_DIR, 'uploads', 'gallery', os.path.basename(item['image_url']))
        if os.path.exists(image_path):
            os.remove(image_path)
        conn.execute("DELETE FROM gallery WHERE id = ? AND school_id = ?", (id, school_id))
        notify_deletion(conn, session['user'], "une image", url_for('gallery.index'), session['user']['school_id'])
        conn.commit()
        flash('Image supprimee.', 'success')
    else:
        flash('Image introuvable.', 'error')

    return redirect(url_for('gallery.index'))

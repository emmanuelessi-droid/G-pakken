from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import notify_deletion

stock_bp = Blueprint('stock', __name__)

@stock_bp.route('/stock')
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    products = conn.execute("SELECT * FROM stock_products WHERE school_id = ? ORDER BY name", (school_id,)).fetchall()
    low_stock = conn.execute("SELECT * FROM stock_products WHERE school_id = ? AND quantity <= alert_threshold ORDER BY quantity ASC", (school_id,)).fetchall()
    return render_template('stock/index.html',
        page_title='Gestion de stock', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        products=[dict(p) for p in products],
        low_stock=[dict(p) for p in low_stock],
    )

@stock_bp.route('/stock/add', methods=['GET', 'POST'])
@login_required
def add_product():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Le nom du produit est obligatoire.', 'error')
            return render_template('stock/product_form.html',
                page_title='Ajouter un produit', user=user, settings=settings,
                initials=get_user_initials(user['full_name']), product=None,
            )
        conn.execute(
            "INSERT INTO stock_products(school_id, name, description, category, quantity, alert_threshold, unit, price) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, name, request.form.get('description', '').strip() or None,
             request.form.get('category', '').strip() or None,
             float(request.form.get('quantity', 0)), float(request.form.get('alert_threshold', 5)),
             request.form.get('unit', 'piece').strip(),
             float(request.form.get('price', 0))),
        )
        conn.commit()
        flash('Produit ajoute avec succes.', 'success')
        return redirect(url_for('stock.index'))
    return render_template('stock/product_form.html',
        page_title='Ajouter un produit', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), product=None,
    )

@stock_bp.route('/stock/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_product(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    product = conn.execute("SELECT * FROM stock_products WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not product:
        flash('Produit introuvable.', 'error')
        return redirect(url_for('stock.index'))
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Le nom du produit est obligatoire.', 'error')
            return redirect(url_for('stock.edit_product', id=id))
        conn.execute(
            "UPDATE stock_products SET name=?, description=?, category=?, alert_threshold=?, unit=?, price=? WHERE id=?",
            (name, request.form.get('description', '').strip() or None,
             request.form.get('category', '').strip() or None,
             float(request.form.get('alert_threshold', 5)),
             request.form.get('unit', 'piece').strip(),
             float(request.form.get('price', 0)), id),
        )
        conn.commit()
        flash('Produit modifie avec succes.', 'success')
        return redirect(url_for('stock.index'))
    return render_template('stock/product_form.html',
        page_title='Modifier un produit', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), product=dict(product),
    )

@stock_bp.route('/stock/delete/<int:id>', methods=['POST'])
@login_required
def delete_product(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM stock_movements WHERE product_id = ?", (id,))
    conn.execute("DELETE FROM stock_products WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "un produit", url_for('stock.index'), session['user']['school_id'])
    conn.commit()
    flash('Produit supprime.', 'success')
    return redirect(url_for('stock.index'))

@stock_bp.route('/stock/movement/<int:product_id>', methods=['GET', 'POST'])
@login_required
def add_movement(product_id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    product = conn.execute("SELECT * FROM stock_products WHERE id = ? AND school_id = ?", (product_id, school_id)).fetchone()
    if not product:
        flash('Produit introuvable.', 'error')
        return redirect(url_for('stock.index'))
    if request.method == 'POST':
        mtype = request.form.get('movement_type', '')
        qty = float(request.form.get('quantity', 0))
        if mtype not in ('in', 'out') or qty <= 0:
            flash('Type de mouvement ou quantite invalide.', 'error')
            return redirect(url_for('stock.add_movement', product_id=product_id))
        conn.execute(
            "INSERT INTO stock_movements(school_id, product_id, movement_type, quantity, reference, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (school_id, product_id, mtype, qty,
             request.form.get('reference', '').strip() or None,
             request.form.get('notes', '').strip() or None),
        )
        if mtype == 'in':
            conn.execute("UPDATE stock_products SET quantity = quantity + ? WHERE id = ?", (qty, product_id))
        else:
            conn.execute("UPDATE stock_products SET quantity = MAX(0, quantity - ?) WHERE id = ?", (qty, product_id))
        conn.commit()
        flash('Mouvement enregistre.', 'success')
        return redirect(url_for('stock.index'))
    movements = conn.execute(
        "SELECT * FROM stock_movements WHERE product_id = ? ORDER BY created_at DESC LIMIT 50",
        (product_id,),
    ).fetchall()
    return render_template('stock/movement.html',
        page_title='Mouvement de stock', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        product=dict(product), movements=[dict(m) for m in movements],
    )

@stock_bp.route('/stock/history/<int:product_id>')
@login_required
def history(product_id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    product = conn.execute("SELECT * FROM stock_products WHERE id = ? AND school_id = ?", (product_id, school_id)).fetchone()
    if not product:
        flash('Produit introuvable.', 'error')
        return redirect(url_for('stock.index'))
    movements = conn.execute(
        "SELECT * FROM stock_movements WHERE product_id = ? ORDER BY created_at DESC",
        (product_id,),
    ).fetchall()
    return render_template('stock/history.html',
        page_title='Historique des mouvements', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        product=dict(product), movements=[dict(m) for m in movements],
    )

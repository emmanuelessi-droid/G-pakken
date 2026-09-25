import os
import time
from collections import defaultdict
from datetime import datetime, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, send_from_directory
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
import config
from helpers import notify_deletion

stock_bp = Blueprint('stock', __name__)

NUMERIC_FIELDS_PRODUCT = {'quantity', 'price', 'avg_price', 'alert_threshold', 'min_stock', 'max_stock'}
NUMERIC_FIELDS_MOVEMENT = {'quantity', 'unit_price', 'total_amount'}

def _to_num(val):
    if val is None: return 0
    try: return float(val)
    except (ValueError, TypeError): return 0

def _dict_row(row, numeric_fields=None):
    d = dict(row)
    if numeric_fields:
        for f in numeric_fields:
            if f in d:
                d[f] = _to_num(d[f])
    return d

def _products_list(rows):
    return [_dict_row(p, NUMERIC_FIELDS_PRODUCT) for p in rows]

def _movements_list(rows):
    return [_dict_row(m, NUMERIC_FIELDS_MOVEMENT) for m in rows]

STOCK_CATEGORIES = [
    'Fournitures scolaires', 'Materiel pedagogique', 'Creche', 'Cantine',
    'Entretien', 'Bureau', 'Informatique',
]

STOCK_FAMILIES = [
    'Fournitures scolaires', 'Materiel pedagogique', 'Cantine',
    'Entretien', 'Informatique',
]

STOCK_SUBCATEGORIES = {
    'Fournitures scolaires': ['Cahiers', 'Stylos/Crayons', 'Ardoises', 'Sacs', 'Autres fournitures'],
    'Materiel pedagogique': ['Jeux educatifs', 'Livres', 'Affiches', 'Materiel sensoriel', 'Autre materiel'],
    'Creche': ['Couches', 'Lait', 'Biberons', 'Lits', 'Jouets'],
    'Cantine': ['Cereales', 'Legumineuses', 'Huile', 'Epicerie', 'Fruits/Legumes', 'Boissons', 'Epices'],
    'Entretien': ['Produits menagers', 'Balais/Serpillieres', 'Poubelles', 'Gants'],
    'Bureau': ['Papier', 'Classeurs', 'Encre/Toner', 'Agendas'],
    'Informatique': ['Consommables', 'Cables', 'Piles'],
}

STOCK_UNITS = ['piece', 'carton', 'boite', 'litre', 'kg', 'sac', 'bouteille', 'rame']

def _stock_status(p):
    threshold = p.get('min_stock') or p.get('alert_threshold') or 0
    qty = p.get('quantity') or 0
    if qty <= 0:
        return 'rupture'
    if qty <= threshold * 0.5:
        return 'critique'
    if qty <= threshold:
        return 'faible'
    return 'normal'

def _forecast(product, conn):
    """Estime le nombre de jours avant rupture et la quantite a commander."""
    pid = product['id']
    today = datetime.now()
    rows = conn.execute(
        "SELECT quantity, created_at FROM stock_movements WHERE product_id = ? AND movement_type = 'out' AND created_at >= ?",
        (pid, (today - timedelta(days=30)).strftime('%Y-%m-%d %H:%M:%S')),
    ).fetchall()
    daily = defaultdict(float)
    for r in rows:
        day = r['created_at'][:10]
        daily[day] += _to_num(r['quantity'])
    if daily:
        avg_daily = sum(daily.values()) / 30.0
    else:
        avg_daily = 0.0
    qty = _to_num(product['quantity'])
    if avg_daily <= 0:
        return {'avg_daily': 0.0, 'days_left': None, 'reorder': 0}
    days_left = int(qty / avg_daily)
    threshold = product.get('min_stock') or product.get('alert_threshold') or 0
    reorder = max(0, int(round((avg_daily * 14) - qty))) if qty < (avg_daily * 14) else 0
    return {'avg_daily': round(avg_daily, 2), 'days_left': days_left, 'reorder': reorder}

@stock_bp.route('/stock')
@login_required
@permission_required('stock.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    products = _products_list(conn.execute("SELECT * FROM stock_products WHERE school_id = ? ORDER BY name", (school_id,)).fetchall())
    total_products = len(products)
    total_value = sum(p['quantity'] * (p['avg_price'] or p['price'] or 0) for p in products)
    low_stock = [p for p in products if _stock_status(p) in ('rupture', 'critique', 'faible')]
    out_of_stock = [p for p in products if p['quantity'] <= 0]

    recent_movements = _movements_list(conn.execute(
        "SELECT sm.*, sp.name as product_name FROM stock_movements sm JOIN stock_products sp ON sm.product_id = sp.id WHERE sm.school_id = ? ORDER BY sm.created_at DESC LIMIT 10",
        (school_id,),
    ).fetchall())

    now = datetime.now()
    month_prefix = now.strftime('%Y-%m')
    monthly_movements = conn.execute(
        "SELECT COUNT(*) as cnt FROM stock_movements WHERE school_id = ? AND created_at LIKE ?",
        (school_id, f'{month_prefix}%'),
    ).fetchone()['cnt']

    # Consumption this month (stock value out)
    monthly_exit_value = conn.execute(
        "SELECT COALESCE(SUM(total_amount), 0) as v FROM stock_movements WHERE school_id = ? AND movement_type = 'out' AND created_at LIKE ?",
        (school_id, f'{month_prefix}%'),
    ).fetchone()['v']
    # Monthly entry value
    monthly_entry_value = conn.execute(
        "SELECT COALESCE(SUM(total_amount), 0) as v FROM stock_movements WHERE school_id = ? AND movement_type = 'in' AND created_at LIKE ?",
        (school_id, f'{month_prefix}%'),
    ).fetchone()['v']

    category_counts = {}
    category_values = {}
    for p in products:
        cat = p['category'] or 'Non classe'
        category_counts[cat] = category_counts.get(cat, 0) + 1
        cat_val = category_values.get(cat, 0)
        category_values[cat] = cat_val + p['quantity'] * (p['avg_price'] or p['price'] or 0)

    # --- Chart data: last 6 months in/out values ---
    months_labels, in_values, out_values = [], [], []
    for i in range(5, -1, -1):
        dt = now.replace(day=1) - timedelta(days=30 * i)
        prefix = dt.strftime('%Y-%m')
        months_labels.append(dt.strftime('%b'))
        inv = conn.execute(
            "SELECT COALESCE(SUM(total_amount), 0) v FROM stock_movements WHERE school_id = ? AND movement_type = 'in' AND created_at LIKE ?",
            (school_id, f'{prefix}%')).fetchone()['v']
        outv = conn.execute(
            "SELECT COALESCE(SUM(total_amount), 0) v FROM stock_movements WHERE school_id = ? AND movement_type = 'out' AND created_at LIKE ?",
            (school_id, f'{prefix}%')).fetchone()['v']
        in_values.append(round(inv, 2))
        out_values.append(round(outv, 2))

    # --- Category distribution for doughnut (top 6) ---
    cat_sorted = sorted(category_values.items(), key=lambda kv: kv[1], reverse=True)[:6]
    cat_labels = [c for c, _ in cat_sorted]
    cat_data = [round(v, 2) for _, v in cat_sorted]

    # --- Forecasts: products with a consumption rate -> days until stockout ---
    forecasts = []
    for p in products:
        if _stock_status(p) == 'normal' and p['quantity'] > 0:
            continue
        f = _forecast(p, conn)
        if f['days_left'] is not None or p['quantity'] <= 0:
            forecasts.append({'product': p, **f})
    forecasts.sort(key=lambda x: (x['days_left'] is None, x['days_left'] if x['days_left'] is not None else 10**9))

    # --- Cantine analysis ---
    cantine_products = [p for p in products if p['category'] == 'Cantine']
    cantine_exits_30d = conn.execute(
        "SELECT COALESCE(SUM(sm.quantity), 0) v FROM stock_movements sm JOIN stock_products sp ON sm.product_id = sp.id WHERE sm.school_id = ? AND sm.movement_type = 'out' AND sp.category = 'Cantine' AND sm.created_at >= ?",
        (school_id, (now - timedelta(days=30)).strftime('%Y-%m-%d %H:%M:%S')),
    ).fetchone()['v']
    cantine_cost_30d = conn.execute(
        "SELECT COALESCE(SUM(sm.total_amount), 0) v FROM stock_movements sm JOIN stock_products sp ON sm.product_id = sp.id WHERE sm.school_id = ? AND sm.movement_type = 'out' AND sp.category = 'Cantine' AND sm.created_at >= ?",
        (school_id, (now - timedelta(days=30)).strftime('%Y-%m-%d %H:%M:%S')),
    ).fetchone()['v']
    student_count = conn.execute("SELECT COUNT(*) c FROM students WHERE school_id = ?", (school_id,)).fetchone()['c'] or 0
    cantine_forecasts = []
    for p in cantine_products:
        f = _forecast(p, conn)
        cantine_forecasts.append({'product': p, **f})
    cantine_forecasts.sort(key=lambda x: (x['days_left'] is None, x['days_left'] if x['days_left'] is not None else 10**9))
    cantine_forecasts = cantine_forecasts[:6]

    # --- Active alerts (for alerts page + dashboard band) ---
    critical = [p for p in products if _stock_status(p) in ('rupture', 'critique')]
    critical.sort(key=lambda p: _to_num(p['quantity']))

    return render_template('stock/index.html',
        page_title='Gestion de stock', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        total_products=total_products, total_value=int(total_value),
        low_stock_count=len(low_stock), out_of_stock_count=len(out_of_stock),
        monthly_movements=monthly_movements,
        monthly_exit_value=int(monthly_exit_value), monthly_entry_value=int(monthly_entry_value),
        recent_movements=recent_movements,
        category_counts=category_counts, category_values=category_values,
        months_labels=months_labels, in_values=in_values, out_values=out_values,
        cat_labels=cat_labels, cat_data=cat_data,
        forecasts=forecasts, critical=critical,
        cantine_products=cantine_products, cantine_exits_30d=round(cantine_exits_30d, 2),
        cantine_cost_30d=int(cantine_cost_30d), student_count=student_count,
        cantine_forecasts=cantine_forecasts,
    )

@stock_bp.route('/stock/products')
@login_required
@permission_required('stock.view')
def products():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    category = request.args.get('category', '')
    search = request.args.get('search', '')
    query = "SELECT sp.*, ss.name as supplier_name FROM stock_products sp LEFT JOIN stock_suppliers ss ON sp.supplier_id = ss.id WHERE sp.school_id = ?"
    params = [school_id]
    if category:
        query += " AND sp.category = ?"
        params.append(category)
    if search:
        query += " AND sp.name LIKE ?"
        params.append(f'%{search}%')
    query += " ORDER BY sp.name"
    products = _products_list(conn.execute(query, params).fetchall())
    low_stock_ids = {p['id'] for p in products if _stock_status(p) != 'normal'}
    low_stock = [p for p in products if _stock_status(p) != 'normal']
    return render_template('stock/products.html',
        page_title='Produits', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        products=products,
        low_stock_ids=low_stock_ids, current_category=category,
        categories=STOCK_CATEGORIES, low_stock_count=len(low_stock),
        statuses={p['id']: _stock_status(p) for p in products},
    )

@stock_bp.route('/stock/products/add', methods=['GET', 'POST'])
@login_required
@permission_required('stock.manage')
def add_product():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    suppliers = conn.execute("SELECT id, name FROM stock_suppliers WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Le nom du produit est obligatoire.', 'error')
            return render_template('stock/product_form.html',
                page_title='Ajouter un produit', user=user, settings=settings,
                initials=get_user_initials(user['full_name']), product=None,
                categories=STOCK_CATEGORIES, subcategories=STOCK_SUBCATEGORIES,
                suppliers=[dict(s) for s in suppliers],
            )
        code = request.form.get('code', '').strip() or None
        if not code:
            count = conn.execute("SELECT COUNT(*) as c FROM stock_products WHERE school_id = ?", (school_id,)).fetchone()['c']
            code = f"PROD-{school_id:04d}-{count + 1:05d}"
        category = request.form.get('category', '').strip() or None
        subcategory = request.form.get('subcategory', '').strip() or None
        unit = request.form.get('unit', 'piece').strip()
        price = float(request.form.get('price', 0))
        alert_threshold = float(request.form.get('alert_threshold', 5))
        min_stock = float(request.form.get('min_stock', 0)) or None
        max_stock = float(request.form.get('max_stock', 0)) or None
        location = request.form.get('location', '').strip() or None
        notes = request.form.get('notes', '').strip() or None
        supplier_id = request.form.get('supplier_id', type=int) or None
        photo_url = None
        file = request.files.get('photo')
        if file and file.filename:
            ext = os.path.splitext(file.filename)[1].lower()
            upload_dir = config.UPLOADS_DIR / 'stock'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"prod_{school_id}_{int(time.time())}{ext}")
            file.save(os.path.join(upload_dir, filename))
            photo_url = '/static/uploads/stock/' + filename
        conn.execute(
            "INSERT INTO stock_products(school_id, code, name, description, category, subcategory, unit, quantity, price, avg_price, alert_threshold, min_stock, max_stock, location, photo_url, notes, active, supplier_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (school_id, code, name, request.form.get('description', '').strip() or None,
             category, subcategory, unit, float(request.form.get('quantity', 0)),
             price, price, alert_threshold, min_stock, max_stock, location, photo_url, notes, supplier_id),
        )
        conn.commit()
        flash(f'Produit "{name}" ajoute avec succes.', 'success')
        return redirect(url_for('stock.products'))
    return render_template('stock/product_form.html',
        page_title='Ajouter un produit', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), product=None,
        categories=STOCK_CATEGORIES, subcategories=STOCK_SUBCATEGORIES,
        suppliers=[dict(s) for s in suppliers],
    )

@stock_bp.route('/stock/products/<int:id>')
@login_required
@permission_required('stock.view')
def product_detail(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    product = conn.execute("SELECT * FROM stock_products WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not product:
        flash('Produit introuvable.', 'error')
        return redirect(url_for('stock.products'))
    movements = conn.execute(
        "SELECT * FROM stock_movements WHERE product_id = ? ORDER BY created_at DESC LIMIT 50",
        (id,),
    ).fetchall()
    product = _dict_row(product, NUMERIC_FIELDS_PRODUCT)
    supplier = None
    if product.get('supplier_id'):
        supplier = conn.execute("SELECT * FROM stock_suppliers WHERE id = ?", (product['supplier_id'],)).fetchone()
    return render_template('stock/product_detail.html',
        page_title=product['name'], user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        product=product, movements=_movements_list(movements),
        supplier=dict(supplier) if supplier else None,
        forecast=_forecast(product, conn), status=_stock_status(product),
    )

@stock_bp.route('/stock/products/<int:id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('stock.manage')
def edit_product(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    product = conn.execute("SELECT * FROM stock_products WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not product:
        flash('Produit introuvable.', 'error')
        return redirect(url_for('stock.products'))
    suppliers = conn.execute("SELECT id, name FROM stock_suppliers WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Le nom du produit est obligatoire.', 'error')
            return redirect(url_for('stock.edit_product', id=id))
        photo_url = product['photo_url']
        file = request.files.get('photo')
        if file and file.filename:
            ext = os.path.splitext(file.filename)[1].lower()
            upload_dir = config.UPLOADS_DIR / 'stock'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"prod_{school_id}_{int(time.time())}{ext}")
            file.save(os.path.join(upload_dir, filename))
            photo_url = '/static/uploads/stock/' + filename
        conn.execute(
            "UPDATE stock_products SET name=?, description=?, category=?, subcategory=?, unit=?, price=?, alert_threshold=?, min_stock=?, max_stock=?, location=?, photo_url=?, notes=?, supplier_id=? WHERE id=?",
            (name, request.form.get('description', '').strip() or None,
             request.form.get('category', '').strip() or None,
             request.form.get('subcategory', '').strip() or None,
             request.form.get('unit', 'piece').strip(),
             float(request.form.get('price', 0)),
             float(request.form.get('alert_threshold', 5)),
             float(request.form.get('min_stock', 0)) or None,
             float(request.form.get('max_stock', 0)) or None,
             request.form.get('location', '').strip() or None,
             photo_url, request.form.get('notes', '').strip() or None,
             request.form.get('supplier_id', type=int) or None, id),
        )
        conn.commit()
        flash('Produit modifie avec succes.', 'success')
        return redirect(url_for('stock.product_detail', id=id))
    return render_template('stock/product_form.html',
        page_title='Modifier un produit', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), product=dict(product),
        categories=STOCK_CATEGORIES, subcategories=STOCK_SUBCATEGORIES,
        suppliers=[dict(s) for s in suppliers],
    )

@stock_bp.route('/stock/products/<int:id>/delete', methods=['POST'])
@login_required
@permission_required('stock.manage')
def delete_product(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    product = conn.execute("SELECT name FROM stock_products WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not product:
        flash('Produit introuvable.', 'error')
        return redirect(url_for('stock.products'))
    conn.execute("DELETE FROM stock_movements WHERE product_id = ?", (id,))
    conn.execute("DELETE FROM stock_inventory_items WHERE product_id = ?", (id,))
    conn.execute("DELETE FROM stock_products WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], f"le produit {product['name']}", url_for('stock.products'), session['user']['school_id'])
    conn.commit()
    flash('Produit supprime.', 'success')
    return redirect(url_for('stock.products'))

@stock_bp.route('/stock/entries')
@login_required
@permission_required('stock.view')
def entries():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    entries = conn.execute(
        "SELECT sm.*, sp.name as product_name, sp.unit FROM stock_movements sm JOIN stock_products sp ON sm.product_id = sp.id WHERE sm.school_id = ? AND sm.movement_type = 'in' ORDER BY sm.created_at DESC",
        (school_id,),
    ).fetchall()
    return render_template('stock/entries.html',
        page_title='Entrees de stock', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        entries=_movements_list(entries),
    )

@stock_bp.route('/stock/entries/add', methods=['GET', 'POST'])
@login_required
@permission_required('stock.entries')
def add_entry():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    products = conn.execute("SELECT * FROM stock_products WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    suppliers = conn.execute("SELECT id, name FROM stock_suppliers WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    if request.method == 'POST':
        product_id = request.form.get('product_id', type=int)
        quantity = float(request.form.get('quantity', 0))
        unit_price = float(request.form.get('unit_price', 0))
        if not product_id or quantity <= 0:
            flash('Produit et quantite obligatoires.', 'error')
            return redirect(url_for('stock.add_entry'))
        total_amount = quantity * unit_price
        supplier = request.form.get('supplier', '').strip() or None
        reference = request.form.get('reference', '').strip() or None
        notes = request.form.get('notes', '').strip() or None
        supplier_id = request.form.get('supplier_id', type=int) or None
        invoice_path = None
        invoice_file = request.files.get('invoice_file')
        if invoice_file and invoice_file.filename:
            from app.helpers import validate_upload_file
            ok, err = validate_upload_file(invoice_file)
            if not ok:
                flash(err, 'error')
                return redirect(url_for('stock.add_entry'))
            ext = os.path.splitext(invoice_file.filename)[1].lower()
            upload_dir = config.UPLOADS_DIR / 'stock' / 'invoices'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"inv_{school_id}_{int(time.time())}{ext}")
            invoice_file.save(os.path.join(upload_dir, filename))
            invoice_path = '/static/uploads/stock/invoices/' + filename
        conn.execute(
            "INSERT INTO stock_movements(school_id, product_id, movement_type, quantity, unit_price, total_amount, supplier, reference, notes, invoice_path) VALUES (?, ?, 'in', ?, ?, ?, ?, ?, ?, ?)",
            (school_id, product_id, quantity, unit_price if unit_price else None, total_amount if total_amount else None, supplier, reference, notes, invoice_path),
        )
        conn.execute("UPDATE stock_products SET quantity = quantity + ? WHERE id = ?", (quantity, product_id))
        if unit_price > 0:
            product = conn.execute("SELECT quantity, avg_price FROM stock_products WHERE id = ?", (product_id,)).fetchone()
            if product:
                qty = float(product['quantity'])
                old_avg = float(product['avg_price'] or 0)
                new_avg = ((old_avg * (qty - quantity)) + (unit_price * quantity)) / qty if qty > 0 else unit_price
                conn.execute("UPDATE stock_products SET avg_price = ?, price = MAX(price, ?) WHERE id = ?", (round(new_avg, 2), unit_price, product_id))
        if total_amount > 0:
            ref = f"DEP-{school_id:04d}-{conn.execute('SELECT COUNT(*) FROM accounting_expenses WHERE school_id = ?', (school_id,)).fetchone()[0] + 1:05d}"
            conn.execute(
                "INSERT INTO accounting_expenses(school_id, reference, description, amount, category, subcategory, service, status, requested_by, requested_by_id, notes) VALUES (?, ?, ?, ?, ?, ?, 'General', 'paid', ?, ?, ?)",
                (school_id, ref, f"Achat stock - {conn.execute('SELECT name FROM stock_products WHERE id = ?', (product_id,)).fetchone()['name']}", int(total_amount), 'Fonctionnement', 'Stock', user['full_name'], user['id'], notes),
            )
            main_cash = conn.execute("SELECT id FROM accounting_cash_accounts WHERE school_id = ? AND is_main = 1", (school_id,)).fetchone()
            if main_cash:
                conn.execute("UPDATE accounting_cash_accounts SET balance = balance - ? WHERE id = ?", (int(total_amount), main_cash['id']))
        conn.commit()
        flash('Entree de stock enregistree.', 'success')
        return redirect(url_for('stock.entries'))
    return render_template('stock/entry_form.html',
        page_title='Nouvelle entree', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        products=[dict(p) for p in products],
        suppliers=[dict(s) for s in suppliers],
    )

@stock_bp.route('/stock/exits')
@login_required
@permission_required('stock.view')
def exits():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    exits = conn.execute(
        "SELECT sm.*, sp.name as product_name, sp.unit FROM stock_movements sm JOIN stock_products sp ON sm.product_id = sp.id WHERE sm.school_id = ? AND sm.movement_type = 'out' ORDER BY sm.created_at DESC",
        (school_id,),
    ).fetchall()
    return render_template('stock/exits.html',
        page_title='Sorties de stock', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        exits=_movements_list(exits),
    )

@stock_bp.route('/stock/exits/add', methods=['GET', 'POST'])
@login_required
@permission_required('stock.manage')
def add_exit():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    products = conn.execute("SELECT * FROM stock_products WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    if request.method == 'POST':
        product_id = request.form.get('product_id', type=int)
        quantity = float(request.form.get('quantity', 0))
        if not product_id or quantity <= 0:
            flash('Produit et quantite obligatoires.', 'error')
            return redirect(url_for('stock.add_exit'))
        product = conn.execute("SELECT * FROM stock_products WHERE id = ? AND school_id = ?", (product_id, school_id)).fetchone()
        if not product or float(product['quantity']) < quantity:
            flash('Quantite insuffisante en stock.', 'error')
            return redirect(url_for('stock.add_exit'))
        destination = request.form.get('destination', '').strip() or None
        reference = request.form.get('reference', '').strip() or None
        notes = request.form.get('notes', '').strip() or None
        conn.execute(
            "INSERT INTO stock_movements(school_id, product_id, movement_type, quantity, unit_price, destination, reference, notes, responsible) VALUES (?, ?, 'out', ?, ?, ?, ?, ?, ?)",
            (school_id, product_id, quantity, product['avg_price'] or product['price'] or 0, destination, reference, notes, user['full_name']),
        )
        conn.execute("UPDATE stock_products SET quantity = MAX(0, quantity - ?) WHERE id = ?", (quantity, product_id))
        conn.commit()
        flash('Sortie de stock enregistree.', 'success')
        return redirect(url_for('stock.exits'))
    return render_template('stock/exit_form.html',
        page_title='Nouvelle sortie', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        products=[dict(p) for p in products],
    )

@stock_bp.route('/stock/suppliers')
@login_required
@permission_required('stock.view')
def suppliers():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    suppliers = conn.execute("SELECT * FROM stock_suppliers WHERE school_id = ? ORDER BY name", (school_id,)).fetchall()
    result = []
    for s in suppliers:
        s = dict(s)
        s['product_count'] = conn.execute("SELECT COUNT(*) c FROM stock_products WHERE supplier_id = ?", (s['id'],)).fetchone()['c']
        s['purchase_total'] = conn.execute(
            "SELECT COALESCE(SUM(total_amount), 0) v FROM stock_movements WHERE supplier = ? AND movement_type = 'in'",
            (s['name'],)).fetchone()['v']
        s['purchase_count'] = conn.execute(
            "SELECT COUNT(*) c FROM stock_movements WHERE supplier = ? AND movement_type = 'in'",
            (s['name'],)).fetchone()['c']
        result.append(s)
    return render_template('stock/suppliers.html',
        page_title='Fournisseurs', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        suppliers=result,
    )

@stock_bp.route('/stock/suppliers/add', methods=['GET', 'POST'])
@login_required
@permission_required('stock.manage')
def add_supplier():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Le nom du fournisseur est obligatoire.', 'error')
            return redirect(url_for('stock.add_supplier'))
        conn = get_db()
        conn.execute(
            "INSERT INTO stock_suppliers(school_id, name, contact, phone, email, address, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (school_id, name, request.form.get('contact', '').strip() or None,
             request.form.get('phone', '').strip() or None,
             request.form.get('email', '').strip() or None,
             request.form.get('address', '').strip() or None,
             request.form.get('notes', '').strip() or None),
        )
        conn.commit()
        flash('Fournisseur ajoute avec succes.', 'success')
        return redirect(url_for('stock.suppliers'))
    return render_template('stock/supplier_form.html',
        page_title='Ajouter un fournisseur', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), supplier=None,
    )

@stock_bp.route('/stock/suppliers/<int:id>/edit', methods=['GET', 'POST'])
@login_required
@permission_required('stock.manage')
def edit_supplier(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    supplier = conn.execute("SELECT * FROM stock_suppliers WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not supplier:
        flash('Fournisseur introuvable.', 'error')
        return redirect(url_for('stock.suppliers'))
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Le nom du fournisseur est obligatoire.', 'error')
            return redirect(url_for('stock.edit_supplier', id=id))
        conn.execute(
            "UPDATE stock_suppliers SET name=?, contact=?, phone=?, email=?, address=?, notes=? WHERE id=?",
            (name, request.form.get('contact', '').strip() or None,
             request.form.get('phone', '').strip() or None,
             request.form.get('email', '').strip() or None,
             request.form.get('address', '').strip() or None,
             request.form.get('notes', '').strip() or None, id),
        )
        conn.commit()
        flash('Fournisseur modifie.', 'success')
        return redirect(url_for('stock.suppliers'))
    return render_template('stock/supplier_form.html',
        page_title='Modifier un fournisseur', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), supplier=dict(supplier),
    )

@stock_bp.route('/stock/suppliers/<int:id>/delete', methods=['POST'])
@login_required
@permission_required('stock.manage')
def delete_supplier(id):
    conn = get_db()
    conn.execute("DELETE FROM stock_suppliers WHERE id = ?", (id,))
    conn.commit()
    flash('Fournisseur supprime.', 'success')
    return redirect(url_for('stock.suppliers'))

@stock_bp.route('/stock/inventory')
@login_required
@permission_required('stock.inventory')
def inventory():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    inventories = conn.execute("SELECT * FROM stock_inventories WHERE school_id = ? ORDER BY created_at DESC", (school_id,)).fetchall()
    return render_template('stock/inventory.html',
        page_title='Inventaires', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        inventories=[dict(i) for i in inventories],
    )

@stock_bp.route('/stock/inventory/add', methods=['GET', 'POST'])
@login_required
@permission_required('stock.inventory')
def add_inventory():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        inv_type = request.form.get('type', 'monthly')
        notes = request.form.get('notes', '').strip() or None
        count = conn.execute("SELECT COUNT(*) as c FROM stock_inventories WHERE school_id = ?", (school_id,)).fetchone()['c']
        reference = f"INV-{school_id:04d}-{count + 1:05d}"
        cur = conn.execute(
            "INSERT INTO stock_inventories(school_id, reference, type, status, notes, created_by) VALUES (?, ?, ?, 'draft', ?, ?)",
            (school_id, reference, inv_type, notes, user['full_name']),
        )
        inv_id = cur.lastrowid
        products = conn.execute("SELECT id, name, quantity FROM stock_products WHERE school_id = ? AND active = 1", (school_id,)).fetchall()
        for p in products:
            conn.execute(
                "INSERT INTO stock_inventory_items(inventory_id, product_id, expected_qty, actual_qty, difference) VALUES (?, ?, ?, ?, 0)",
                (inv_id, p['id'], p['quantity'], p['quantity']),
            )
        conn.commit()
        flash(f'Inventaire {reference} cree avec {len(products)} produits.', 'success')
        return redirect(url_for('stock.inventory_detail', id=inv_id))
    return render_template('stock/inventory_form.html',
        page_title='Nouvel inventaire', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
    )

@stock_bp.route('/stock/inventory/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('stock.inventory')
def inventory_detail(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    inv = conn.execute("SELECT * FROM stock_inventories WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not inv:
        flash('Inventaire introuvable.', 'error')
        return redirect(url_for('stock.inventory'))
    items = conn.execute(
        "SELECT si.*, sp.name as product_name, sp.unit FROM stock_inventory_items si JOIN stock_products sp ON si.product_id = sp.id WHERE si.inventory_id = ?",
        (id,),
    ).fetchall()
    if request.method == 'POST' and inv['status'] == 'draft':
        for item in items:
            actual = request.form.get(f'actual_{item["id"]}', type=float)
            if actual is not None:
                diff = actual - item['expected_qty']
                conn.execute(
                    "UPDATE stock_inventory_items SET actual_qty=?, difference=? WHERE id=?",
                    (actual, round(diff, 2), item['id']),
                )
                if diff != 0:
                    conn.execute("UPDATE stock_products SET quantity = ? WHERE id = ?", (actual, item['product_id']))
                    avg_price = conn.execute("SELECT avg_price, price FROM stock_products WHERE id = ?", (item['product_id'],)).fetchone()
                    avg_price = avg_price['avg_price'] or avg_price['price'] or 0 if avg_price else 0
                    conn.execute(
                        "INSERT INTO stock_movements(school_id, product_id, movement_type, quantity, unit_price, reference, notes, responsible, inventory_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (school_id, item['product_id'], 'in' if diff > 0 else 'out', abs(diff),
                         avg_price, f"INV-{inv['reference']}",
                         f"Correction inventaire: {item['expected_qty']} -> {actual}",
                         user['full_name'], id),
                    )
        note = request.form.get('complete_notes', '').strip()
        if note:
            conn.execute("UPDATE stock_inventories SET notes = CASE WHEN notes IS NULL THEN ? ELSE notes || '\n' || ? END WHERE id = ?",
                        (note, note, id))
        if request.form.get('action') == 'complete':
            conn.execute("UPDATE stock_inventories SET status = 'completed', completed_at = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE id = ?", (id,))
            flash('Inventaire valide et stock mis a jour.', 'success')
        else:
            flash('Modifications enregistrees.', 'success')
        conn.commit()
        return redirect(url_for('stock.inventory_detail', id=id))
    total_diff = sum(i['difference'] or 0 for i in items)
    return render_template('stock/inventory_detail.html',
        page_title=f"Inventaire {inv['reference']}", user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        inv=dict(inv), items=[dict(i) for i in items], total_diff=round(total_diff, 2),
    )

@stock_bp.route('/stock/reports')
@login_required
@permission_required('stock.view')
def reports():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    products = _products_list(conn.execute("SELECT * FROM stock_products WHERE school_id = ? ORDER BY name", (school_id,)).fetchall())
    movements = _movements_list(conn.execute(
        "SELECT sm.*, sp.name as product_name, sp.category as category FROM stock_movements sm JOIN stock_products sp ON sm.product_id = sp.id WHERE sm.school_id = ? ORDER BY sm.created_at DESC",
        (school_id,),
    ).fetchall())
    total_entries = sum(m['quantity'] for m in movements if m['movement_type'] == 'in')
    total_exits = sum(m['quantity'] for m in movements if m['movement_type'] == 'out')
    total_value = sum(p['quantity'] * (p['avg_price'] or p['price'] or 0) for p in products)
    low_stock = [p for p in products if _stock_status(p) != 'normal']

    # Category breakdown for reports
    category_report = []
    cat_totals = defaultdict(lambda: {'count': 0, 'value': 0.0, 'exits': 0.0})
    for p in products:
        cat = p['category'] or 'Non classe'
        cat_totals[cat]['count'] += 1
        cat_totals[cat]['value'] += p['quantity'] * (p['avg_price'] or p['price'] or 0)
    for m in movements:
        if m['movement_type'] == 'out':
            cat = m.get('category') or 'Non classe'
            cat_totals[cat]['exits'] += m['total_amount'] or 0
    for cat, t in cat_totals.items():
        category_report.append({'category': cat, **t})

    # Monthly consumption (last 6 months)
    monthly_report = []
    for i in range(5, -1, -1):
        dt = datetime.now().replace(day=1) - timedelta(days=30 * i)
        prefix = dt.strftime('%Y-%m')
        inv = conn.execute(
            "SELECT COALESCE(SUM(total_amount), 0) v FROM stock_movements WHERE school_id = ? AND movement_type = 'in' AND created_at LIKE ?",
            (school_id, f'{prefix}%')).fetchone()['v']
        outv = conn.execute(
            "SELECT COALESCE(SUM(total_amount), 0) v FROM stock_movements WHERE school_id = ? AND movement_type = 'out' AND created_at LIKE ?",
            (school_id, f'{prefix}%')).fetchone()['v']
        monthly_report.append({'month': dt.strftime('%Y-%m'), 'label': dt.strftime('%b %Y'), 'entries': round(inv, 2), 'exits': round(outv, 2)})

    return render_template('stock/reports.html',
        page_title='Rapports stock', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        products=products,
        movements=movements,
        total_entries=round(total_entries, 2), total_exits=round(total_exits, 2),
        total_value=int(total_value), low_stock_count=len(low_stock),
        category_report=category_report, monthly_report=monthly_report,
    )


@stock_bp.route('/stock/alerts')
@login_required
@permission_required('stock.view')
def alerts():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    products = _products_list(conn.execute(
        "SELECT sp.*, ss.name as supplier_name FROM stock_products sp LEFT JOIN stock_suppliers ss ON sp.supplier_id = ss.id WHERE sp.school_id = ?",
        (school_id,)).fetchall())
    active = [p for p in products if _stock_status(p) != 'normal']
    for p in active:
        p['status'] = _stock_status(p)
        p['forecast'] = _forecast(p, conn)
    active.sort(key=lambda p: (_stock_status_rank(p['status']), p['quantity']))
    counts = {
        'rupture': sum(1 for p in active if p['status'] == 'rupture'),
        'critique': sum(1 for p in active if p['status'] == 'critique'),
        'faible': sum(1 for p in active if p['status'] == 'faible'),
    }
    return render_template('stock/alerts.html',
        page_title='Alertes de stock', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        alerts=active, counts=counts,
    )


def _stock_status_rank(status):
    return {'rupture': 0, 'critique': 1, 'faible': 2}[status]


@stock_bp.route('/stock/requests')
@login_required
@permission_required('stock.view')
def requests():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    status = request.args.get('status', '')
    query = "SELECT * FROM stock_requests WHERE school_id = ?"
    params = [school_id]
    if status:
        query += " AND status = ?"
        params.append(status)
    query += " ORDER BY created_at DESC"
    reqs = conn.execute(query, params).fetchall()
    result = []
    for r in reqs:
        r = dict(r)
        items = conn.execute("SELECT * FROM stock_request_items WHERE request_id = ?", (r['id'],)).fetchall()
        names = []
        for it in items:
            p = conn.execute("SELECT name FROM stock_products WHERE id = ?", (it['product_id'],)).fetchone()
            if p:
                names.append(p['name'])
        r['item_count'] = len(items)
        r['item_names'] = ', '.join(names[:3]) + ('...' if len(names) > 3 else '')
        result.append(r)
    counts = {}
    for st in ('pending', 'approved', 'rejected', 'delivered'):
        counts[st] = conn.execute("SELECT COUNT(*) c FROM stock_requests WHERE school_id = ? AND status = ?", (school_id, st)).fetchone()['c']
    return render_template('stock/requests.html',
        page_title='Demandes de materiel', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        requests=result, current_status=status, counts=counts,
    )


@stock_bp.route('/stock/requests/add', methods=['GET', 'POST'])
@login_required
@permission_required('stock.requests')
def add_request():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    products = _products_list(conn.execute("SELECT * FROM stock_products WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall())
    if request.method == 'POST':
        product_ids = request.form.getlist('product_id')
        quantities = request.form.getlist('quantity')
        purpose = request.form.get('purpose', '').strip() or None
        destination = request.form.get('destination', '').strip() or None
        notes = request.form.get('notes', '').strip() or None
        items = [(int(pid), float(qty)) for pid, qty in zip(product_ids, quantities) if pid and float(qty or 0) > 0]
        if not items:
            flash('Ajoutez au moins un produit avec une quantite.', 'error')
            return redirect(url_for('stock.add_request'))
        count = conn.execute("SELECT COUNT(*) c FROM stock_requests WHERE school_id = ?", (school_id,)).fetchone()['c']
        reference = f"DEM-{school_id:04d}-{count + 1:05d}"
        cur = conn.execute(
            "INSERT INTO stock_requests(school_id, reference, requested_by, requested_by_id, purpose, destination, status, notes) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)",
            (school_id, reference, user['full_name'], user['id'], purpose, destination, notes),
        )
        req_id = cur.lastrowid
        for pid, qty in items:
            conn.execute("INSERT INTO stock_request_items(request_id, product_id, quantity) VALUES (?, ?, ?)", (req_id, pid, qty))
        conn.commit()
        flash(f'Demande {reference} envoyee.', 'success')
        return redirect(url_for('stock.requests'))
    return render_template('stock/request_form.html',
        page_title='Nouvelle demande de materiel', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        products=products,
    )


@stock_bp.route('/stock/requests/<int:id>')
@login_required
@permission_required('stock.view')
def request_detail(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    req = conn.execute("SELECT * FROM stock_requests WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not req:
        flash('Demande introuvable.', 'error')
        return redirect(url_for('stock.requests'))
    items = conn.execute(
        "SELECT si.*, sp.name as product_name, sp.unit, sp.quantity as stock_qty, sp.supplier_id FROM stock_request_items si JOIN stock_products sp ON si.product_id = sp.id WHERE si.request_id = ?",
        (id,)).fetchall()
    return render_template('stock/request_detail.html',
        page_title=f"Demande {req['reference']}", user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        req=dict(req), items=[dict(i) for i in items],
        can_manage=(session.get('role') in ('superadmin', 'admin')) or bool(user.get('permissions', {}).get('stock.manage')),
    )


@stock_bp.route('/stock/requests/<int:id>/status', methods=['POST'])
@login_required
@permission_required('stock.requests')
def update_request_status(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    req = conn.execute("SELECT * FROM stock_requests WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not req:
        flash('Demande introuvable.', 'error')
        return redirect(url_for('stock.requests'))
    action = request.form.get('action')
    if action == 'approve' and req['status'] == 'pending':
        conn.execute("UPDATE stock_requests SET status = 'approved', validated_by = ?, validated_at = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE id = ?", (user['full_name'], id))
        flash('Demande approuvee.', 'success')
    elif action == 'reject' and req['status'] == 'pending':
        conn.execute("UPDATE stock_requests SET status = 'rejected', validated_by = ?, validated_at = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE id = ?", (user['full_name'], id))
        flash('Demande rejetee.', 'success')
    elif action == 'deliver' and req['status'] in ('approved', 'partial'):
        items = conn.execute("SELECT * FROM stock_request_items WHERE request_id = ?", (id,)).fetchall()
        ok = True
        for it in items:
            product = conn.execute("SELECT * FROM stock_products WHERE id = ?", (it['product_id'],)).fetchone()
            if not product or float(product['quantity']) < float(it['quantity']) - float(it['delivered']):
                ok = False
                break
        if not ok:
            flash('Stock insuffisant pour cette livraison.', 'error')
            return redirect(url_for('stock.request_detail', id=id))
        for it in items:
            qty = float(it['quantity'])
            remaining = qty - float(it['delivered'])
            product = conn.execute("SELECT * FROM stock_products WHERE id = ?", (it['product_id'],)).fetchone()
            conn.execute("UPDATE stock_products SET quantity = MAX(0, quantity - ?) WHERE id = ?", (remaining, it['product_id']))
            conn.execute(
                "INSERT INTO stock_movements(school_id, product_id, movement_type, quantity, unit_price, destination, reference, notes, responsible) VALUES (?, ?, 'out', ?, ?, ?, ?, ?, ?)",
                (school_id, it['product_id'], remaining, product['avg_price'] or product['price'] or 0,
                 req['destination'] or req['purpose'], req['reference'], f"Livraison demande {req['reference']}", user['full_name']),
            )
            conn.execute("UPDATE stock_request_items SET delivered = ? WHERE id = ?", (qty, it['id']))
        conn.execute("UPDATE stock_requests SET status = 'delivered', validated_by = ?, validated_at = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE id = ?", (user['full_name'], id))
        flash('Demande livree, stock mis a jour.', 'success')
    conn.commit()
    return redirect(url_for('stock.requests'))


@stock_bp.route('/stock/requests/<int:id>/delete', methods=['POST'])
@login_required
@permission_required('stock.requests')
def delete_request(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    req = conn.execute("SELECT * FROM stock_requests WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not req:
        flash('Demande introuvable.', 'error')
        return redirect(url_for('stock.requests'))
    conn.execute("DELETE FROM stock_request_items WHERE request_id = ?", (id,))
    conn.execute("DELETE FROM stock_requests WHERE id = ?", (id,))
    notify_deletion(conn, user, f"la demande de materiel {req['reference']}", url_for('stock.requests'), school_id)
    conn.commit()
    flash('Demande supprimee.', 'success')
    return redirect(url_for('stock.requests'))


@stock_bp.route('/stock/movements/<int:id>/invoice')
@login_required
@permission_required('stock.view')
def download_invoice(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    mv = conn.execute("SELECT * FROM stock_movements WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not mv or not mv['invoice_path']:
        flash('Facture introuvable.', 'error')
        return redirect(url_for('stock.entries'))
    return send_from_directory(
        os.path.join(config.UPLOADS_DIR, 'stock', 'invoices'),
        os.path.basename(mv['invoice_path']),
        as_attachment=True,
    )

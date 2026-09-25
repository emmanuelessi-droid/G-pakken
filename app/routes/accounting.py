import os, time, json
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, send_file, send_from_directory, jsonify
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
import config

accounting_bp = Blueprint('accounting', __name__)

SERVICES = ['General', 'Creche', 'Garderie', 'Education specialisee', 'Prescolaire', 'Primaire']

EXPENSE_CATEGORIES = [
    'Salaires', 'Eau', 'Electricite', 'Internet', 'Fournitures scolaires',
    'Entretien', 'Carburant', 'Cantine', 'Transport scolaire', 'Fonctionnement',
    'Pedagogie', 'Evenements', 'Assurance', 'Honoraires', 'Achats', 'Autre'
]

EXPENSE_FAMILIES = [
    {'key': 'personnel', 'label': 'Dépenses Personnel', 'short': 'Personnel', 'icon': 'users',
     'categories': ['Salaires', 'Honoraires']},
    {'key': 'fonctionnement', 'label': 'Dépenses Fonctionnement', 'short': 'Fonctionnement', 'icon': 'building',
     'categories': ['Eau', 'Électricité', 'Internet', 'Entretien', 'Carburant', 'Assurance', 'Achats', 'Fonctionnement', 'Autre']},
    {'key': 'pedagogie', 'label': 'Dépenses Pédagogie', 'short': 'Pédagogie', 'icon': 'book-open',
     'categories': ['Fournitures scolaires', 'Pédagogie', 'Cantine', 'Transport scolaire', 'Événements']},
]

# Mapping legacy (anciens libellés sans accents, y compris ceux créés par le stock) -> (famille, catégorie canonique)
_EXPENSE_ALIASES = {
    'salaires': ('personnel', 'Salaires'),
    'honoraires': ('personnel', 'Honoraires'),
    'eau': ('fonctionnement', 'Eau'),
    'electricite': ('fonctionnement', 'Électricité'),
    'internet': ('fonctionnement', 'Internet'),
    'entretien': ('fonctionnement', 'Entretien'),
    'carburant': ('fonctionnement', 'Carburant'),
    'assurance': ('fonctionnement', 'Assurance'),
    'achats': ('fonctionnement', 'Achats'),
    'fonctionnement': ('fonctionnement', 'Fonctionnement'),
    'autre': ('fonctionnement', 'Autre'),
    'fournitures scolaires': ('pedagogie', 'Fournitures scolaires'),
    'fournitures': ('pedagogie', 'Fournitures scolaires'),
    'pedagogie': ('pedagogie', 'Pédagogie'),
    'cantine': ('pedagogie', 'Cantine'),
    'transport scolaire': ('pedagogie', 'Transport scolaire'),
    'transport': ('pedagogie', 'Transport scolaire'),
    'evenements': ('pedagogie', 'Événements'),
}

def _expense_family_key(category):
    n = _norm_rev_category(category)
    if n in _EXPENSE_ALIASES:
        return _EXPENSE_ALIASES[n][0]
    return 'fonctionnement'

def _expense_category_canonical(category):
    n = _norm_rev_category(category)
    if n in _EXPENSE_ALIASES and _EXPENSE_ALIASES[n][1]:
        return _EXPENSE_ALIASES[n][1]
    return category or 'Autre'

def _expense_row_family(e):
    fam = (e.get('family') or '').strip()
    if fam in ('personnel', 'fonctionnement', 'pedagogie'):
        return fam
    return _expense_family_key(e.get('category') or '')

def _expense_family_label(key):
    for f in EXPENSE_FAMILIES:
        if f['key'] == key:
            return f['label']
    return key

def _expense_families_totals(conn, school_id):
    """Regroupe les depenses (montants reels) par famille puis par categorie."""
    rows = conn.execute("SELECT category, family, COALESCE(SUM(amount), 0) AS total FROM accounting_expenses WHERE school_id=? GROUP BY category, family", (school_id,)).fetchall()
    families = {}
    categories_map = {}
    for r in rows:
        fam_key = _expense_row_family({'category': r['category'], 'family': r['family'] or ''})
        cat = _expense_category_canonical(r['category'])
        families[fam_key] = families.get(fam_key, 0) + r['total']
        key = (fam_key, cat)
        categories_map[key] = categories_map.get(key, 0) + r['total']
    return families, categories_map

def _enrich_expenses(items):
    for e in items:
        e['family'] = _expense_row_family(e)
        e['family_label'] = _expense_family_label(e['family'])
        e['category_label'] = _expense_category_canonical(e.get('category') or '')
    return items

def _expense_redirect(expense):
    fam = _expense_row_family({'category': expense['category'], 'family': expense['family'] or ''})
    return url_for('accounting.expenses_family', family=fam)

REVENUE_FAMILIES = [
    {'key': 'ecole', 'label': 'Revenus École', 'short': 'École', 'icon': 'school',
     'categories': ['Inscription', 'Scolarité', 'Cantine', 'Transport', 'Tenue']},
    {'key': 'periscolaire', 'label': 'Revenus Périscolaire', 'short': 'Périscolaire', 'icon': 'palette',
     'categories': ['Danse', 'Musique', 'Piscine']},
]

REVENUE_LEGACY_CATEGORIES = ['Garderie', 'Creche', 'Activites extrascolaires', 'Dons et subventions', 'Autre']

INCOME_CATEGORIES = [c for f in REVENUE_FAMILIES for c in f['categories']] + REVENUE_LEGACY_CATEGORIES

# Mapping legacy (anciens libellés sans accents, types de paiement) -> (famille, catégorie canonique)
_REVENUE_ALIASES = {
    'inscription': ('ecole', 'Inscription'),
    'scolarite': ('ecole', 'Scolarité'),
    'frais de scolarite': ('ecole', 'Scolarité'),
    'cantine': ('ecole', 'Cantine'),
    'transport': ('ecole', 'Transport'),
    'transport scolaire': ('ecole', 'Transport'),
    'tenue': ('ecole', 'Tenue'),
    'garderie': ('ecole', 'Garderie'),
    'creche': ('ecole', 'Creche'),
    'dons et subventions': ('ecole', 'Dons et subventions'),
    'autre': ('ecole', 'Autre'),
    'danse': ('periscolaire', 'Danse'),
    'musique': ('periscolaire', 'Musique'),
    'piscine': ('periscolaire', 'Piscine'),
    'activites extrascolaires': ('periscolaire', 'Activites extrascolaires'),
}

_ACCENTS_MAP = {'à': 'a', 'â': 'a', 'ä': 'a', 'é': 'e', 'è': 'e', 'ê': 'e', 'ë': 'e',
                'î': 'i', 'ï': 'i', 'ô': 'o', 'ö': 'o', 'ù': 'u', 'û': 'u', 'ü': 'u', 'ç': 'c'}

def _norm_rev_category(s):
    s = (s or '').lower().strip()
    return ''.join(_ACCENTS_MAP.get(ch, ch) for ch in s)

def _revenue_family_key(category):
    n = _norm_rev_category(category)
    if n in _REVENUE_ALIASES:
        return _REVENUE_ALIASES[n][0]
    return 'ecole'

def _revenue_category_canonical(category):
    n = _norm_rev_category(category)
    if n in _REVENUE_ALIASES and _REVENUE_ALIASES[n][1]:
        return _REVENUE_ALIASES[n][1]
    return category or 'Autre'

def _entry_family(e):
    if e.get('subcategory') in ('ecole', 'periscolaire'):
        return e['subcategory']
    return _revenue_family_key(e.get('category') or '')

def _family_label(key):
    for f in REVENUE_FAMILIES:
        if f['key'] == key:
            return f['label']
    return key

ASSET_CATEGORIES = ['Mobilier', 'Informatique', 'Vehicule', 'Immobilier', 'Materiel pedagogique', 'Electromenager', 'Autre']

def _class_name_to_service(class_name):
    cn = (class_name or '').lower().strip()
    if not cn:
        return 'General'
    if any(k in cn for k in ('creche', 'crèche', 'nourisson', 'nourrisson', 'baby')):
        return 'Creche'
    if 'garderie' in cn:
        return 'Garderie'
    if any(k in cn for k in ('special', 'spécial', 'specialise')):
        return 'Education specialisee'
    if any(k in cn for k in ('ps', 'ms', 'gs', 'petite section', 'moyenne section', 'grande section')):
        return 'Prescolaire'
    if any(k in cn for k in ('cp', 'ce1', 'ce2', 'cm1', 'cm2', 'ci', 'primaire', 'cours preparatoire', 'cours elementaire', 'cours moyen', 'ce', 'cm')):
        return 'Primaire'
    return 'General'

def _student_name_to_service(conn, school_id, student_name):
    row = conn.execute("SELECT class_name FROM students WHERE school_id = ? AND full_name = ?", (school_id, student_name)).fetchone()
    return _class_name_to_service(row['class_name']) if row else None

def _get_cash_account_for_service(conn, school_id, service):
    if not service:
        row = conn.execute("SELECT id FROM accounting_cash_accounts WHERE school_id = ? AND is_main = 1", (school_id,)).fetchone()
        return row['id'] if row else None
    row = conn.execute("SELECT id FROM accounting_cash_accounts WHERE school_id = ? AND service = ?", (school_id, service)).fetchone()
    if row:
        return row['id']
    row = conn.execute("SELECT id FROM accounting_cash_accounts WHERE school_id = ? AND is_main = 1", (school_id,)).fetchone()
    return row['id'] if row else None

def _payment_service(conn, school_id, p):
    svc = _student_name_to_service(conn, school_id, p['student_name'])
    if svc:
        return svc
    cat = p['payment_type']
    for svc in ['Creche', 'Garderie', 'Prescolaire', 'Primaire']:
        if svc.lower() in cat.lower():
            return svc
    return 'General'

def sync_revenue_entries(conn, school_id):
    synced = set()
    rows = conn.execute("SELECT DISTINCT reference_id FROM accounting_entries WHERE school_id=? AND entry_type='revenue' AND reference_type='payment' AND reference_id IS NOT NULL", (school_id,)).fetchall()
    for r in rows:
        synced.add(r['reference_id'])
    payments = conn.execute("SELECT id, payment_type, amount, description, payment_date, student_name FROM payments WHERE school_id=?", (school_id,)).fetchall()
    for p in payments:
        if p['id'] in synced:
            continue
        service = _payment_service(conn, school_id, p)
        fam_key = _revenue_family_key(p['payment_type'])
        cat = _revenue_category_canonical(p['payment_type'])
        conn.execute("INSERT INTO accounting_entries(school_id, entry_type, category, subcategory, description, amount, service, reference_id, reference_type, entry_date) VALUES (?,'revenue',?,?,?,?,?,?,'payment',?)",
                     (school_id, cat, fam_key, p['description'] or p['student_name'], p['amount'], service, p['id'], p['payment_date']))
        account_id = _get_cash_account_for_service(conn, school_id, service)
        if account_id:
            conn.execute("UPDATE accounting_cash_accounts SET balance = balance + ? WHERE id = ?", (p['amount'], account_id))
    conn.commit()

def _migrate_cash_credit(conn, school_id):
    flag = conn.execute("SELECT value FROM settings WHERE school_id=? AND key='acct_migrated_cash'", (school_id,)).fetchone()
    if flag:
        return
    count = conn.execute("SELECT COUNT(*) FROM accounting_cash_accounts WHERE school_id=?", (school_id,)).fetchone()[0]
    if count <= 1:
        # Nouvelle caisse unique approvisionnable : aucun recalcul necessaire,
        # on marque juste le flag pour eviter tout ecrasement futur.
        conn.execute("INSERT OR REPLACE INTO settings(school_id, key, value) VALUES (?,'acct_migrated_cash','1')", (school_id,))
        conn.commit()
        return
    conn.execute("UPDATE accounting_cash_accounts SET balance = 0 WHERE school_id=?", (school_id,))
    payments = conn.execute("SELECT id, payment_type, amount, description, payment_date, student_name FROM payments WHERE school_id=?", (school_id,)).fetchall()
    for p in payments:
        service = _payment_service(conn, school_id, p)
        conn.execute("UPDATE accounting_entries SET service=? WHERE school_id=? AND entry_type='revenue' AND reference_type='payment' AND reference_id=?", (service, school_id, p['id']))
        account_id = _get_cash_account_for_service(conn, school_id, service)
        if account_id:
            conn.execute("UPDATE accounting_cash_accounts SET balance = balance + ? WHERE id = ?", (p['amount'], account_id))
    expenses = conn.execute("SELECT e.amount, e.service, e.paid_from_account FROM accounting_expenses e WHERE e.school_id=? AND e.status='paid'", (school_id,)).fetchall()
    for e in expenses:
        if e['paid_from_account']:
            conn.execute("UPDATE accounting_cash_accounts SET balance = balance - ? WHERE id = ?", (e['amount'], e['paid_from_account']))
    conn.execute("INSERT OR REPLACE INTO settings(school_id, key, value) VALUES (?,'acct_migrated_cash','1')", (school_id,))
    conn.commit()


# ═══════════════════════════════════════════════
# 1. TABLEAU DE BORD FINANCIER
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting')
@login_required
@permission_required('payments.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    _migrate_cash_credit(conn, school_id)
    sync_revenue_entries(conn, school_id)

    total_revenue = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id=? AND entry_type='revenue'", (school_id,)).fetchone()[0]
    total_expenses = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id=? AND entry_type='expense'", (school_id,)).fetchone()[0]
    pending_expenses = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_expenses WHERE school_id=? AND status NOT IN ('paid','rejected')", (school_id,)).fetchone()[0]
    solde = total_revenue - total_expenses

    month = request.args.get('month', '')
    year = request.args.get('year', '')

    revenue_month = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id=? AND entry_type='revenue' AND substr(entry_date,1,7)=?",
                                  (school_id, time.strftime('%Y-%m'))).fetchone()[0]
    expense_month = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id=? AND entry_type='expense' AND substr(entry_date,1,7)=?",
                                  (school_id, time.strftime('%Y-%m'))).fetchone()[0]

    cash_balance = conn.execute("SELECT COALESCE(SUM(balance), 0) FROM accounting_cash_accounts WHERE school_id=?", (school_id,)).fetchone()[0]
    bank_balance = conn.execute("SELECT COALESCE(SUM(balance), 0) FROM bank_accounts WHERE school_id=? AND is_active=1", (school_id,)).fetchone()[0]
    treasury = cash_balance + bank_balance

    total_students = conn.execute("SELECT COUNT(*) FROM students WHERE school_id=?", (school_id,)).fetchone()[0]
    unpaid_students = conn.execute("SELECT COUNT(*) FROM students s WHERE school_id=? AND full_name NOT IN (SELECT DISTINCT student_name FROM payments WHERE school_id=? AND student_name IS NOT NULL)",
                                    (school_id, school_id)).fetchone()[0]
    recovery_rate = round(((total_students - unpaid_students) / total_students * 100) if total_students > 0 else 0, 1)

    rev_by_cat = conn.execute("SELECT category, COALESCE(SUM(amount), 0) as total FROM accounting_entries WHERE school_id=? AND entry_type='revenue' GROUP BY category ORDER BY total DESC LIMIT 5",
                               (school_id,)).fetchall()

    monthly = conn.execute("""
        SELECT substr(entry_date,1,7) as month,
               SUM(CASE WHEN entry_type='revenue' THEN amount ELSE 0 END) as revenue,
               SUM(CASE WHEN entry_type='expense' THEN amount ELSE 0 END) as expense
        FROM accounting_entries WHERE school_id=?
        GROUP BY month ORDER BY month ASC LIMIT 12
    """, (school_id,)).fetchall()

    recent_entries = conn.execute("SELECT * FROM accounting_entries WHERE school_id=? ORDER BY entry_date DESC, id DESC LIMIT 10", (school_id,)).fetchall()
    accounts = conn.execute("SELECT * FROM accounting_cash_accounts WHERE school_id=? ORDER BY is_main DESC, name", (school_id,)).fetchall()
    bank_accounts = conn.execute("SELECT id, account_name, bank_name, balance FROM bank_accounts WHERE school_id=? AND is_active=1", (school_id,)).fetchall()

    pending_invoices = conn.execute("SELECT COUNT(*) FROM supplier_invoices WHERE school_id=? AND status IN ('impayee','partielle')", (school_id,)).fetchone()[0]

    return render_template('accounting/index.html',
        page_title='Tableau de bord financier', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        total_revenue=total_revenue, total_expenses=total_expenses, solde=solde,
        revenue_month=revenue_month, expense_month=expense_month,
        treasury=treasury, cash_balance=cash_balance, bank_balance=bank_balance,
        recovery_rate=recovery_rate, unpaid_students=unpaid_students,
        pending_expenses=pending_expenses, pending_invoices=pending_invoices,
        rev_by_cat=[dict(r) for r in rev_by_cat],
        monthly=[dict(m) for m in monthly],
        recent_entries=[dict(e) for e in recent_entries],
        accounts=[dict(a) for a in accounts],
        bank_accounts=[dict(a) for a in bank_accounts],
        services=SERVICES,
    )


# ═══════════════════════════════════════════════
# 2. GESTION DES REVENUS
#    REVENUS ÉCOLE | REVENUS PÉRISCOLAIRE
# ═══════════════════════════════════════════════

def _revenue_families_totals(conn, school_id, date_from=None, date_to=None):
    """Regroupe les revenus par famille puis par catégorie (montants réels)."""
    q = "SELECT category, subcategory, COALESCE(SUM(amount), 0) AS total FROM accounting_entries WHERE school_id=? AND entry_type='revenue'"
    params = [school_id]
    if date_from:
        q += " AND substr(entry_date,1,10) >= ?"
        params.append(date_from)
    if date_to:
        q += " AND substr(entry_date,1,10) <= ?"
        params.append(date_to)
    q += " GROUP BY category, subcategory"
    rows = conn.execute(q, params).fetchall()
    families = {}
    categories_map = {}
    for r in rows:
        fam_key = _entry_family({'category': r['category'], 'subcategory': r['subcategory'] or ''})
        cat = r['category'] or 'Autre'
        if fam_key == _revenue_family_key(cat):
            cat = _revenue_category_canonical(cat)
        families[fam_key] = families.get(fam_key, 0) + r['total']
        key = (fam_key, cat)
        categories_map[key] = categories_map.get(key, 0) + r['total']
    return families, categories_map

def _enrich_entries(entries):
    for e in entries:
        e['family'] = _entry_family(e)
        e['family_label'] = _family_label(e['family'])
        e['category_label'] = _revenue_category_canonical(e.get('category') or '')
    return entries

@accounting_bp.route('/accounting/revenues')
@login_required
@permission_required('payments.view')
def revenues():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    sync_revenue_entries(conn, school_id)

    period = request.args.get('period', 'all')
    year = request.args.get('year', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    query = "SELECT * FROM accounting_entries WHERE school_id=? AND entry_type='revenue'"
    params = [school_id]
    if period == 'month':
        query += " AND substr(entry_date,1,7)=?"
        params.append(time.strftime('%Y-%m'))
    elif period == 'year':
        query += " AND substr(entry_date,1,4)=?"
        params.append(time.strftime('%Y'))
    if year:
        query += " AND substr(entry_date,1,4)=?"
        params.append(year)
    if date_from:
        query += " AND substr(entry_date,1,10) >= ?"
        params.append(date_from)
    if date_to:
        query += " AND substr(entry_date,1,10) <= ?"
        params.append(date_to)
    query += " ORDER BY entry_date DESC, id DESC"
    entries = _enrich_entries([dict(e) for e in conn.execute(query, params).fetchall()])

    years = [r[0] for r in conn.execute("SELECT DISTINCT substr(entry_date,1,4) AS y FROM accounting_entries WHERE school_id=? AND entry_type='revenue' AND entry_date IS NOT NULL AND entry_date != '' ORDER BY y DESC", (school_id,)).fetchall()]

    total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id=? AND entry_type='revenue'", (school_id,)).fetchone()[0]
    month_total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id=? AND entry_type='revenue' AND substr(entry_date,1,7)=?",
                                (school_id, time.strftime('%Y-%m'))).fetchone()[0]

    families, categories_map = _revenue_families_totals(conn, school_id)
    family_totals = []
    for f in REVENUE_FAMILIES:
        fam_key = f['key']
        fam_data = {'key': fam_key, 'label': f['label'], 'short': f['short'], 'icon': f['icon'],
                    'total': families.get(fam_key, 0), 'categories': []}
        for full_cat in f['categories']:
            fam_data['categories'].append({'name': full_cat, 'total': categories_map.get((fam_key, full_cat), 0)})
        extra = sorted({c for (fk, c) in categories_map if fk == fam_key and c not in f['categories']})
        for c in extra:
            fam_data['categories'].append({'name': c, 'total': categories_map.get((fam_key, c), 0)})
        fam_data['categories'].sort(key=lambda x: -x['total'])
        family_totals.append(fam_data)

    total_ecole = families.get('ecole', 0)
    total_periscolaire = families.get('periscolaire', 0)

    payments = conn.execute("SELECT * FROM payments WHERE school_id=? ORDER BY payment_date DESC", (school_id,)).fetchall()

    return render_template('accounting/revenues.html',
        page_title='Revenus', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        entries=entries,
        payments=[dict(p) for p in payments],
        total=total, month_total=month_total, period=period, year=year,
        date_from=date_from, date_to=date_to, years=years,
        categories=INCOME_CATEGORIES, services=SERVICES,
        revenue_families=REVENUE_FAMILIES, family_totals=family_totals,
        total_ecole=total_ecole, total_periscolaire=total_periscolaire,
    )

@accounting_bp.route('/accounting/revenues/<family>')
@login_required
@permission_required('payments.view')
def revenues_family(family):
    fam = next((f for f in REVENUE_FAMILIES if f['key'] == family), None)
    if not fam:
        flash('Famille de revenus introuvable.', 'error')
        return redirect(url_for('accounting.revenues'))
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    sync_revenue_entries(conn, school_id)

    period = request.args.get('period', 'all')
    year = request.args.get('year', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    category = request.args.get('category', '')

    families, categories_map = _revenue_families_totals(conn, school_id)
    fam_total = families.get(family, 0)

    fam_cats = []
    for cat in fam['categories']:
        fam_cats.append({'name': cat, 'total': categories_map.get((family, cat), 0)})
    extra = sorted({c for (fk, c) in categories_map if fk == family and c not in fam['categories']})
    for c in extra:
        fam_cats.append({'name': c, 'total': categories_map.get((family, c), 0)})

    query = "SELECT * FROM accounting_entries WHERE school_id=? AND entry_type='revenue'"
    params = [school_id]
    if period == 'month':
        query += " AND substr(entry_date,1,7)=?"
        params.append(time.strftime('%Y-%m'))
    elif period == 'year':
        query += " AND substr(entry_date,1,4)=?"
        params.append(time.strftime('%Y'))
    if year:
        query += " AND substr(entry_date,1,4)=?"
        params.append(year)
    if date_from:
        query += " AND substr(entry_date,1,10) >= ?"
        params.append(date_from)
    if date_to:
        query += " AND substr(entry_date,1,10) <= ?"
        params.append(date_to)
    query += " ORDER BY entry_date DESC, id DESC"
    entries = _enrich_entries([dict(e) for e in conn.execute(query, params).fetchall()])
    entries = [e for e in entries if e['family'] == family]
    if category:
        wanted = _norm_rev_category(category)
        entries = [e for e in entries if _norm_rev_category(e.get('category') or '') == wanted]

    years = [r[0] for r in conn.execute("SELECT DISTINCT substr(entry_date,1,4) AS y FROM accounting_entries WHERE school_id=? AND entry_type='revenue' AND entry_date IS NOT NULL AND entry_date != '' ORDER BY y DESC", (school_id,)).fetchall()]
    month_total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id=? AND entry_type='revenue' AND substr(entry_date,1,7)=?",
                                (school_id, time.strftime('%Y-%m'))).fetchone()[0]

    return render_template('accounting/revenues_family.html',
        page_title=fam['label'], user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        family=fam, entries=entries,
        fam_total=fam_total, fam_cats=fam_cats,
        period=period, year=year, date_from=date_from, date_to=date_to,
        years=years, category=category, month_total=month_total,
    )

@accounting_bp.route('/accounting/revenues/add', methods=['GET','POST'])
@login_required
@permission_required('payments.manage')
def add_revenue():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        category = request.form.get('category', '').strip()
        amount = request.form.get('amount', '0').strip()
        description = request.form.get('description', '').strip()
        entry_date = request.form.get('entry_date', '').strip()
        service = request.form.get('service', 'General').strip()
        family = request.form.get('family', '').strip()
        if family not in ('ecole', 'periscolaire'):
            family = _revenue_family_key(category)

        if not category or not amount:
            flash('Catégorie et montant sont obligatoires.', 'error')
            return redirect(url_for('accounting.add_revenue'))

        amount = int(amount)
        if amount <= 0:
            flash('Le montant doit être supérieur à 0.', 'error')
            return redirect(url_for('accounting.add_revenue'))

        if not entry_date:
            entry_date = time.strftime('%Y-%m-%d')

        conn.execute("INSERT INTO accounting_entries(school_id, entry_type, category, subcategory, description, amount, service, entry_date, created_by) VALUES (?,'revenue',?,?,?,?,?,?,?)",
                     (school_id, category, family, description, amount, service, entry_date, user['full_name']))
        account_id = _get_cash_account_for_service(conn, school_id, service)
        if account_id:
            conn.execute("UPDATE accounting_cash_accounts SET balance = balance + ? WHERE id = ?", (amount, account_id))
        conn.commit()
        flash('Revenu enregistré avec succès.', 'success')
        return redirect(url_for('accounting.revenues_family', family=family))

    preselect_family = request.args.get('family', '')
    if preselect_family not in ('ecole', 'periscolaire'):
        preselect_family = ''
    return render_template('accounting/revenue_form.html',
        page_title='Ajouter un revenu', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        categories=INCOME_CATEGORIES, services=SERVICES,
        revenue_families=REVENUE_FAMILIES, preselect_family=preselect_family,
    )

@accounting_bp.route('/accounting/revenues/<int:id>/delete', methods=['POST'])
@login_required
@permission_required('payments.manage')
def delete_revenue(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    entry = conn.execute("SELECT * FROM accounting_entries WHERE id=? AND school_id=? AND entry_type='revenue' AND reference_type IS NULL", (id, school_id)).fetchone()
    if not entry:
        flash('Revenu introuvable ou ne peut pas être supprimé.', 'error')
        return redirect(url_for('accounting.revenues'))
    family = _entry_family(dict(entry))
    conn.execute("DELETE FROM accounting_entries WHERE id=?", (id,))
    conn.commit()
    flash('Revenu supprimé.', 'success')
    return redirect(url_for('accounting.revenues_family', family=family) if family in ('ecole', 'periscolaire') else url_for('accounting.revenues'))


# ═══════════════════════════════════════════════
# 3. GESTION DES DEPENSES
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting/expenses')
@login_required
@permission_required('accounting.view')
def expenses():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    sync_revenue_entries(conn, school_id)

    status = request.args.get('status', '')
    period = request.args.get('period', 'all')
    year = request.args.get('year', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    query = "SELECT * FROM accounting_expenses WHERE school_id=?"
    params = [school_id]
    if status:
        query += " AND status=?"
        params.append(status)
    if period == 'month':
        query += " AND substr(created_at,1,7)=?"
        params.append(time.strftime('%Y-%m'))
    elif period == 'year':
        query += " AND substr(created_at,1,4)=?"
        params.append(time.strftime('%Y'))
    if year:
        query += " AND substr(created_at,1,4)=?"
        params.append(year)
    if date_from:
        query += " AND substr(created_at,1,10) >= ?"
        params.append(date_from)
    if date_to:
        query += " AND substr(created_at,1,10) <= ?"
        params.append(date_to)
    query += " ORDER BY created_at DESC, id DESC"
    items = _enrich_expenses([dict(e) for e in conn.execute(query, params).fetchall()])

    years = [r[0] for r in conn.execute("SELECT DISTINCT substr(created_at,1,4) AS y FROM accounting_expenses WHERE school_id=? AND created_at IS NOT NULL AND created_at != '' ORDER BY y DESC", (school_id,)).fetchall()]

    total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_expenses WHERE school_id=?", (school_id,)).fetchone()[0]
    pending_total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_expenses WHERE school_id=? AND status='pending'", (school_id,)).fetchone()[0]

    families, categories_map = _expense_families_totals(conn, school_id)
    family_totals = []
    for f in EXPENSE_FAMILIES:
        fam_key = f['key']
        fam_data = {'key': fam_key, 'label': f['label'], 'short': f['short'], 'icon': f['icon'],
                    'total': families.get(fam_key, 0), 'categories': []}
        for full_cat in f['categories']:
            fam_data['categories'].append({'name': full_cat, 'total': categories_map.get((fam_key, full_cat), 0)})
        extra = sorted({c for (fk, c) in categories_map if fk == fam_key and c not in f['categories']})
        for c in extra:
            fam_data['categories'].append({'name': c, 'total': categories_map.get((fam_key, c), 0)})
        fam_data['categories'].sort(key=lambda x: -x['total'])
        family_totals.append(fam_data)

    accounts = conn.execute("SELECT id, name, balance FROM accounting_cash_accounts WHERE school_id=? ORDER BY is_main DESC, name", (school_id,)).fetchall()
    bank_accounts = conn.execute("SELECT id, account_name, bank_name, balance FROM bank_accounts WHERE school_id=? AND is_active=1", (school_id,)).fetchall()

    return render_template('accounting/expenses.html',
        page_title='Depenses', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        expenses=items,
        cash_accounts=[dict(a) for a in accounts],
        bank_accounts=[dict(a) for a in bank_accounts],
        categories=EXPENSE_CATEGORIES, services=SERVICES,
        expense_families=EXPENSE_FAMILIES, family_totals=family_totals,
        total=total, pending_total=pending_total,
        status_filter=status, period=period, year=year, date_from=date_from, date_to=date_to, years=years,
    )

@accounting_bp.route('/accounting/expenses/<family>')
@login_required
@permission_required('accounting.view')
def expenses_family(family):
    fam = next((f for f in EXPENSE_FAMILIES if f['key'] == family), None)
    if not fam:
        flash('Famille de dépenses introuvable.', 'error')
        return redirect(url_for('accounting.expenses'))
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    sync_revenue_entries(conn, school_id)

    status = request.args.get('status', '')
    period = request.args.get('period', 'all')
    year = request.args.get('year', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    category = request.args.get('category', '')

    query = "SELECT * FROM accounting_expenses WHERE school_id=?"
    params = [school_id]
    if status:
        query += " AND status=?"
        params.append(status)
    if period == 'month':
        query += " AND substr(created_at,1,7)=?"
        params.append(time.strftime('%Y-%m'))
    elif period == 'year':
        query += " AND substr(created_at,1,4)=?"
        params.append(time.strftime('%Y'))
    if year:
        query += " AND substr(created_at,1,4)=?"
        params.append(year)
    if date_from:
        query += " AND substr(created_at,1,10) >= ?"
        params.append(date_from)
    if date_to:
        query += " AND substr(created_at,1,10) <= ?"
        params.append(date_to)
    query += " ORDER BY created_at DESC, id DESC"
    items = _enrich_expenses([dict(e) for e in conn.execute(query, params).fetchall()])
    items = [e for e in items if e['family'] == family]
    if category:
        wanted = _norm_rev_category(category)
        items = [e for e in items if _norm_rev_category(e.get('category') or '') == wanted]

    years = [r[0] for r in conn.execute("SELECT DISTINCT substr(created_at,1,4) AS y FROM accounting_expenses WHERE school_id=? AND created_at IS NOT NULL AND created_at != '' ORDER BY y DESC", (school_id,)).fetchall()]

    families, categories_map = _expense_families_totals(conn, school_id)
    fam_total = families.get(family, 0)

    fam_cats = []
    for cat in fam['categories']:
        fam_cats.append({'name': cat, 'total': categories_map.get((family, cat), 0)})
    extra = sorted({c for (fk, c) in categories_map if fk == family and c not in fam['categories']})
    for c in extra:
        fam_cats.append({'name': c, 'total': categories_map.get((family, c), 0)})

    month_total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_expenses WHERE school_id=? AND substr(created_at,1,7)=?", (school_id, time.strftime('%Y-%m'))).fetchone()[0]
    pending_total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_expenses WHERE school_id=? AND status='pending'", (school_id,)).fetchone()[0]

    accounts = conn.execute("SELECT id, name, balance FROM accounting_cash_accounts WHERE school_id=? ORDER BY is_main DESC, name", (school_id,)).fetchall()
    bank_accounts = conn.execute("SELECT id, account_name, bank_name, balance FROM bank_accounts WHERE school_id=? AND is_active=1", (school_id,)).fetchall()

    return render_template('accounting/expenses_family.html',
        page_title=fam['label'], user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        expenses=items, family=fam, fam_total=fam_total, fam_cats=fam_cats,
        month_total=month_total, pending_total=pending_total,
        cash_accounts=[dict(a) for a in accounts],
        bank_accounts=[dict(a) for a in bank_accounts],
        status_filter=status, period=period, year=year, date_from=date_from, date_to=date_to,
        years=years, category=category,
    )

@accounting_bp.route('/accounting/expenses/add', methods=['GET','POST'])
@login_required
@permission_required('accounting.manage')
def add_expense():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        description = request.form.get('description', '').strip()
        amount = request.form.get('amount', '0').strip()
        category = request.form.get('category', '').strip()
        service = request.form.get('service', 'General').strip()
        notes = request.form.get('notes', '').strip()

        if not description or not amount or not category:
            flash('Description, montant et catégorie sont obligatoires.', 'error')
            return redirect(url_for('accounting.add_expense'))

        amount = int(amount)
        if amount <= 0:
            flash('Le montant doit être supérieur à 0.', 'error')
            return redirect(url_for('accounting.add_expense'))

        count = conn.execute("SELECT COUNT(*) FROM accounting_expenses WHERE school_id=?", (school_id,)).fetchone()[0]
        reference = f"DEP-{school_id:04d}-{count + 1:05d}"

        justification_file = None
        file = request.files.get('justification')
        if file and file.filename:
            from app.helpers import validate_upload_file
            ok, err = validate_upload_file(file)
            if not ok:
                flash(err, 'error')
                return redirect(url_for('accounting.add_expense'))
            ext = os.path.splitext(file.filename)[1].lower()
            upload_dir = config.UPLOADS_DIR / 'accounting'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"expense_{school_id}_{int(time.time())}{ext}")
            file.save(os.path.join(upload_dir, filename))
            justification_file = '/static/uploads/accounting/' + filename

        status = request.form.get('status', 'draft')
        if status not in ('draft', 'pending'):
            status = 'draft'

        family = _expense_family_key(category)

        conn.execute(
            "INSERT INTO accounting_expenses(school_id, reference, description, amount, category, family, subcategory, service, status, justification_file, requested_by, requested_by_id, notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (school_id, reference, description, amount, category, family, request.form.get('subcategory',''), service, status, justification_file, user['full_name'], user['id'], notes or None),
        )
        conn.commit()
        flash('Dépense ajoutée avec succès.', 'success')
        return redirect(url_for('accounting.expenses_family', family=family))

    return render_template('accounting/expense_form.html',
        page_title='Ajouter une depense', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        expense=None, categories=EXPENSE_CATEGORIES, services=SERVICES,
        expense_families=EXPENSE_FAMILIES, preselect_family=request.args.get('family', ''),
    )

@accounting_bp.route('/accounting/expenses/<int:id>/edit', methods=['GET','POST'])
@login_required
@permission_required('accounting.manage')
def edit_expense(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    expense = conn.execute("SELECT * FROM accounting_expenses WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not expense:
        flash('Dépense introuvable.', 'error')
        return redirect(url_for('accounting.expenses'))
    if expense['status'] not in ('draft', 'rejected'):
        flash('Seules les dépenses en brouillon ou rejetées peuvent être modifiées.', 'error')
        return redirect(url_for('accounting.expenses'))

    if request.method == 'POST':
        description = request.form.get('description', '').strip()
        amount = request.form.get('amount', '0').strip()
        category = request.form.get('category', '').strip()
        service = request.form.get('service', 'General').strip()
        notes = request.form.get('notes', '').strip()

        if not description or not amount or not category:
            flash('Description, montant et catégorie sont obligatoires.', 'error')
            return redirect(url_for('accounting.edit_expense', id=id))

        amount = int(amount)
        if amount <= 0:
            flash('Le montant doit être supérieur à 0.', 'error')
            return redirect(url_for('accounting.edit_expense', id=id))

        justification_file = expense['justification_file']
        file = request.files.get('justification')
        if file and file.filename:
            from app.helpers import validate_upload_file
            ok, err = validate_upload_file(file)
            if not ok:
                flash(err, 'error')
                return redirect(url_for('accounting.edit_expense', id=id))
            ext = os.path.splitext(file.filename)[1].lower()
            upload_dir = config.UPLOADS_DIR / 'accounting'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"expense_{school_id}_{int(time.time())}{ext}")
            file.save(os.path.join(upload_dir, filename))
            justification_file = '/static/uploads/accounting/' + filename

        family = _expense_family_key(category)

        conn.execute(
            "UPDATE accounting_expenses SET description=?, amount=?, category=?, family=?, subcategory=?, service=?, justification_file=?, notes=? WHERE id=? AND school_id=?",
            (description, amount, category, family, request.form.get('subcategory',''), service, justification_file, notes or None, id, school_id),
        )
        conn.commit()
        flash('Dépense modifiée avec succès.', 'success')
        return redirect(url_for('accounting.expenses_family', family=family))

    fam_default = request.args.get('family', '') or (_expense_family_key(expense['category']))
    return render_template('accounting/expense_form.html',
        page_title='Modifier une depense', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        expense=dict(expense), categories=EXPENSE_CATEGORIES, services=SERVICES,
        expense_families=EXPENSE_FAMILIES, preselect_family=fam_default,
    )


# ═══════════════════════════════════════════════
# 4. FACTURES FOURNISSEURS
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting/supplier-invoices')
@login_required
@permission_required('accounting.view')
def supplier_invoices():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("SELECT * FROM supplier_invoices WHERE school_id=? ORDER BY invoice_date DESC", (school_id,)).fetchall()
    return render_template('accounting/supplier_invoices.html',
        page_title='Factures fournisseurs', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        invoices=[dict(i) for i in items],
    )

@accounting_bp.route('/accounting/supplier-invoices/add', methods=['GET','POST'])
@login_required
@permission_required('accounting.manage')
def add_supplier_invoice():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        fournisseur = request.form.get('fournisseur', '').strip()
        invoice_date = request.form.get('invoice_date', '').strip()
        due_date = request.form.get('due_date', '').strip()
        amount_ht = float(request.form.get('amount_ht', '0'))
        tva = float(request.form.get('tva', '0'))
        category = request.form.get('category', '').strip()
        description = request.form.get('description', '').strip()
        notes = request.form.get('notes', '').strip()

        if not fournisseur or not invoice_date:
            flash('Fournisseur et date sont obligatoires.', 'error')
            return redirect(url_for('accounting.add_supplier_invoice'))

        amount_ttc = amount_ht + tva
        count = conn.execute("SELECT COUNT(*) FROM supplier_invoices WHERE school_id=?", (school_id,)).fetchone()[0]
        reference = f"FA-{school_id:04d}-{count + 1:05d}"

        file_attachment = None
        file = request.files.get('attachment')
        if file and file.filename:
            from app.helpers import validate_upload_file
            ok, err = validate_upload_file(file)
            if not ok:
                flash(err, 'error')
                return redirect(url_for('accounting.add_supplier_invoice'))
            ext = os.path.splitext(file.filename)[1].lower()
            upload_dir = config.UPLOADS_DIR / 'accounting'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"invoice_{school_id}_{int(time.time())}{ext}")
            file.save(os.path.join(upload_dir, filename))
            file_attachment = '/static/uploads/accounting/' + filename

        conn.execute(
            "INSERT INTO supplier_invoices(school_id, reference, fournisseur, invoice_date, due_date, amount_ht, tva, amount_ttc, category, description, notes, file_attachment, created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (school_id, reference, fournisseur, invoice_date, due_date or None, amount_ht, tva, amount_ttc, category or None, description or None, notes or None, file_attachment, user['full_name']),
        )
        conn.commit()
        flash('Facture fournisseur ajoutée.', 'success')
        return redirect(url_for('accounting.supplier_invoices'))

    return render_template('accounting/supplier_invoice_form.html',
        page_title='Nouvelle facture fournisseur', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
    )

@accounting_bp.route('/accounting/supplier-invoices/<int:id>/download-attachment')
@login_required
@permission_required('accounting.view')
def download_invoice_attachment(id):
    user = session['user']
    conn = get_db()
    inv = conn.execute("SELECT * FROM supplier_invoices WHERE id=? AND school_id=?", (id, user['school_id'])).fetchone()
    if not inv or not inv['file_attachment']:
        flash('Facture introuvable.', 'error')
        return redirect(url_for('accounting.supplier_invoices'))
    rel = inv['file_attachment'].replace('/static/uploads/', '')
    directory = config.UPLOADS_DIR / os.path.dirname(rel)
    filename = os.path.basename(rel)
    return send_from_directory(directory, filename, as_attachment=True, download_name=filename)

@accounting_bp.route('/accounting/supplier-invoices/<int:id>/pay', methods=['POST'])
@login_required
@permission_required('accounting.manage')
def pay_supplier_invoice(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    inv = conn.execute("SELECT * FROM supplier_invoices WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not inv or inv['status'] in ('payee', 'annulee'):
        flash('Facture introuvable ou déjà payée.', 'error')
        return redirect(url_for('accounting.supplier_invoices'))

    amount = float(request.form.get('amount', inv['amount_ttc']))
    new_paid = inv['amount_paid'] + amount
    if new_paid >= inv['amount_ttc']:
        new_status = 'payee'
    elif new_paid > 0:
        new_status = 'partielle'
    else:
        new_status = inv['status']

    conn.execute("UPDATE supplier_invoices SET amount_paid=?, status=? WHERE id=?", (new_paid, new_status, id))
    conn.execute("INSERT INTO accounting_entries(school_id, entry_type, category, description, amount, service, reference_id, reference_type, entry_date, created_by) VALUES (?,'expense',?,?,?,?,'General',?,'supplier_invoice',?,?)",
                 (school_id, 'Achats', f"Paiement facture {inv['reference']} - {inv['fournisseur']}", amount, id, time.strftime('%Y-%m-%d'), user['full_name']))
    conn.commit()
    flash('Paiement enregistré.', 'success')
    return redirect(url_for('accounting.supplier_invoices'))

@accounting_bp.route('/accounting/supplier-invoices/<int:id>/delete', methods=['POST'])
@login_required
@permission_required('accounting.manage')
def delete_supplier_invoice(id):
    conn = get_db()
    conn.execute("DELETE FROM supplier_invoices WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    conn.commit()
    flash('Facture supprimée.', 'success')
    return redirect(url_for('accounting.supplier_invoices'))


# ═══════════════════════════════════════════════
# 5. GESTION DE CAISSE
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting/cash')
@login_required
@permission_required('accounting.view')
def cash():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    _migrate_cash_credit(conn, school_id)
    sync_revenue_entries(conn, school_id)
    account = conn.execute("SELECT * FROM accounting_cash_accounts WHERE school_id=? ORDER BY is_main DESC, id LIMIT 1", (school_id,)).fetchone()
    main_balance = account['balance'] if account else 0

    deposits = conn.execute("SELECT * FROM accounting_cash_deposits WHERE school_id=? ORDER BY created_at DESC, id DESC LIMIT 50", (school_id,)).fetchall()
    bank_accounts = conn.execute("SELECT id, account_name, bank_name, balance FROM bank_accounts WHERE school_id=? AND is_active=1", (school_id,)).fetchall()

    cash_entries = conn.execute(
        "SELECT * FROM accounting_entries WHERE school_id=? AND entry_type IN ('revenue','expense') ORDER BY entry_date DESC, id DESC LIMIT 50",
        (school_id,),
    ).fetchall()

    return render_template('accounting/cash.html',
        page_title='Gestion de caisse', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        account=dict(account) if account else None,
        deposits=[dict(d) for d in deposits],
        bank_accounts=[dict(b) for b in bank_accounts],
        main_balance=main_balance,
        cash_entries=[dict(e) for e in cash_entries],
    )

@accounting_bp.route('/accounting/cash/provision', methods=['POST'])
@login_required
@permission_required('accounting.manage')
def provision_cash():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    amount_str = request.form.get('amount', '0').strip()
    source = request.form.get('source', 'cash')
    bank_account_id = request.form.get('bank_account_id', '').strip()
    description = request.form.get('description', '').strip()

    if not amount_str:
        flash('Le montant est obligatoire.', 'error')
        return redirect(url_for('accounting.cash'))
    try:
        amount = int(amount_str)
    except ValueError:
        flash('Le montant doit être un nombre.', 'error')
        return redirect(url_for('accounting.cash'))
    if amount <= 0:
        flash('Le montant doit être supérieur à 0.', 'error')
        return redirect(url_for('accounting.cash'))

    if source == 'bank':
        if not bank_account_id:
            flash('Sélectionnez le compte bancaire source.', 'error')
            return redirect(url_for('accounting.cash'))
        bank = conn.execute("SELECT * FROM bank_accounts WHERE id=? AND school_id=?", (bank_account_id, school_id)).fetchone()
        if not bank:
            flash('Compte bancaire introuvable.', 'error')
            return redirect(url_for('accounting.cash'))
        if bank['balance'] < amount:
            flash(f"Solde insuffisant sur {bank['account_name']}. Solde: {bank['balance']} FCFA.", 'error')
            return redirect(url_for('accounting.cash'))
        conn.execute("UPDATE bank_accounts SET balance = balance - ? WHERE id = ?", (amount, bank_account_id))
    elif source != 'cash':
        source = 'cash'

    account = conn.execute("SELECT * FROM accounting_cash_accounts WHERE school_id=? ORDER BY is_main DESC, id LIMIT 1", (school_id,)).fetchone()
    if account:
        conn.execute("UPDATE accounting_cash_accounts SET balance = balance + ? WHERE id = ?", (amount, account['id']))
    else:
        conn.execute("INSERT INTO accounting_cash_accounts(school_id, name, service, balance, is_main, description) VALUES (?, 'Caisse principale', 'General', ?, 1, 'Caisse principale unique')",
                     (school_id, amount))
        account_id = conn.lastrowid
        conn.execute("INSERT INTO accounting_cash_deposits(school_id, amount, source, bank_account_id, description, created_by) VALUES (?,?,?,?,?,?)",
                     (school_id, amount, source, bank_account_id or None, description or None, user['full_name']))
        conn.commit()
        flash(f'Caisse principale créée et approvisionnée de {amount} FCFA.', 'success')
        return redirect(url_for('accounting.cash'))

    conn.execute("INSERT INTO accounting_cash_deposits(school_id, amount, source, bank_account_id, description, created_by) VALUES (?,?,?,?,?,?)",
                 (school_id, amount, source, bank_account_id or None, description or None, user['full_name']))
    conn.commit()
    flash(f'Caisse approvisionnée de {amount} FCFA.', 'success')
    return redirect(url_for('accounting.cash'))




# ═══════════════════════════════════════════════
# 6. GESTION BANCAIRE
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting/bank')
@login_required
@permission_required('accounting.view')
def bank():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    accounts = conn.execute("SELECT * FROM bank_accounts WHERE school_id=? ORDER BY is_active DESC, account_name", (school_id,)).fetchall()

    account_id = request.args.get('account_id', '')
    if account_id:
        transactions = conn.execute(
            "SELECT * FROM bank_transactions WHERE school_id=? AND bank_account_id=? ORDER BY transaction_date DESC, id DESC LIMIT 100",
            (school_id, account_id),
        ).fetchall()
    else:
        transactions = conn.execute(
            "SELECT * FROM bank_transactions WHERE school_id=? ORDER BY transaction_date DESC, id DESC LIMIT 100",
            (school_id,),
        ).fetchall()

    total_balance = conn.execute("SELECT COALESCE(SUM(balance), 0) FROM bank_accounts WHERE school_id=? AND is_active=1", (school_id,)).fetchone()[0]

    reconciliations = conn.execute(
        "SELECT r.*, b.account_name as bank_name FROM bank_reconciliation r LEFT JOIN bank_accounts b ON r.bank_account_id=b.id WHERE r.school_id=? ORDER BY r.created_at DESC LIMIT 10",
        (school_id,),
    ).fetchall()

    return render_template('accounting/bank.html',
        page_title='Gestion bancaire', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        accounts=[dict(a) for a in accounts],
        transactions=[dict(t) for t in transactions],
        total_balance=total_balance,
        reconciliations=[dict(r) for r in reconciliations],
        selected_account=account_id,
    )

@accounting_bp.route('/accounting/bank/account/add', methods=['GET','POST'])
@login_required
@permission_required('accounting.manage')
def add_bank_account():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        account_name = request.form.get('account_name', '').strip()
        bank_name = request.form.get('bank_name', '').strip()
        account_number = request.form.get('account_number', '').strip()
        account_type = request.form.get('account_type', 'courant').strip()
        opening_balance = float(request.form.get('opening_balance', '0'))
        iban = request.form.get('iban', '').strip()
        swift = request.form.get('swift', '').strip()
        notes = request.form.get('notes', '').strip()

        if not account_name or not bank_name:
            flash('Nom du compte et banque sont obligatoires.', 'error')
            return redirect(url_for('accounting.add_bank_account'))

        conn.execute(
            "INSERT INTO bank_accounts(school_id, account_name, bank_name, account_number, account_type, opening_balance, balance, iban, swift, notes) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (school_id, account_name, bank_name, account_number or None, account_type, opening_balance, opening_balance, iban or None, swift or None, notes or None),
        )
        conn.commit()
        flash('Compte bancaire ajouté.', 'success')
        return redirect(url_for('accounting.bank'))

    return render_template('accounting/bank_account_form.html',
        page_title='Nouveau compte bancaire', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
    )

@accounting_bp.route('/accounting/bank/account/<int:id>/edit', methods=['GET','POST'])
@login_required
@permission_required('accounting.manage')
def edit_bank_account(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    acc = conn.execute("SELECT * FROM bank_accounts WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not acc:
        flash('Compte introuvable.', 'error')
        return redirect(url_for('accounting.bank'))

    if request.method == 'POST':
        conn.execute(
            "UPDATE bank_accounts SET account_name=?, bank_name=?, account_number=?, account_type=?, iban=?, swift=?, notes=?, is_active=? WHERE id=?",
            (request.form.get('account_name','').strip(), request.form.get('bank_name','').strip(), request.form.get('account_number','').strip() or None,
             request.form.get('account_type','courant').strip(), request.form.get('iban','').strip() or None, request.form.get('swift','').strip() or None,
             request.form.get('notes','').strip() or None, 1 if request.form.get('is_active') else 0, id),
        )
        conn.commit()
        flash('Compte bancaire mis à jour.', 'success')
        return redirect(url_for('accounting.bank'))

    return render_template('accounting/bank_account_form.html',
        page_title='Modifier compte bancaire', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        account=dict(acc),
    )

@accounting_bp.route('/accounting/bank/transaction/add', methods=['GET','POST'])
@login_required
@permission_required('accounting.manage')
def add_bank_transaction():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        bank_account_id = request.form.get('bank_account_id', '').strip()
        transaction_type = request.form.get('transaction_type', '').strip()
        amount = float(request.form.get('amount', '0'))
        description = request.form.get('description', '').strip()
        transaction_date = request.form.get('transaction_date', '').strip()
        beneficiaire = request.form.get('beneficiaire', '').strip()
        categorie = request.form.get('categorie', '').strip()

        if not bank_account_id or not transaction_type or not amount or not transaction_date:
            flash('Compte, type, montant et date sont obligatoires.', 'error')
            return redirect(url_for('accounting.add_bank_transaction'))

        count = conn.execute("SELECT COUNT(*) FROM bank_transactions WHERE school_id=?", (school_id,)).fetchone()[0]
        reference = f"BNK-{school_id:04d}-{count + 1:05d}"

        account = conn.execute("SELECT * FROM bank_accounts WHERE id=? AND school_id=?", (bank_account_id, school_id)).fetchone()
        if not account:
            flash('Compte bancaire introuvable.', 'error')
            return redirect(url_for('accounting.add_bank_transaction'))

        balance_change = amount if transaction_type in ('depot', 'virement_recu', 'interet', 'cheque_recu') else -amount
        new_balance = account['balance'] + balance_change
        if new_balance < 0:
            flash('Solde insuffisant pour cette opération.', 'error')
            return redirect(url_for('accounting.add_bank_transaction'))

        pieces_jointes = None
        file = request.files.get('attachment')
        if file and file.filename:
            ext = os.path.splitext(file.filename)[1].lower()
            upload_dir = config.UPLOADS_DIR / 'accounting'
            os.makedirs(upload_dir, exist_ok=True)
            filename = secure_filename(f"bank_{school_id}_{int(time.time())}{ext}")
            file.save(os.path.join(upload_dir, filename))
            pieces_jointes = '/static/uploads/accounting/' + filename

        conn.execute("UPDATE bank_accounts SET balance = ? WHERE id = ?", (new_balance, bank_account_id))
        conn.execute(
            "INSERT INTO bank_transactions(school_id, bank_account_id, transaction_type, reference, amount, balance_after, description, transaction_date, beneficiaire, categorie, pieces_jointes) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (school_id, bank_account_id, transaction_type, reference, amount, new_balance, description or None, transaction_date, beneficiaire or None, categorie or None, pieces_jointes),
        )

        if transaction_type in ('depot', 'virement_recu'):
            conn.execute("INSERT INTO accounting_entries(school_id, entry_type, category, description, amount, service, entry_date, created_by) VALUES (?,'revenue',?,?,?,'General',?,?)",
                         (school_id, 'Depot bancaire', description or f"Depot #{reference}", amount, transaction_date, user['full_name']))
        elif transaction_type in ('retrait', 'virement_emis', 'frais', 'cheque_emis'):
            conn.execute("INSERT INTO accounting_entries(school_id, entry_type, category, description, amount, service, entry_date, created_by) VALUES (?,'expense',?,?,?,'General',?,?)",
                         (school_id, 'Frais bancaires' if transaction_type == 'frais' else 'Retrait bancaire', description or f"Retrait #{reference}", amount, transaction_date, user['full_name']))

        conn.commit()
        flash('Transaction bancaire enregistrée.', 'success')
        return redirect(url_for('accounting.bank'))

    accounts = conn.execute("SELECT id, account_name, bank_name, balance FROM bank_accounts WHERE school_id=? AND is_active=1", (school_id,)).fetchall()
    return render_template('accounting/bank_transaction_form.html',
        page_title='Nouvelle opération bancaire', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        accounts=[dict(a) for a in accounts],
    )


# ═══════════════════════════════════════════════
# 7. BUDGET
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting/budget')
@login_required
@permission_required('accounting.view')
def budget():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    budgets = conn.execute("SELECT * FROM budgets WHERE school_id=? ORDER BY annee DESC, departement", (school_id,)).fetchall()
    years = conn.execute("SELECT DISTINCT annee FROM budgets WHERE school_id=? ORDER BY annee DESC", (school_id,)).fetchall()

    year = request.args.get('year', time.strftime('%Y'))
    month = request.args.get('month', '')
    if month and (len(month) != 2 or not month.isdigit() or not 1 <= int(month) <= 12):
        month = ''
    departement = request.args.get('departement', '')

    query = "SELECT * FROM budgets WHERE school_id=? AND annee=?"
    params = [school_id, year]
    if departement:
        query += " AND departement=?"
        params.append(departement)
    query += " ORDER BY departement"
    filtered = conn.execute(query, params).fetchall()

    # Utilisé réel : dépenses payées, par département (service) et par mois de l'année
    month_rows = conn.execute(
        "SELECT service, substr(COALESCE(paid_at, created_at), 1, 7) AS ym, SUM(amount) AS total "
        "FROM accounting_expenses "
        "WHERE school_id=? AND status='paid' AND substr(COALESCE(paid_at, created_at), 1, 4)=? "
        "GROUP BY service, ym",
        (school_id, year),
    ).fetchall()
    monthly = {}
    for r in month_rows:
        svc = r['service'] or 'General'
        monthly.setdefault(svc, {})[r['ym']] = r['total']

    month_totals = []
    for i in range(1, 13):
        ym = '%s-%02d' % (year, i)
        month_totals.append(sum(d.get(ym, 0) for d in monthly.values()))
    year_total = sum(month_totals)
    max_month_index = month_totals.index(max(month_totals)) if month_totals else 0
    month_ym = ('%s-%s' % (year, month)) if month else ''

    rows = []
    for b in filtered:
        row = dict(b)
        dept_months = monthly.get(b['departement'], {})
        if month:
            row['month_used'] = dept_months.get(month_ym, 0)
            row['cumul'] = sum(v for ym, v in dept_months.items() if year + '-01' <= ym <= month_ym)
            row['disponible'] = max(0.0, b['budget_initial'] - row['cumul'])
        else:
            row['month_used'] = None
            row['cumul'] = None
        rows.append(row)

    total_budget = sum(b['budget_initial'] for b in filtered)
    if month:
        total_used = sum(r['month_used'] for r in rows)
        total_cumul = sum(r['cumul'] for r in rows)
        total_available = max(0.0, total_budget - total_cumul)
        total_rate = (total_cumul / total_budget * 100) if total_budget else 0
    else:
        total_used = sum(b['utilise'] for b in filtered)
        total_available = sum(b['disponible'] for b in filtered)
        total_cumul = None
        total_rate = (total_used / total_budget * 100) if total_budget else 0

    dept_matrix = []
    for b in filtered:
        dept_months = monthly.get(b['departement'], {})
        dept_matrix.append({
            'departement': b['departement'],
            'months': dept_months,
            'total': sum(v for ym, v in dept_months.items() if ym.startswith(year)),
        })

    return render_template('accounting/budget.html',
        page_title='Budget prévisionnel', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        budgets=rows,
        all_budgets=[dict(b) for b in budgets],
        years=[y['annee'] for y in years],
        months=[('%02d' % i) for i in range(1, 13)],
        month_labels=['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
                      'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'],
        selected_year=year, selected_dept=departement, selected_month=month,
        total_budget=total_budget, total_used=total_used, total_available=total_available,
        total_cumul=total_cumul, total_rate=total_rate,
        month_totals=month_totals, year_total=year_total, dept_matrix=dept_matrix,
        max_month_index=max_month_index,
    )

@accounting_bp.route('/accounting/budget/add', methods=['GET','POST'])
@login_required
@permission_required('accounting.manage')
def add_budget():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        annee = request.form.get('annee', '').strip()
        departement = request.form.get('departement', '').strip()
        budget_initial = float(request.form.get('budget_initial', '0'))

        if not annee or not departement:
            flash('Année et département sont obligatoires.', 'error')
            return redirect(url_for('accounting.add_budget'))

        conn.execute(
            "INSERT INTO budgets(school_id, annee, departement, budget_initial, utilise, disponible) VALUES (?,?,?,?,0,?)",
            (school_id, annee, departement, budget_initial, budget_initial),
        )
        conn.commit()
        flash('Budget ajouté.', 'success')
        return redirect(url_for('accounting.budget'))

    years = [str(y) for y in range(int(time.strftime('%Y')) - 2, int(time.strftime('%Y')) + 3)]
    return render_template('accounting/budget_form.html',
        page_title='Nouveau budget', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        years=years, services=SERVICES, budget=None,
    )

@accounting_bp.route('/accounting/budget/edit/<int:id>', methods=['GET','POST'])
@login_required
@permission_required('accounting.manage')
def edit_budget(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    budget = conn.execute("SELECT * FROM budgets WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not budget:
        flash('Budget introuvable.', 'error')
        return redirect(url_for('accounting.budget'))

    if request.method == 'POST':
        annee = request.form.get('annee', '').strip()
        departement = request.form.get('departement', '').strip()
        try:
            budget_initial = max(0.0, float(request.form.get('budget_initial', '0')))
        except ValueError:
            budget_initial = 0.0

        if not annee or not departement:
            flash('Année et département sont obligatoires.', 'error')
            return redirect(url_for('accounting.edit_budget', id=id))

        disponible = max(0.0, budget_initial - (budget['utilise'] or 0))
        conn.execute(
            "UPDATE budgets SET annee=?, departement=?, budget_initial=?, disponible=? WHERE id=? AND school_id=?",
            (annee, departement, budget_initial, disponible, id, school_id),
        )
        conn.commit()
        flash('Budget mis à jour.', 'success')
        return redirect(url_for('accounting.budget'))

    years = [str(y) for y in range(int(time.strftime('%Y')) - 2, int(time.strftime('%Y')) + 3)]
    if budget['annee'] not in years:
        years.append(budget['annee'])
        years.sort()
    return render_template('accounting/budget_form.html',
        page_title='Modifier le budget', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        years=years, services=SERVICES, budget=dict(budget),
    )

@accounting_bp.route('/accounting/budget/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('accounting.manage')
def delete_budget(id):
    conn = get_db()
    conn.execute("DELETE FROM budgets WHERE id=?", (id,))
    conn.commit()
    flash('Budget supprimé.', 'success')
    return redirect(url_for('accounting.budget'))


# ═══════════════════════════════════════════════
# 8. IMMOBILISATIONS
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting/assets')
@login_required
@permission_required('accounting.view')
def assets():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("SELECT * FROM fixed_assets WHERE school_id=? ORDER BY created_at DESC", (school_id,)).fetchall()
    total_value = conn.execute("SELECT COALESCE(SUM(current_value), 0) FROM fixed_assets WHERE school_id=?", (school_id,)).fetchone()[0]
    total_purchase = conn.execute("SELECT COALESCE(SUM(purchase_price), 0) FROM fixed_assets WHERE school_id=?", (school_id,)).fetchone()[0]
    return render_template('accounting/assets.html',
        page_title='Immobilisations', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        assets=[dict(a) for a in items],
        total_value=total_value, total_purchase=total_purchase,
        categories=ASSET_CATEGORIES,
    )

@accounting_bp.route('/accounting/assets/add', methods=['GET','POST'])
@login_required
@permission_required('accounting.manage')
def add_asset():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        asset_name = request.form.get('asset_name', '').strip()
        category = request.form.get('category', '').strip()
        purchase_price = float(request.form.get('purchase_price', '0'))
        purchase_date = request.form.get('purchase_date', '').strip()
        location = request.form.get('location', '').strip()
        supplier = request.form.get('supplier', '').strip()
        serial_number = request.form.get('serial_number', '').strip()
        notes = request.form.get('notes', '').strip()

        if not asset_name or not category:
            flash('Nom et catégorie sont obligatoires.', 'error')
            return redirect(url_for('accounting.add_asset'))

        conn.execute(
            "INSERT INTO fixed_assets(school_id, asset_name, category, purchase_date, purchase_price, current_value, location, supplier, serial_number, notes) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (school_id, asset_name, category, purchase_date or None, purchase_price, purchase_price, location or None, supplier or None, serial_number or None, notes or None),
        )
        conn.commit()
        flash('Immobilisation ajoutée.', 'success')
        return redirect(url_for('accounting.assets'))

    return render_template('accounting/asset_form.html',
        page_title='Nouvelle immobilisation', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        categories=ASSET_CATEGORIES,
    )


# ═══════════════════════════════════════════════
# 9. GESTION DES SALAIRES
# ═══════════════════════════════════════════════

@accounting_bp.route('/payroll')
@login_required
@permission_required('payments.view')
def payroll():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    items = conn.execute("""
        SELECT p.*, s.full_name as staff_name, s.position
        FROM payroll p JOIN staff s ON p.staff_id = s.id
        WHERE p.school_id = ? ORDER BY p.created_at DESC
    """, (school_id,)).fetchall()
    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()

    month = request.args.get('month', '')
    if month:
        items = [i for i in items if i['month'] == month]

    total_net = sum(i['net_salary'] for i in items)
    total_bonuses = sum(i['bonuses'] for i in items)
    total_deductions = sum(i['deductions'] for i in items)

    months = conn.execute("SELECT DISTINCT month FROM payroll WHERE school_id=? ORDER BY month DESC", (school_id,)).fetchall()

    return render_template('accounting/payroll.html',
        page_title='Gestion des salaires', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        payroll_items=[dict(i) for i in items],
        staff_list=[dict(s) for s in staff_list],
        total_net=total_net, total_bonuses=total_bonuses, total_deductions=total_deductions,
        months=[m['month'] for m in months], selected_month=month,
    )

@accounting_bp.route('/payroll/add', methods=['GET','POST'])
@login_required
@permission_required('payments.manage')
def add_payroll():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        staff_id = request.form.get('staff_id', '').strip()
        month = request.form.get('month', '').strip()
        base_salary = float(request.form.get('base_salary', '0'))
        bonuses = float(request.form.get('bonuses', '0'))
        deductions = float(request.form.get('deductions', '0'))
        net_salary = base_salary + bonuses - deductions
        status = request.form.get('status', 'pending')
        notes = request.form.get('notes', '').strip()

        if not staff_id or not month:
            flash('Membre et mois sont obligatoires.', 'error')
            return redirect(url_for('accounting.add_payroll'))

        existing = conn.execute("SELECT id FROM payroll WHERE school_id=? AND staff_id=? AND month=?", (school_id, staff_id, month)).fetchone()
        if existing:
            flash('Ce membre a déjà une fiche de paie pour ce mois.', 'error')
            return redirect(url_for('accounting.add_payroll'))

        conn.execute("INSERT INTO payroll(school_id, staff_id, month, base_salary, bonuses, deductions, net_salary, status, notes) VALUES (?,?,?,?,?,?,?,?,?)",
                     (school_id, staff_id, month, base_salary, bonuses, deductions, net_salary, status, notes or None))
        conn.commit()
        flash('Fiche de paie ajoutée avec succès.', 'success')
        return redirect(url_for('accounting.payroll'))

    staff_list = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('accounting/payroll_form.html',
        page_title='Ajouter une fiche de paie', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        staff_list=[dict(s) for s in staff_list],
    )


# ═══════════════════════════════════════════════
# 10. RAPPORTS FINANCIERS
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting/reports')
@login_required
@permission_required('accounting.view')
def reports():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    _migrate_cash_credit(conn, school_id)
    sync_revenue_entries(conn, school_id)

    report_type = request.args.get('type', 'journal')
    from_date = request.args.get('from', '')
    to_date = request.args.get('to', '')
    period = request.args.get('period', 'monthly')

    def _date_where(col):
        if from_date and to_date:
            return f" AND {col} >= ? AND {col} <= ?", [from_date, to_date]
        if period == 'month':
            return f" AND substr({col},1,7)=?", [time.strftime('%Y-%m')]
        if period == 'year':
            return f" AND substr({col},1,4)=?", [time.strftime('%Y')]
        return "", []

    dw, dp = _date_where('entry_date')
    rev_params = [school_id] + dp
    rev_by_cat = conn.execute(
        "SELECT category, COALESCE(SUM(amount), 0) as total FROM accounting_entries WHERE school_id=? AND entry_type='revenue'" + dw + " GROUP BY category ORDER BY total DESC",
        rev_params,
    ).fetchall()

    total_rev = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id=? AND entry_type='revenue'" + dw, rev_params).fetchone()[0]

    total_exp = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id=? AND entry_type='expense'" + dw, [school_id] + dp).fetchone()[0]

    journal_entries = conn.execute(
        "SELECT * FROM accounting_entries WHERE school_id=?" + dw + " ORDER BY entry_date DESC, id DESC LIMIT 200",
        [school_id] + dp,
    ).fetchall()

    dw_exp, dp_exp = _date_where('created_at')
    exp_by_cat = conn.execute(
        "SELECT category, COALESCE(SUM(amount), 0) as total FROM accounting_expenses WHERE school_id=? AND status='paid'" + dw_exp + " GROUP BY category ORDER BY total DESC",
        [school_id] + dp_exp,
    ).fetchall()

    monthly = conn.execute("""
        SELECT substr(entry_date,1,7) as month,
               SUM(CASE WHEN entry_type='revenue' THEN amount ELSE 0 END) as revenue,
               SUM(CASE WHEN entry_type='expense' THEN amount ELSE 0 END) as expense
        FROM accounting_entries WHERE school_id=?
        GROUP BY month ORDER BY month DESC LIMIT 12
    """, (school_id,)).fetchall()

    ledger_accounts = conn.execute(
        "SELECT DISTINCT category FROM accounting_entries WHERE school_id=? ORDER BY category", (school_id,)
    ).fetchall()

    revenue_by_month = {}
    expense_by_month = {}
    for m in monthly:
        revenue_by_month[m['month']] = m['revenue']
        expense_by_month[m['month']] = m['expense']

    # Balance sheet calculation
    assets_total = conn.execute("SELECT COALESCE(SUM(current_value), 0) FROM fixed_assets WHERE school_id=?", (school_id,)).fetchone()[0]
    cash_total = conn.execute("SELECT COALESCE(SUM(balance), 0) FROM accounting_cash_accounts WHERE school_id=?", (school_id,)).fetchone()[0]
    bank_total = conn.execute("SELECT COALESCE(SUM(balance), 0) FROM bank_accounts WHERE school_id=? AND is_active=1", (school_id,)).fetchone()[0]
    total_assets = assets_total + cash_total + bank_total
    total_liabilities = conn.execute("SELECT COALESCE(SUM(amount_ttc - amount_paid), 0) FROM supplier_invoices WHERE school_id=? AND status IN ('impayee','partielle')", (school_id,)).fetchone()[0]
    equity = total_assets - total_liabilities

    return render_template('accounting/reports.html',
        page_title='Rapports financiers', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        report_type=report_type, period=period,
        from_date=from_date, to_date=to_date,
        rev_by_cat=[dict(r) for r in rev_by_cat],
        exp_by_cat=[dict(r) for r in exp_by_cat],
        monthly=[dict(m) for m in monthly],
        revenue_by_month=revenue_by_month, expense_by_month=expense_by_month,
        journal_entries=[dict(e) for e in journal_entries],
        ledger_accounts=[dict(a) for a in ledger_accounts],
        total_revenue=total_rev, total_expenses=total_exp, solde=total_rev - total_exp,
        services=SERVICES,
        total_assets=total_assets, total_liabilities=total_liabilities, equity=equity,
    )


# ═══════════════════════════════════════════════
# 11. AUDIT & HISTORIQUE
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting/audit')
@login_required
@permission_required('accounting.view')
def audit():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    entries = conn.execute("SELECT * FROM accounting_entries WHERE school_id=? ORDER BY created_at DESC, id DESC LIMIT 200", (school_id,)).fetchall()
    expenses = conn.execute("SELECT * FROM accounting_expenses WHERE school_id=? ORDER BY created_at DESC LIMIT 100", (school_id,)).fetchall()
    transfers = conn.execute(
        "SELECT t.*, f.name as from_name, t2.name as to_name FROM accounting_cash_transfers t LEFT JOIN accounting_cash_accounts f ON t.from_account=f.id LEFT JOIN accounting_cash_accounts t2 ON t.to_account=t2.id WHERE t.school_id=? ORDER BY t.transferred_at DESC LIMIT 100",
        (school_id,),
    ).fetchall()
    bank_trans = conn.execute("SELECT t.*, b.account_name FROM bank_transactions t LEFT JOIN bank_accounts b ON t.bank_account_id=b.id WHERE t.school_id=? ORDER BY t.created_at DESC LIMIT 100", (school_id,)).fetchall()
    payroll_items = conn.execute("SELECT p.*, s.full_name as staff_name FROM payroll p LEFT JOIN staff s ON p.staff_id=s.id WHERE p.school_id=? ORDER BY p.created_at DESC LIMIT 100", (school_id,)).fetchall()

    return render_template('accounting/audit.html',
        page_title='Audit & Historique', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        entries=[dict(e) for e in entries],
        expenses=[dict(e) for e in expenses],
        transfers=[dict(t) for t in transfers],
        bank_transactions=[dict(t) for t in bank_trans],
        payroll_items=[dict(p) for p in payroll_items],
    )


# ═══════════════════════════════════════════════
# API: AI FORECAST
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting/api/forecast')
@login_required
@permission_required('accounting.view')
def forecast_data():
    school_id = session['user']['school_id']
    conn = get_db()
    monthly = conn.execute("""
        SELECT substr(entry_date,1,7) as month,
               SUM(CASE WHEN entry_type='revenue' THEN amount ELSE 0 END) as revenue,
               SUM(CASE WHEN entry_type='expense' THEN amount ELSE 0 END) as expense
        FROM accounting_entries WHERE school_id=?
        GROUP BY month ORDER BY month ASC LIMIT 12
    """, (school_id,)).fetchall()
    return {'months': [dict(m) for m in monthly]}

@accounting_bp.route('/accounting/api/alerts')
@login_required
@permission_required('accounting.view')
def alerts_data():
    school_id = session['user']['school_id']
    conn = get_db()
    alerts = []

    # Students without payments
    unpaid = conn.execute("""
        SELECT COUNT(*) as cnt FROM students s WHERE s.school_id=? AND s.full_name NOT IN (
            SELECT DISTINCT student_name FROM payments WHERE school_id=? AND student_name IS NOT NULL
        )
    """, (school_id, school_id)).fetchone()
    if unpaid and unpaid['cnt'] > 0:
        alerts.append({'type': 'warning', 'message': f"{unpaid['cnt']} élèves n'ont aucun paiement enregistré."})

    # Budget alerts (>80% used)
    budgets = conn.execute("SELECT departement, annee, budget_initial, utilise FROM budgets WHERE school_id=?", (school_id,)).fetchall()
    for b in budgets:
        if b['budget_initial'] > 0:
            pct = (b['utilise'] / b['budget_initial']) * 100
            if pct >= 100:
                alerts.append({'type': 'danger', 'message': f"Budget {b['departement']} ({b['annee']}): {pct:.0f}% utilisé!"})
            elif pct >= 90:
                alerts.append({'type': 'warning', 'message': f"Budget {b['departement']} ({b['annee']}): {pct:.0f}% utilisé."})
            elif pct >= 80:
                alerts.append({'type': 'info', 'message': f"Budget {b['departement']} ({b['annee']}): {pct:.0f}% utilisé."})

    # Pending invoices
    pending_inv = conn.execute("SELECT COUNT(*) FROM supplier_invoices WHERE school_id=? AND status IN ('impayee','partielle')", (school_id,)).fetchone()[0]
    if pending_inv > 0:
        alerts.append({'type': 'info', 'message': f"{pending_inv} factures fournisseurs en attente de paiement."})

    return {'alerts': alerts}


# ═══════════════════════════════════════════════
# Expense validation helpers
# ═══════════════════════════════════════════════

@accounting_bp.route('/accounting/expenses/<int:id>/submit', methods=['POST'])
@login_required
@permission_required('accounting.manage')
def submit_expense(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    expense = conn.execute("SELECT * FROM accounting_expenses WHERE id=? AND school_id=? AND status='draft'", (id, school_id)).fetchone()
    if not expense:
        flash('Dépense introuvable ou déjà soumise.', 'error')
        return redirect(url_for('accounting.expenses'))
    conn.execute("UPDATE accounting_expenses SET status='pending' WHERE id=?", (id,))
    conn.commit()
    flash('Dépense soumise pour validation.', 'success')
    return redirect(_expense_redirect(expense))

@accounting_bp.route('/accounting/expenses/<int:id>/validate', methods=['POST'])
@login_required
@permission_required('accounting.validate')
def validate_expense(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    expense = conn.execute("SELECT * FROM accounting_expenses WHERE id=? AND school_id=? AND status='pending'", (id, school_id)).fetchone()
    if not expense:
        flash('Dépense introuvable ou déjà traitée.', 'error')
        return redirect(url_for('accounting.expenses'))
    conn.execute("UPDATE accounting_expenses SET status='validated', validated_by=?, validated_at=strftime('%Y-%m-%d %H:%M:%S','now') WHERE id=?", (user['full_name'], id))
    conn.commit()
    flash('Dépense validée. En attente de paiement.', 'success')
    return redirect(_expense_redirect(expense))

@accounting_bp.route('/accounting/expenses/<int:id>/reject', methods=['POST'])
@login_required
@permission_required('accounting.validate')
def reject_expense(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    expense = conn.execute("SELECT * FROM accounting_expenses WHERE id=? AND school_id=? AND status='pending'", (id, school_id)).fetchone()
    if not expense:
        flash('Dépense introuvable ou déjà traitée.', 'error')
        return redirect(url_for('accounting.expenses'))
    conn.execute("UPDATE accounting_expenses SET status='rejected', validated_by=?, validated_at=strftime('%Y-%m-%d %H:%M:%S','now') WHERE id=?", (user['full_name'], id))
    conn.commit()
    flash('Dépense rejetée.', 'success')
    return redirect(_expense_redirect(expense))

@accounting_bp.route('/accounting/expenses/<int:id>/pay', methods=['POST'])
@login_required
@permission_required('accounting.manage')
def pay_expense(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    expense = conn.execute("SELECT * FROM accounting_expenses WHERE id=? AND school_id=? AND status='validated'", (id, school_id)).fetchone()
    if not expense:
        flash('Dépense introuvable ou déjà payée.', 'error')
        return redirect(url_for('accounting.expenses'))

    payment_source = request.form.get('payment_source', 'cash')
    account_id = request.form.get('account_id', '').strip()

    if not account_id:
        flash('Sélectionnez le compte de paiement.', 'error')
        return redirect(url_for('accounting.expenses'))

    if payment_source == 'cash':
        account = conn.execute("SELECT * FROM accounting_cash_accounts WHERE id=? AND school_id=?", (account_id, school_id)).fetchone()
        if not account:
            flash('Compte caisse introuvable.', 'error')
            return redirect(url_for('accounting.expenses'))
        if account['balance'] < expense['amount']:
            flash(f"Solde insuffisant dans {account['name']}.", 'error')
            return redirect(url_for('accounting.expenses'))
        conn.execute("UPDATE accounting_cash_accounts SET balance = balance - ? WHERE id = ?", (expense['amount'], account_id))
    else:
        account = conn.execute("SELECT * FROM bank_accounts WHERE id=? AND school_id=?", (account_id, school_id)).fetchone()
        if not account:
            flash('Compte bancaire introuvable.', 'error')
            return redirect(url_for('accounting.expenses'))
        if account['balance'] < expense['amount']:
            flash(f"Solde insuffisant dans {account['account_name']}.", 'error')
            return redirect(url_for('accounting.expenses'))
        conn.execute("UPDATE bank_accounts SET balance = balance - ? WHERE id = ?", (expense['amount'], account_id))

    conn.execute("UPDATE accounting_expenses SET status='paid', paid_at=strftime('%Y-%m-%d %H:%M:%S','now'), paid_from_account=? WHERE id=?", (account_id, id))
    conn.execute("INSERT INTO accounting_entries(school_id, entry_type, category, subcategory, description, amount, service, reference_id, reference_type, entry_date, created_by) VALUES (?,'expense',?,?,?,?,'General',?,'expense',?,?)",
                 (school_id, expense['category'], expense['subcategory'], expense['description'], expense['amount'], id, expense['created_at'][:10] if expense['created_at'] else '', user['full_name']))
    conn.commit()
    flash('Dépense payée.', 'success')
    return redirect(_expense_redirect(expense))

@accounting_bp.route('/accounting/expenses/<int:id>/delete', methods=['POST'])
@login_required
@permission_required('accounting.manage')
def delete_expense(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    expense = conn.execute("SELECT * FROM accounting_expenses WHERE id=? AND school_id=? AND status IN ('draft','rejected')", (id, school_id)).fetchone()
    if not expense:
        flash('Dépense introuvable ou ne peut pas être supprimée.', 'error')
        return redirect(url_for('accounting.expenses'))
    conn.execute("DELETE FROM accounting_expenses WHERE id=?", (id,))
    conn.commit()
    flash('Dépense supprimée.', 'success')
    return redirect(_expense_redirect(expense))


# ── Tarifs (preserved from legacy) ──

TARIF_CATEGORIES = ['Creche', 'Garderie', 'Education specialisee', 'Prescolaire', 'Primaire', 'Cantine', 'Transport', 'Autre']

@accounting_bp.route('/tarifs/add', methods=['GET','POST'])
@login_required
@permission_required('cantine.manage')
def add_tarif():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        category = request.form.get('category', '').strip()
        label = request.form.get('label', '').strip()
        amount = request.form.get('amount', '0')
        period = request.form.get('period', 'annuel')
        description = request.form.get('description', '').strip()
        if not category or not label:
            flash('La catégorie et le libellé sont requis.', 'error')
            return redirect(url_for('accounting.add_tarif'))
        try:
            amount = float(amount) if amount else 0
        except ValueError:
            amount = 0
        conn.execute("INSERT INTO school_tariffs(school_id, category, label, amount, period, description) VALUES (?,?,?,?,?,?)",
                     (school_id, category, label, amount, period, description or None))
        conn.commit()
        flash('Tarif ajouté avec succès.', 'success')
        return redirect(url_for('accounting.tarifs'))
    return render_template('accounting/tarif_form.html', item=None, categories=TARIF_CATEGORIES, page_title='Ajouter un tarif', user=user, settings=fetch_settings(school_id), initials=get_user_initials(user['full_name']))

@accounting_bp.route('/tarifs/edit/<int:id>', methods=['GET','POST'])
@login_required
@permission_required('cantine.manage')
def edit_tarif(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    item = conn.execute("SELECT * FROM school_tariffs WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not item:
        flash('Tarif introuvable.', 'error')
        return redirect(url_for('accounting.tarifs'))
    if request.method == 'POST':
        category = request.form.get('category', '').strip()
        label = request.form.get('label', '').strip()
        amount = request.form.get('amount', '0')
        period = request.form.get('period', 'annuel')
        description = request.form.get('description', '').strip()
        if not category or not label:
            flash('La catégorie et le libellé sont requis.', 'error')
            return redirect(url_for('accounting.edit_tarif', id=id))
        try:
            amount = float(amount) if amount else 0
        except ValueError:
            amount = 0
        conn.execute("UPDATE school_tariffs SET category=?, label=?, amount=?, period=?, description=? WHERE id=?",
                     (category, label, amount, period, description or None, id))
        conn.commit()
        flash('Tarif mis à jour.', 'success')
        return redirect(url_for('accounting.tarifs'))
    return render_template('accounting/tarif_form.html', item=dict(item), categories=TARIF_CATEGORIES, page_title='Modifier le tarif', user=user, settings=fetch_settings(school_id), initials=get_user_initials(user['full_name']))

@accounting_bp.route('/tarifs/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('cantine.manage')
def delete_tarif(id):
    conn = get_db()
    conn.execute("DELETE FROM school_tariffs WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    conn.commit()
    flash('Tarif supprimé.', 'success')
    return redirect(url_for('accounting.tarifs'))

# ═══════════════════════════════════════════════════════════════════════
#  RÉFÉRENTIEL FINANCIER — Tarifs & Échéanciers (additif, non cassant)
#  Modules : dashboard KPIs, échéanciers référentiels (contrôle somme),
#  archive/restore + historique/audit, application à un enfant.
# ═══════════════════════════════════════════════════════════════════════

TARIFF_SCHEDULE_STATUS = ('actif', 'archive')


def _log_tariff_audit(action, entity_type, entity_id, old_value=None, new_value=None, user_name=None):
    """Journalise une action tarif/échéancier dans tariff_audit (historique)."""
    _school = session['user']['school_id']
    _user = user_name or session['user'].get('full_name') or session['user'].get('username', '')
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO tariff_audit(school_id, action, entity_type, entity_id, user_name, old_value, new_value) "
            "VALUES (?,?,?,?,?,?,?)",
            (_school, action, entity_type, entity_id, _user, old_value, new_value))
        conn.commit()
    except Exception:
        pass


def _tarifs_dashboard_stats(school_id):
    """Aggrégations KPIs du référentiel tarifaire pour le dashboard."""
    conn = get_db()
    stats = {
        'total': 0, 'actifs': 0, 'archives': 0,
        'categories': set(), 'prestations': set(),
        'derniere_modif': None, 'montant_total': 0,
        'echeanciers': 0, 'echeanciers_actifs': 0,
    }
    for row in conn.execute(
        "SELECT category, label, amount, is_archived, updated_at, archived_at, created_at "
        "FROM school_tariffs WHERE school_id=? ORDER BY updated_at DESC, created_at DESC",
        (school_id,)).fetchall():
        stats['total'] += 1
        stats['categories'].add(row['category'])
        stats['prestations'].add(row['label'])
        stats['montant_total'] += row['amount'] or 0
        if row['is_archived']:
            stats['archives'] += 1
        else:
            stats['actifs'] += 1
        ts = row['updated_at'] or row['archived_at'] or row['created_at']
        if ts and (not stats['derniere_modif'] or ts > stats['derniere_modif']):
            stats['derniere_modif'] = ts
    try:
        sched = conn.execute(
            "SELECT COUNT(*) AS n, "
            "(SELECT COUNT(*) FROM tariff_schedules WHERE school_id=? AND is_archived=0) AS actifs "
            "FROM tariff_schedules WHERE school_id=?",
            (school_id, school_id)).fetchone()
        stats['echeanciers'] = sched['n'] or 0
        stats['echeanciers_actifs'] = sched['actifs'] or 0
    except Exception:
        pass
    return stats


@accounting_bp.route('/tarifs')
@login_required
@permission_required('cantine.view')
def tarifs():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    items = conn.execute("SELECT * FROM school_tariffs WHERE school_id=? AND is_archived=0 ORDER BY category, label",
                         (school_id,)).fetchall()
    archived = conn.execute("SELECT * FROM school_tariffs WHERE school_id=? AND is_archived=1 ORDER BY archived_at DESC, category, label",
                            (school_id,)).fetchall()
    stats = _tarifs_dashboard_stats(school_id)
    return render_template('accounting/tarifs.html',
                           items=[dict(i) for i in items],
                           archived=[dict(a) for a in archived],
                           stats=stats,
                           page_title='Tarifs & Échéanciers',
                           user=user,
                           settings=fetch_settings(school_id),
                           initials=get_user_initials(user['full_name']))

# ── Échéanciers référentiels ────────────────────────────────────────────

@accounting_bp.route('/tarifs/echeanciers')
@login_required
@permission_required('cantine.view')
def echeanciers():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    status = request.args.get('status', '')
    q = request.args.get('q', '').strip()
    sql = "SELECT ts.*, (SELECT COUNT(*) FROM tariff_schedule_items i WHERE i.schedule_id=ts.id) AS nb_items FROM tariff_schedules ts WHERE ts.school_id=?"
    args = [school_id]
    if status in ('actif', 'archive'):
        sql += " AND ts.is_archived=?"
        args.append(1 if status == 'archive' else 0)
    if q:
        sql += " AND (ts.niveau LIKE ? OR ts.label LIKE ? OR ts.category LIKE ? OR ts.annee_scolaire LIKE ?)"
        args += ['%' + q + '%'] * 4
    sql += " ORDER BY ts.annee_scolaire DESC, ts.niveau, ts.category"
    schedules = [dict(r) for r in conn.execute(sql, args).fetchall()]
    found = 'local' if not q else 'search'
    export = 'échéanciers'
    return render_template('accounting/echeanciers.html', schedules=schedules, status=status,
                           export=export, found=found, page_title='Échéanciers référentiels',
                           user=user, settings=fetch_settings(school_id),
                           initials=get_user_initials(user['full_name']))

@accounting_bp.route('/tarifs/echeanciers/add', methods=['GET', 'POST'])
@accounting_bp.route('/tarifs/echeanciers/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('cantine.manage')
def echeancier_form(id=None):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    schedule = None
    if id is not None:
        row = conn.execute("SELECT * FROM tariff_schedules WHERE id=? AND school_id=?", (id, school_id)).fetchone()
        if row is None:
            flash('Échéancier introuvable.', 'error')
            return redirect(url_for('accounting.echeanciers'))
        schedule = dict(row)

    # Pre-remplissage depuis un tarif referentiel (?from_tarif=<id>) : annee scolaire courante,
    # categorie + libelle + montant total du tarif, une premiere ligne d'echeance vide.
    initial = None
    if not schedule and request.args.get('from_tarif'):
        from_tarif = conn.execute("SELECT * FROM school_tariffs WHERE id=? AND school_id=?",
                                  (request.args.get('from_tarif', type=int), school_id)).fetchone()
        if from_tarif:
            import app.billing as billing
            initial = dict(from_tarif)
            initial['annee_scolaire'] = billing.current_annee_scolaire()
            initial['total'] = from_tarif['amount']

    if request.method == 'POST':
        annee_scolaire = request.form.get('annee_scolaire', '').strip()
        niveau = request.form.get('niveau', '').strip()
        category = request.form.get('category', '').strip()
        label = request.form.get('label', '').strip()
        description = request.form.get('description', '').strip()
        items_nums = request.form.getlist('item_numero')
        items_labels = request.form.getlist('item_libelle')
        items_dates = request.form.getlist('item_due_date')
        items_amounts = request.form.getlist('item_amount')

        if not annee_scolaire or not niveau or not category or not label:
            flash('L\'année scolaire, le niveau, la catégorie et le libellé sont requis.', 'error')
            return render_template('accounting/echeancier_form.html', schedule=schedule, initial=initial,
                                   errors={'form': 'Champs requis.'},
                                   page_title='Ajouter un échéancier' if not schedule else 'Modifier l\'échéancier',
                                   user=user, settings=fetch_settings(school_id),
                                   initials=get_user_initials(user['full_name']))

        # Construit les lignes + contrôle somme = total avant écriture
        items = []
        total_sum = 0.0
        for num, lab, dte, amt in zip(items_nums, items_labels, items_dates, items_amounts):
            if not lab or not dte:
                continue
            try:
                amt = float(amt) if amt else 0.0
            except ValueError:
                amt = 0.0
            items.append({'numero': int(num or 1), 'libelle': lab, 'due_date': dte, 'amount': amt})
            total_sum += amt
        if not items:
            flash('Ajoutez au moins une échéance.', 'error')
            return render_template('accounting/echeancier_form.html', schedule=schedule, initial=initial,
                                   errors={'items': 'Au moins une échéance.'},
                                   page_title='Ajouter un échéancier' if not schedule else 'Modifier l\'échéancier',
                                   user=user, settings=fetch_settings(school_id),
                                   initials=get_user_initials(user['full_name']))

        # Contrôle fort : la somme des échéances doit égaler le total annoncé (± 1 FCFA)
        submitted_total = float(request.form.get('total', '0') or 0)
        if abs(total_sum - submitted_total) > 1.0:
            flash(f'La somme des échéances ({total_sum:,.0f} FCFA) ne correspond pas au total indiqué '
                  f'({submitted_total:,.0f} FCFA).', 'error')
            return render_template('accounting/echeancier_form.html', schedule=schedule, initial=initial,
                                   errors={'total': f'Somme {total_sum:,.0f} != total {submitted_total:,.0f}'},
                                   page_title='Ajouter un échéancier' if not schedule else 'Modifier l\'échéancier',
                                   user=user, settings=fetch_settings(school_id),
                                   initials=get_user_initials(user['full_name']))

        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        if schedule:
            _old = json.dumps({'total': schedule['total'], 'items': schedule['nb_items'], 'status': schedule['status']}, ensure_ascii=False)
            conn.execute(
                "UPDATE tariff_schedules SET annee_scolaire=?, niveau=?, category=?, label=?, total=?, "
                "nb_items=?, description=?, updated_at=? WHERE id=? AND school_id=?",
                (annee_scolaire, niveau, category, label, submitted_total, len(items), description or None, now,
                 schedule['id'], school_id))
            conn.execute("DELETE FROM tariff_schedule_items WHERE schedule_id=?", (schedule['id'],))
            schedule_id = schedule['id']
            _new = json.dumps({'total': submitted_total, 'items': len(items), 'status': 'actif'}, ensure_ascii=False)
            _log_tariff_audit('edit', 'tariff_schedules', schedule_id, _old, _new)
        else:
            cur = conn.execute(
                "INSERT INTO tariff_schedules(school_id, annee_scolaire, niveau, category, label, total, nb_items, description, status, created_by) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (school_id, annee_scolaire, niveau, category, label, submitted_total, len(items), description or None,
                 'actif', user.get('full_name') or user.get('username', '')))
            schedule_id = cur.lastrowid
            _log_tariff_audit('create', 'tariff_schedules', schedule_id, None,
                              json.dumps({'total': submitted_total, 'items': len(items)}, ensure_ascii=False))

        for it in items:
            conn.execute(
                "INSERT INTO tariff_schedule_items(schedule_id, numero, libelle, due_date, amount) VALUES (?,?,?,?,?)",
                (schedule_id, it['numero'], it['libelle'], it['due_date'], it['amount']))
        conn.commit()
        flash('Échéancier enregistré (somme contrôlée = total).', 'success')
        return redirect(url_for('accounting.echeanciers'))

    # GET — pré-remplit si un tarif existant est fourni (connexion référentiel)
    if initial is not None:
        return render_template('accounting/echeancier_form.html', schedule=None,
                               initial=initial,
                               page_title='Ajouter un échéancier',
                               user=user, settings=fetch_settings(school_id),
                               initials=get_user_initials(user['full_name']))

    return render_template('accounting/echeancier_form.html', schedule=schedule,
                           initial=initial,
                           page_title='Ajouter un échéancier' if not schedule else 'Modifier l\'échéancier',
                           user=user, settings=fetch_settings(school_id),
                           initials=get_user_initials(user['full_name']))


@accounting_bp.route('/tarifs/echeanciers/archive/<int:id>', methods=['POST'])
@login_required
@permission_required('cantine.manage')
def archive_echeancier(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    row = conn.execute("SELECT * FROM tariff_schedules WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not row:
        flash('Échéancier introuvable.', 'error')
        return redirect(url_for('accounting.echeanciers'))
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn.execute("UPDATE tariff_schedules SET is_archived=1, status='archive', archived_at=? WHERE id=?",
                 (now, id))
    _log_tariff_audit('archive', 'tariff_schedules', id, row['status'], 'archive')
    conn.commit()
    flash('Échéancier archivé (conservation historique).', 'success')
    return redirect(url_for('accounting.echeanciers'))


@accounting_bp.route('/tarifs/echeanciers/restore/<int:id>', methods=['POST'])
@login_required
@permission_required('cantine.manage')
def restore_echeancier(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    row = conn.execute("SELECT * FROM tariff_schedules WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not row:
        flash('Échéancier introuvable.', 'error')
        return redirect(url_for('accounting.echeanciers'))
    conn.execute("UPDATE tariff_schedules SET is_archived=0, status='actif', archived_at=NULL, updated_at=? WHERE id=?",
                 (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), id))
    _log_tariff_audit('restore', 'tariff_schedules', id, 'archive', 'actif')
    conn.commit()
    flash('Échéancier réactivé.', 'success')
    return redirect(url_for('accounting.echeanciers'))


@accounting_bp.route('/tarifs/echeanciers/items/<int:id>')
@login_required
@permission_required('cantine.view')
def echeancier_items(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    sched = conn.execute("SELECT * FROM tariff_schedules WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not sched:
        return jsonify({'error': 'not found'}), 404
    items = [dict(r) for r in conn.execute(
        "SELECT * FROM tariff_schedule_items WHERE schedule_id=? ORDER BY numero, due_date", (id,)).fetchall()]
    return jsonify({'schedule': dict(sched), 'items': items})


# ── Historique / audit des tarifs & échéanciers ─────────────────────────

@accounting_bp.route('/tarifs/history')
@login_required
@permission_required('cantine.view')
def tarifs_history():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    records = [dict(r) for r in conn.execute(
        "SELECT * FROM tariff_audit WHERE school_id=? ORDER BY created_at DESC, id DESC LIMIT 300",
        (school_id,)).fetchall()]
    return render_template('accounting/tarifs_history.html', records=records,
                           page_title='Historique des tarifs & échéanciers',
                           user=user, settings=fetch_settings(school_id),
                           initials=get_user_initials(user['full_name']))


# ── Archive / restore des tarifs référentiels + aide à la ventilation ───

@accounting_bp.route('/tarifs/archive/<int:id>', methods=['POST'])
@login_required
@permission_required('cantine.manage')
def archive_tarif(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    row = conn.execute("SELECT * FROM school_tariffs WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not row:
        flash('Tarif introuvable.', 'error')
        return redirect(url_for('accounting.tarifs'))
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn.execute("UPDATE school_tariffs SET is_archived=1, updated_at=?, archived_at=? WHERE id=?", (now, now, id))
    _log_tariff_audit('archive', 'school_tariffs', id,
                      json.dumps({'amount': row['amount'], 'category': row['category']}, ensure_ascii=False),
                      json.dumps({'archived': True}, ensure_ascii=False))
    conn.commit()
    flash('Tarif archivé (conservation historique).', 'success')
    return redirect(url_for('accounting.tarifs'))


@accounting_bp.route('/tarifs/restore/<int:id>', methods=['POST'])
@login_required
@permission_required('cantine.manage')
def restore_tarif(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    row = conn.execute("SELECT * FROM school_tariffs WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not row:
        flash('Tarif introuvable.', 'error')
        return redirect(url_for('accounting.tarifs'))
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn.execute("UPDATE school_tariffs SET is_archived=0, updated_at=?, archived_at=NULL WHERE id=?", (now, id))
    _log_tariff_audit('restore', 'school_tariffs', id,
                      json.dumps({'archived': True}, ensure_ascii=False),
                      json.dumps({'archived': False}, ensure_ascii=False))
    conn.commit()
    flash('Tarif réactivé.', 'success')
    return redirect(url_for('accounting.tarifs'))


# ── Connexion enfant : application d'un échéancier référentiel ──────────

@accounting_bp.route('/tarifs/echeanciers/apply/<int:id>', methods=['POST'])
@login_required
@permission_required('cantine.manage')
def apply_echeancier_to_student(id):
    """Ventile l'échéancier référentiel sur un enfant : crée les échéances
    (payment_installments, table existante) en remplaçant celles de la même
    catégorie + année scolaire pour éviter les doublons."""
    user = session['user']
    school_id = user['school_id']
    student_id = request.form.get('student_id', type=int)
    if not student_id:
        flash('Enfant requis.', 'error')
        return redirect(url_for('accounting.echeanciers'))
    conn = get_db()
    sched = conn.execute("SELECT * FROM tariff_schedules WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not sched:
        flash('Échéancier introuvable.', 'error')
        return redirect(url_for('accounting.echeanciers'))
    student = conn.execute("SELECT * FROM students WHERE id=? AND school_id=?", (student_id, school_id)).fetchone()
    if not student:
        flash('Enfant introuvable.', 'error')
        return redirect(url_for('accounting.echeanciers'))

    items = [dict(r) for r in conn.execute(
        "SELECT * FROM tariff_schedule_items WHERE schedule_id=? ORDER BY numero, due_date", (id,)).fetchall()]
    if not items:
        flash('Cet échéancier ne contient aucune échéance.', 'error')
        return redirect(url_for('accounting.echeanciers'))

    # Supprime les échéances antérieures de la même catégorie + année (idempotent)
    conn.execute(
        "DELETE FROM payment_installments WHERE school_id=? AND student_id=? AND category=? AND annee_scolaire=?",
        (school_id, student_id, sched['category'], sched['annee_scolaire']))

    total_inserted = 0.0
    for it in items:
        conn.execute(
            "INSERT INTO payment_installments(school_id, student_id, category, label, numero, libelle, due_date, amount, annee_scolaire) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (school_id, student_id, sched['category'], sched['label'], it['numero'], it['libelle'],
             it['due_date'], it['amount'], sched['annee_scolaire']))
        total_inserted += it['amount']
    conn.commit()
    _log_tariff_audit('apply_to_student', 'tariff_schedules', id,
                      json.dumps({'student_id': student_id, 'category': sched['category']}, ensure_ascii=False),
                      json.dumps({'nb_items': len(items), 'total': total_inserted}, ensure_ascii=False))
    flash(f'Échéancier appliqué à l\'enfant (objet {len(items)} échéances, '
          f'{total_inserted:,.0f} FCFA).', 'success')
    return redirect(url_for('accounting.echeanciers'))

# Printemps 2026 — Référentiel financier « Tarifs & Échéanciers »
# ── Échéanciers référentiels (par niveau + prestation + année scolaire) ──

def _log_tariff_audit(action, entity_type, entity_id, old_value=None, new_value=None):
    user = session.get('user', {})
    try:
        conn = get_db()
        conn.execute(
            "INSERT INTO tariff_audit(school_id, action, entity_type, entity_id, user_name, old_value, new_value) VALUES (?,?,?,?,?,?,?)",
            (user.get('school_id', 1), action, entity_type, entity_id, user.get('full_name'), old_value, new_value))
        conn.commit()
    except Exception:
        pass


def _tariffs_options():
    """Prestations / catégories disponibles (depuis la liste scolaires + fixe)."""
    perms = school_tariffs = {}
    try:
        conn = get_db()
        rows = conn.execute("SELECT DISTINCT category, label, amount, period FROM school_tariffs WHERE school_id=? AND is_archived=0 ORDER BY category, label",
                            (session['user']['school_id'],)).fetchall()
        perms = {r['category']: r['label'] for r in rows}
    except Exception:
        pass
    return perms

from flask import Blueprint, render_template, session, request
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from datetime import date, datetime, timedelta

dashboard_bp = Blueprint('dashboard', __name__)

def _trend(current, previous):
    if previous and previous > 0:
        return round(((current - previous) / previous) * 100, 1)
    return None

def _fmt(amount):
    return "{:,.0f}".format(amount or 0)

def _short_date(value):
    if not value:
        return ''
    return str(value)[:16]

WEEKDAYS_FR = {0: 'Lundi', 1: 'Mardi', 2: 'Mercredi', 3: 'Jeudi', 4: 'Vendredi', 5: 'Samedi', 6: 'Dimanche'}
MONTHS_FR = {1: 'Janv', 2: 'Fevr', 3: 'Mars', 4: 'Avr', 5: 'Mai', 6: 'Juin', 7: 'Juil', 8: 'Aout', 9: 'Sept', 10: 'Oct', 11: 'Nov', 12: 'Dec'}
MONTHS_FR_FULL = {1: 'janvier', 2: 'fevrier', 3: 'mars', 4: 'avril', 5: 'mai', 6: 'juin', 7: 'juillet', 8: 'aout', 9: 'septembre', 10: 'octobre', 11: 'novembre', 12: 'decembre'}
METHOD_LABELS = {'especes': 'Especes', 'wave': 'Wave', 'orange_money': 'Orange Money', 'mtn_money': 'MTN Mobile Money', 'card': 'Carte', 'mobile': 'Mobile Money', 'virement': 'Virement', 'cheque': 'Cheque'}

@dashboard_bp.route('/')
@dashboard_bp.route('/dashboard')
@login_required
@permission_required('dashboard.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    now = datetime.now()
    today = date.today().isoformat()
    current_month = date.today().strftime('%Y-%m')
    last_month = date.today().replace(day=1).replace(month=date.today().month - 1 if date.today().month > 1 else 12).strftime('%Y-%m') if date.today().month > 1 else None

    hour = now.hour
    if hour < 11:
        greeting = 'Bonjour'
    elif hour < 18:
        greeting = 'Bon apres-midi'
    else:
        greeting = 'Bonsoir'
    d = date.today()
    today_fr = f"{WEEKDAYS_FR[d.weekday()]} {d.day} {MONTHS_FR_FULL[d.month]} {d.year}"
    weekday_fr = WEEKDAYS_FR[d.weekday()]

    students_count = conn.execute("SELECT COUNT(*) FROM students WHERE school_id = ?", (school_id,)).fetchone()[0]
    parents_count = conn.execute("SELECT COUNT(*) FROM parents WHERE school_id = ?", (school_id,)).fetchone()[0]
    staff_count = conn.execute("SELECT COUNT(*) FROM staff WHERE school_id = ?", (school_id,)).fetchone()[0]
    pending_admissions = conn.execute("SELECT COUNT(*) FROM admissions WHERE status = 'pending' AND school_id = ?", (school_id,)).fetchone()[0]
    total_revenue = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE school_id = ?", (school_id,)).fetchone()[0]

    males = conn.execute("SELECT COUNT(*) FROM students WHERE school_id = ? AND gender = 'garcon'", (school_id,)).fetchone()[0]
    females = conn.execute("SELECT COUNT(*) FROM students WHERE school_id = ? AND gender = 'fille'", (school_id,)).fetchone()[0]
    class_count = conn.execute("SELECT COUNT(DISTINCT class_name) FROM students WHERE school_id = ?", (school_id,)).fetchone()[0]

    today_present = conn.execute("SELECT COUNT(*) FROM staff_pointage WHERE school_id = ? AND date = ? AND status = 'present'", (school_id, today)).fetchone()[0]
    today_late = conn.execute("SELECT COUNT(*) FROM staff_pointage WHERE school_id = ? AND date = ? AND status = 'late'", (school_id, today)).fetchone()[0]
    today_absent = conn.execute("SELECT COUNT(*) FROM staff_pointage WHERE school_id = ? AND date = ? AND status = 'absent'", (school_id, today)).fetchone()[0]
    today_events = conn.execute("SELECT * FROM activities WHERE school_id = ? AND date = ? ORDER BY title LIMIT 5", (school_id, today)).fetchall()
    upcoming_events = conn.execute("SELECT * FROM activities WHERE school_id = ? AND date > ? ORDER BY date ASC LIMIT 5", (school_id, today)).fetchall()
    today_planning = conn.execute("SELECT * FROM planning WHERE school_id = ? AND day_of_week = ? ORDER BY time_start", (school_id, weekday_fr)).fetchall()

    presence_row = conn.execute(
        "SELECT COALESCE(SUM(presence), 0) as present, COUNT(*) as total FROM daily_reports WHERE school_id = ? AND report_date = ?",
        (school_id, today),
    ).fetchone()
    presence_rate = round((presence_row['present'] / presence_row['total']) * 100, 1) if presence_row['total'] else None
    students_absent_today = conn.execute("SELECT COUNT(*) FROM daily_reports WHERE school_id = ? AND report_date = ? AND presence = 0", (school_id, today)).fetchone()[0]

    revenue_this_month = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE school_id = ? AND strftime('%Y-%m', payment_date) = ?", (school_id, current_month)).fetchone()[0]
    revenue_last_month = 0
    if last_month:
        revenue_last_month = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE school_id = ? AND strftime('%Y-%m', payment_date) = ?", (school_id, last_month)).fetchone()[0]
    payments_count_month = conn.execute("SELECT COUNT(*) FROM payments WHERE school_id = ? AND strftime('%Y-%m', payment_date) = ?", (school_id, current_month)).fetchone()[0]
    admissions_this_month = conn.execute("SELECT COUNT(*) FROM admissions WHERE school_id = ? AND strftime('%Y-%m', created_at) = ? AND status = 'approved'", (school_id, current_month)).fetchone()[0]
    admissions_last_month = 0
    if last_month:
        admissions_last_month = conn.execute("SELECT COUNT(*) FROM admissions WHERE school_id = ? AND strftime('%Y-%m', created_at) = ? AND status = 'approved'", (school_id, last_month)).fetchone()[0]

    pending_appointments = conn.execute("SELECT COUNT(*) FROM appointments WHERE school_id = ? AND status = 'pending'", (school_id,)).fetchone()[0]
    unread_messages = conn.execute("SELECT COUNT(*) FROM messages WHERE school_id = ? AND is_read = 0 AND sender_role = 'parent'", (school_id,)).fetchone()[0]
    unread_messages += conn.execute("SELECT COUNT(*) FROM staff_messages WHERE school_id = ? AND is_read = 0 AND sender_role = 'staff'", (school_id,)).fetchone()[0]
    pending_payment_requests = conn.execute("SELECT COUNT(*) FROM payment_requests WHERE school_id = ? AND status = 'pending'", (school_id,)).fetchone()[0]
    stock_alerts = conn.execute("SELECT COUNT(*) FROM stock_products WHERE school_id = ? AND quantity <= alert_threshold", (school_id,)).fetchone()[0]

    unpaid_amount = conn.execute("SELECT COALESCE(SUM(amount_ttc - amount_paid), 0) FROM supplier_invoices WHERE school_id = ? AND status IN ('impayee', 'partielle')", (school_id,)).fetchone()[0]
    unpaid_students = conn.execute(
        "SELECT COUNT(*) FROM students s WHERE s.school_id = ? AND s.full_name NOT IN (SELECT DISTINCT student_name FROM payments WHERE school_id = ? AND student_name IS NOT NULL)",
        (school_id, school_id),
    ).fetchone()[0]

    finance_revenue_month = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id = ? AND entry_type = 'revenue' AND substr(entry_date, 1, 7) = ?", (school_id, current_month)).fetchone()[0]
    if not finance_revenue_month:
        finance_revenue_month = revenue_this_month
    finance_expense_month = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_entries WHERE school_id = ? AND entry_type = 'expense' AND substr(entry_date, 1, 7) = ?", (school_id, current_month)).fetchone()[0]
    cash_balance = conn.execute("SELECT COALESCE(SUM(balance), 0) FROM accounting_cash_accounts WHERE school_id = ?", (school_id,)).fetchone()[0]
    bank_balance = conn.execute("SELECT COALESCE(SUM(balance), 0) FROM bank_accounts WHERE school_id = ? AND is_active = 1", (school_id,)).fetchone()[0]
    finance_treasury = cash_balance + bank_balance
    pending_expenses = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM accounting_expenses WHERE school_id = ? AND status NOT IN ('paid', 'rejected')", (school_id,)).fetchone()[0]

    students_by_class = conn.execute(
        "SELECT class_name, COUNT(*) as count FROM students WHERE school_id = ? GROUP BY class_name ORDER BY class_name",
        (school_id,),
    ).fetchall()

    monthly_rows = conn.execute(
        "SELECT strftime('%Y-%m', payment_date) as ym, COALESCE(SUM(amount), 0) as total FROM payments WHERE school_id = ? AND payment_date IS NOT NULL GROUP BY ym ORDER BY ym",
        (school_id,),
    ).fetchall()
    monthly_map = {r['ym']: r['total'] for r in monthly_rows}
    revenue_labels, revenue_data = [], []
    for k in range(5, -1, -1):
        mm = d.month - k
        yy = d.year
        if mm <= 0:
            mm += 12
            yy -= 1
        revenue_labels.append(MONTHS_FR[mm])
        revenue_data.append(monthly_map.get(f"{yy:04d}-{mm:02d}", 0))

    payment_methods = conn.execute(
        "SELECT payment_method, COALESCE(SUM(amount), 0) as total, COUNT(*) as count FROM payments WHERE school_id = ? GROUP BY payment_method ORDER BY total DESC",
        (school_id,),
    ).fetchall()
    payment_methods = [{'method': METHOD_LABELS.get(r['payment_method'], r['payment_method']), 'total': r['total'], 'count': r['count']} for r in payment_methods]

    staff_week = []
    for k in range(6, -1, -1):
        day = date.today() - timedelta(days=k)
        cnt = conn.execute("SELECT COUNT(*) FROM staff_pointage WHERE school_id = ? AND date = ? AND status = 'present'", (school_id, day.isoformat())).fetchone()[0]
        staff_week.append({'day': WEEKDAYS_FR[day.weekday()][:3], 'present': cnt})

    recent_admissions = conn.execute(
        "SELECT * FROM admissions WHERE school_id = ? ORDER BY created_at DESC LIMIT 5",
        (school_id,),
    ).fetchall()
    recent_payments = conn.execute(
        "SELECT * FROM payments WHERE school_id = ? ORDER BY payment_date DESC LIMIT 5",
        (school_id,),
    ).fetchall()

    feed = []
    for p in recent_payments[:3]:
        feed.append({'icon': 'credit-card', 'color': '#4F46E5', 'bg': '#EEF2FF', 'label': 'Paiement recu', 'text': f"{p['parent_name']} - {_fmt(p['amount'])} FCFA", 'time': _short_date(p['payment_date']), 'link': '/billing'})
    for a in recent_admissions[:3]:
        feed.append({'icon': 'user-plus', 'color': '#E8600A', 'bg': '#FFF1E6', 'label': 'Inscription', 'text': f"{a['student_name']} - {a['class_name']}", 'time': _short_date(a['created_at']), 'link': '/admissions'})
    for m in conn.execute("SELECT * FROM messages WHERE school_id = ? AND is_read = 0 AND sender_role = 'parent' ORDER BY created_at DESC LIMIT 3", (school_id,)).fetchall():
        feed.append({'icon': 'message-square', 'color': '#16A34A', 'bg': '#ECFDF5', 'label': 'Message parent', 'text': m['subject'], 'time': _short_date(m['created_at']), 'link': '/messaging'})
    for s in conn.execute("SELECT * FROM suggestions WHERE school_id = ? ORDER BY created_at DESC LIMIT 2", (school_id,)).fetchall():
        feed.append({'icon': 'lightbulb', 'color': '#F59E0B', 'bg': '#FEF3C7', 'label': 'Suggestion', 'text': (s['content'] or '')[:80], 'time': _short_date(s['created_at']), 'link': '/messaging'})
    for ap in conn.execute("SELECT a.*, p.full_name as parent_name FROM appointments a JOIN parents p ON p.id = a.parent_id WHERE a.school_id = ? AND a.status = 'pending' ORDER BY a.created_at DESC LIMIT 3", (school_id,)).fetchall():
        feed.append({'icon': 'calendar-check', 'color': '#DC2626', 'bg': '#FEF2F2', 'label': 'Rendez-vous', 'text': f"{ap['parent_name']} - {ap['student_name'] or ''}", 'time': _short_date(ap['created_at']), 'link': '/appointments'})
    feed.sort(key=lambda x: x['time'], reverse=True)
    feed = feed[:10]

    alerts = []
    if pending_admissions:
        alerts.append({'niveau': 'info', 'icon': 'user-plus', 'message': f"{pending_admissions} demande(s) d'inscription en attente de validation", 'link': '/admissions'})
    if pending_appointments:
        alerts.append({'niveau': 'warning', 'icon': 'calendar-clock', 'message': f"{pending_appointments} rendez-vous parent en attente", 'link': '/appointments'})
    if pending_payment_requests:
        alerts.append({'niveau': 'warning', 'icon': 'wallet', 'message': f"{pending_payment_requests} demande(s) de paiement en ligne a traiter", 'link': '/paiements/requetes'})
    if stock_alerts:
        alerts.append({'niveau': 'warning', 'icon': 'package-minus', 'message': f"{stock_alerts} produit(s) en stock bas", 'link': '/stock/products'})
    if unread_messages:
        alerts.append({'niveau': 'info', 'icon': 'inbox', 'message': f"{unread_messages} message(s) non lu(s) des parents", 'link': '/messaging'})
    if unpaid_students:
        alerts.append({'niveau': 'danger', 'icon': 'alert-triangle', 'message': f"{unpaid_students} eleve(s) sans paiement enregistre", 'link': '/accounting'})
    if unpaid_amount:
        alerts.append({'niveau': 'danger', 'icon': 'receipt-text', 'message': f"{_fmt(unpaid_amount)} FCFA de factures fournisseurs impayees", 'link': '/accounting'})

    geo_distribution = conn.execute(
        "SELECT p.address as address, COUNT(s.id) as student_count FROM students s JOIN parents p ON p.id = s.parent_id WHERE s.school_id = ? AND p.address IS NOT NULL AND TRIM(p.address) != '' GROUP BY p.address ORDER BY student_count DESC LIMIT 10",
        (school_id,),
    ).fetchall()
    geo_distribution = [dict(r) for r in geo_distribution]
    geo_max = max((g['student_count'] for g in geo_distribution), default=0)

    return render_template('dashboard.html',
        user=user,
        settings=settings,
        initials=get_user_initials(user['full_name']),
        page_title='Centre de pilotage',
        today=today,
        today_fr=today_fr,
        weekday_fr=weekday_fr,
        greeting=greeting,
        students_count=students_count,
        parents_count=parents_count,
        staff_count=staff_count,
        pending_admissions=pending_admissions,
        total_revenue=total_revenue,
        males=males,
        females=females,
        class_count=class_count,
        today_present=today_present,
        today_late=today_late,
        today_absent=today_absent,
        today_events=[dict(r) for r in today_events],
        upcoming_events=[dict(r) for r in upcoming_events],
        today_planning=[dict(r) for r in today_planning],
        presence_rate=presence_rate,
        students_absent_today=students_absent_today,
        revenue_this_month=revenue_this_month,
        revenue_last_month=revenue_last_month,
        revenue_trend=_trend(revenue_this_month, revenue_last_month),
        payments_count_month=payments_count_month,
        admissions_this_month=admissions_this_month,
        admissions_last_month=admissions_last_month,
        admissions_trend=_trend(admissions_this_month, admissions_last_month),
        pending_appointments=pending_appointments,
        unread_messages=unread_messages,
        pending_payment_requests=pending_payment_requests,
        stock_alerts=stock_alerts,
        unpaid_amount=unpaid_amount,
        unpaid_students=unpaid_students,
        finance_revenue_month=finance_revenue_month,
        finance_expense_month=finance_expense_month,
        finance_treasury=finance_treasury,
        pending_expenses=pending_expenses,
        students_by_class=[dict(r) for r in students_by_class],
        revenue_labels=revenue_labels,
        revenue_data=revenue_data,
        payment_methods=payment_methods,
        staff_week=staff_week,
        recent_admissions=[dict(r) for r in recent_admissions],
        recent_payments=[dict(r) for r in recent_payments],
        activity_feed=feed,
        alerts=alerts,
        geo_distribution=geo_distribution,
        geo_max=geo_max,
    )


@dashboard_bp.route('/recherche')
@login_required
def recherche():
    q = request.args.get('q', '').strip()
    school_id = session['user']['school_id']
    user = session['user']
    settings = fetch_settings(school_id)
    conn = get_db()

    students = []
    parents = []
    staff = []

    if q:
        pattern = f'%{q}%'
        students = [dict(r) for r in conn.execute(
            "SELECT id, full_name, class_name, matricule FROM students WHERE school_id = ? AND (full_name LIKE ? OR matricule LIKE ?) LIMIT 10",
            (school_id, pattern, pattern)
        ).fetchall()]
        parents = [dict(r) for r in conn.execute(
            "SELECT id, full_name, phone, email FROM parents WHERE school_id = ? AND (full_name LIKE ? OR phone LIKE ? OR email LIKE ?) LIMIT 10",
            (school_id, pattern, pattern, pattern)
        ).fetchall()]
        staff = [dict(r) for r in conn.execute(
            "SELECT id, full_name, position, department FROM staff WHERE school_id = ? AND (full_name LIKE ? OR position LIKE ?) LIMIT 10",
            (school_id, pattern, pattern)
        ).fetchall()]

    return render_template('recherche.html',
        user=user, settings=settings, initials=get_user_initials(user['full_name']),
        page_title='Recherche', q=q,
        students=students, parents=parents, staff=staff)

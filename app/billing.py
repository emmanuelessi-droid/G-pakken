import calendar
import datetime
from collections import OrderedDict

# ─── Année scolaire ────────────────────────────────────────────────────────
def current_annee_scolaire():
    y, m = datetime.date.today().year, datetime.date.today().month
    if m >= 9:
        return f"{y}-{y + 1}"
    return f"{y - 1}-{y}"


def school_month_dates(annee_scolaire):
    """12 dates d'échéance (10 du mois), septembre → août."""
    start = int(annee_scolaire.split('-')[0])
    out = []
    for i in range(12):
        mnum = ((9 + i - 1) % 12) + 1
        year = start if mnum >= 9 else start + 1
        last = calendar.monthrange(year, mnum)[1]
        out.append(f"{year:04d}-{mnum:02d}-{min(10, last):02d}")
    return out


# ─── Service (caisse / comptabilité) ──────────────────────────────────────
def class_service(class_name):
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
    if any(k in cn for k in ('cp', 'ce1', 'ce2', 'cm1', 'cm2', 'ci', 'primaire', 'cours preparatoire',
                             'cours elementaire', 'cours moyen', 'ce', 'cm')):
        return 'Primaire'
    return 'General'


# ─── Tarifs ────────────────────────────────────────────────────────────────
CATEGORY_KEYS = {
    'scolarite': ('scolar', 'frais de scolarité', 'frais de scolarite', 'ecole', 'pension'),
    'cantine': ('cantine', 'restauration', 'repas'),
    'transport': ('transport', 'bus', 'navette', 'scolaire'),
    'tenue': ('tenue', 'uniforme', 'tenues', 'maillot'),
    'autres': ('activite', 'extrascolaire', 'excursion', 'assurance', 'kit', 'autres', 'autre'),
}

# Durées scolaires de référence pour annualiser les tarifs « Jour » / « Semaine ».
JOURS_SCOLAIRES_AN = 176   # ≈ 36 semaines × 5 jours (cantine/transport 1×/jour)
SEMAINES_SCOLAIRES_AN = 36

PERIOD_MULT = {'mensuel': 12, 'trimestriel': 4, 'semestriel': 2, 'annuel': 1, 'ponctuel': 1,
               'jour': JOURS_SCOLAIRES_AN, 'semaine': SEMAINES_SCOLAIRES_AN}


def annual_tarifs(conn, school_id):
    """Montants annuels par catégorie agrégés depuis school_tariffs."""
    rows = conn.execute(
        "SELECT category, label, amount, period FROM school_tariffs WHERE school_id = ?", (school_id,)
    ).fetchall()
    out = {'scolarite': 0.0, 'cantine': 0.0, 'transport': 0.0, 'tenue': 0.0, 'autres': 0.0}
    for r in rows:
        cat = (r['category'] or '').lower()
        label = (r['label'] or '').lower()
        mult = PERIOD_MULT.get((r['period'] or '').lower(), 1)
        matched = None
        for key, needles in CATEGORY_KEYS.items():
            if any(n in cat for n in needles) or any(n in label for n in needles):
                matched = key
                break
        if not matched:
            matched = 'autres'
        out[matched] += float(r['amount'] or 0) * mult
    return {k: round(v, 2) for k, v in out.items()}


def total_annual(tarifs):
    return round(sum(tarifs.values()), 2)


# ─── Inscriptions (enrollments) ────────────────────────────────────────────
def create_enrollment(conn, school_id, student_id, annee_scolaire, admission_id=None,
                      created_by=None, class_name=None, tarifs=None, override=True):
    """Crée l'inscription (idempotent par (student_id, annee_scolaire))."""
    row = conn.execute(
        "SELECT * FROM student_enrollments WHERE student_id = ? AND annee_scolaire = ?",
        (student_id, annee_scolaire),
    ).fetchone()
    if row:
        if override and tarifs is not None:
            conn.execute("""
                UPDATE student_enrollments SET tarif_scolarite=?, tarif_cantine=?, tarif_transport=?,
                tarif_tenue=?, tarif_autres=?, class_name=?, status='active'
                WHERE id=?""",
                         (tarifs['scolarite'], tarifs['cantine'], tarifs['transport'],
                          tarifs['tenue'], tarifs['autres'], class_name, row['id']))
        return row['id']
    if tarifs is None:
        tarifs = annual_tarifs(conn, school_id)
    if class_name is None:
        st = conn.execute("SELECT class_name FROM students WHERE id = ?", (student_id,)).fetchone()
        class_name = st['class_name'] if st else None
    cur = conn.execute("""
        INSERT INTO student_enrollments
        (school_id, student_id, admission_id, annee_scolaire, class_name, education_type, status,
         tarif_scolarite, tarif_cantine, tarif_transport, tarif_tenue, tarif_autres, created_by)
        VALUES (?,?,?,?,?,?, 'active',?,?,?,?,?,?)""",
                       (school_id, student_id, admission_id, annee_scolaire, class_name,
                        'normal', tarifs['scolarite'], tarifs['cantine'], tarifs['transport'],
                        tarifs['tenue'], tarifs['autres'], created_by))
    return cur.lastrowid


def generate_installments(conn, school_id, enrollment_id, annee_scolaire, student_id):
    """Échéances par catégorie (scolarité/cantine/transport/tenue/autres).

    Chaque catégorie génère « nb_echances_cat » échéances (défaut 12) dès que
    son tarif annuel est > 0, libellé préfixé par la catégorie (Éch. i/n).
    Numérotation globale par inscription (UNIQUE(enrollment_id, numero)).
    Idempotent."""
    has = conn.execute(
        "SELECT COUNT(*) AS c FROM payment_installments WHERE enrollment_id = ?", (enrollment_id,)
    ).fetchone()['c']
    if has:
        return 0
    enr = conn.execute("SELECT * FROM student_enrollments WHERE id = ?", (enrollment_id,)).fetchone()
    if not enr:
        return 0

    cats = [('Scolarité', 'scolarite', 'tarif_scolarite', 'nb_echances_scolarite'),
            ('Cantine', 'cantine', 'tarif_cantine', 'nb_echances_cantine'),
            ('Transport', 'transport', 'tarif_transport', 'nb_echances_transport'),
            ('Tenues', 'tenue', 'tarif_tenue', 'nb_echances_tenue'),
            ('Autres', 'autres', 'tarif_autres', 'nb_echances_autres')]
    dates = school_month_dates(annee_scolaire)
    num = 0
    for label, cat, amount_col, nb_col in cats:
        annual = float(enr[amount_col] or 0)
        if annual <= 0:
            continue
        nb = int(enr[nb_col] or 12)
        if nb < 1:
            nb = 12
        per = round(annual / nb, 2)
        for i in range(min(nb, 12)):
            d = dates[i % 12]
            num += 1
            conn.execute("""
                INSERT INTO payment_installments
                (school_id, enrollment_id, student_id, annee_scolaire, numero, libelle, due_date, amount, category)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                         (school_id, enrollment_id, student_id, annee_scolaire, num,
                          f"{label} — Éch. {i + 1}/{nb}", d, per, cat))
    return num


def reset_installments(conn, school_id, enrollment_id, annee_scolaire, student_id):
    conn.execute("DELETE FROM payment_installments WHERE enrollment_id = ?", (enrollment_id,))
    return generate_installments(conn, school_id, enrollment_id, annee_scolaire, student_id)


# ─── Suivi (échéancier, soldes, statuts) ────────────────────────────────────
def installments_state(conn, enrollment_id):
    """Liste des échéances avec payé/reste/statut (paiements validés uniquement)."""
    rows = conn.execute(
        "SELECT * FROM payment_installments WHERE enrollment_id = ? ORDER BY numero", (enrollment_id,)
    ).fetchall()
    out = []
    today = datetime.date.today().isoformat()
    for r in rows:
        paid = conn.execute("""
            SELECT COALESCE(SUM(a.amount),0) AS s FROM student_payment_allocations a
            JOIN student_payments p ON p.id = a.payment_id
            WHERE a.installment_id = ? AND p.status = 'validated'""", (r['id'],)).fetchone()['s']
        reste = round(float(r['amount']) - float(paid), 2)
        statut = 'paye' if reste <= 0 else ('retard' if str(r['due_date']) < today else
                                            'a_venir' if str(r['due_date']) > today else 'a_venir')
        out.append({
            'id': r['id'], 'numero': r['numero'], 'libelle': r['libelle'],
            'due_date': r['due_date'], 'amount': float(r['amount']), 'paid': float(paid),
            'reste': max(0.0, reste), 'statut': statut,
        })
    days_to = None
    for it in out:
        if it['reste'] > 0:
            days_to = (datetime.date.fromisoformat(it['due_date']) - datetime.date.today()).days
            break
    return out, days_to


def paid_totals(conn, enrollment_id):
    p = conn.execute("""
        SELECT COALESCE(SUM(amount_scolarite),0) AS scolarite, COALESCE(SUM(amount_cantine),0) AS cantine,
               COALESCE(SUM(amount_transport),0) AS transport, COALESCE(SUM(amount_tenue),0) AS tenue,
               COALESCE(SUM(amount_autres),0) AS autres FROM student_payments
        WHERE enrollment_id = ? AND status = 'validated'""", (enrollment_id,)).fetchone()
    return {'scolarite': float(p['scolarite']), 'cantine': float(p['cantine']),
            'transport': float(p['transport']), 'tenue': float(p['tenue']), 'autres': float(p['autres'])}


def enrollment_followup(conn, enrollment_id):
    enr = conn.execute("SELECT * FROM student_enrollments WHERE id = ?", (enrollment_id,)).fetchone()
    if not enr:
        return None
    tarifs = {'scolarite': float(enr['tarif_scolarite']), 'cantine': float(enr['tarif_cantine']),
              'transport': float(enr['tarif_transport']), 'tenue': float(enr['tarif_tenue']),
              'autres': float(enr['tarif_autres'])}
    total = total_annual(tarifs)
    paid = paid_totals(conn, enrollment_id)
    paid_total = round(paid['scolarite'] + paid['cantine'] + paid['transport'] + paid['tenue'] + paid['autres'], 2)
    reste = round(total - paid_total, 2)
    inst, days_to = installments_state(conn, enrollment_id)
    next_inst = next((x for x in inst if x['reste'] > 0), None)
    scolarite_rest = round(tarifs['scolarite'] - paid['scolarite'], 2)
    return {
        'id': enr['id'], 'school_id': enr['school_id'], 'student_id': enr['student_id'],
        'admission_id': enr['admission_id'], 'annee_scolaire': enr['annee_scolaire'],
        'class_name': enr['class_name'], 'status': enr['status'], 'tarifs': tarifs,
        'total': total, 'paid': paid, 'paid_total': paid_total, 'reste': reste,
        'scolarite_reste': scolarite_rest, 'installments': inst, 'next_installment': next_inst,
        'days_to_next': days_to,
    }


def billing_status(followup):
    """Statut global d'un enfant (Paiements, section 2)."""
    if followup is None:
        return 'Non payé'
    if followup['total'] <= 0:
        return 'Non payé'
    if followup['paid_total'] <= 0:
        return 'Non payé'
    if followup['reste'] <= 0:
        return 'Entièrement payé'
    nxt = followup['next_installment']
    if nxt and followup['days_to_next'] is not None and followup['days_to_next'] < 0:
        return 'Échéance en retard'
    if nxt and followup['days_to_next'] is not None and followup['days_to_next'] <= 3:
        return 'Échéance proche'
    if followup['paid_total'] > 0:
        return 'À jour'
    return 'Partiellement payé'


# ─── Paiements ─────────────────────────────────────────────────────────────
def payment_reference(conn, school_id, annee_scolaire):
    year = annee_scolaire.split('-')[0]
    n = conn.execute(
        "SELECT COUNT(*) AS c FROM student_payments WHERE school_id = ? AND reference LIKE ?",
        (school_id, f"SP-{year}-%"),
    ).fetchone()['c']
    seq = '0001'
    while True:
        ref = f"SP-{year}-{seq}"
        if not conn.execute("SELECT id FROM student_payments WHERE school_id = ? AND reference = ?",
                            (school_id, ref)).fetchone():
            return ref
        seq = str(int(seq) + 1).zfill(4)


def create_payment(conn, school_id, student_id, parent_id, enrollment_id, annee_scolaire,
                   amount, split, payment_method, payment_date, created_by, created_by_id,
                   notes=''):
    ref = payment_reference(conn, school_id, annee_scolaire)
    cur = conn.execute("""
        INSERT INTO student_payments
        (school_id, student_id, parent_id, enrollment_id, annee_scolaire, reference, amount,
         amount_scolarite, amount_cantine, amount_transport, amount_tenue, amount_autres,
         payment_method, payment_date, status, created_by, created_by_id, notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'pending', ?,?,?)""",
                       (school_id, student_id, parent_id, enrollment_id, annee_scolaire, ref,
                        amount, split['scolarite'], split['cantine'], split['transport'],
                        split['tenue'], split['autres'], payment_method, payment_date,
                        created_by, created_by_id, notes))
    return cur.lastrowid


def validate_split(total, split):
    """Retourne (ok, message). Somme des répartitions == total."""
    s = round(split['scolarite'] + split['cantine'] + split['transport'] + split['tenue'] + split['autres'], 2)
    if s != round(float(total), 2):
        return False, 'La répartition (scolarité + cantine + transport + tenue + autres) doit être égale au montant total.'
    return True, ''


def apply_allocations(conn, payment_id):
    """Alloue chaque part (scolarité/cantine/transport/tenue/autres) aux échéances
    les plus anciennes non soldées DE SA CATÉGORIE. Idempotent par ligne."""
    p = conn.execute("SELECT * FROM student_payments WHERE id = ?", (payment_id,)).fetchone()
    if not p:
        return
    for cat, col in (('scolarite', 'amount_scolarite'), ('cantine', 'amount_cantine'),
                     ('transport', 'amount_transport'), ('tenue', 'amount_tenue'),
                     ('autres', 'amount_autres')):
        montant = float(p[col] or 0)
        if montant <= 0:
            continue
        # Échéances de la catégorie, puis toutes si aucune (repli)
        rows = conn.execute("""
            SELECT i.id FROM payment_installments i
            WHERE i.enrollment_id = ? AND COALESCE(i.category,'scolarite') = ?
            ORDER BY i.numero""", (p['enrollment_id'], cat)).fetchall()
        if not rows:
            rows = conn.execute("""
                SELECT i.id FROM payment_installments i
                WHERE i.enrollment_id = ? ORDER BY i.numero""", (p['enrollment_id'],)).fetchall()
        for row in rows:
            if montant <= 0:
                break
            inst = row['id']
            paid = conn.execute("""
                SELECT COALESCE(SUM(a.amount),0) AS s FROM student_payment_allocations a
                JOIN student_payments pp ON pp.id = a.payment_id
                WHERE a.installment_id = ? AND pp.status = 'validated'""", (inst,)).fetchone()['s']
            reste = round(float(conn.execute("SELECT amount FROM payment_installments WHERE id = ?",
                                             (inst,)).fetchone()['amount']) - float(paid), 2)
            if reste <= 0:
                continue
            take = min(montant, reste)
            conn.execute("INSERT INTO student_payment_allocations (payment_id, installment_id, amount) VALUES (?,?,?)",
                         (payment_id, inst, take))
            montant = round(montant - take, 2)


def get_cash_account(conn, school_id, service):
    if service:
        row = conn.execute("SELECT id FROM accounting_cash_accounts WHERE school_id = ? AND service = ?",
                           (school_id, service)).fetchone()
        if row:
            return row['id']
    row = conn.execute("SELECT id FROM accounting_cash_accounts WHERE school_id = ? AND is_main = 1",
                       (school_id,)).fetchone()
    return row['id'] if row else None


def post_to_accounting(conn, school_id, payment):
    """Validation → écriture revenue + incrément caisse."""
    enr = conn.execute("SELECT class_name FROM student_enrollments WHERE id = ?",
                       (payment['enrollment_id'],)).fetchone()
    service = class_service(enr['class_name'] if enr else None)
    detail = _split_detail(payment)
    conn.execute("""
        INSERT INTO accounting_entries
        (school_id, entry_type, category, description, amount, service, reference_id, reference_type, entry_date, created_by)
        VALUES (?, 'revenue', 'Frais de scolarite', ?, ?, ?, ?, 'student_payment', ?, ?)""",
                 (school_id, detail, payment['amount'], service, payment['id'],
                  payment['payment_date'], payment['created_by']))
    account_id = get_cash_account(conn, school_id, service)
    if account_id:
        conn.execute("UPDATE accounting_cash_accounts SET balance = balance + ? WHERE id = ?",
                     (int(round(payment['amount'])), account_id))


def reverse_accounting(conn, school_id, payment, user_name):
    """Annulation → écriture expense compensatoire + décrément caisse."""
    enr = conn.execute("SELECT class_name FROM student_enrollments WHERE id = ?",
                       (payment['enrollment_id'],)).fetchone()
    service = class_service(enr['class_name'] if enr else None)
    conn.execute("""
        INSERT INTO accounting_entries
        (school_id, entry_type, category, description, amount, service, reference_id, reference_type, entry_date, created_by)
        VALUES (?, 'expense', 'Annulations', ?, ?, ?, ?, 'student_payment_cancel', ?, ?)""",
                 (school_id, f"Annulation paiement {payment['reference']} — {_split_detail(payment)}",
                  payment['amount'], service, payment['id'], payment['payment_date'], user_name))
    account_id = get_cash_account(conn, school_id, service)
    if account_id:
        conn.execute("UPDATE accounting_cash_accounts SET balance = balance - ? WHERE id = ?",
                     (int(round(payment['amount'])), account_id))


def _split_detail(payment):
    parts = []
    for k, label in (('amount_scolarite', 'scolarité'), ('amount_cantine', 'cantine'),
                     ('amount_transport', 'transport'), ('amount_tenue', 'tenue'),
                     ('amount_autres', 'autres')):
        v = float(payment[k] or 0)
        if v > 0:
            parts.append(f"{label} {int(round(v))}")
    return f"Paiement {payment['reference']} — " + (', '.join(parts) if parts else 'autre')


# ─── Reçus ─────────────────────────────────────────────────────────────────
def receipt_number(conn, school_id, annee_scolaire):
    year = annee_scolaire.split('-')[0]
    n = conn.execute(
        "SELECT COUNT(*) AS c FROM payment_receipts WHERE school_id = ? AND receipt_number LIKE ?",
        (school_id, f"RC-{year}-%"),
    ).fetchone()['c']
    return f"RC-{year}-{int(n) + 1:04d}"


def create_receipt(conn, school_id, payment, user_name):
    num = receipt_number(conn, school_id, payment['annee_scolaire'])
    cur = conn.execute("""
        INSERT INTO payment_receipts (school_id, payment_id, receipt_number, annee_scolaire, generated_by)
        VALUES (?,?,?,?,?)""",
                       (school_id, payment['id'], num, payment['annee_scolaire'], user_name))
    return cur.lastrowid, num


def receipt_data(conn, school_id, receipt_id):
    r = conn.execute("SELECT * FROM payment_receipts WHERE id = ? AND school_id = ?",
                     (receipt_id, school_id)).fetchone()
    if not r:
        return None
    p = conn.execute("SELECT * FROM student_payments WHERE id = ?", (r['payment_id'],)).fetchone()
    if not p:
        return None
    st = conn.execute("SELECT full_name, class_name, matricule FROM students WHERE id = ?",
                      (p['student_id'],)).fetchone()
    pa = conn.execute("SELECT full_name, phone, email FROM parents WHERE id = ?",
                      (p['parent_id'],)).fetchone()
    school = conn.execute("SELECT name, code, contact_email, phone, address FROM schools WHERE id = ?",
                          (school_id,)).fetchone()
    return {
        'receipt': dict(r),
        'payment': dict(p),
        'student': dict(st) if st else {},
        'parent': dict(pa) if pa else {},
        'school': dict(school) if school else {},
        'amount_words': number_to_words_fr(float(p['amount'])),
    }


# ─── Montant en toutes lettres (français) ──────────────────────────────────
_UNITS = ('', 'un', 'deux', 'trois', 'quatre', 'cinq', 'six', 'sept', 'huit', 'neuf', 'dix',
          'onze', 'douze', 'treize', 'quatorze', 'quinze', 'seize', 'dix-sept', 'dix-huit', 'dix-neuf')
_TENS = ('', 'dix', 'vingt', 'trente', 'quarante', 'cinquante', 'soixante', 'soixante', 'quatre-vingt', 'quatre-vingt')


def _under100(n):
    if n < 20:
        return _UNITS[n]
    t, u = divmod(n, 10)
    if t == 7:
        return _TENS[7] + ('-' + _under100(10 + u) if u else '')
    if t == 9:
        return _TENS[9] + ('-' + _under100(10 + u) if u else '')
    base = _TENS[t]
    if u == 1:
        return base + '-et-un' if t == 8 else base + '-' + _UNITS[1]
    return base + ('-' + _UNITS[u] if u else '')


def _under1000(n):
    h, r = divmod(n, 100)
    if not h:
        return _under100(r)
    if h == 1:
        return 'cent' + (' ' + _under100(r) if r else 's')
    return _UNITS[h] + ' cent' + (' ' + _under100(r) if r else 's' if r == 0 else '')


def number_to_words_fr(amount):
    f = int(round(float(amount)))
    if f == 0:
        return 'Zéro franc'
    groups = []
    parts = []
    x = f
    while x:
        parts.append(x % 1000)
        x //= 1000
    names = ('', 'mille', 'million', 'milliard', 'billion')
    for i in range(len(parts) - 1, -1, -1):
        v = parts[i]
        if not v:
            continue
        word = _under1000(v) if i == 0 or v != 1 else names[i]
        if i == 1 and v == 1:
            word = 'mille'
        elif i > 0:
            word = _under1000(v) + ' ' + names[i] + ('s' if v > 1 and names[i] not in ('mille',) else '')
        groups.append(word)
    text = ' '.join(groups)
    return text[:1].upper() + text[1:] + ' franc CFA'


# ─── Notifications parents ─────────────────────────────────────────────────
def sync_parent_due_notifications(conn, school_id, parent_id):
    """Échéances dues/proches pour les enfants du parent (dédoublonné par ref_key)."""
    today = datetime.date.today()
    children = conn.execute("SELECT id, full_name, class_name FROM students WHERE school_id = ? AND parent_id = ?",
                            (school_id, parent_id)).fetchall()
    for ch in children:
        enr = conn.execute("""
            SELECT id FROM student_enrollments
            WHERE school_id = ? AND student_id = ? AND status = 'active'
            ORDER BY annee_scolaire DESC LIMIT 1""", (school_id, ch['id'])).fetchone()
        if not enr:
            continue
        insts = conn.execute("""
            SELECT i.id, i.due_date, i.amount, i.libelle FROM payment_installments i
            WHERE i.enrollment_id = ? ORDER BY i.numero""", (enr['id'],)).fetchall()
        for it in insts:
            paid = conn.execute("""
                SELECT COALESCE(SUM(a.amount),0) AS s FROM student_payment_allocations a
                JOIN student_payments p ON p.id = a.payment_id
                WHERE a.installment_id = ? AND p.status = 'validated'""", (it['id'],)).fetchone()['s']
            if float(paid) >= float(it['amount']):
                continue
            delta = (datetime.date.fromisoformat(it['due_date']) - today).days
            if delta == 2:
                ref_key = f"due_j2_{it['id']}"
                title = 'Échéance dans 2 jours'
                message = f"{ch['full_name']} — {it['libelle']} ({it['due_date']})"
            elif delta == 1:
                ref_key = f"due_j1_{it['id']}"
                title = 'Échéance demain'
                message = f"{ch['full_name']} — {it['libelle']} ({it['due_date']})"
            elif delta == 0:
                ref_key = f"due_j0_{it['id']}"
                title = 'Échéance aujourd’hui'
                message = f"{ch['full_name']} — {it['libelle']} est exigible aujourd’hui."
            elif delta < 0:
                ref_key = f"due_over_{it['id']}"
                title = 'Échéance arrivée à échéance'
                message = f"{ch['full_name']} — {it['libelle']} du {it['due_date']} reste impayé."
            else:
                continue
            conn.execute("""
                INSERT OR IGNORE INTO parent_notifications
                (school_id, parent_id, student_id, type, title, message, link, ref_key, sent_at)
                VALUES (?,?,?, 'echeance', ?, ?, ?, ?, ?)""",
                         (school_id, parent_id, ch['id'], title, message,
                          f"/parents-space/echeancier/{ch['id']}", ref_key,
                          today.strftime('%Y-%m-%d %H:%M:%S')))
            conn.commit()


def parent_billing_ctx(conn, school_id, parent_id):
    """Résumé par enfant pour l'espace parent."""
    out = []
    children = conn.execute("SELECT id, full_name, class_name, matricule, photo_url FROM students "
                            "WHERE school_id = ? AND parent_id = ? ORDER BY full_name",
                            (school_id, parent_id)).fetchall()
    for ch in children:
        enr = conn.execute("""
            SELECT id FROM student_enrollments WHERE school_id = ? AND student_id = ?
            ORDER BY annee_scolaire DESC LIMIT 1""", (school_id, ch['id'])).fetchone()
        fup = enrollment_followup(conn, enr['id']) if enr else None
        out.append({
            'student': dict(ch),
            'followup': fup,
            'status': billing_status(fup),
        })
    return out
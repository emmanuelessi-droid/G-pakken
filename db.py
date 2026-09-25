import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
import config

def db_connection():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    # En production, plusieurs workers gunicorn ecrivent en meme temps.
    # Sans delai, SQLite leve immediatement "database is locked" ; on laisse
    # donc la transaction attendre jusqu'a 10 s avant d'echouer.
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def fetch_settings(conn, school_id=1):
    rows = conn.execute("SELECT key, value FROM settings WHERE school_id = ? ORDER BY key", (school_id,)).fetchall()
    settings = {row["key"]: row["value"] for row in rows}
    school = conn.execute("SELECT name, contact_email, contact_phone, address FROM schools WHERE id = ?", (school_id,)).fetchone()
    school_name = school["name"] if school else "Maison Pakken"
    defaults = {
        "school_name": school_name,
        "school_slogan": "Excellence, discipline et accompagnement familial",
        "school_email": school["contact_email"] if school else "",
        "school_phone": school["contact_phone"] if school else "",
        "school_address": school["address"] if school else "",
        "school_year": "2025-2026",
    }
    for key, default in defaults.items():
        if not settings.get(key):
            settings[key] = default
    return settings


def init_db():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    conn = db_connection()
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS schools (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            code TEXT NOT NULL UNIQUE,
            contact_email TEXT,
            contact_phone TEXT,
            address TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        );

        CREATE TABLE IF NOT EXISTS parents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            full_name TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            address TEXT,
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            username TEXT NOT NULL,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('superadmin', 'admin', 'parent', 'staff')),
            linked_parent_id INTEGER,
            linked_staff_id INTEGER,
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(linked_parent_id) REFERENCES parents(id),
            FOREIGN KEY(linked_staff_id) REFERENCES staff(id)
        );

        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            full_name TEXT NOT NULL,
            class_name TEXT NOT NULL,
            birth_date TEXT,
            gender TEXT,
            parent_id INTEGER NOT NULL,
            photo_url TEXT,
            matricule TEXT,
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(parent_id) REFERENCES parents(id)
        );

        CREATE TABLE IF NOT EXISTS staff (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            full_name TEXT NOT NULL,
            position TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            photo_url TEXT,
            last_name TEXT,
            first_name TEXT,
            birth_date TEXT,
            address TEXT,
            marital_status TEXT,
            children_count INTEGER DEFAULT 0,
            spouse_name TEXT,
            social_security TEXT,
            disability TEXT,
            disability_details TEXT,
            department TEXT,
            qualification TEXT,
            contract_type TEXT,
            contract_details TEXT,
            monthly_salary TEXT,
            last_diploma TEXT,
            emergency_name TEXT,
            emergency_contact TEXT,
            emergency_relationship TEXT,
            matricule TEXT,
            parent_id INTEGER,
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(parent_id) REFERENCES parents(id)
        );

        CREATE TABLE IF NOT EXISTS gallery (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            image_url TEXT NOT NULL,
            description TEXT,
            category TEXT NOT NULL DEFAULT 'Autres',
            school_year TEXT DEFAULT '2025-2026',
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS settings (
            school_id INTEGER NOT NULL DEFAULT 1,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            PRIMARY KEY (school_id, key),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS space_bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            client_name TEXT NOT NULL,
            client_phone TEXT NOT NULL,
            client_email TEXT,
            event_type TEXT NOT NULL,
            event_date TEXT NOT NULL,
            event_start_time TEXT NOT NULL,
            event_end_time TEXT NOT NULL,
            guest_count INTEGER NOT NULL DEFAULT 0,
            price REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'confirmed', 'completed', 'cancelled')),
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS pool_subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            full_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT,
            address TEXT,
            subscription_type TEXT NOT NULL CHECK(subscription_type IN ('monthly', 'quarterly', 'annual', '10-entry')),
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            price REAL NOT NULL DEFAULT 0,
            entries_remaining INTEGER,
            photo_url TEXT,
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'expired', 'cancelled')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS admissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_name TEXT NOT NULL,
            class_name TEXT NOT NULL,
            birth_date TEXT,
            gender TEXT,
            languages TEXT,
            admission_date TEXT,
            attendance_days TEXT,
            father_name TEXT,
            father_address TEXT,
            father_email TEXT,
            father_mobile TEXT,
            father_phone TEXT,
            father_job TEXT,
            father_employer TEXT,
            father_employer_phone TEXT,
            father_spouse_name TEXT,
            mother_married_name TEXT,
            mother_firstname TEXT,
            mother_maiden_name TEXT,
            mother_address TEXT,
            mother_mobile TEXT,
            mother_phone TEXT,
            mother_email TEXT,
            mother_job TEXT,
            mother_employer TEXT,
            mother_employer_phone TEXT,
            mother_spouse_name TEXT,
            guardian_name TEXT,
            guardian_address TEXT,
            guardian_phone TEXT,
            guardian_job TEXT,
            guardian_mobile TEXT,
            previous_school TEXT,
            lives_with TEXT,
            authorized_persons TEXT,
            emergency_contacts TEXT,
            invoice_address TEXT,
            medical_age TEXT,
            medical_height TEXT,
            medical_weight TEXT,
            vaccines_obligatory TEXT,
            vaccines_uptodate TEXT,
            has_allergies TEXT,
            allergies_details TEXT,
            has_health_problems TEXT,
            health_problems_details TEXT,
            has_medications TEXT,
            medications_details TEXT,
            medications_side_effects TEXT,
            has_medical_dispositions TEXT,
            medical_dispositions_details TEXT,
            eats_well TEXT,
            preferred_foods TEXT,
            other_health_issues TEXT,
            doctor_name TEXT,
            doctor_address TEXT,
            doctor_phone TEXT,
            consent_activities TEXT,
            consent_photos TEXT,
            consent_emergency TEXT,
            consent_commitment TEXT,
            signature_date TEXT,
            signature TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'approved', 'rejected', 'draft')),
            documents TEXT,
            notes TEXT,
            specialise_data TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            type TEXT NOT NULL DEFAULT 'info',
            message TEXT NOT NULL,
            link TEXT,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS communications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            author TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            target TEXT NOT NULL DEFAULT 'all',
            parent_id INTEGER,
            sent_sms INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(parent_id) REFERENCES parents(id)
        );

        CREATE TABLE IF NOT EXISTS suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            parent_name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'suggestion' CHECK(category IN ('suggestion','reclamation','pas_content')),
            content TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'new',
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            parent_name TEXT NOT NULL,
            student_name TEXT NOT NULL,
            payment_type TEXT NOT NULL,
            amount INTEGER NOT NULL,
            description TEXT,
            payment_method TEXT NOT NULL DEFAULT 'especes',
            payment_date TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            isbn TEXT,
            code TEXT,
            category TEXT,
            book_group TEXT,
            total_copies INTEGER NOT NULL DEFAULT 1,
            available_copies INTEGER NOT NULL DEFAULT 1,
            image_url TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS book_loans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            book_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            loan_date TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            due_date TEXT NOT NULL,
            return_date TEXT,
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(book_id) REFERENCES books(id)
        );

        CREATE TABLE IF NOT EXISTS planning (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            day_of_week TEXT NOT NULL,
            time_start TEXT NOT NULL,
            time_end TEXT NOT NULL,
            subject TEXT NOT NULL,
            class_name TEXT NOT NULL,
            teacher_name TEXT,
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            description TEXT,
            date TEXT NOT NULL,
            activity_type TEXT,
            image_url TEXT,
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );
    """)
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS staff_evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            evaluation_date TEXT NOT NULL,
            competence_pedagogique INTEGER DEFAULT 0,
            ponctualite INTEGER DEFAULT 0,
            relation_parents INTEGER DEFAULT 0,
            travail_equipe INTEGER DEFAULT 0,
            average_score TEXT DEFAULT '0/20',
            appreciation TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(staff_id) REFERENCES staff(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS staff_pointage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            check_in TEXT,
            check_out TEXT,
            status TEXT NOT NULL DEFAULT 'present' CHECK(status IN ('present', 'absent', 'late', 'leave', 'mission', 'permanence', 'excused')),
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(staff_id) REFERENCES staff(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS staff_permissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            permission_type TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT,
            start_time TEXT,
            end_time TEXT,
            reason TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'approved', 'rejected')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(staff_id) REFERENCES staff(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS payroll (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            month TEXT NOT NULL,
            base_salary REAL NOT NULL DEFAULT 0,
            bonuses REAL NOT NULL DEFAULT 0,
            deductions REAL NOT NULL DEFAULT 0,
            net_salary REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'paid', 'cancelled')),
            notes TEXT,
            paid_date TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(staff_id) REFERENCES staff(id)
        )""")
    except Exception:
        pass

    # ── Module Paie complet : colonnes synthese bulletins (additive) ──
    for _payroll_col, _payroll_typ in [
        ('gross_salary', 'REAL'), ('cot_salariales', 'REAL'), ('cot_patronales', 'REAL'),
        ('net_imposable', 'REAL'), ('total_patronal', 'REAL'),
        ('heures_travaillees', 'REAL'), ('heures_supp', 'REAL'), ('avantages_nature', 'REAL'),
        ('conges_acquis', 'REAL'), ('conges_pris', 'REAL'), ('conges_reste', 'REAL'),
        ('mode_paiement', 'TEXT'), ('valide_par', 'TEXT'), ('validation_date', 'TEXT'),
        ('commentaire', 'TEXT'), ('impot', 'REAL'),
    ]:
        try:
            cur.execute(f"ALTER TABLE payroll ADD COLUMN {_payroll_col} {_payroll_typ}")
        except Exception:
            pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS payroll_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            payroll_id INTEGER NOT NULL,
            section TEXT NOT NULL DEFAULT 'remuneration',
            numero TEXT,
            code TEXT,
            designation TEXT,
            base REAL NOT NULL DEFAULT 0,
            taux REAL NOT NULL DEFAULT 0,
            gain REAL NOT NULL DEFAULT 0,
            retenue REAL NOT NULL DEFAULT 0,
            charge_patronale REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(payroll_id) REFERENCES payroll(id) ON DELETE CASCADE
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS payroll_grille (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            code TEXT NOT NULL,
            designation TEXT,
            nature TEXT NOT NULL DEFAULT 'salaire',
            base_type TEXT NOT NULL DEFAULT 'brut',
            taux_salarial REAL NOT NULL DEFAULT 0,
            taux_patronal REAL NOT NULL DEFAULT 0,
            actif INTEGER NOT NULL DEFAULT 1,
            ordre INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS accounting_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            entry_type TEXT NOT NULL CHECK(entry_type IN ('revenue', 'expense')),
            category TEXT NOT NULL,
            subcategory TEXT,
            description TEXT NOT NULL,
            amount REAL NOT NULL DEFAULT 0,
            service TEXT DEFAULT 'General',
            reference_id INTEGER,
            reference_type TEXT,
            entry_date TEXT NOT NULL,
            created_by TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
CREATE TABLE IF NOT EXISTS accounting_expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            reference TEXT NOT NULL,
            description TEXT NOT NULL,
            amount INTEGER NOT NULL,
            category TEXT NOT NULL,
            subcategory TEXT,
            family TEXT,
            service TEXT DEFAULT 'General',
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK(status IN ('draft', 'pending', 'validated', 'rejected', 'paid')),
            justification_file TEXT,
            requested_by TEXT,
            requested_by_id INTEGER,
            validated_by TEXT,
            validated_at TEXT,
            paid_at TEXT,
            paid_from_account INTEGER,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(paid_from_account) REFERENCES accounting_cash_accounts(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS accounting_cash_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            service TEXT,
            balance INTEGER NOT NULL DEFAULT 0,
            is_main INTEGER NOT NULL DEFAULT 0,
            description TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS accounting_cash_transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            from_account INTEGER NOT NULL,
            to_account INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            reference TEXT,
            description TEXT,
            transferred_by TEXT,
            transferred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(from_account) REFERENCES accounting_cash_accounts(id),
            FOREIGN KEY(to_account) REFERENCES accounting_cash_accounts(id)
        )""")
    except Exception:
        pass

    # Caisse unique approvisionnable : aucune caisse pre-creee.
    # La caisse principale est creee par le formulaire "Approvisionner la caisse"
    # (voir route accounting.provision_cash) ; la migration en section Accounting
    # schema migrations fusionne les anciennes caisses multiples en une seule.
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS procedures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'General',
            content TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'archived', 'draft')),
            attachment_url TEXT,
            attachment_name TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS cantine_menus (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            menu_date TEXT NOT NULL,
            menu_type TEXT NOT NULL DEFAULT 'dejeuner' CHECK(menu_type IN ('petit_dejeuner', 'dejeuner', 'gouter')),
            entree TEXT,
            plat_principal TEXT NOT NULL,
            accompagnement TEXT,
            dessert TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS school_tariffs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            category TEXT NOT NULL,
            label TEXT NOT NULL,
            amount REAL NOT NULL DEFAULT 0,
            period TEXT DEFAULT 'annuel',
             description TEXT,
             created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
             FOREIGN KEY(school_id) REFERENCES schools(id)
         )""")
    except Exception:
        pass

    # Référentiel financier — colonnes d'archive/audit sur school_tariffs (additif)
    for _col, _ddl in (
        ("is_archived", "ALTER TABLE school_tariffs ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0"),
        ("updated_at", "ALTER TABLE school_tariffs ADD COLUMN updated_at TEXT"),
        ("archived_at", "ALTER TABLE school_tariffs ADD COLUMN archived_at TEXT"),
    ):
        try:
            _cols = {r['name'] for r in cur.execute("PRAGMA table_info(school_tariffs)").fetchall()}
            if _col not in _cols:
                cur.execute(_ddl)
        except Exception:
            pass

    # Échéanciers référentiels (par niveau + prestation + année scolaire)
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS tariff_schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            annee_scolaire TEXT NOT NULL,
            niveau TEXT NOT NULL,
            category TEXT NOT NULL,
            label TEXT NOT NULL,
            total REAL NOT NULL DEFAULT 0,
            nb_items INTEGER NOT NULL DEFAULT 1,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'actif',
            is_archived INTEGER NOT NULL DEFAULT 0,
            created_by TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT,
            archived_at TEXT,
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS tariff_schedule_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            schedule_id INTEGER NOT NULL,
            numero INTEGER NOT NULL DEFAULT 1,
            libelle TEXT NOT NULL,
            due_date TEXT NOT NULL,
            amount REAL NOT NULL DEFAULT 0,
            pct REAL NOT NULL DEFAULT 0,
            FOREIGN KEY(schedule_id) REFERENCES tariff_schedules(id) ON DELETE CASCADE
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS tariff_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            action TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id INTEGER,
            user_name TEXT,
            old_value TEXT,
            new_value TEXT,
            description TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    # Référentiel financier — colonnes d'archive/audit sur school_tariffs (additif)
    for _col, _ddl in (
        ("is_archived", "ALTER TABLE school_tariffs ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0"),
        ("updated_at", "ALTER TABLE school_tariffs ADD COLUMN updated_at TEXT"),
        ("archived_at", "ALTER TABLE school_tariffs ADD COLUMN archived_at TEXT"),
    ):
        try:
            _cols = {r['name'] for r in cur.execute("PRAGMA table_info(school_tariffs)").fetchall()}
            if _col not in _cols:
                cur.execute(_ddl)
        except Exception:
            pass

    # Échéanciers référentiels (par niveau + prestation + année scolaire)
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS tariff_schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            annee_scolaire TEXT NOT NULL,
            niveau TEXT NOT NULL,
            category TEXT NOT NULL,
            label TEXT NOT NULL,
            total REAL NOT NULL DEFAULT 0,
            nb_items INTEGER NOT NULL DEFAULT 1,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'actif',
            is_archived INTEGER NOT NULL DEFAULT 0,
            created_by TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT,
            archived_at TEXT,
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS tariff_schedule_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            schedule_id INTEGER NOT NULL,
            numero INTEGER NOT NULL DEFAULT 1,
            libelle TEXT NOT NULL,
            due_date TEXT NOT NULL,
            amount REAL NOT NULL DEFAULT 0,
            FOREIGN KEY(schedule_id) REFERENCES tariff_schedules(id) ON DELETE CASCADE
        )""")
    except Exception:
        pass

    # Journal d'audit des actions tarifs/échéanciers (historique)
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS tariff_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            user_name TEXT,
            action TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id INTEGER,
            old_value TEXT,
            new_value TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS admission_dossiers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            document_name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'General',
            description TEXT,
            is_required INTEGER NOT NULL DEFAULT 1,
            order_index INTEGER NOT NULL DEFAULT 0,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS admission_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admission_id INTEGER NOT NULL,
            school_id INTEGER NOT NULL DEFAULT 1,
            filename TEXT NOT NULL,
            original_name TEXT NOT NULL,
            file_size INTEGER,
            file_type TEXT,
            category TEXT DEFAULT 'document',
            uploaded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(admission_id) REFERENCES admissions(id) ON DELETE CASCADE,
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS api_tokens (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            school_id INTEGER NOT NULL DEFAULT 1,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS message_attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id INTEGER,
            staff_message_id INTEGER,
            school_id INTEGER NOT NULL DEFAULT 1,
            filename TEXT NOT NULL,
            original_name TEXT NOT NULL,
            file_size INTEGER,
            file_type TEXT,
            uploaded_by INTEGER,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(message_id) REFERENCES messages(id) ON DELETE CASCADE,
            FOREIGN KEY(staff_message_id) REFERENCES staff_messages(id) ON DELETE CASCADE
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS communication_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            user_id INTEGER,
            user_name TEXT,
            action TEXT NOT NULL,
            details TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    # ─── Communication center v2 – column migrations (idempotent) ───────
    for _col in ['student_id', 'category', 'author_name', 'sender_user_id']:
        try:
            cur.execute(f"ALTER TABLE messages ADD COLUMN {_col} TEXT")
        except Exception:
            pass
    for _col in ['is_draft', 'archived']:
        try:
            cur.execute(f"ALTER TABLE messages ADD COLUMN {_col} INTEGER NOT NULL DEFAULT 0")
        except Exception:
            pass
    try:
        cur.execute("ALTER TABLE messages ADD COLUMN read_at TEXT")
    except Exception:
        pass
    for _col in ['is_draft', 'archived']:
        try:
            cur.execute(f"ALTER TABLE staff_messages ADD COLUMN {_col} INTEGER NOT NULL DEFAULT 0")
        except Exception:
            pass
    for _col in ['read_at', 'author_name', 'sender_user_id']:
        try:
            cur.execute(f"ALTER TABLE staff_messages ADD COLUMN {_col} TEXT")
        except Exception:
            pass
    # Normalize legacy NULL is_draft/archived values so `= 0` filters include them
    for _t in ['messages', 'staff_messages']:
        for _col in ['is_draft', 'archived']:
            try:
                cur.execute(f"UPDATE {_t} SET {_col} = 0 WHERE {_col} IS NULL")
            except Exception:
                pass
    try:
        cur.execute("ALTER TABLE communications ADD COLUMN class_name TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE communications ADD COLUMN department TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE communications ADD COLUMN sent_email INTEGER NOT NULL DEFAULT 0")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE message_attachments ADD COLUMN communication_id INTEGER")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE message_attachments ADD COLUMN child_note_id INTEGER")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS student_medical_dossiers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            class_name TEXT NOT NULL,
            birth_date TEXT,
            blood_type TEXT,
            weight_kg REAL,
            height_cm REAL,
            allergies TEXT,
            chronic_conditions TEXT,
            medications TEXT,
            vaccinations TEXT,
            emergency_contact_name TEXT,
            emergency_contact_phone TEXT,
            doctor_name TEXT,
            doctor_phone TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            UNIQUE(school_id, student_id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS medical_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            dossier_id INTEGER NOT NULL,
            file_name TEXT NOT NULL,
            file_path TEXT NOT NULL,
            file_size INTEGER,
            document_type TEXT NOT NULL DEFAULT 'autre' CHECK(document_type IN ('ordonnance', 'analyse', 'certificat', 'radiologie', 'vaccination', 'autre')),
            description TEXT,
            uploaded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(dossier_id) REFERENCES student_medical_dossiers(id) ON DELETE CASCADE
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            user TEXT,
            ip TEXT,
            details TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS payment_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            parent_id INTEGER NOT NULL,
            parent_name TEXT NOT NULL,
            student_name TEXT NOT NULL,
            payment_type TEXT NOT NULL,
            payment_method TEXT NOT NULL,
            amount INTEGER NOT NULL,
            reference TEXT,
            fedapay_transaction_id TEXT,
            fedapay_status TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'approved', 'rejected')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(parent_id) REFERENCES parents(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pedagogie_normal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            subject TEXT,
            level TEXT,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pedagogie_special (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            type TEXT,
            level TEXT,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS student_assessments (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id       INTEGER NOT NULL DEFAULT 1,
            student_id      INTEGER NOT NULL,
            student_name    TEXT NOT NULL,
            matricule       TEXT,
            class_name      TEXT NOT NULL,
            niveau          TEXT,
            enseignant      TEXT,
            annee_scolaire  TEXT,
            period_type     TEXT NOT NULL DEFAULT 'trimestriel',
            period_label    TEXT NOT NULL,
            bilan_date      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d')),
            competences     TEXT NOT NULL DEFAULT '[]',
            niveau_general  TEXT,
            commentaires    TEXT,
            recommandations TEXT,
            teacher_signature TEXT,
            director_signature TEXT,
            published       INTEGER NOT NULL DEFAULT 0,
            created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        );
        CREATE TABLE IF NOT EXISTS assessment_files (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            assessment_id   INTEGER NOT NULL,
            filename        TEXT NOT NULL,
            original_name   TEXT NOT NULL,
            file_size       INTEGER NOT NULL DEFAULT 0,
            file_type       TEXT NOT NULL DEFAULT 'unknown',
            created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        );
        CREATE TABLE IF NOT EXISTS evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            class_name TEXT NOT NULL,
            subject TEXT NOT NULL,
            teacher_name TEXT NOT NULL,
            evaluation_type TEXT NOT NULL,
            evaluation_date TEXT NOT NULL,
            trimester TEXT NOT NULL,
            bareme INTEGER NOT NULL DEFAULT 20,
            coefficient REAL NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            description TEXT,
            validated_by TEXT,
            validated_at TEXT,
            published INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        );
        CREATE TABLE IF NOT EXISTS grades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evaluation_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            grade REAL,
            observation TEXT,
            absent INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        );
        CREATE TABLE IF NOT EXISTS grade_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            grade_id INTEGER,
            evaluation_id INTEGER,
            student_id INTEGER,
            field_name TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            changed_by TEXT NOT NULL,
            changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        );
        CREATE TABLE IF NOT EXISTS report_cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            class_name TEXT NOT NULL,
            trimester TEXT NOT NULL,
            school_year TEXT NOT NULL,
            data TEXT NOT NULL,
            generated_by TEXT NOT NULL,
            generated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        );
        CREATE TABLE IF NOT EXISTS bilans_competences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_name TEXT NOT NULL,
            class_name TEXT NOT NULL,
            period_type TEXT NOT NULL CHECK(period_type IN ('week', 'month')),
            period_label TEXT NOT NULL,
            competences TEXT NOT NULL,
            teacher_name TEXT,
            comments TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS exercices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            class_name TEXT NOT NULL,
            subject TEXT,
            description TEXT,
            file_url TEXT,
            is_public INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS student_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            class_name TEXT NOT NULL,
            subject TEXT NOT NULL,
            note REAL NOT NULL DEFAULT 0,
            max_note REAL NOT NULL DEFAULT 20,
            appreciation TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS student_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            file_name TEXT NOT NULL,
            file_path TEXT NOT NULL,
            file_size INTEGER,
            category TEXT NOT NULL DEFAULT 'autre' CHECK(category IN ('bulletin','certificat','dossier','autre')),
            description TEXT,
            uploaded_by TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS daily_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            class_name TEXT NOT NULL,
            report_type TEXT NOT NULL DEFAULT 'daily' CHECK(report_type IN ('daily','weekly','monthly')),
            report_date TEXT NOT NULL,
            heure_arrivee TEXT,
            heure_depart TEXT,
            presence INTEGER NOT NULL DEFAULT 1,
            humeur TEXT,
            activites TEXT,
            comportement TEXT,
            petit_dejeuner INTEGER,
            dejeuner INTEGER,
            gouter INTEGER,
            quantite_mangee TEXT,
            sieste INTEGER,
            heure_sieste TEXT,
            duree_sommeil TEXT,
            temperature TEXT,
            medicaments TEXT,
            allergies TEXT,
            incident TEXT,
            blessure TEXT,
            passage_toilettes TEXT,
            changement_couche INTEGER,
            communication_parents TEXT,
            photos TEXT,
            teacher_name TEXT,
            week_start TEXT,
            week_end TEXT,
            weekly_data TEXT,
            menu_week TEXT,
            activities_week TEXT,
            observations TEXT,
            parent_message TEXT,
            teacher_signature TEXT,
            parent_signature TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            parent_id INTEGER NOT NULL,
            student_name TEXT,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            sender_role TEXT NOT NULL CHECK(sender_role IN ('parent','admin')),
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(parent_id) REFERENCES parents(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS staff_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            sender_role TEXT NOT NULL CHECK(sender_role IN ('staff','admin')),
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(staff_id) REFERENCES staff(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS staff_weekly_bilans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            week_start TEXT NOT NULL,
            week_end TEXT NOT NULL,
            ponctualite TEXT,
            absences TEXT,
            tâches_realisees TEXT,
            performances TEXT,
            observations_direction TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(staff_id) REFERENCES staff(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS push_subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            user_id INTEGER NOT NULL,
            endpoint TEXT NOT NULL UNIQUE,
            p256dh_key TEXT NOT NULL,
            auth_key TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            parent_id INTEGER NOT NULL,
            student_name TEXT,
            staff_id INTEGER,
            appointment_date TEXT NOT NULL,
            time_slot TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','confirmed','completed','cancelled')),
            admin_notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(parent_id) REFERENCES parents(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS stock_products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            description TEXT,
            category TEXT,
            quantity REAL NOT NULL DEFAULT 0,
            alert_threshold REAL NOT NULL DEFAULT 5,
            unit TEXT NOT NULL DEFAULT 'piece',
            price REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS needs_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            numero TEXT,
            annee_scolaire TEXT,
            date_demande TEXT NOT NULL,
            staff_id INTEGER,
            staff_name TEXT,
            service TEXT,
            periode TEXT,
            motif TEXT,
            priorite TEXT NOT NULL DEFAULT 'Normal',
            statut TEXT NOT NULL DEFAULT 'brouillon',
            responsable_name TEXT,
            responsable_date TEXT,
            responsable_observation TEXT,
            direction_name TEXT,
            direction_date TEXT,
            direction_observation TEXT,
            refus_motif TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS needs_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL,
            ligne INTEGER NOT NULL,
            designation TEXT NOT NULL,
            unite TEXT,
            stock_dispo INTEGER,
            qte_demandee INTEGER NOT NULL DEFAULT 0,
            qte_accorde INTEGER,
            observation TEXT,
            FOREIGN KEY(request_id) REFERENCES needs_requests(id) ON DELETE CASCADE
        )""")
    except Exception:
        pass
    # ── Module FACTURATION & PAIEMENTS (élèves) ─────────────────────────────
    # Lien enfant ↔ année scolaire ↔ tarifs (inscription comptable)
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS student_enrollments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            admission_id INTEGER,
            annee_scolaire TEXT NOT NULL,
            class_name TEXT,
            education_type TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'active',
             tarif_scolarite REAL NOT NULL DEFAULT 0,
             tarif_cantine REAL NOT NULL DEFAULT 0,
             tarif_transport REAL NOT NULL DEFAULT 0,
             tarif_tenue REAL NOT NULL DEFAULT 0,
             tarif_autres REAL NOT NULL DEFAULT 0,
             nb_echances_scolarite INTEGER NOT NULL DEFAULT 12,
             nb_echances_cantine INTEGER NOT NULL DEFAULT 12,
             nb_echances_transport INTEGER NOT NULL DEFAULT 12,
             nb_echances_tenue INTEGER NOT NULL DEFAULT 12,
             nb_echances_autres INTEGER NOT NULL DEFAULT 12,
            created_by TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            UNIQUE(student_id, annee_scolaire),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(student_id) REFERENCES students(id),
            FOREIGN KEY(admission_id) REFERENCES admissions(id)
        )""")
    except Exception:
        pass
    # Migration: nb_echances_* ajoutes aux bases existantes (echeancier par categorie)
    for _col in ['nb_echances_scolarite', 'nb_echances_cantine', 'nb_echances_transport',
                 'nb_echances_tenue', 'nb_echances_autres']:
        exist = cur.execute("SELECT COUNT(*) AS c FROM pragma_table_info('student_enrollments') WHERE name=?", (_col,)).fetchone()['c']
        if not exist:
            try:
                cur.execute(f"ALTER TABLE student_enrollments ADD COLUMN {_col} INTEGER NOT NULL DEFAULT 12")
            except Exception:
                pass
    # Échéancier mensuel d'une inscription
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS payment_installments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            enrollment_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            annee_scolaire TEXT NOT NULL,
            numero INTEGER NOT NULL,
            libelle TEXT,
            due_date TEXT NOT NULL,
            amount REAL NOT NULL DEFAULT 0,
            category TEXT NOT NULL DEFAULT 'scolarite',
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            UNIQUE(enrollment_id, numero),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(enrollment_id) REFERENCES student_enrollments(id) ON DELETE CASCADE,
            FOREIGN KEY(student_id) REFERENCES students(id)
        )""")
    except Exception:
        pass
    # Migration : colonne `category` sur payment_installments pour les bases existantes.
    try:
        cols = [r['name'] for r in conn.execute("PRAGMA table_info(payment_installments)").fetchall()]
        if 'category' not in cols:
            conn.execute("ALTER TABLE payment_installments ADD COLUMN category TEXT NOT NULL DEFAULT 'scolarite'")
    except Exception:
        pass
    # Nouveaux paiements structurés (répartition + workflow + traçabilité)
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS student_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            parent_id INTEGER,
            enrollment_id INTEGER NOT NULL,
            annee_scolaire TEXT NOT NULL,
            reference TEXT,
            amount REAL NOT NULL DEFAULT 0,
            amount_scolarite REAL NOT NULL DEFAULT 0,
            amount_cantine REAL NOT NULL DEFAULT 0,
            amount_transport REAL NOT NULL DEFAULT 0,
            amount_tenue REAL NOT NULL DEFAULT 0,
            amount_autres REAL NOT NULL DEFAULT 0,
            payment_method TEXT NOT NULL DEFAULT 'especes',
            payment_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_by TEXT,
            created_by_id INTEGER,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            validated_by TEXT,
            validated_by_id INTEGER,
            validated_at TEXT,
            rejected_by TEXT,
            rejected_at TEXT,
            cancelled_by TEXT,
            cancelled_at TEXT,
            cancel_reason TEXT,
            notes TEXT,
            UNIQUE(school_id, reference),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(student_id) REFERENCES students(id),
            FOREIGN KEY(parent_id) REFERENCES parents(id),
            FOREIGN KEY(enrollment_id) REFERENCES student_enrollments(id)
        )""")
    except Exception:
        pass
    # Répartition d'un paiement sur les échéances (soldes partiels)
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS student_payment_allocations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            payment_id INTEGER NOT NULL,
            installment_id INTEGER NOT NULL,
            amount REAL NOT NULL DEFAULT 0,
            UNIQUE(payment_id, installment_id),
            FOREIGN KEY(payment_id) REFERENCES student_payments(id) ON DELETE CASCADE,
            FOREIGN KEY(installment_id) REFERENCES payment_installments(id)
        )""")
    except Exception:
        pass
    # Reçus (numéro unique + historique)
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS payment_receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            payment_id INTEGER NOT NULL UNIQUE,
            receipt_number TEXT NOT NULL,
            annee_scolaire TEXT,
            generated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            generated_by TEXT,
            UNIQUE(school_id, receipt_number),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(payment_id) REFERENCES student_payments(id)
        )""")
    except Exception:
        pass
    # Notifications ciblées parents (échéances, dédoublonnées)
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS parent_notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            parent_id INTEGER,
            student_id INTEGER,
            type TEXT NOT NULL DEFAULT 'echeance',
            title TEXT,
            message TEXT NOT NULL,
            link TEXT,
            ref_key TEXT UNIQUE,
            is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            sent_at TEXT,
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(parent_id) REFERENCES parents(id),
            FOREIGN KEY(student_id) REFERENCES students(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS stock_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            product_id INTEGER NOT NULL,
            movement_type TEXT NOT NULL CHECK(movement_type IN ('in', 'out')),
            quantity REAL NOT NULL,
            reference TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(product_id) REFERENCES stock_products(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            vehicle_number TEXT NOT NULL,
            plate TEXT NOT NULL,
            make TEXT,
            model TEXT,
            year INTEGER,
            vehicle_type TEXT NOT NULL DEFAULT 'car' CHECK(vehicle_type IN ('bus', 'minibus', 'car')),
            capacity INTEGER NOT NULL DEFAULT 1,
            mileage REAL NOT NULL DEFAULT 0,
            condition TEXT NOT NULL DEFAULT 'bon' CHECK(condition IN ('excellent', 'bon', 'correct', 'mauvais')),
            registration_date TEXT,
            photo_url TEXT,
            insurance_info TEXT,
            insurance_expiry TEXT,
            inspection_expiry TEXT,
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'maintenance', 'out_of_service')),
            driver_id INTEGER,
            escort_name TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicle_drivers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            phone TEXT,
            license_number TEXT,
            license_expiry TEXT,
            photo_url TEXT,
            notes TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicle_fuel (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            vehicle_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            liters REAL NOT NULL,
            cost REAL NOT NULL,
            station TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicle_maintenance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            vehicle_id INTEGER NOT NULL,
            maintenance_type TEXT NOT NULL CHECK(maintenance_type IN ('oil_change', 'repair', 'tires', 'insurance', 'brakes', 'battery', 'ac', 'other')),
            date TEXT NOT NULL,
            mileage REAL,
            description TEXT,
            cost REAL NOT NULL DEFAULT 0,
            next_due TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicle_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            vehicle_id INTEGER,
            driver_id INTEGER,
            doc_type TEXT NOT NULL CHECK(doc_type IN ('assurance', 'carte_grise', 'visite_technique', 'permis')),
            title TEXT NOT NULL,
            file_path TEXT,
            expires_at TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id),
            FOREIGN KEY(driver_id) REFERENCES vehicle_drivers(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicle_inspections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            vehicle_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            next_due TEXT,
            result TEXT NOT NULL DEFAULT 'pending' CHECK(result IN ('ok', 'fail', 'pending')),
            station TEXT,
            cost REAL NOT NULL DEFAULT 0,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicle_incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            vehicle_id INTEGER,
            driver_id INTEGER,
            incident_type TEXT NOT NULL CHECK(incident_type IN ('accident', 'panne', 'retard', 'reclamation')),
            date TEXT NOT NULL,
            description TEXT NOT NULL,
            location TEXT,
            status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'in_progress', 'resolved')),
            photo_url TEXT,
            cost REAL NOT NULL DEFAULT 0,
            resolution TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id),
            FOREIGN KEY(driver_id) REFERENCES vehicle_drivers(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicle_gps_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            vehicle_id INTEGER NOT NULL,
            lat REAL NOT NULL,
            lng REAL NOT NULL,
            speed REAL NOT NULL DEFAULT 0,
            heading REAL NOT NULL DEFAULT 0,
            recorded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS transport_circuits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            vehicle_id INTEGER,
            driver_id INTEGER,
            start_time TEXT,
            end_time TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id),
            FOREIGN KEY(driver_id) REFERENCES vehicle_drivers(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS transport_stops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            circuit_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            address TEXT,
            lat REAL,
            lng REAL,
            order_index INTEGER NOT NULL DEFAULT 0,
            pickup_time TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(circuit_id) REFERENCES transport_circuits(id) ON DELETE CASCADE
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS transport_enrollments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            circuit_id INTEGER NOT NULL,
            pickup_stop_id INTEGER,
            dropoff_stop_id INTEGER,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(student_id) REFERENCES students(id),
            FOREIGN KEY(circuit_id) REFERENCES transport_circuits(id),
            FOREIGN KEY(pickup_stop_id) REFERENCES transport_stops(id),
            FOREIGN KEY(dropoff_stop_id) REFERENCES transport_stops(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS transport_trips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            vehicle_id INTEGER NOT NULL,
            driver_id INTEGER,
            circuit_id INTEGER,
            trip_date TEXT NOT NULL,
            departure_time TEXT,
            arrival_time TEXT,
            km_start REAL,
            km_end REAL,
            children_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'scheduled' CHECK(status IN ('scheduled', 'ongoing', 'completed', 'cancelled')),
            estimated_fuel REAL,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(vehicle_id) REFERENCES vehicles(id),
            FOREIGN KEY(driver_id) REFERENCES vehicle_drivers(id),
            FOREIGN KEY(circuit_id) REFERENCES transport_circuits(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS transport_trip_students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            present INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(trip_id) REFERENCES transport_trips(id) ON DELETE CASCADE,
            FOREIGN KEY(student_id) REFERENCES students(id)
        )""")
    except Exception:
        pass

    # ---- Vehicle schema migration (old minimal schema -> full fleet) ----
    vcols = [r[1] for r in cur.execute("PRAGMA table_info(vehicles)").fetchall()]
    for col, ddl in [
        ("make", "TEXT"),
        ("model", "TEXT"),
        ("year", "INTEGER"),
        ("vehicle_type", "TEXT NOT NULL DEFAULT 'car'"),
        ("mileage", "REAL NOT NULL DEFAULT 0"),
        ("condition", "TEXT NOT NULL DEFAULT 'bon'"),
        ("registration_date", "TEXT"),
        ("photo_url", "TEXT"),
        ("insurance_expiry", "TEXT"),
        ("inspection_expiry", "TEXT"),
        ("driver_id", "INTEGER"),
    ]:
        if col not in vcols:
            try:
                cur.execute(f"ALTER TABLE vehicles ADD COLUMN {col} {ddl}")
            except Exception:
                pass

    # Promote legacy inline driver fields into vehicle_drivers
    if "driver_name" in vcols and "driver_id" in vcols:
        legacy = cur.execute(
            "SELECT id, driver_name, driver_license, driver_phone FROM vehicles WHERE driver_name IS NOT NULL AND driver_name != '' AND driver_id IS NULL"
        ).fetchall()
        for v in legacy:
            cur.execute(
                "INSERT INTO vehicle_drivers(school_id, name, phone, license_number) VALUES (1, ?, ?, ?)",
                (v["driver_name"], v["driver_phone"], v["driver_license"]),
            )
            cur.execute("UPDATE vehicles SET driver_id = ? WHERE id = ?", (cur.lastrowid, v["id"]))

    # vehicle_fuel: add station column
    fcols = [r[1] for r in cur.execute("PRAGMA table_info(vehicle_fuel)").fetchall()]
    if "station" not in fcols:
        try:
            cur.execute("ALTER TABLE vehicle_fuel ADD COLUMN station TEXT")
        except Exception:
            pass

    # vehicle_maintenance: rebuild to add mileage + new types (old CHECK blocks them)
    mcols = [r[1] for r in cur.execute("PRAGMA table_info(vehicle_maintenance)").fetchall()]
    if "mileage" not in mcols:
        try:
            cur.execute("ALTER TABLE vehicle_maintenance RENAME TO vehicle_maintenance_old")
            cur.execute("""CREATE TABLE vehicle_maintenance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                school_id INTEGER NOT NULL DEFAULT 1,
                vehicle_id INTEGER NOT NULL,
                maintenance_type TEXT NOT NULL CHECK(maintenance_type IN ('oil_change', 'repair', 'tires', 'insurance', 'brakes', 'battery', 'ac', 'other')),
                date TEXT NOT NULL,
                mileage REAL,
                description TEXT,
                cost REAL NOT NULL DEFAULT 0,
                next_due TEXT,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
                FOREIGN KEY(school_id) REFERENCES schools(id),
                FOREIGN KEY(vehicle_id) REFERENCES vehicles(id)
            )""")
            cur.execute("""INSERT INTO vehicle_maintenance(id, school_id, vehicle_id, maintenance_type, date, description, cost, next_due, notes, created_at)
                SELECT id, school_id, vehicle_id, maintenance_type, date, description, cost, next_due, notes, created_at FROM vehicle_maintenance_old""")
            cur.execute("DROP TABLE vehicle_maintenance_old")
        except Exception:
            pass

    # ---- Transport / fleet permissions ----
    try:
        existing = cur.execute("SELECT id FROM permissions WHERE code = 'vehicles.transport'").fetchone()
        if not existing:
            cur.execute("INSERT INTO permissions(code, name, module, description) VALUES ('vehicles.transport', 'Gerer le transport scolaire', 'vehicles', 'Gerer le transport scolaire')")
            for role_name in ['Super Administrateur', 'Directeur']:
                role = cur.execute("SELECT id FROM roles WHERE name = ?", (role_name,)).fetchone()
                if role:
                    p = cur.execute("SELECT id FROM permissions WHERE code = 'vehicles.transport'").fetchone()
                    if p:
                        cur.execute("INSERT OR IGNORE INTO role_permissions(role_id, permission_id) VALUES (?, ?)", (role['id'], p['id']))
    except Exception:
        pass


    try:
        cols = [r[1] for r in cur.execute("PRAGMA table_info(admission_dossiers)").fetchall()]
        if "student_name" in cols and "document_name" not in cols:
            cur.execute("DROP TABLE IF EXISTS admission_dossiers")
            cur.execute("""CREATE TABLE admission_dossiers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                school_id INTEGER NOT NULL DEFAULT 1,
                document_name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'General',
                description TEXT,
                is_required INTEGER NOT NULL DEFAULT 1,
                order_index INTEGER NOT NULL DEFAULT 0,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
                FOREIGN KEY(school_id) REFERENCES schools(id)
            )""")
    except Exception:
        pass

    for col in ["hire_date", "criteria_json", "average_score", "appreciation", "strengths", "improvement_areas", "objectives", "staff_comments", "evaluator_signature", "staff_signature", "total_score"]:
        try:
            cur.execute(f"ALTER TABLE staff_evaluations ADD COLUMN {col} TEXT")
        except Exception:
            pass
    for col in ["cycle", "classes", "school_year", "evaluator_function", "niveau_global", "recommandation_autre", "evaluator_date", "staff_date", "observations_json", "plan_developpement"]:
        try:
            cur.execute(f"ALTER TABLE staff_evaluations ADD COLUMN {col} TEXT")
        except Exception:
            pass

    try:
        cur.execute("ALTER TABLE staff ADD COLUMN parent_id INTEGER REFERENCES parents(id)")
    except Exception:
        pass

    try:
        cur.execute("ALTER TABLE stock_products ADD COLUMN price REAL NOT NULL DEFAULT 0")
    except Exception:
        pass

    # Stock module redesign migrations
    for col in ["code", "supplier_info", "location", "expiry_date", "photo_url", "notes", "active", "updated_at"]:
        try:
            cur.execute(f"ALTER TABLE stock_products ADD COLUMN {col} TEXT")
        except Exception:
            pass
    for col in ["min_stock", "max_stock"]:
        try:
            cur.execute(f"ALTER TABLE stock_products ADD COLUMN {col} REAL")
        except Exception:
            pass
    try:
        cur.execute("ALTER TABLE stock_products ADD COLUMN avg_price REAL NOT NULL DEFAULT 0")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE stock_products ADD COLUMN subcategory TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE stock_products ADD COLUMN category_id INTEGER")
    except Exception:
        pass
    for col in ["unit_price", "total_amount"]:
        try:
            cur.execute(f"ALTER TABLE stock_movements ADD COLUMN {col} REAL")
        except Exception:
            pass
    for col in ["supplier", "destination", "responsible", "inventory_id"]:
        try:
            cur.execute(f"ALTER TABLE stock_movements ADD COLUMN {col} TEXT")
        except Exception:
            pass

    try:
        cur.execute("ALTER TABLE stock_movements ADD COLUMN invoice_path TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE stock_products ADD COLUMN supplier_id INTEGER")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS stock_suppliers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            contact TEXT,
            phone TEXT,
            email TEXT,
            address TEXT,
            notes TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS stock_inventories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            reference TEXT NOT NULL,
            type TEXT NOT NULL DEFAULT 'monthly' CHECK(type IN ('monthly','annual','partial')),
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','completed','cancelled')),
            notes TEXT,
            created_by TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            completed_at TEXT,
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS stock_inventory_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inventory_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            expected_qty REAL NOT NULL DEFAULT 0,
            actual_qty REAL NOT NULL DEFAULT 0,
            difference REAL NOT NULL DEFAULT 0,
            notes TEXT,
            FOREIGN KEY(inventory_id) REFERENCES stock_inventories(id) ON DELETE CASCADE,
            FOREIGN KEY(product_id) REFERENCES stock_products(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS stock_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            reference TEXT NOT NULL,
            requested_by TEXT NOT NULL,
            requested_by_id INTEGER,
            purpose TEXT,
            destination TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','delivered','cancelled')),
            notes TEXT,
            validated_by TEXT,
            validated_at TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS stock_request_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity REAL NOT NULL DEFAULT 1,
            delivered REAL NOT NULL DEFAULT 0,
            FOREIGN KEY(request_id) REFERENCES stock_requests(id) ON DELETE CASCADE,
            FOREIGN KEY(product_id) REFERENCES stock_products(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS student_assessments (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id       INTEGER NOT NULL DEFAULT 1,
            student_id      INTEGER NOT NULL,
            student_name    TEXT NOT NULL,
            matricule       TEXT,
            class_name      TEXT NOT NULL,
            niveau          TEXT,
            enseignant      TEXT,
            annee_scolaire  TEXT,
            period_type     TEXT NOT NULL DEFAULT 'trimestriel',
            period_label    TEXT NOT NULL,
            bilan_date      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d')),
            competences     TEXT NOT NULL DEFAULT '[]',
            niveau_general  TEXT,
            commentaires    TEXT,
            recommandations TEXT,
            teacher_signature TEXT,
            director_signature TEXT,
            published       INTEGER NOT NULL DEFAULT 0,
            created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS assessment_files (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            assessment_id   INTEGER NOT NULL,
            filename        TEXT NOT NULL,
            original_name   TEXT NOT NULL,
            file_size       INTEGER NOT NULL DEFAULT 0,
            file_type       TEXT NOT NULL DEFAULT 'unknown',
            created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            class_name TEXT NOT NULL,
            subject TEXT NOT NULL,
            teacher_name TEXT NOT NULL,
            evaluation_type TEXT NOT NULL,
            evaluation_date TEXT NOT NULL,
            trimester TEXT NOT NULL,
            bareme INTEGER NOT NULL DEFAULT 20,
            coefficient REAL NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            description TEXT,
            validated_by TEXT,
            validated_at TEXT,
            published INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS grades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evaluation_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            grade REAL,
            observation TEXT,
            absent INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS grade_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            grade_id INTEGER,
            evaluation_id INTEGER,
            student_id INTEGER,
            field_name TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            changed_by TEXT NOT NULL,
            changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS report_cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            class_name TEXT NOT NULL,
            trimester TEXT NOT NULL,
            school_year TEXT NOT NULL,
            data TEXT NOT NULL,
            generated_by TEXT NOT NULL,
            generated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    for table in ["parents", "users", "students", "staff", "gallery", "space_bookings", "pool_subscriptions", "admissions", "planning", "activities", "payments", "books", "book_loans", "communications", "suggestions", "notifications", "payment_requests", "staff_pointage", "staff_permissions", "staff_evaluations", "payroll", "accounting_entries", "procedures", "cantine_menus", "school_tariffs", "admission_dossiers", "student_medical_dossiers", "medical_documents", "pedagogie_normal", "pedagogie_special", "bilans_competences", "student_assessments", "assessment_files", "evaluations", "grades", "grade_history", "report_cards", "exercices", "student_notes",                    "daily_reports", "messages", "message_attachments", "communication_audit", "appointments", "push_subscriptions", "stock_products", "stock_movements", "stock_requests", "stock_suppliers", "vehicles", "vehicle_fuel", "vehicle_maintenance", "vehicle_drivers", "vehicle_documents", "vehicle_inspections", "vehicle_incidents", "vehicle_gps_logs", "transport_circuits", "transport_stops", "transport_enrollments", "transport_trips", "transport_trip_students", "biometric_devices", "biometric_logs", "school_accreditations", "tariff_schedules", "tariff_schedule_items", "tariff_audit"]:
        try:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN school_id INTEGER NOT NULL DEFAULT 1")
        except Exception:
            pass

    # Additional ALTER TABLE migrations from app.py
    try:
        cur.execute("INSERT OR IGNORE INTO schools(id, name, code, status) VALUES (1, 'Maison Pakken', 'PAKKEN-DEFAULT', 'active')")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE staff ADD COLUMN photo_url TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE staff ADD COLUMN hire_date TEXT")
    except Exception:
        pass
    for col in ['last_name','first_name','birth_date','address','marital_status','children_count','spouse_name','social_security','disability','disability_details','department','qualification','contract_type','contract_details','monthly_salary','last_diploma','emergency_name','emergency_contact','emergency_relationship','matricule']:
        try:
            cur.execute(f"ALTER TABLE staff ADD COLUMN {col} TEXT")
        except Exception:
            pass
    # Champs de reference du bulletin de paie (niveau, coefficient, indice, categorie...)
    for col in ['niveau', 'coefficient', 'indice', 'categorie', 'convention_collective', 'horaire']:
        try:
            cur.execute(f"ALTER TABLE staff ADD COLUMN {col} TEXT")
        except Exception:
            pass
    try:
        cur.execute("UPDATE staff SET children_count = CAST(children_count AS INTEGER) WHERE children_count IS NOT NULL")
    except Exception:
        pass
    for col in ['performance_score']:
        try:
            cur.execute(f"ALTER TABLE staff_weekly_bilans ADD COLUMN {col} INTEGER")
        except Exception:
            pass
    for col in ['proposed_start_date', 'proposed_end_date', 'admin_message', 'responded_at']:
        try:
            cur.execute(f"ALTER TABLE staff_permissions ADD COLUMN {col} TEXT")
        except Exception:
            pass
    # Backfill staff matricule for existing records
    schools = cur.execute("SELECT DISTINCT school_id FROM staff").fetchall()
    for sch in schools:
        sid = sch['school_id']
        existing = cur.execute("SELECT matricule FROM staff WHERE school_id = ? AND matricule IS NOT NULL AND matricule != ''", (sid,)).fetchall()
        max_seq = 0
        for e in existing:
            try:
                n = int(e['matricule'].replace('MP', ''))
                if n > max_seq:
                    max_seq = n
            except (ValueError, AttributeError):
                pass
        rows = cur.execute("SELECT id FROM staff WHERE school_id = ? AND (matricule IS NULL OR matricule = '') ORDER BY id", (sid,)).fetchall()
        for idx, row in enumerate(rows, 1):
            cur.execute("UPDATE staff SET matricule=? WHERE id=?", (f"MP{max_seq + idx}", row['id']))
    try:
        cur.execute("ALTER TABLE admissions ADD COLUMN photo_url TEXT")
    except Exception:
        pass
    for col in ['gender','languages','admission_date','attendance_days','parent_name','parent_phone','parent_email','parent_address','father_name','father_address','father_email','father_mobile','father_phone','father_job','father_employer','father_employer_phone','father_spouse_name','mother_married_name','mother_firstname','mother_maiden_name','mother_address','mother_mobile','mother_phone','mother_email','mother_job','mother_employer','mother_employer_phone','mother_spouse_name','guardian_name','guardian_address','guardian_phone','guardian_job','guardian_mobile','lives_with','authorized_persons','emergency_contacts','invoice_address','medical_age','medical_height','medical_weight','vaccines_obligatory','vaccines_uptodate','has_allergies','allergies_details','has_health_problems','health_problems_details','has_medications','medications_details','medications_side_effects','has_medical_dispositions','medical_dispositions_details','eats_well','preferred_foods','other_health_issues','doctor_name','doctor_address','doctor_phone','consent_activities','consent_photos','consent_emergency','consent_commitment','signature_date','signature']:
        try:
            cur.execute(f"ALTER TABLE admissions ADD COLUMN {col} TEXT")
        except Exception:
            pass
    try:
        cur.execute("ALTER TABLE admissions ADD COLUMN type TEXT NOT NULL DEFAULT 'normal'")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE admissions ADD COLUMN specialise_data TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE students ADD COLUMN photo_url TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE students ADD COLUMN gender TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE students ADD COLUMN matricule TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE students ADD COLUMN education_type TEXT NOT NULL DEFAULT 'normal'")
    except Exception:
        pass

    # ── Format officiel matricule eleves : MP-YYYY-NNNNN ──────────────────────
    # ANNEE = annee de PREMIERE inscription (extraite de l'ancien format MPK-* si possible)
    # Numero sequentiel GLOBAL a 5 chiffres, sequence reinitialisee par annee.
    # Le matricule est permanent : jamais regenere lors des reinscriptions.
    matricules = cur.execute("SELECT id, matricule FROM students ORDER BY id").fetchall()
    max_seq = {}  # annee -> plus grand numero deja attribue
    to_convert = []
    for row in matricules:
        m = row['matricule'] or ''
        mm = re.match(r'^MP-(\d{4})-(\d{5})$', m)
        if mm:
            annee = mm.group(1)
            max_seq[annee] = max(max_seq.get(annee, 0), int(mm.group(2)))
            continue
        if not m.startswith('MP-'):
            to_convert.append(row)
    for row in to_convert:
        m = row['matricule'] or ''
        annee = None
        # essayer d'extraire l'annee de premiere inscription depuis l'ancien format MPK-PREFIXE-ANNEE-NNNN
        if m:
            parts = m.split('-')
            if len(parts) >= 4 and parts[0] == 'MPK':
                y = parts[-2]
                if re.match(r'^\d{4}$', y):
                    annee = y
                elif re.match(r'^\d{2}$', y):
                    annee = '20' + y
        if not annee:
            annee = datetime.now().strftime('%Y')
        seq = max_seq.get(annee, 0) + 1
        max_seq[annee] = seq
        new_m = f"MP-{annee}-{seq:05d}"
        cur.execute("UPDATE students SET matricule=? WHERE id=?", (new_m, row['id']))
        print(f"[matricule] eleve {row['id']}: {m or '(vide)'} -> {new_m}")
    # Contrainte UNIQUE sur le matricule des eleves (toute la base)
    try:
        cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_students_matricule_unique ON students(matricule)")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE books ADD COLUMN image_url TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE books ADD COLUMN code TEXT")
    except Exception:
        pass
    try:
        cur.execute("UPDATE books SET code = 'LIV' || code WHERE code IS NOT NULL AND code != '' AND code NOT LIKE 'LIV%'")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE books ADD COLUMN book_group TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE payments ADD COLUMN payment_date TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE book_loans ADD COLUMN parent_id INTEGER NOT NULL DEFAULT 0")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE appointments ADD COLUMN is_read INTEGER NOT NULL DEFAULT 0")
    except Exception:
        pass

    try:
        cur.execute("ALTER TABLE bilans_competences ADD COLUMN comportement TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE bilans_competences ADD COLUMN evolution TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE bilans_competences ADD COLUMN niveaux_progression TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE bilans_competences ADD COLUMN student_id INTEGER")
    except Exception:
        pass

    try:
        cur.execute("ALTER TABLE communications ADD COLUMN sent_email INTEGER NOT NULL DEFAULT 0")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE communications ADD COLUMN sent_sms INTEGER NOT NULL DEFAULT 0")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE communications ADD COLUMN target_type TEXT NOT NULL DEFAULT 'parent'")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE communications ADD COLUMN staff_id INTEGER")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE suggestions ADD COLUMN author_role TEXT NOT NULL DEFAULT 'parent'")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE users ADD COLUMN role_id INTEGER")
    except Exception:
        pass

    # Roles & permissions tables
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            description TEXT,
            is_system INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS permissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            module TEXT NOT NULL,
            description TEXT
        )""")
    except Exception:
        pass
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS role_permissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role_id INTEGER NOT NULL,
            permission_id INTEGER NOT NULL,
            FOREIGN KEY(role_id) REFERENCES roles(id) ON DELETE CASCADE,
            FOREIGN KEY(permission_id) REFERENCES permissions(id) ON DELETE CASCADE,
            UNIQUE(role_id, permission_id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE payments ADD COLUMN payment_method TEXT NOT NULL DEFAULT 'especes'")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE payment_requests ADD COLUMN fedapay_transaction_id TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE payment_requests ADD COLUMN fedapay_status TEXT")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS online_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            parent_id INTEGER,
            parent_name TEXT NOT NULL,
            student_name TEXT NOT NULL,
            payment_type TEXT NOT NULL,
            amount INTEGER NOT NULL,
            payment_method TEXT NOT NULL DEFAULT 'wave',
            reference TEXT NOT NULL,
            gateway_transaction_id TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'processing', 'completed', 'failed', 'refunded')),
            paid_at TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(parent_id) REFERENCES parents(id)
        )""")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE book_loans ADD COLUMN request_status TEXT NOT NULL DEFAULT 'approved'")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE notifications ADD COLUMN type TEXT")
    except Exception:
        pass

    # Accounting schema migrations
    try:
        cur.execute("ALTER TABLE accounting_entries ADD COLUMN service TEXT DEFAULT 'General'")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS accounting_expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            reference TEXT NOT NULL,
            description TEXT NOT NULL,
            amount INTEGER NOT NULL,
            category TEXT NOT NULL,
            subcategory TEXT,
            family TEXT,
            service TEXT DEFAULT 'General',
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','pending','validated','rejected','paid')),
            justification_file TEXT,
            requested_by TEXT,
            requested_by_id INTEGER,
            validated_by TEXT,
            validated_at TEXT,
            paid_at TEXT,
            paid_from_account INTEGER,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(paid_from_account) REFERENCES accounting_cash_accounts(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS accounting_cash_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, school_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL, service TEXT, balance INTEGER NOT NULL DEFAULT 0,
            is_main INTEGER NOT NULL DEFAULT 0, description TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS accounting_cash_transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT, school_id INTEGER NOT NULL DEFAULT 1,
            from_account INTEGER NOT NULL, to_account INTEGER NOT NULL,
            amount INTEGER NOT NULL, reference TEXT, description TEXT,
            transferred_by TEXT,
            transferred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(from_account) REFERENCES accounting_cash_accounts(id),
            FOREIGN KEY(to_account) REFERENCES accounting_cash_accounts(id)
        )""")
    except Exception:
        pass

    # Caisse unique approvisionnable (migration depuis les anciennes caisses multiples)
    if cur.execute("SELECT COUNT(*) FROM accounting_cash_accounts").fetchone()[0] > 1:
        # Agrege les soldes de toutes les caisses vers une unique "Caisse principale"
        # et conserve UNIQUEMENT celle-ci : les anciennes caisses multiples sont
        # supprimees (les ecritures paid_from_account sont neutralisees).
        rows = cur.execute("SELECT id, school_id, balance, is_main FROM accounting_cash_accounts ORDER BY is_main DESC, id").fetchall()
        main_id = None
        for r in rows:
            if r['is_main'] and main_id is None:
                main_id = r['id']
        total = sum(r['balance'] for r in rows)
        if main_id is None:
            cur.execute("""INSERT INTO accounting_cash_accounts(school_id, name, service, balance, is_main, description)
                           VALUES (1, 'Caisse principale', 'General', ?, 1, 'Caisse principale unique')""", (total,))
            main_id = cur.lastrowid
        else:
            cur.execute("UPDATE accounting_cash_accounts SET balance=?, name='Caisse principale', service='General', is_main=1, description='Caisse principale unique' WHERE id=?", (total, main_id))
        other_ids = [r['id'] for r in rows if r['id'] != main_id]
        if other_ids:
            marks = ','.join('?' * len(other_ids))
            cur.execute(f"UPDATE accounting_expenses SET paid_from_account=NULL WHERE paid_from_account IN ({marks})", other_ids)
            cur.execute(f"DELETE FROM accounting_cash_transfers WHERE from_account IN ({marks}) OR to_account IN ({marks})", other_ids + other_ids)
            cur.execute(f"DELETE FROM accounting_cash_accounts WHERE id IN ({marks})", other_ids)
        print(f"[caisse] fusion des {len(rows)} caisses -> 'Caisse principale' unique (solde {total})")

    # Colonne famille sur les depenses (regroupement en familles comme les Revenus)
    try:
        cur.execute("ALTER TABLE accounting_expenses ADD COLUMN family TEXT")
    except Exception:
        pass

    # Approvisionnements de caisse : historique des depots/versements
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS accounting_cash_deposits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            amount INTEGER NOT NULL,
            source TEXT NOT NULL DEFAULT 'cash' CHECK(source IN ('cash', 'bank')),
            bank_account_id INTEGER,
            description TEXT,
            created_by TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(bank_account_id) REFERENCES bank_accounts(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS biometric_devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            ip_address TEXT NOT NULL,
            port INTEGER NOT NULL DEFAULT 80,
            api_key TEXT,
            device_model TEXT DEFAULT 'ZKTeco',
            location TEXT,
            status TEXT NOT NULL DEFAULT 'offline' CHECK(status IN ('online', 'offline', 'maintenance')),
            last_ping TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS school_accreditations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            doc_type TEXT NOT NULL CHECK(doc_type IN ('agrement', 'certificat', 'agrement_municipal', 'agrement_ministeriel', 'certificat_medical', 'certificat_securite', 'autre')),
            issuing_authority TEXT,
            reference_number TEXT,
            issue_date TEXT,
            expiry_date TEXT,
            file_url TEXT,
            description TEXT,
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS biometric_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            device_id INTEGER,
            event_type TEXT NOT NULL CHECK(event_type IN ('check_in', 'check_out')),
            mode TEXT NOT NULL DEFAULT 'fingerprint' CHECK(mode IN ('fingerprint', 'card', 'pin', 'face')),
            event_time TEXT NOT NULL,
            raw_data TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(staff_id) REFERENCES staff(id),
            FOREIGN KEY(device_id) REFERENCES biometric_devices(id)
        )""")
    except Exception:
        pass
    for col in ["driver_license", "driver_phone", "driver_id_card"]:
        try:
            cur.execute(f"ALTER TABLE vehicles ADD COLUMN {col} TEXT")
        except Exception:
            pass

    for col in ["original_name", "doc_type", "title", "file_path", "expires_at", "notes"]:
        try:
            cur.execute(f"ALTER TABLE vehicle_documents ADD COLUMN {col} TEXT")
        except Exception:
            pass

    try:
        cols = [r[1] for r in cur.execute("PRAGMA table_info(users)").fetchall()]
        if "plain_password" in cols:
            cur.execute("ALTER TABLE users DROP COLUMN plain_password")
        if "linked_staff_id" not in cols:
            cur.execute("ALTER TABLE users ADD COLUMN linked_staff_id INTEGER REFERENCES staff(id)")
    except Exception:
        pass

    # Gallery category/school_year migration
    try:
        cur.execute("ALTER TABLE gallery ADD COLUMN category TEXT NOT NULL DEFAULT 'Autres'")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE gallery ADD COLUMN school_year TEXT DEFAULT '2025-2026'")
    except Exception:
        pass

    # Recreate users table with updated CHECK constraint including 'staff'
    try:
        schema = cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
        if schema and "'staff'" not in schema[0]:
            cur.executescript("""
                CREATE TABLE users_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    school_id INTEGER NOT NULL DEFAULT 1,
                    username TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('superadmin', 'admin', 'parent', 'staff')),
                    linked_parent_id INTEGER,
                    linked_staff_id INTEGER,
                    FOREIGN KEY(school_id) REFERENCES schools(id),
                    FOREIGN KEY(linked_parent_id) REFERENCES parents(id),
                    FOREIGN KEY(linked_staff_id) REFERENCES staff(id)
                );
            """)
            old_cols = [r[1] for r in cur.execute("PRAGMA table_info(users)").fetchall()]
            cols_str = ', '.join(old_cols)
            cur.execute(f"INSERT INTO users_new ({cols_str}) SELECT {cols_str} FROM users")
            cur.execute("DROP TABLE users")
            cur.execute("ALTER TABLE users_new RENAME TO users")
    except Exception:
        pass

    # Add category column to suggestions if missing
    try:
        cur.execute("ALTER TABLE suggestions ADD COLUMN category TEXT NOT NULL DEFAULT 'suggestion'")
    except Exception:
        pass

    # Add reset_token and reset_expiry to users if missing
    try:
        cur.execute("ALTER TABLE users ADD COLUMN reset_token TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE users ADD COLUMN reset_expiry TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE users ADD COLUMN photo_url TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE users ADD COLUMN email TEXT")
    except Exception:
        pass

    # Recreate staff_documents if it has the old schema
    try:
        cur.execute("SELECT is_archived FROM staff_documents LIMIT 0")
    except Exception:
        try:
            cur.execute("DROP TABLE IF EXISTS staff_documents")
        except Exception:
            pass

    # Add original_name and expires_at to staff_documents if missing
    for col, ddl in (
        ('original_name', 'TEXT'),
        ('expires_at', 'TEXT'),
    ):
        try:
            cur.execute(f"ALTER TABLE staff_documents ADD COLUMN {col} {ddl}")
        except Exception:
            pass

    # Add report_type to daily_reports if missing
    try:
        cur.execute("ALTER TABLE daily_reports ADD COLUMN report_type TEXT NOT NULL DEFAULT 'daily'")
    except Exception:
        pass
    # Add weekly/monthly report columns to daily_reports if missing
    for col in ('teacher_name','week_start','week_end','weekly_data','menu_week','activities_week','observations','parent_message','teacher_signature','parent_signature'):
        try:
            cur.execute(f"ALTER TABLE daily_reports ADD COLUMN {col} TEXT")
        except Exception:
            pass

    # Single-school mode: remove extra schools and their data
    extras = cur.execute("SELECT id, name FROM schools WHERE id > 1").fetchall()
    for row in extras:
        sid = row['id']
        cur.execute("DELETE FROM settings WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM parents WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM students WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM staff WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM users WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM gallery WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM admissions WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM needs_requests WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM student_enrollments WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM payment_installments WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM student_payments WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM payment_receipts WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM parent_notifications WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM payroll_items WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM payroll_grille WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM payroll WHERE school_id = ?", (sid,))
        cur.execute("DELETE FROM schools WHERE id = ?", (sid,))

    conn.commit()

    # --- Finance module tables ---
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS revenus (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            reference TEXT NOT NULL,
            date_operation TEXT NOT NULL,
            categorie TEXT NOT NULL,
            eleve_nom TEXT,
            parent_nom TEXT,
            departement TEXT NOT NULL DEFAULT 'General',
            montant REAL NOT NULL DEFAULT 0,
            mode_paiement TEXT NOT NULL DEFAULT 'especes',
            statut TEXT NOT NULL DEFAULT 'encaisser' CHECK(statut IN ('encaisser', 'encaisse', 'annule')),
            observations TEXT,
            justificatif TEXT,
            utilisateur TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    for col in ['reference', 'date_operation', 'categorie', 'departement', 'mode_paiement', 'statut']:
        try:
            cur.execute(f"ALTER TABLE revenus ADD COLUMN {col} TEXT")
        except Exception:
            pass
    try:
        cur.execute("ALTER TABLE revenus ADD COLUMN montant REAL NOT NULL DEFAULT 0")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS depenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            reference TEXT NOT NULL,
            fournisseur TEXT NOT NULL,
            departement TEXT NOT NULL DEFAULT 'General',
            categorie TEXT NOT NULL,
            montant_ht REAL NOT NULL DEFAULT 0,
            tva REAL NOT NULL DEFAULT 0,
            montant_ttc REAL NOT NULL DEFAULT 0,
            mode_paiement TEXT NOT NULL DEFAULT 'especes',
            commentaire TEXT,
            statut TEXT NOT NULL DEFAULT 'brouillon' CHECK(statut IN ('brouillon', 'soumise', 'validee_n1', 'validee_n2', 'validee_n3', 'rejetee', 'payee')),
            utilisateur TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS depense_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            depense_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            original_name TEXT NOT NULL,
            file_size INTEGER NOT NULL DEFAULT 0,
            file_type TEXT NOT NULL DEFAULT 'unknown',
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            nom TEXT NOT NULL,
            chemin TEXT NOT NULL,
            hash_sha256 TEXT NOT NULL,
            taille INTEGER NOT NULL DEFAULT 0,
            type_fichier TEXT NOT NULL DEFAULT 'unknown',
            date_upload TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            utilisateur TEXT
        )""")
    except Exception:
        pass
    for col in ['hash_sha256', 'type_fichier']:
        try:
            cur.execute(f"ALTER TABLE documents ADD COLUMN {col} TEXT")
        except Exception:
            pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            annee TEXT NOT NULL,
            departement TEXT NOT NULL,
            budget_initial REAL NOT NULL DEFAULT 0,
            utilise REAL NOT NULL DEFAULT 0,
            disponible REAL NOT NULL DEFAULT 0,
            alerte_80 INTEGER NOT NULL DEFAULT 0,
            alerte_90 INTEGER NOT NULL DEFAULT 0,
            alerte_100 INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS validation_depenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            depense_id INTEGER NOT NULL,
            niveau INTEGER NOT NULL,
            validateur TEXT NOT NULL,
            validateur_role TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('approuve', 'rejete')),
            commentaire TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS charges_recurrentes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            libelle TEXT NOT NULL,
            fournisseur TEXT,
            montant REAL NOT NULL DEFAULT 0,
            frequence TEXT NOT NULL DEFAULT 'mensuelle' CHECK(frequence IN ('mensuelle', 'trimestrielle', 'semestrielle', 'annuelle')),
            departement TEXT NOT NULL DEFAULT 'General',
            categorie TEXT,
            prochaine_echeance TEXT,
            actif INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS bank_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            account_name TEXT NOT NULL,
            bank_name TEXT,
            account_number TEXT,
            account_type TEXT NOT NULL DEFAULT 'courant' CHECK(account_type IN ('courant','epargne','bloque','pret')),
            currency TEXT NOT NULL DEFAULT 'XOF',
            balance REAL NOT NULL DEFAULT 0,
            opening_balance REAL NOT NULL DEFAULT 0,
            iban TEXT,
            swift TEXT,
            contact_phone TEXT,
            contact_email TEXT,
            notes TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS bank_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            bank_account_id INTEGER NOT NULL,
            transaction_type TEXT NOT NULL CHECK(transaction_type IN ('depot','retrait','virement_emis','virement_recu','frais','interet','cheque_emis','cheque_recu','rapprochement')),
            reference TEXT NOT NULL,
            amount REAL NOT NULL DEFAULT 0,
            balance_after REAL,
            description TEXT,
            transaction_date TEXT NOT NULL,
            beneficiaire TEXT,
            emetteur TEXT,
            categorie TEXT,
            pieces_jointes TEXT,
            reconciliated INTEGER NOT NULL DEFAULT 0,
            reconciliated_at TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS bank_reconciliation (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            bank_account_id INTEGER NOT NULL,
            period TEXT NOT NULL,
            date_debut TEXT NOT NULL,
            date_fin TEXT NOT NULL,
            solde_comptable REAL NOT NULL DEFAULT 0,
            solde_bancaire REAL NOT NULL DEFAULT 0,
            ecart REAL NOT NULL DEFAULT 0,
            statut TEXT NOT NULL DEFAULT 'en_cours' CHECK(statut IN ('en_cours','rapproche','ecart')),
            rapprocheur TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS supplier_invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            reference TEXT NOT NULL,
            fournisseur TEXT NOT NULL,
            invoice_date TEXT NOT NULL,
            due_date TEXT,
            amount_ht REAL NOT NULL DEFAULT 0,
            tva REAL NOT NULL DEFAULT 0,
            amount_ttc REAL NOT NULL DEFAULT 0,
            amount_paid REAL NOT NULL DEFAULT 0,
            category TEXT,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'impayee' CHECK(status IN ('brouillon','impayee','partielle','payee','annulee')),
            file_attachment TEXT,
            notes TEXT,
            created_by TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS fixed_assets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            asset_name TEXT NOT NULL,
            category TEXT NOT NULL,
            purchase_date TEXT,
            purchase_price REAL NOT NULL DEFAULT 0,
            current_value REAL NOT NULL DEFAULT 0,
            depreciation_method TEXT NOT NULL DEFAULT 'lineaire' CHECK(depreciation_method IN ('lineaire','degressif','aucun')),
            depreciation_rate REAL DEFAULT 0,
            residual_value REAL DEFAULT 0,
            location TEXT,
            serial_number TEXT,
            supplier TEXT,
            status TEXT NOT NULL DEFAULT 'actif' CHECK(status IN ('actif','maintenance','revendu','mis_au_rebut')),
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS budget_lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            budget_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            label TEXT NOT NULL,
            budgeted REAL NOT NULL DEFAULT 0,
            actual REAL NOT NULL DEFAULT 0,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS hr_contracts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            type TEXT NOT NULL DEFAULT 'CDI' CHECK(type IN ('CDI','CDD','Stage','Prestation','Essai')),
            start_date TEXT NOT NULL,
            end_date TEXT,
            status TEXT NOT NULL DEFAULT 'actif' CHECK(status IN ('actif','termine','resilie','renouvele')),
            monthly_salary REAL NOT NULL DEFAULT 0,
            position TEXT,
            department TEXT,
            clause TEXT,
            renewal_count INTEGER DEFAULT 0,
            signed_by_employer TEXT,
            signed_by_employee TEXT,
            signed_date TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    # Add contrat document attachment columns if missing
    for col, ddl in (
        ('document_path', 'TEXT'),
        ('original_name', 'TEXT'),
    ):
        try:
            cur.execute(f"ALTER TABLE hr_contracts ADD COLUMN {col} {ddl}")
        except Exception:
            pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS hr_leave_balances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            annee TEXT NOT NULL,
            conges_annuel_total REAL NOT NULL DEFAULT 25,
            conges_annuel_pris REAL NOT NULL DEFAULT 0,
            conges_annuel_restant REAL NOT NULL DEFAULT 25,
            maladie_total REAL NOT NULL DEFAULT 10,
            maladie_pris REAL NOT NULL DEFAULT 0,
            maladie_restant REAL NOT NULL DEFAULT 10,
            permission_total REAL NOT NULL DEFAULT 5,
            permission_pris REAL NOT NULL DEFAULT 0,
            permission_restant REAL NOT NULL DEFAULT 5,
            exceptionnel_total REAL NOT NULL DEFAULT 3,
            exceptionnel_pris REAL NOT NULL DEFAULT 0,
            exceptionnel_restant REAL NOT NULL DEFAULT 3,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            UNIQUE(school_id, staff_id, annee)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS hr_trainings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER,
            titre TEXT NOT NULL,
            organisme TEXT,
            type TEXT NOT NULL DEFAULT 'interne' CHECK(type IN ('interne','externe','en_ligne','certification')),
            start_date TEXT,
            end_date TEXT,
            duree_heures REAL,
            cout REAL DEFAULT 0,
            financement TEXT DEFAULT 'employeur' CHECK(financement IN ('employeur','employe','partage','bourse')),
            certification TEXT,
            statut TEXT NOT NULL DEFAULT 'planifie' CHECK(statut IN ('planifie','en_cours','termine','annule')),
            description TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS hr_discipline (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('avertissement','blame','suspension','retenue_salariale','avertissement_oral','avertissement_ecrit','mise_a_pied','licenciement')),
            motif TEXT NOT NULL,
            description TEXT,
            date_faits TEXT,
            date_notification TEXT,
            sanction TEXT,
            duree TEXT,
            pieces TEXT,
            statut TEXT NOT NULL DEFAULT 'actif' CHECK(statut IN ('actif','cloture','annule')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS hr_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('contrat','cv','diplome','certificat','attestation','carte_identite','casier_judiciaire','assurance','medical','autre')),
            titre TEXT NOT NULL,
            fichier TEXT,
            date_expiration TEXT,
            statut TEXT NOT NULL DEFAULT 'actif' CHECK(statut IN ('actif','expire','archive')),
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS staff_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            document_type TEXT NOT NULL CHECK(document_type IN ('contrat','carte_identite','diplome','casier_judiciaire','certificat_medical','attestation_bancaire','cv','photo','lettre_nomination','evaluation','avertissement')),
            file_name TEXT NOT NULL,
            file_path TEXT NOT NULL,
            file_size INTEGER,
            original_name TEXT,
            description TEXT,
            expires_at TEXT,
            version INTEGER NOT NULL DEFAULT 1,
            is_current INTEGER NOT NULL DEFAULT 1,
            is_archived INTEGER NOT NULL DEFAULT 0,
            archived_at TEXT,
            uploaded_by TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id)
        )""")
    except Exception:
        pass

    # --- Association & Vie Associative tables ---
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            member_type TEXT NOT NULL CHECK(member_type IN ('parent','eleve','enseignant','personnel','ancien_eleve','benevole','partenaire','membre_honneur')),
            photo TEXT,
            full_name TEXT NOT NULL,
            email TEXT,
            phone TEXT,
            address TEXT,
            fonction TEXT,
            statut TEXT NOT NULL DEFAULT 'actif' CHECK(statut IN ('actif','inactif','suspendu')),
            date_adhesion TEXT NOT NULL,
            carte_membre TEXT,
            user_id INTEGER,
            parent_id INTEGER,
            student_id INTEGER,
            staff_id INTEGER,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            member_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('annuelle','mensuelle')),
            montant REAL NOT NULL,
            devise TEXT NOT NULL DEFAULT 'XOF',
            date_paiement TEXT NOT NULL,
            date_debut TEXT NOT NULL,
            date_fin TEXT NOT NULL,
            methode TEXT NOT NULL CHECK(methode IN ('especes','mobile_money','virement','carte','en_ligne')),
            statut TEXT NOT NULL DEFAULT 'paye' CHECK(statut IN ('paye','en_attente','echeance','relance')),
            reference TEXT,
            recu TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            description TEXT,
            date_activite TEXT NOT NULL,
            responsable TEXT,
            budget REAL DEFAULT 0,
            participants_count INTEGER DEFAULT 0,
            statut TEXT NOT NULL DEFAULT 'planifie' CHECK(statut IN ('planifie','en_cours','termine','annule')),
            club_id INTEGER,
            location TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_activity_participants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            activity_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            role TEXT DEFAULT 'participant',
            presence INTEGER DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_clubs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            description TEXT,
            responsable_id INTEGER,
            logo TEXT,
            date_creation TEXT NOT NULL,
            statut TEXT NOT NULL DEFAULT 'actif' CHECK(statut IN ('actif','inactif')),
            max_members INTEGER DEFAULT 0,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_club_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            club_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            role TEXT NOT NULL DEFAULT 'membre' CHECK(role IN ('responsable','co_responsable','membre')),
            date_inscription TEXT NOT NULL,
            statut TEXT NOT NULL DEFAULT 'actif' CHECK(statut IN ('actif','inactif')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            description TEXT,
            date_event TEXT NOT NULL,
            heure_debut TEXT,
            heure_fin TEXT,
            lieu TEXT,
            type TEXT NOT NULL CHECK(type IN ('interne','externe','payant','gratuit')),
            capacite INTEGER DEFAULT 0,
            prix REAL DEFAULT 0,
            responsable_id INTEGER,
            statut TEXT NOT NULL DEFAULT 'planifie' CHECK(statut IN ('planifie','en_cours','termine','annule')),
            qr_code TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_event_participants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL,
            member_id INTEGER,
            full_name TEXT,
            email TEXT,
            phone TEXT,
            billet_type TEXT DEFAULT 'standard',
            qr_code TEXT,
            presence INTEGER DEFAULT 0,
            date_inscription TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_volunteers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            member_id INTEGER NOT NULL,
            disponibilite TEXT,
            competences TEXT,
            missions TEXT,
            heures_total REAL DEFAULT 0,
            missions_count INTEGER DEFAULT 0,
            attestation TEXT,
            statut TEXT NOT NULL DEFAULT 'actif' CHECK(statut IN ('actif','inactif','suspendu')),
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_volunteer_missions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            volunteer_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            date_mission TEXT NOT NULL,
            heures REAL DEFAULT 0,
            statut TEXT NOT NULL DEFAULT 'planifie' CHECK(statut IN ('planifie','en_cours','termine','annule')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            category TEXT NOT NULL CHECK(category IN ('statuts','pv','comptes_rendus','photos','videos','rapports','budget','convocations','autre')),
            title TEXT NOT NULL,
            description TEXT,
            file_name TEXT,
            file_path TEXT,
            file_size INTEGER,
            version INTEGER NOT NULL DEFAULT 1,
            is_current INTEGER NOT NULL DEFAULT 1,
            is_archived INTEGER NOT NULL DEFAULT 0,
            uploaded_by TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_finances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            type TEXT NOT NULL CHECK(type IN ('cotisation','don','sponsoring','subvention','depense','transfert')),
            category TEXT NOT NULL,
            montant REAL NOT NULL,
            devise TEXT NOT NULL DEFAULT 'XOF',
            description TEXT,
            date_operation TEXT NOT NULL,
            membre_id INTEGER,
            club_id INTEGER,
            event_id INTEGER,
            methode TEXT CHECK(methode IN ('especes','mobile_money','virement','cheque','carte','en_ligne')),
            reference TEXT,
            piece_jointe TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS association_communications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            canal TEXT NOT NULL CHECK(canal IN ('email','sms','whatsapp','notification','newsletter')),
            target_type TEXT NOT NULL CHECK(target_type IN ('membres','parents','enseignants','participants','tous')),
            sent_count INTEGER DEFAULT 0,
            sent_at TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    # ──────────────────────────────────────────────
    # Parent Éducateur tables
    # ──────────────────────────────────────────────
    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pe_volunteers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            parent_id INTEGER,
            user_id INTEGER,
            photo TEXT,
            full_name TEXT NOT NULL,
            profession TEXT,
            company TEXT,
            domaine_expertise TEXT,
            years_experience INTEGER DEFAULT 0,
            presentation TEXT,
            langues_parlees TEXT,
            disponibilites TEXT,
            niveau_scope TEXT,
            enfants_inscrits TEXT,
            points_total INTEGER DEFAULT 0,
            badge TEXT DEFAULT 'aucun' CHECK(badge IN ('aucun','bronze','argent','or','ambassadeur')),
            interventions_count INTEGER DEFAULT 0,
            statut TEXT NOT NULL DEFAULT 'actif' CHECK(statut IN ('actif','inactif','en_attente')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pe_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            volunteer_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            class_id INTEGER,
            duree_minutes INTEGER DEFAULT 45,
            objectifs TEXT,
            description TEXT,
            materiel_necessaire TEXT,
            statut TEXT NOT NULL DEFAULT 'en_attente' CHECK(statut IN ('en_attente','valide','refuse')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pe_expertises (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            nom TEXT NOT NULL,
            description TEXT,
            icon TEXT,
            active INTEGER DEFAULT 1
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pe_interventions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            volunteer_id INTEGER NOT NULL,
            application_id INTEGER,
            class_id INTEGER,
            enseignant_id INTEGER,
            salle TEXT,
            date_intervention TEXT NOT NULL,
            heure_debut TEXT,
            heure_fin TEXT,
            duree INTEGER DEFAULT 45,
            titre TEXT NOT NULL,
            objectifs_pedagogiques TEXT,
            materiel_necessaire TEXT,
            nombre_eleves INTEGER DEFAULT 0,
            compte_rendu TEXT,
            statut TEXT NOT NULL DEFAULT 'planifiee' CHECK(statut IN ('planifiee','en_cours','terminee','annulee')),
            validation_teacher INTEGER DEFAULT 0,
            validation_teacher_id INTEGER,
            validation_teacher_at TEXT,
            validation_direction INTEGER DEFAULT 0,
            validation_direction_id INTEGER,
            validation_direction_at TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pe_resources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            intervention_id INTEGER,
            volunteer_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('pdf','powerpoint','video','photo','lien','quiz','document')),
            title TEXT NOT NULL,
            description TEXT,
            file_path TEXT,
            file_size INTEGER,
            url TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pe_evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            intervention_id INTEGER NOT NULL,
            teacher_id INTEGER NOT NULL,
            interet_eleves INTEGER DEFAULT 3 CHECK(interet_eleves BETWEEN 1 AND 5),
            qualite_intervention INTEGER DEFAULT 3 CHECK(qualite_intervention BETWEEN 1 AND 5),
            interaction INTEGER DEFAULT 3 CHECK(interaction BETWEEN 1 AND 5),
            pedagogie INTEGER DEFAULT 3 CHECK(pedagogie BETWEEN 1 AND 5),
            respect_temps INTEGER DEFAULT 3 CHECK(respect_temps BETWEEN 1 AND 5),
            note_globale REAL DEFAULT 3,
            commentaire TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pe_evaluations_eleves (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            intervention_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            smiley TEXT NOT NULL CHECK(smiley IN ('triste','neutre','content','tres_content')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pe_attestations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            intervention_id INTEGER NOT NULL,
            volunteer_id INTEGER NOT NULL,
            numero_attestation TEXT,
            date_generation TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d', 'now')),
            contenu_texte TEXT,
            pdf_path TEXT,
            statut TEXT NOT NULL DEFAULT 'generee' CHECK(statut IN ('generee','envoyee')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pe_gallery (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            intervention_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('photo','video','temoignage')),
            title TEXT,
            file_path TEXT,
            description TEXT,
            authorised INTEGER DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pe_passport_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            volunteer_id INTEGER NOT NULL,
            intervention_id INTEGER,
            points INTEGER NOT NULL DEFAULT 0,
            action TEXT,
            date_action TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d', 'now')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    # ──────────────────────────────────────────────
    # Seed missing permissions (Parent Éducateur + Association if missing)
    # ──────────────────────────────────────────────
    pe_perms = [
        ('parent_educator', 'parent_educator.view', 'Voir le module Parent Educateur', 'Parent Educateur - Vue'),
        ('parent_educator', 'parent_educator.manage', 'Gerer le programme Parent Educateur', 'Parent Educateur - Gestion'),
        ('parent_educator', 'parent_educator.volunteers', 'Gerer les parents volontaires', 'Parent Educateur - Volontaires'),
        ('parent_educator', 'parent_educator.applications', 'Gerer les candidatures', 'Parent Educateur - Candidatures'),
        ('parent_educator', 'parent_educator.interventions', 'Gerer les interventions', 'Parent Educateur - Interventions'),
        ('parent_educator', 'parent_educator.evaluations', 'Gerer les evaluations', 'Parent Educateur - Evaluations'),
        ('parent_educator', 'parent_educator.attestations', 'Generer les attestations', 'Parent Educateur - Attestations'),
        ('parent_educator', 'parent_educator.gallery', 'Gerer la galerie', 'Parent Educateur - Galerie'),
    ]
    assoc_perms_check = [
        ('association', 'association.view', 'Voir le module Association', 'Association - Vue'),
        ('association', 'association.manage', "Gerer l'association", 'Association - Gestion'),
        ('association', 'association.subscriptions', 'Gerer les cotisations', 'Association - Cotisations'),
        ('association', 'association.finances', "Gerer les finances de l'association", 'Association - Finances'),
        ('association', 'association.communications', "Gerer les communications de l'association", 'Association - Communications'),
        ('association', 'association.events', "Gerer les evenements de l'association", 'Association - Evenements'),
        ('association', 'association.reports', "Voir les rapports de l'association", 'Association - Rapports'),
    ]
    for module, code, description, name in pe_perms + assoc_perms_check:
        existing = cur.execute("SELECT id FROM permissions WHERE code = ?", (code,)).fetchone()
        if not existing:
            cur.execute(
                "INSERT INTO permissions (code, name, module, description) VALUES (?, ?, ?, ?)",
                (code, name, module, description)
            )
            perm_id = cur.lastrowid
            # Assign to superadmin (1) and directeur (2)
            cur.execute("INSERT OR IGNORE INTO role_permissions (role_id, permission_id) VALUES (1, ?)", (perm_id,))
            cur.execute("INSERT OR IGNORE INTO role_permissions (role_id, permission_id) VALUES (2, ?)", (perm_id,))

    # Seed default budgets if empty
    if cur.execute("SELECT COUNT(*) FROM budgets").fetchone()[0] == 0:
        departements = ['Administration', 'Cantine', 'Transport', 'Informatique', 'Entretien', 'Marketing', 'Pedagogie']
        for dep in departements:
            cur.execute(
                "INSERT INTO budgets (school_id, annee, departement, budget_initial, utilise, disponible) VALUES (?, ?, ?, ?, ?, ?)",
                (1, '2026', dep, 0, 0, 0)
            )

    conn.commit()

    # --- Seed roles & permissions (always runs, gated per-table) ---

    from auth import hash_password

    # Seed permissions if missing
    if cur.execute("SELECT COUNT(*) FROM permissions").fetchone()[0] == 0:
        all_perms = [
            ('ai', 'ai.view', 'Acceder a l\'assistant IA'),
            ('ai', 'ai.manage', 'Gerer les parametres de l\'assistant IA'),
            ('dashboard', 'dashboard.view', 'Voir le tableau de bord'),
            ('students', 'students.view', 'Voir la gestion des eleves'),
            ('students', 'students.manage', 'Gerer les eleves (ajout/modif/suppression)'),
            ('parents', 'parents.view', 'Voir la gestion des parents'),
            ('parents', 'parents.manage', 'Gerer les parents (ajout/modif/suppression)'),
            ('staff', 'staff.view', 'Voir la gestion du personnel'),
            ('staff', 'staff.manage', 'Gerer le personnel (ajout/modif/suppression)'),
            ('admissions', 'admissions.view', 'Voir les inscriptions'),
            ('admissions', 'admissions.manage', 'Gerer les inscriptions (valider/refuser/supprimer)'),
            ('payments', 'payments.view', 'Voir les paiements/facturation'),
            ('payments', 'payments.manage', 'Gerer les paiements (ajout/modif/suppression/validation)'),
            ('online_payments', 'online_payments.view', 'Voir les paiements en ligne'),
            ('online_payments', 'online_payments.manage', 'Gerer les paiements en ligne (approuver/refuser)'),
            ('payroll', 'payroll.view', 'Voir la paie'),
            ('payroll', 'payroll.manage', 'Gerer la paie'),
            ('communications', 'communications.view', 'Voir les communications'),
            ('communications', 'communications.manage', 'Envoyer et gerer les communications'),
            ('planning', 'planning.view', 'Voir le planning'),
            ('planning', 'planning.manage', 'Gerer le planning et les activites'),
            ('pedagogy', 'pedagogy.view', 'Voir la pedagogie'),
            ('pedagogy', 'pedagogy.manage', 'Gerer la pedagogie (enseignement, notes, exercices, procedures)'),
            ('bilans', 'bilans.view', 'Voir les bilans de competences'),
            ('bilans', 'bilans.manage', 'Gerer les bilans de competences'),
            ('notes', 'notes.view', 'Voir les notes et evaluations'),
            ('notes', 'notes.manage', 'Gerer les notes et evaluations'),
            ('notes', 'notes.validate', 'Valider/publier les evaluations'),
            ('notes', 'notes.reports', 'Voir les rapports de notes'),
            ('cantine', 'cantine.view', 'Voir la cantine et les tarifs'),
            ('cantine', 'cantine.manage', 'Gerer la cantine et les tarifs'),
            ('library', 'library.view', 'Voir la bibliotheque'),
            ('library', 'library.manage', 'Gerer la bibliotheque'),
            ('stock', 'stock.view', 'Voir le stock'),
            ('stock', 'stock.manage', 'Gerer le stock'),
            ('vehicles', 'vehicles.view', 'Voir les vehicules'),
            ('vehicles', 'vehicles.manage', 'Gerer les vehicules'),
            ('biometric', 'biometric.view', 'Voir le pointage biometrique'),
            ('biometric', 'biometric.manage', 'Gerer les terminaux et pointages'),
            ('messaging_parents', 'messaging_parents.view', 'Voir les messages des parents'),
            ('messaging_parents', 'messaging_parents.manage', 'Repondre et gerer les messages parents'),
            ('messaging_staff', 'messaging_staff.view', 'Voir les messages du personnel'),
            ('messaging_staff', 'messaging_staff.manage', 'Repondre et gerer les messages personnel'),
            ('medical', 'medical.view', 'Voir les dossiers medicaux'),
            ('medical', 'medical.manage', 'Gerer les dossiers medicaux'),
            ('gallery', 'gallery.view', 'Voir la galerie'),
            ('gallery', 'gallery.manage', 'Gerer la galerie'),
            ('cahier', 'cahier.view', 'Voir le cahier numerique'),
            ('cahier', 'cahier.manage', 'Gerer le cahier numerique'),
            ('settings', 'settings.view', 'Voir les parametres'),
            ('settings', 'settings.manage', 'Gerer les parametres'),
            ('users', 'users.view', 'Voir les utilisateurs'),
            ('users', 'users.manage', 'Gerer les utilisateurs (ajout/modif/suppression)'),
            ('roles', 'roles.view', 'Voir les roles'),
            ('roles', 'roles.manage', 'Gerer les roles et permissions'),
            ('reports', 'reports.view', 'Voir les rapports'),
            ('reports', 'reports.manage', 'Generer et gerer les rapports'),
            ('events', 'events.view', 'Voir les evenements'),
            ('events', 'events.manage', 'Gerer les evenements (reservations, abonnements)'),
            ('accounting', 'accounting.view', 'Voir la comptabilite centralisee'),
            ('accounting', 'accounting.manage', 'Gerer les ecritures/transferts de caisse'),
            ('accounting', 'accounting.validate', 'Valider/rejeter les depenses'),
            ('finance', 'finance.view', 'Voir le module Finance'),
            ('finance', 'finance.manage', 'Gerer les revenus et depenses'),
            ('finance', 'finance.validate', 'Valider les depenses (workflow)'),
            ('finance', 'finance.budgets', 'Gerer les budgets'),
            ('finance', 'finance.reports', 'Voir les rapports financiers'),
            ('sirh', 'sirh.view', 'Voir le module RH'),
            ('sirh', 'sirh.manage', 'Gerer les donnees RH'),
            ('sirh', 'sirh.contracts', 'Gerer les contrats'),
            ('sirh', 'sirh.leaves', 'Gerer les conges et absences'),
            ('sirh', 'sirh.trainings', 'Gerer les formations'),
            ('sirh', 'sirh.discipline', 'Gerer la discipline'),
            ('sirh', 'sirh.documents', 'Gerer les documents RH'),
            ('sirh', 'sirh.reports', 'Voir les rapports RH'),
            ('sirh', 'sirh.permanences', 'Gerer les permanences'),
            ('hr_recruitment', 'hr_recruitment.view', 'Voir le recrutement'),
            ('hr_recruitment', 'hr_recruitment.manage', 'Gerer le recrutement'),
            ('hr_development', 'hr_development.view', 'Voir le developpement'),
            ('hr_development', 'hr_development.manage', 'Gerer le developpement'),
            ('hr_performance', 'hr_performance.view', 'Voir la performance'),
            ('hr_performance', 'hr_performance.manage', 'Gerer la performance'),
            ('hr_rewards', 'hr_rewards.view', 'Voir les recompenses'),
            ('hr_rewards', 'hr_rewards.manage', 'Gerer les recompenses'),
            ('hr_schedules', 'hr_schedules.view', 'Voir les horaires'),
            ('hr_schedules', 'hr_schedules.manage', 'Gerer les horaires'),
        ]
        cur.executemany(
            "INSERT INTO permissions(code, name, module, description) VALUES (?, ?, ?, ?)",
            [(p[1], p[2], p[0], p[2]) for p in all_perms],
        )

    # Seed built-in roles (independent of permissions seeding)
    if cur.execute("SELECT COUNT(*) FROM roles").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO roles(school_id, name, description, is_system) VALUES (?, ?, ?, ?)",
            [
                (1, 'Super Administrateur', 'Acces complet a toutes les fonctionnalites de l\'application', 1),
                (1, 'Directeur', 'Direction de l\'ecole - gestion globale', 1),
                (1, 'Responsable Pedagogique', 'Gestion pedagogique (enseignement, notes, exercices, bilans)', 1),
                (1, 'Comptable', 'Gestion financiere (paiements, facturation, paie, comptabilite)', 1),
                (1, 'Secretaire', 'Gestion administrative (inscriptions, parents, courrier)', 1),
                (1, 'Parent', 'Espace parent - suivi scolaire et paiements', 1),
                (1, 'Employe', 'Espace personnel - pointage, permissions, messagerie', 1),
            ],
        )

    # Assign permissions
    if cur.execute("SELECT COUNT(*) FROM role_permissions").fetchone()[0] == 0:
        perm_ids = [r['id'] for r in cur.execute("SELECT id FROM permissions").fetchall()]
        role_ids = {}
        for r in cur.execute("SELECT id, name FROM roles").fetchall():
            role_ids[r['name']] = r['id']

        def grant(role_name, *codes):
            rid = role_ids.get(role_name)
            if not rid:
                return
            for code in codes:
                p = cur.execute("SELECT id FROM permissions WHERE code = ?", (code,)).fetchone()
                if p:
                    try:
                        cur.execute("INSERT INTO role_permissions(role_id, permission_id) VALUES (?, ?)", (rid, p['id']))
                    except Exception:
                        pass

        for pid in perm_ids:
            cur.execute("INSERT OR IGNORE INTO role_permissions(role_id, permission_id) VALUES (?, ?)", (role_ids['Super Administrateur'], pid))
        for pid in perm_ids:
            cur.execute("INSERT OR IGNORE INTO role_permissions(role_id, permission_id) VALUES (?, ?)", (role_ids['Directeur'], pid))
        for code in ['dashboard.view', 'students.view', 'students.manage', 'parents.view', 'planning.view', 'planning.manage',
                       'pedagogy.view', 'pedagogy.manage', 'cantine.view', 'cantine.manage',
                       'medical.view', 'medical.manage', 'cahier.view', 'cahier.manage',
                       'gallery.view', 'gallery.manage', 'communications.view', 'communications.manage',
                       'messaging_parents.view', 'messaging_parents.manage', 'messaging_staff.view', 'messaging_staff.manage',
                       'messaging.dashboard', 'messaging.announcements', 'messaging.children', 'messaging.settings',
                       'messaging.attachments', 'messaging.reports',
                       'library.view', 'library.manage', 'biometric.view',
                       'admissions.view', 'admissions.manage', 'reports.view',
                        'bilans.view', 'bilans.manage',
                        'notes.view', 'notes.manage', 'notes.validate']:
            grant('Responsable Pedagogique', code)
        for code in ['dashboard.view', 'payments.view', 'payments.manage', 'online_payments.view', 'online_payments.manage',
                       'payroll.view', 'payroll.manage', 'students.view', 'parents.view', 'staff.view',
                       'reports.view', 'reports.manage', 'accounting.view', 'accounting.manage', 'accounting.validate',
                       'finance.view', 'finance.manage', 'finance.validate', 'finance.budgets', 'finance.reports',
                       'sirh.view', 'sirh.leaves']:
            grant('Comptable', code)
        for code in ['dashboard.view', 'admissions.view', 'admissions.manage', 'parents.view', 'parents.manage',
                       'students.view', 'students.manage', 'communications.view', 'communications.manage',
                       'messaging_parents.view', 'messaging_parents.manage', 'messaging_staff.view',
                       'messaging.dashboard', 'messaging.announcements', 'messaging.children', 'messaging.settings',
                       'messaging.attachments', 'messaging.reports',
                       'planning.view', 'gallery.view', 'library.view', 'events.view', 'events.manage']:
            grant('Secretaire', code)
        for code in ['dashboard.view', 'staff.view', 'biometric.view', 'biometric.manage',
                       'messaging_staff.view', 'messaging_staff.manage', 'planning.view', 'cantine.view',
                       'sirh.view']:
            grant('Employe', code)

    # Assign role_id to existing users
    role_map = {}
    for r in cur.execute("SELECT id, name FROM roles").fetchall():
        role_map[r['name']] = r['id']
    cur.execute("UPDATE users SET role_id = ? WHERE role = 'superadmin' AND role_id IS NULL", (role_map.get('Super Administrateur'),))
    cur.execute("UPDATE users SET role_id = ? WHERE role = 'admin' AND role_id IS NULL", (role_map.get('Directeur'),))
    cur.execute("UPDATE users SET role_id = ? WHERE role = 'parent' AND role_id IS NULL", (role_map.get('Parent'),))
    cur.execute("UPDATE users SET role_id = ? WHERE role = 'staff' AND role_id IS NULL", (role_map.get('Employe'),))

    conn.commit()

    # ─── RH v2 – New tables (always runs, before seed check) ───────
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_recruitment (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            full_name TEXT NOT NULL,
            email TEXT,
            phone TEXT,
            poste TEXT NOT NULL,
            cv_path TEXT,
            lettre_path TEXT,
            statut TEXT NOT NULL DEFAULT 'nouveau' CHECK(statut IN ('nouveau','contacte','entretien','retenu','refuse','embauche')),
            source TEXT,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_interviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            recruitment_id INTEGER,
            candidat_name TEXT NOT NULL,
            interview_date TEXT NOT NULL,
            heure TEXT,
            type TEXT NOT NULL DEFAULT 'physique' CHECK(type IN ('physique','visio','telephonique')),
            interviewer TEXT,
            notes TEXT,
            evaluation INTEGER,
            statut TEXT NOT NULL DEFAULT 'planifie' CHECK(statut IN ('planifie','realise','annule')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_onboarding (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            date_debut TEXT NOT NULL,
            tuteur TEXT,
            checklist TEXT,
            statut TEXT NOT NULL DEFAULT 'en_cours' CHECK(statut IN ('en_cours','termine')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_competences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            competence TEXT NOT NULL,
            niveau TEXT NOT NULL DEFAULT 'debutant' CHECK(niveau IN ('debutant','intermediaire','avance','expert')),
            categorie TEXT,
            date_acquisition TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_certifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            titre TEXT NOT NULL,
            organisme TEXT,
            date_obtention TEXT,
            date_expiration TEXT,
            fichier_path TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_career_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            poste_actuel TEXT,
            poste_souhaite TEXT,
            competences_requises TEXT,
            actions TEXT,
            echeance TEXT,
            statut TEXT NOT NULL DEFAULT 'en_cours' CHECK(statut IN ('en_cours','atteint','abandonne')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_career_moves (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            type TEXT NOT NULL DEFAULT 'promotion' CHECK(type IN ('promotion','mutation','affectation','titularisation','retraite')),
            poste_avant TEXT,
            poste_apres TEXT,
            date_mouvement TEXT NOT NULL,
            motif TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_objectives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            periode_debut TEXT,
            periode_fin TEXT,
            indicateurs TEXT,
            progression INTEGER DEFAULT 0,
            statut TEXT NOT NULL DEFAULT 'en_cours' CHECK(statut IN ('en_cours','atteint','depasse','abandonne')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_performance_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            date_entretien TEXT NOT NULL,
            periode TEXT,
            appreciations TEXT,
            points_amélioration TEXT,
            objectifs_futurs TEXT,
            note_globale REAL,
            evaluator_id INTEGER,
            staff_comment TEXT,
            statut TEXT NOT NULL DEFAULT 'planifie' CHECK(statut IN ('planifie','realise','annule')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_bonuses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('primes','gratification','commission','13e_mois','interessement')),
            montant REAL NOT NULL,
            mois TEXT NOT NULL,
            motif TEXT,
            valide_par INTEGER,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_anniversaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('naissance','embauche')),
            date_event TEXT NOT NULL,
            notified INTEGER DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_rewards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('employe_mois','felicitation','medaille','certificat_reconnaissance','badge_performance')),
            titre TEXT NOT NULL,
            description TEXT,
            date_attribution TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_absences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            date_debut TEXT NOT NULL,
            date_fin TEXT,
            type TEXT NOT NULL CHECK(type IN ('maladie','autorisation','retard','absence_injustifiee')),
            motif TEXT,
            justifie INTEGER DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            jour_semaine INTEGER NOT NULL,
            heure_debut TEXT,
            heure_fin TEXT,
            type TEXT NOT NULL DEFAULT 'normal',
            pause_debut TEXT,
            pause_fin TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    for col in ["pause_debut", "pause_fin"]:
        try:
            cur.execute(f"ALTER TABLE hr_schedules ADD COLUMN {col} TEXT")
        except Exception:
            pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_lateness (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            minutes_retard INTEGER NOT NULL,
            motif TEXT,
            justifie INTEGER DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS hr_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            type TEXT NOT NULL,
            message TEXT NOT NULL,
            niveau TEXT NOT NULL DEFAULT 'info' CHECK(niveau IN ('info','warning','danger')),
            lu INTEGER DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS hr_permanences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            staff_id INTEGER NOT NULL,
            jour_semaine INTEGER NOT NULL,
            date_permanence TEXT,
            heure_debut TEXT NOT NULL,
            heure_fin TEXT NOT NULL,
            lieu TEXT,
            type_permanence TEXT NOT NULL DEFAULT 'normale' CHECK(type_permanence IN ('normale','garde_nuit','weekend','ferie')),
            statut TEXT NOT NULL DEFAULT 'planifiee' CHECK(statut IN ('planifiee','effectuee','annulee')),
            prime REAL DEFAULT 0,
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(staff_id) REFERENCES staff(id)
        )""")
    except Exception:
        pass

    try:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS hr_orgchart (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            parent_id INTEGER,
            title TEXT NOT NULL,
            staff_id INTEGER,
            sort_order INTEGER DEFAULT 0,
            color TEXT DEFAULT '#0EA5E9',
            FOREIGN KEY(school_id) REFERENCES schools(id),
            FOREIGN KEY(parent_id) REFERENCES hr_orgchart(id),
            FOREIGN KEY(staff_id) REFERENCES staff(id)
        )""")
    except Exception:
        pass

    # ── Module Pedagogie v2 ────────────────────────────────────────────
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS pg_programmes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            level TEXT NOT NULL,
            subject TEXT NOT NULL,
            periode TEXT,
            objectifs TEXT,
            notions TEXT,
            activites TEXT,
            competences TEXT,
            statut TEXT NOT NULL DEFAULT 'actif' CHECK(statut IN ('actif','archive')),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS pg_progression (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            level TEXT NOT NULL,
            subject TEXT NOT NULL,
            progression INTEGER DEFAULT 0,
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS pg_cahier_textes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            level TEXT NOT NULL,
            date_seance TEXT NOT NULL,
            subject TEXT,
            teacher_name TEXT,
            lecon TEXT,
            activites TEXT,
            devoirs TEXT,
            observations TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN objective TEXT""")
    except Exception:
        pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN competence TEXT""")
    except Exception:
        pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN supports TEXT""")
    except Exception:
        pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN time_start TEXT""")
    except Exception:
        pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN time_end TEXT""")
    except Exception:
        pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN duration INTEGER""")
    except Exception:
        pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN evaluation TEXT""")
    except Exception:
        pass
    for _col in ['present_count', 'success_count', 'followup_count']:
        try:
            cur.execute(f"ALTER TABLE pg_cahier_textes ADD COLUMN {_col} INTEGER")
        except Exception:
            pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN homework_due TEXT""")
    except Exception:
        pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN attachment_path TEXT""")
    except Exception:
        pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN attachment_original TEXT""")
    except Exception:
        pass
    try:
        cur.execute("""ALTER TABLE pg_cahier_textes ADD COLUMN status TEXT NOT NULL DEFAULT 'brouillon'""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS pg_eval_competences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            domain TEXT NOT NULL,
            skill TEXT NOT NULL,
            niveau TEXT NOT NULL CHECK(niveau IN ('acquis','en_cours','a_renforcer')),
            eval_date TEXT NOT NULL,
            teacher_name TEXT,
            comment TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS pg_suivi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            suivi_date TEXT NOT NULL,
            forces TEXT,
            difficultes TEXT,
            evolution TEXT,
            observations TEXT,
            photos TEXT,
            teacher_name TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS pg_bulletins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            trimestre TEXT NOT NULL,
            commentaire TEXT,
            conseils TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS pg_activites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            type TEXT NOT NULL DEFAULT 'lecture' CHECK(type IN ('lecture','anglais','informatique','musique','arts_plastiques','sport','sciences','autre')),
            level TEXT NOT NULL,
            date_activite TEXT NOT NULL,
            description TEXT,
            photos TEXT,
            videos TEXT,
            teacher_name TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    try:
        cur.execute("""CREATE TABLE IF NOT EXISTS pg_portfolio (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            student_id INTEGER NOT NULL,
            item_type TEXT NOT NULL CHECK(item_type IN ('photo','travail','dessin','video','attestation','evaluation')),
            title TEXT,
            file_url TEXT,
            description TEXT,
            item_date TEXT,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
        )""")
    except Exception:
        pass
    conn.commit()

    # Migration: add sirh.permanences permission for existing installs
    for perm_code, perm_name in [('sirh.permanences', 'Gerer les permanences')]:
        try:
            existing = cur.execute("SELECT id FROM permissions WHERE code = ?", (perm_code,)).fetchone()
            if not existing:
                module_name = perm_code.split('.')[0]
                cur.execute("INSERT INTO permissions(code, name, module, description) VALUES (?, ?, ?, ?)", (perm_code, perm_name, module_name, perm_name))
                for role_name in ['Super Administrateur', 'Directeur']:
                    role = cur.execute("SELECT id FROM roles WHERE name = ?", (role_name,)).fetchone()
                    if role:
                        p = cur.execute("SELECT id FROM permissions WHERE code = ?", (perm_code,)).fetchone()
                        if p:
                            cur.execute("INSERT OR IGNORE INTO role_permissions(role_id, permission_id) VALUES (?, ?)", (role['id'], p['id']))
        except Exception:
            pass
    conn.commit()

    # Migration: seed default orgchart for existing installs
    try:
        if cur.execute("SELECT COUNT(*) FROM hr_orgchart WHERE school_id = 1").fetchone()[0] == 0:
            org_nodes = [
                (1, None, 'Fondatrice', None, 0, '#6a1b9a'),
                (1, 1, 'Directeur General', None, 0, '#0EA5E9'),
                (1, 2, 'Directrice Pedagogique', None, 0, '#2e7d32'),
            ]
            cur.executemany("INSERT INTO hr_orgchart(school_id, parent_id, title, staff_id, sort_order, color) VALUES (?, ?, ?, ?, ?, ?)", org_nodes)
            cur.execute("SELECT id FROM hr_orgchart WHERE title = 'Directrice Pedagogique' AND school_id = 1")
            parent_id = cur.fetchone()['id']
            depts = [
                (1, parent_id, 'Administration', None, 0, '#e65100'),
                (1, parent_id, 'Comptabilite', None, 1, '#00838f'),
                (1, parent_id, 'Ressources Humaines', None, 2, '#c62828'),
                (1, parent_id, 'Enseignants', None, 3, '#4e342e'),
                (1, parent_id, 'Garderie', None, 4, '#827717'),
                (1, parent_id, 'Cantine', None, 5, '#ad1457'),
                (1, parent_id, 'Transport', None, 6, '#37474f'),
                (1, parent_id, 'Entretien', None, 7, '#558b2f'),
                (1, parent_id, 'Securite', None, 8, '#bf360c'),
            ]
            cur.executemany("INSERT INTO hr_orgchart(school_id, parent_id, title, staff_id, sort_order, color) VALUES (?, ?, ?, ?, ?, ?)", depts)
    except Exception:
        pass
    conn.commit()

    # ─── Communication center v2 – permissions migration (always runs, idempotent) ───────
    comm_perms = [
        ('messaging.dashboard', 'Voir le tableau de bord communication'),
        ('messaging.announcements', 'Gerer les annonces generales'),
        ('messaging.children', 'Acceder aux conversations par enfant (cahier de liaison)'),
        ('messaging.settings', 'Gerer les parametres de communication'),
        ('messaging.attachments', 'Voir les pieces jointes des messages'),
        ('messaging.reports', 'Voir les rapports de communication'),
    ]
    for perm_code, perm_name in comm_perms:
        try:
            existing = cur.execute("SELECT id FROM permissions WHERE code = ?", (perm_code,)).fetchone()
            if not existing:
                cur.execute("INSERT INTO permissions(code, name, module, description) VALUES (?, ?, ?, ?)",
                            (perm_code, perm_name, 'messaging', perm_name))
            p = cur.execute("SELECT id FROM permissions WHERE code = ?", (perm_code,)).fetchone()
            if p:
                for role_name in ['Super Administrateur', 'Directeur', 'Responsable Pedagogique', 'Secretaire']:
                    role = cur.execute("SELECT id FROM roles WHERE name = ?", (role_name,)).fetchone()
                    if role:
                        cur.execute("INSERT OR IGNORE INTO role_permissions(role_id, permission_id) VALUES (?, ?)",
                                    (role['id'], p['id']))
        except Exception:
            pass

    # Seed data (runs only once — first app start)
    seeded = cur.execute("SELECT value FROM settings WHERE key = 'db_seeded' AND school_id = 1").fetchone()
    if seeded:
        conn.commit()
        conn.close()
        return

    if cur.execute("SELECT COUNT(*) FROM schools").fetchone()[0] == 0:
        cur.execute("INSERT INTO schools(name, code) VALUES (?, ?)", ("Maison Pakken", "MPK"))
        conn.commit()

    if cur.execute("SELECT COUNT(*) FROM settings WHERE school_id = 1 AND key = 'school_name'").fetchone()[0] == 0:
        default_settings = [
            (1, "school_name", "Maison Pakken"),
            (1, "school_slogan", "Excellence, discipline et accompagnement familial"),
            (1, "school_email", "contact@maisonpakken.ci"),
            (1, "school_phone", "+225 01 02 03 04 05"),
            (1, "school_address", "Abidjan, Cocody"),
            (1, "school_year", "2025-2026"),
        ]
        cur.executemany("INSERT OR IGNORE INTO settings(school_id, key, value) VALUES (?, ?, ?)", default_settings)
        conn.commit()

    # Add new stock permissions to fresh install list
    all_perms_extra = [
        ('stock', 'stock.entries', 'Gerer les entrees de stock'),
        ('stock', 'stock.inventory', 'Gerer les inventaires'),
        ('stock', 'stock.requests', 'Gerer les demandes de materiel'),
    ]

    if cur.execute("SELECT COUNT(*) FROM parents").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO parents(full_name, phone, email, address) VALUES (?, ?, ?, ?)",
            [
                ("Aminata Kouassi", "+225 07 00 00 00 01", "aminata@maisonpakken.test", "Cocody, Abidjan"),
                ("Jean Koffi", "+225 07 00 00 00 02", "jean@maisonpakken.test", "Yopougon, Abidjan"),
                ("Clarisse Yao", "+225 07 00 00 00 03", "clarisse@maisonpakken.test", "Bingerville"),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO students(full_name, class_name, birth_date, parent_id, matricule) VALUES (?, ?, ?, ?, ?)",
            [
                ("Noah Kouassi", "CP1", "2018-01-12", 1, "MP-2018-00001"),
                ("Lina Kouassi", "Moyenne Section", "2019-05-03", 1, "MP-2019-00001"),
                ("David Koffi", "CE1", "2017-09-22", 2, "MP-2017-00001"),
                ("Sarah Yao", "CM1", "2015-11-18", 3, "MP-2015-00001"),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM admission_dossiers").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO admission_dossiers(school_id, document_name, category, description, is_required, order_index) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (1, "Acte de naissance", "Identite", "Copie integrale de l'acte de naissance", 1, 1),
                (1, "Photo d'identite", "Photos", "2 photos d'identite recentes", 1, 2),
                (1, "Certificat de residence", "Residence", "Attestation de residence du parent", 1, 3),
                (1, "Certificat medical", "Medical", "Certificat de bonne sante", 1, 4),
                (1, "Carnet de vaccination", "Medical", "A jour selon le calendrier national", 1, 5),
                (1, "Extrait d'immatriculation", "Identite", "Pour les parents etrangers", 0, 6),
                (1, "Bulletin de salaire", "Financier", "3 derniers bulletins du parent", 1, 7),
                (1, "Attestation de travail", "Financier", "Delivree par l'employeur", 1, 8),
                (1, "Releve de notes precedent", "Scolarite", "Dernier releve de notes de l'eleve", 0, 9),
                (1, "Certificat de radiation", "Scolarite", "En cas de changement d'ecole", 0, 10),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM staff").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO staff(full_name, position, phone, email) VALUES (?, ?, ?, ?)",
            [
                ("Mariam Bamba", "Directrice", "+225 01 10 20 30 40", "direction@maisonpakken.test"),
                ("Arthur Kone", "Surveillant general", "+225 05 11 22 33 44", "surveillance@maisonpakken.test"),
                ("Awa Toure", "Secretaire", "+225 07 55 66 77 88", "secretariat@maisonpakken.test"),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM gallery").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO gallery(school_id, title, image_url, description, category, school_year) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (1, "Journee culturelle", "/static/uploads/default1.jpg", "Moments forts des activites culturelles de l'ecole.", "Fetes scolaires", "2025-2026"),
                (1, "Salle numerique", "/static/uploads/default2.jpg", "Presentation des espaces d'apprentissage modernes de Maison Pakken.", "Primaire", "2025-2026"),
                (1, "Sortie educative", "/static/uploads/default3.jpg", "Visite scolaire et decouverte sur le terrain.", "Sorties educatives", "2025-2026"),
            ],
        )

    cur.execute("UPDATE gallery SET image_url = '/static/uploads/default1.jpg' WHERE image_url LIKE 'https://images.unsplash.com%1503676260728%'")
    cur.execute("UPDATE gallery SET image_url = '/static/uploads/default2.jpg' WHERE image_url LIKE 'https://images.unsplash.com%1513258496099%'")
    cur.execute("UPDATE gallery SET image_url = '/static/uploads/default3.jpg' WHERE image_url LIKE 'https://images.unsplash.com%1509062522246%'")

    # Seed default stock suppliers
    if cur.execute("SELECT COUNT(*) FROM stock_suppliers WHERE school_id = 1").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO stock_suppliers(school_id, name, contact, phone, email, active) VALUES (?, ?, ?, ?, ?, 1)",
            [
                (1, "Fournitures Plus", "M. Diallo", "+225 01 11 11 11", "contact@fournplus.ci"),
                (1, "Alimentation Generale", "Mme Bamba", "+225 02 22 22 22", "bamba@alimgen.ci"),
                (1, "Materiel Educatif SARL", "M. Kone", "+225 03 33 33 33", "kone@matedu.ci"),
                (1, "Produits d'Entretien CI", "M. Traore", "+225 04 44 44 44", "traore@pentretien.ci"),
            ],
        )

    # Default settings for school 1 (only if not set)
    if cur.execute("SELECT COUNT(*) FROM settings WHERE school_id = 1 AND key = 'school_name'").fetchone()[0] == 0:
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_name', 'Maison Pakken')")
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_slogan', 'Excellence, discipline et accompagnement familial')")
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_email', 'contact@maisonpakken.test')")
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_phone', '+225 27 22 00 11 22')")
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_address', 'Riviera 4, Abidjan')")
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_year', '2025-2026')")
        conn.commit()

    # --- Seed roles & permissions ---

    from auth import hash_password

    # Seed permissions if missing
    if cur.execute("SELECT COUNT(*) FROM permissions").fetchone()[0] == 0:
        all_perms = list(all_perms_extra) + [
            ('ai', 'ai.view', 'Acceder a l\'assistant IA'),
            ('ai', 'ai.manage', 'Gerer les parametres de l\'assistant IA'),
            ('dashboard', 'dashboard.view', 'Voir le tableau de bord'),
            ('students', 'students.view', 'Voir la gestion des eleves'),
            ('students', 'students.manage', 'Gerer les eleves (ajout/modif/suppression)'),
            ('parents', 'parents.view', 'Voir la gestion des parents'),
            ('parents', 'parents.manage', 'Gerer les parents (ajout/modif/suppression)'),
            ('staff', 'staff.view', 'Voir la gestion du personnel'),
            ('staff', 'staff.manage', 'Gerer le personnel (ajout/modif/suppression)'),
            ('admissions', 'admissions.view', 'Voir les inscriptions'),
            ('admissions', 'admissions.manage', 'Gerer les inscriptions (valider/refuser/supprimer)'),
            ('payments', 'payments.view', 'Voir les paiements/facturation'),
            ('payments', 'payments.manage', 'Gerer les paiements (ajout/modif/suppression/validation)'),
            ('online_payments', 'online_payments.view', 'Voir les paiements en ligne'),
            ('online_payments', 'online_payments.manage', 'Gerer les paiements en ligne (approuver/refuser)'),
            ('payroll', 'payroll.view', 'Voir la paie'),
            ('payroll', 'payroll.manage', 'Gerer la paie'),
            ('communications', 'communications.view', 'Voir les communications'),
            ('communications', 'communications.manage', 'Envoyer et gerer les communications'),
            ('planning', 'planning.view', 'Voir le planning'),
            ('planning', 'planning.manage', 'Gerer le planning et les activites'),
            ('pedagogy', 'pedagogy.view', 'Voir la pedagogie'),
            ('pedagogy', 'pedagogy.manage', 'Gerer la pedagogie (enseignement, notes, exercices, procedures)'),
            ('bilans', 'bilans.view', 'Voir les bilans de competences'),
            ('bilans', 'bilans.manage', 'Gerer les bilans de competences'),
            ('notes', 'notes.view', 'Voir les notes et evaluations'),
            ('notes', 'notes.manage', 'Gerer les notes et evaluations'),
            ('notes', 'notes.validate', 'Valider/publier les evaluations'),
            ('notes', 'notes.reports', 'Voir les rapports de notes'),
            ('cantine', 'cantine.view', 'Voir la cantine et les tarifs'),
            ('cantine', 'cantine.manage', 'Gerer la cantine et les tarifs'),
            ('library', 'library.view', 'Voir la bibliotheque'),
            ('library', 'library.manage', 'Gerer la bibliotheque'),
            ('stock', 'stock.view', 'Voir le stock'),
            ('stock', 'stock.manage', 'Gerer le stock'),
            ('vehicles', 'vehicles.view', 'Voir les vehicules'),
            ('vehicles', 'vehicles.manage', 'Gerer les vehicules'),
            ('biometric', 'biometric.view', 'Voir le pointage biometrique'),
            ('biometric', 'biometric.manage', 'Gerer les terminaux et pointages'),
            ('messaging_parents', 'messaging_parents.view', 'Voir les messages des parents'),
            ('messaging_parents', 'messaging_parents.manage', 'Repondre et gerer les messages parents'),
            ('messaging_staff', 'messaging_staff.view', 'Voir les messages du personnel'),
            ('messaging_staff', 'messaging_staff.manage', 'Repondre et gerer les messages personnel'),
            ('medical', 'medical.view', 'Voir les dossiers medicaux'),
            ('medical', 'medical.manage', 'Gerer les dossiers medicaux'),
            ('gallery', 'gallery.view', 'Voir la galerie'),
            ('gallery', 'gallery.manage', 'Gerer la galerie'),
            ('cahier', 'cahier.view', 'Voir le cahier numerique'),
            ('cahier', 'cahier.manage', 'Gerer le cahier numerique'),
            ('settings', 'settings.view', 'Voir les parametres'),
            ('settings', 'settings.manage', 'Gerer les parametres'),
            ('users', 'users.view', 'Voir les utilisateurs'),
            ('users', 'users.manage', 'Gerer les utilisateurs (ajout/modif/suppression)'),
            ('roles', 'roles.view', 'Voir les roles'),
            ('roles', 'roles.manage', 'Gerer les roles et permissions'),
            ('reports', 'reports.view', 'Voir les rapports'),
            ('reports', 'reports.manage', 'Generer et gerer les rapports'),
            ('events', 'events.view', 'Voir les evenements'),
            ('events', 'events.manage', 'Gerer les evenements (reservations, abonnements)'),
            ('accounting', 'accounting.view', 'Voir la comptabilite centralisee'),
            ('accounting', 'accounting.manage', 'Gerer les ecritures/transferts de caisse'),
            ('accounting', 'accounting.validate', 'Valider/rejeter les depenses'),
            ('finance', 'finance.view', 'Voir le module Finance'),
            ('finance', 'finance.manage', 'Gerer les revenus et depenses'),
            ('finance', 'finance.validate', 'Valider les depenses (workflow)'),
            ('finance', 'finance.budgets', 'Gerer les budgets'),
            ('finance', 'finance.reports', 'Voir les rapports financiers'),
            ('sirh', 'sirh.view', 'Voir le module RH'),
            ('sirh', 'sirh.manage', 'Gerer les donnees RH'),
            ('sirh', 'sirh.contracts', 'Gerer les contrats'),
            ('sirh', 'sirh.leaves', 'Gerer les conges et absences'),
            ('sirh', 'sirh.trainings', 'Gerer les formations'),
            ('sirh', 'sirh.discipline', 'Gerer la discipline'),
            ('sirh', 'sirh.documents', 'Gerer les documents RH'),
            ('sirh', 'sirh.reports', 'Voir les rapports RH'),
            ('sirh', 'sirh.permanences', 'Gerer les permanences'),
            ('association', 'association.view', 'Voir le module Association'),
            ('association', 'association.manage', 'Gerer l\'association (adherents, clubs, activites)'),
            ('association', 'association.subscriptions', 'Gerer les cotisations'),
            ('association', 'association.finances', 'Gerer les finances de l\'association'),
            ('association', 'association.communications', 'Gerer les communications de l\'association'),
            ('association', 'association.events', 'Gerer les evenements de l\'association'),
            ('association', 'association.reports', 'Voir les rapports de l\'association'),
            ('vehicles', 'vehicles.transport', 'Gerer le transport scolaire'),
        ]
        cur.executemany(
            "INSERT INTO permissions(code, name, module, description) VALUES (?, ?, ?, ?)",
            [(p[1], p[2], p[0], p[2]) for p in all_perms],
        )

    # Seed built-in roles (independent of permissions seeding)
    if cur.execute("SELECT COUNT(*) FROM roles").fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO roles(school_id, name, description, is_system) VALUES (?, ?, ?, ?)",
            [
                (1, 'Super Administrateur', 'Acces complet a toutes les fonctionnalites de l\'application', 1),
                (1, 'Directeur', 'Direction de l\'ecole - gestion globale', 1),
                (1, 'Responsable Pedagogique', 'Gestion pedagogique (enseignement, notes, exercices, bilans)', 1),
                (1, 'Comptable', 'Gestion financiere (paiements, facturation, paie, comptabilite)', 1),
                (1, 'Secretaire', 'Gestion administrative (inscriptions, parents, courrier)', 1),
                (1, 'Parent', 'Espace parent - suivi scolaire et paiements', 1),
                (1, 'Employe', 'Espace personnel - pointage, permissions, messagerie', 1),
            ],
        )

    # Assign permissions
    if cur.execute("SELECT COUNT(*) FROM role_permissions").fetchone()[0] == 0:
        perm_ids = [r['id'] for r in cur.execute("SELECT id FROM permissions").fetchall()]
        role_ids = {}
        for r in cur.execute("SELECT id, name FROM roles").fetchall():
            role_ids[r['name']] = r['id']

        def grant(role_name, *codes):
            rid = role_ids.get(role_name)
            if not rid:
                return
            for code in codes:
                p = cur.execute("SELECT id FROM permissions WHERE code = ?", (code,)).fetchone()
                if p:
                    try:
                        cur.execute("INSERT INTO role_permissions(role_id, permission_id) VALUES (?, ?)", (rid, p['id']))
                    except Exception:
                        pass

        # Super Administrateur: all permissions
        for pid in perm_ids:
            cur.execute("INSERT OR IGNORE INTO role_permissions(role_id, permission_id) VALUES (?, ?)", (role_ids['Super Administrateur'], pid))

        # Directeur: all permissions
        for pid in perm_ids:
            cur.execute("INSERT OR IGNORE INTO role_permissions(role_id, permission_id) VALUES (?, ?)", (role_ids['Directeur'], pid))

        # Responsable Pedagogique
        for code in ['dashboard.view', 'students.view', 'students.manage', 'parents.view', 'planning.view', 'planning.manage',
                       'pedagogy.view', 'pedagogy.manage', 'cantine.view', 'cantine.manage',
                       'medical.view', 'medical.manage', 'cahier.view', 'cahier.manage',
                       'gallery.view', 'gallery.manage', 'communications.view', 'communications.manage',
                       'messaging_parents.view', 'messaging_parents.manage', 'messaging_staff.view', 'messaging_staff.manage',
                       'library.view', 'library.manage', 'biometric.view',
                       'admissions.view', 'admissions.manage', 'reports.view',
                        'bilans.view', 'bilans.manage',
                        'notes.view', 'notes.manage', 'notes.validate',
                        'association.view', 'association.manage', 'association.subscriptions', 'association.events']:
            grant('Responsable Pedagogique', code)

        # Comptable
        for code in ['dashboard.view', 'payments.view', 'payments.manage', 'online_payments.view', 'online_payments.manage',
                       'payroll.view', 'payroll.manage', 'students.view', 'parents.view', 'staff.view',
                       'reports.view', 'reports.manage', 'accounting.view', 'accounting.manage', 'accounting.validate',
                       'finance.view', 'finance.manage', 'finance.validate', 'finance.budgets', 'finance.reports',
                       'sirh.view', 'sirh.leaves',
                       'association.view', 'association.finances', 'association.reports']:
            grant('Comptable', code)

        # Secretaire
        for code in ['dashboard.view', 'admissions.view', 'admissions.manage', 'parents.view', 'parents.manage',
                       'students.view', 'students.manage', 'communications.view', 'communications.manage',
                       'messaging_parents.view', 'messaging_parents.manage', 'messaging_staff.view',
                       'planning.view', 'gallery.view', 'library.view', 'events.view', 'events.manage',
                       'association.view', 'association.manage', 'association.subscriptions', 'association.events', 'association.communications']:
            grant('Secretaire', code)

        # Parent: no granular permissions needed (handled by role check)
        # Employe
        for code in ['dashboard.view', 'staff.view', 'biometric.view', 'biometric.manage',
                       'messaging_staff.view', 'messaging_staff.manage', 'planning.view', 'cantine.view',
                       'sirh.view']:
            grant('Employe', code)

    # Seed default user accounts
    if cur.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        import secrets as _secrets
        role_map = {}
        for r in cur.execute("SELECT id, name FROM roles").fetchall():
            role_map[r['name']] = r['id']
        admin_user = os.getenv("ADMIN_USERNAME", "admin")
        is_production = os.getenv("APP_ENV", "development") == "production"
        admin_pass = os.getenv("ADMIN_PASSWORD", "")
        super_pass = os.getenv("SUPERADMIN_PASSWORD", "")
        parent_pass = os.getenv("PARENT_PASSWORD", "")
        if is_production:
            # In production, never fall back to known default passwords.
            admin_pass = admin_pass or _secrets.token_urlsafe(16)
            super_pass = super_pass or _secrets.token_urlsafe(16)
            parent_pass = parent_pass or _secrets.token_urlsafe(16)
        else:
            admin_pass = admin_pass or "admin123"
            super_pass = super_pass or "super123"
            parent_pass = parent_pass or "parent123"
            print("ATTENTION: Comptes par defaut (admin/admin123, superadmin/super123, parent1/parent123). "
                  "Definissez ADMIN_PASSWORD / SUPERADMIN_PASSWORD / PARENT_PASSWORD en production.")
        cur.executemany(
            "INSERT INTO users(username, school_id, full_name, password_hash, role, linked_parent_id, role_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("superadmin", 1, "Super Administrateur", hash_password(super_pass), "superadmin", None, role_map.get('Super Administrateur')),
                (admin_user, 1, "Administrateur Maison Pakken", hash_password(admin_pass), "admin", None, role_map.get('Directeur')),
                ("parent1", 1, "Aminata Kouassi", hash_password(parent_pass), "parent", 1, role_map.get('Parent')),
            ],
        )

    # Seed default orgchart structure
    if cur.execute("SELECT COUNT(*) FROM hr_orgchart WHERE school_id = 1").fetchone()[0] == 0:
        org_nodes = [
            (1, None, 'Fondatrice', None, 0, '#6a1b9a'),
            (1, 1, 'Directeur General', None, 0, '#0EA5E9'),
            (1, 2, 'Directrice Pedagogique', None, 0, '#2e7d32'),
        ]
        cur.executemany("INSERT INTO hr_orgchart(school_id, parent_id, title, staff_id, sort_order, color) VALUES (?, ?, ?, ?, ?, ?)", org_nodes)
        cur.execute("SELECT id FROM hr_orgchart WHERE title = 'Directrice Pedagogique' AND school_id = 1")
        parent_id = cur.fetchone()['id']
        depts = [
            (1, parent_id, 'Administration', None, 0, '#e65100'),
            (1, parent_id, 'Comptabilite', None, 1, '#00838f'),
            (1, parent_id, 'Ressources Humaines', None, 2, '#c62828'),
            (1, parent_id, 'Enseignants', None, 3, '#4e342e'),
            (1, parent_id, 'Garderie', None, 4, '#827717'),
            (1, parent_id, 'Cantine', None, 5, '#ad1457'),
            (1, parent_id, 'Transport', None, 6, '#37474f'),
            (1, parent_id, 'Entretien', None, 7, '#558b2f'),
            (1, parent_id, 'Securite', None, 8, '#bf360c'),
        ]
        cur.executemany("INSERT INTO hr_orgchart(school_id, parent_id, title, staff_id, sort_order, color) VALUES (?, ?, ?, ?, ?, ?)", depts)
    conn.commit()

    # Backfill: inscriptions comptables (student_enrollments + échéancier) des élèves existants
    try:
        import calendar as _cal
        _today = datetime.now()
        _y, _m = _today.year, _today.month
        _annee = f"{_y}-{_y + 1}" if _m >= 9 else f"{_y - 1}-{_y}"

        def _tarifs_annual(_cur, _school_id):
            _out = {'scolarite': 0.0, 'cantine': 0.0, 'transport': 0.0, 'tenue': 0.0, 'autres': 0.0}
            _mult = {'mensuel': 12, 'trimestriel': 4, 'semestriel': 2, 'annuel': 1, 'ponctuel': 1}
            for _r in _cur.execute("SELECT category, label, amount, period FROM school_tariffs WHERE school_id = ?", (_school_id,)).fetchall():
                _cat = (_r['category'] or '').lower()
                _lab = (_r['label'] or '').lower()
                _mm = _mult.get((_r['period'] or '').lower(), 1)
                _key = None
                for _k, _nd in (('scolarite', ('scolar', 'pension', 'ecole')),
                                ('cantine', ('cantine', 'restauration', 'repas')),
                                ('transport', ('transport', 'bus', 'navette')),
                                ('tenue', ('tenue', 'uniforme'))):
                    if any(_n in _cat for _n in _nd) or any(_n in _lab for _n in _nd):
                        _key = _k
                        break
                _out[_key or 'autres'] += float(_r['amount'] or 0) * _mm
            return _out

        for _r in cur.execute("SELECT id, school_id, class_name FROM students").fetchall():
            if cur.execute("SELECT id FROM student_enrollments WHERE student_id = ? AND annee_scolaire = ?",
                           (_r['id'], _annee)).fetchone():
                continue
            _t = _tarifs_annual(cur, _r['school_id'])
            _eid = cur.execute("""
                INSERT INTO student_enrollments
                (school_id, student_id, annee_scolaire, class_name, status,
                 tarif_scolarite, tarif_cantine, tarif_transport, tarif_tenue, tarif_autres)
                VALUES (?,?,?,?, 'active',?,?,?,?,?)""",
                               (_r['school_id'], _r['id'], _annee, _r['class_name'],
                                _t['scolarite'], _t['cantine'], _t['transport'], _t['tenue'], _t['autres'])).lastrowid
            _basis = _t['scolarite'] or sum(_t.values())
            if _basis <= 0:
                continue
            _monthly = round(_basis / 12, 2)
            _start = int(_annee.split('-')[0])
            for _i in range(12):
                _mn = ((9 + _i - 1) % 12) + 1
                _yr = _start if _mn >= 9 else _start + 1
                _last = _cal.monthrange(_yr, _mn)[1]
                _dd = f"{_yr:04d}-{_mn:02d}-{min(10, _last):02d}"
                cur.execute("""
                    INSERT INTO payment_installments
                    (school_id, enrollment_id, student_id, annee_scolaire, numero, libelle, due_date, amount)
                    VALUES (?,?,?,?,?,?,?,?)""",
                            (_r['school_id'], _eid, _r['id'], _annee, _i + 1,
                             f"Échéance {_i + 1}", _dd, _monthly))
        conn.commit()
    except Exception as _e:
        print("Backfill inscriptions :", _e)
        pass
    conn.commit()

    cur.execute("INSERT OR IGNORE INTO settings(school_id, key, value) VALUES (1, 'db_seeded', '1')")
    conn.commit()
    conn.close()

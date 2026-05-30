import os
import sqlite3
from datetime import datetime
from pathlib import Path
import config

def db_connection():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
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
            FOREIGN KEY(school_id) REFERENCES schools(id)
        );

        CREATE TABLE IF NOT EXISTS gallery (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            image_url TEXT NOT NULL,
            description TEXT,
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
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'approved', 'rejected')),
            documents TEXT,
            notes TEXT,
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
            capacity INTEGER NOT NULL DEFAULT 1,
            driver_name TEXT,
            escort_name TEXT,
            insurance_info TEXT,
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'maintenance', 'out_of_service')),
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
            maintenance_type TEXT NOT NULL CHECK(maintenance_type IN ('oil_change', 'repair', 'tires', 'insurance', 'other')),
            date TEXT NOT NULL,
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
        cur.execute("ALTER TABLE stock_products ADD COLUMN price REAL NOT NULL DEFAULT 0")
    except Exception:
        pass

    for table in ["parents", "users", "students", "staff", "gallery", "space_bookings", "pool_subscriptions", "admissions", "planning", "activities", "payments", "books", "book_loans", "communications", "suggestions", "notifications", "payment_requests", "staff_pointage", "staff_permissions", "staff_evaluations", "payroll", "accounting_entries", "procedures", "cantine_menus", "school_tariffs", "admission_dossiers", "student_medical_dossiers", "medical_documents", "pedagogie_normal", "pedagogie_special", "bilans_competences", "exercices", "student_notes",                     "daily_reports", "messages", "appointments", "push_subscriptions", "stock_products", "stock_movements", "vehicles", "vehicle_fuel", "vehicle_maintenance", "biometric_devices", "biometric_logs", "school_accreditations"]:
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
    try:
        cur.execute("UPDATE staff SET children_count = CAST(children_count AS INTEGER) WHERE children_count IS NOT NULL")
    except Exception:
        pass
    for col in ['performance_score']:
        try:
            cur.execute(f"ALTER TABLE staff_weekly_bilans ADD COLUMN {col} INTEGER")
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
    for col in ['gender','languages','admission_date','attendance_days','father_name','father_address','father_email','father_mobile','father_phone','father_job','father_employer','father_employer_phone','father_spouse_name','mother_married_name','mother_firstname','mother_maiden_name','mother_address','mother_mobile','mother_phone','mother_email','mother_job','mother_employer','mother_employer_phone','mother_spouse_name','guardian_name','guardian_address','guardian_phone','guardian_job','guardian_mobile','lives_with','authorized_persons','emergency_contacts','invoice_address','medical_age','medical_height','medical_weight','vaccines_obligatory','vaccines_uptodate','has_allergies','allergies_details','has_health_problems','health_problems_details','has_medications','medications_details','medications_side_effects','has_medical_dispositions','medical_dispositions_details','eats_well','preferred_foods','other_health_issues','doctor_name','doctor_address','doctor_phone','consent_activities','consent_photos','consent_emergency','consent_commitment','signature_date','signature']:
        try:
            cur.execute(f"ALTER TABLE admissions ADD COLUMN {col} TEXT")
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
    # Backfill matricule for existing students that don't have one
    rows = cur.execute("SELECT id, school_id, class_name FROM students WHERE matricule IS NULL OR matricule = ''").fetchall()
    for row in rows:
        class_lower = row['class_name'].lower()
        if 'creche' in class_lower or 'crèche' in class_lower or 'nursery' in class_lower:
            prefix = 'D'
        elif 'garderie' in class_lower or 'daycare' in class_lower:
            continue
        elif 'moyen' in class_lower or class_lower.startswith('ms'):
            prefix = 'J'
        elif 'grande' in class_lower or class_lower.startswith('gs'):
            prefix = 'S'
        else:
            prefix = row['class_name'].upper()
        year = '25'
        pattern = f"MPK-{prefix}-{year}-%"
        count = cur.execute(
            "SELECT COUNT(*) FROM students WHERE school_id = ? AND matricule LIKE ?",
            (row['school_id'], pattern),
        ).fetchone()[0]
        seq = count + 1
        matricule = f"MPK-{prefix}-{year}-{seq:04d}"
        cur.execute("UPDATE students SET matricule=? WHERE id=?", (matricule, row['id']))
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

    try:
        cols = [r[1] for r in cur.execute("PRAGMA table_info(users)").fetchall()]
        if "plain_password" in cols:
            cur.execute("ALTER TABLE users DROP COLUMN plain_password")
        if "linked_staff_id" not in cols:
            cur.execute("ALTER TABLE users ADD COLUMN linked_staff_id INTEGER REFERENCES staff(id)")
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

    conn.commit()

    # Seed data (runs only once — first app start)
    seeded = cur.execute("SELECT value FROM settings WHERE key = 'db_seeded' AND school_id = 1").fetchone()
    if seeded:
        conn.commit()
        conn.close()
        return

    if cur.execute("SELECT COUNT(*) FROM schools").fetchone()[0] == 0:
        cur.execute("INSERT INTO schools(name, code) VALUES (?, ?)", ("Maison Pakken", "MPK"))
        cur.execute("INSERT INTO schools(name, code) VALUES (?, ?)", ("Les Papillons", "PAP"))
        cur.execute("INSERT INTO schools(name, code) VALUES (?, ?)", ("Les Angelots", "ANG"))
        conn.commit()

    if cur.execute("SELECT COUNT(*) FROM settings WHERE school_id = 1 AND key = 'school_name'").fetchone()[0] == 0:
        default_settings = [
            (1, "school_name", "Maison Pakken"),
            (1, "school_slogan", "Excellence, discipline et accompagnement familial"),
            (1, "school_email", "contact@maisonpakken.ci"),
            (1, "school_phone", "+225 01 02 03 04 05"),
            (1, "school_address", "Abidjan, Cocody"),
            (1, "school_year", "2025-2026"),
            (2, "school_name", "Les Papillons"),
            (2, "school_slogan", "Grandir en toute confiance"),
            (2, "school_email", "contact@lespapillons.ci"),
            (2, "school_phone", "+225 05 06 07 08 09"),
            (2, "school_year", "2025-2026"),
            (3, "school_name", "Les Angelots"),
            (3, "school_slogan", "Savoir et sagesse"),
            (3, "school_email", "contact@lesangelots.ci"),
            (3, "school_phone", "+225 07 08 09 10 11"),
            (3, "school_year", "2025-2026"),
        ]
        cur.executemany("INSERT OR IGNORE INTO settings(school_id, key, value) VALUES (?, ?, ?)", default_settings)
        conn.commit()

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
                ("Noah Kouassi", "CP1", "2018-01-12", 1, "MPK-PS-2018-0001"),
                ("Lina Kouassi", "Moyenne Section", "2019-05-03", 1, "MPK-PS-2019-0001"),
                ("David Koffi", "CE1", "2017-09-22", 2, "MPK-PS-2017-0001"),
                ("Sarah Yao", "CM1", "2015-11-18", 3, "MPK-PS-2015-0001"),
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
            "INSERT INTO gallery(school_id, title, image_url, description) VALUES (?, ?, ?, ?)",
            [
                (1, "Journee culturelle", "/static/uploads/default1.jpg", "Moments forts des activites culturelles de l'ecole."),
                (1, "Salle numerique", "/static/uploads/default2.jpg", "Presentation des espaces d'apprentissage modernes de Maison Pakken."),
                (1, "Sortie educative", "/static/uploads/default3.jpg", "Visite scolaire et decouverte sur le terrain."),
            ],
        )

    cur.execute("UPDATE gallery SET image_url = '/static/uploads/default1.jpg' WHERE image_url LIKE 'https://images.unsplash.com%1503676260728%'")
    cur.execute("UPDATE gallery SET image_url = '/static/uploads/default2.jpg' WHERE image_url LIKE 'https://images.unsplash.com%1513258496099%'")
    cur.execute("UPDATE gallery SET image_url = '/static/uploads/default3.jpg' WHERE image_url LIKE 'https://images.unsplash.com%1509062522246%'")

    # Default settings for school 1 (only if not set)
    if cur.execute("SELECT COUNT(*) FROM settings WHERE school_id = 1 AND key = 'school_name'").fetchone()[0] == 0:
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_name', 'Maison Pakken')")
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_slogan', 'Excellence, discipline et accompagnement familial')")
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_email', 'contact@maisonpakken.test')")
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_phone', '+225 27 22 00 11 22')")
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_address', 'Riviera 4, Abidjan')")
        cur.execute("INSERT INTO settings(key, value) VALUES ('school_year', '2025-2026')")
        conn.commit()

    # Accounts
    from auth import hash_password
    if cur.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        admin_user = os.getenv("ADMIN_USERNAME", "admin")
        admin_pass = os.getenv("ADMIN_PASSWORD", "admin123")
        super_pass = os.getenv("SUPERADMIN_PASSWORD", "super123")
        cur.executemany(
            "INSERT INTO users(username, school_id, full_name, password_hash, role, linked_parent_id) VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("superadmin", 1, "Super Administrateur", hash_password(super_pass), "superadmin", None),
                (admin_user, 1, "Administrateur Maison Pakken", hash_password(admin_pass), "admin", None),
                ("parent1", 1, "Aminata Kouassi", hash_password("parent123"), "parent", 1),
            ],
        )

    cur.execute("INSERT OR IGNORE INTO settings(school_id, key, value) VALUES (1, 'db_seeded', '1')")
    conn.commit()
    conn.close()

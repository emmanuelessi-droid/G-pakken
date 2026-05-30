# AGENTS.md

## Done

- Added activities section to parent space: fetches last 10 school activities with title, date, type, image, and description
- Added add/edit/delete CRUD for activities: routes at `/activities/add`, `/activities/edit/<id>`, `/activities/delete/<id>` with form, type select, image URL, and actions column in table
- Added medical dossier display in parent space: fetches student_medical_dossiers per child
- Added exercises for parents: per-child exercices filtered by class_name, with download links
- Added full CRUD for exercices with file upload: `/pedagogie/exercices/add`, `/edit/<id>`, `/delete/<id>`, `/download/<id>`
- Added staff user accounts: `add_staff` auto-creates user (`role='staff'`, `linked_staff_id`), `edit_staff` manages credentials, `delete_staff` removes linked user; staff redirect to `/staff-space` on login; CRUD page shows account status column; settings page has staff password reset section
- Added online payment module with modern dashboard: `/paiements` with KPI cards, revenue/method charts, transaction history, payment request management (approve/reject), receipt printing, and parent-side payment initiation
- Added biometric attendance module: `/biometrie` with dashboard KPI cards, terminal management (add/edit/delete/test), webhook endpoint for fingerprint terminals, attendance history with filters, monthly report, and enrollment guide

## Next Steps

- (none)

## Relevant Files

- `app/routes/planning.py` — `add_activity()`, `edit_activity()`, `delete_activity()` routes
- `app/templates/planning/activities.html` — added "Ajouter" button, type/image/actions columns, delete confirmation
- `app/templates/planning/activity_form.html` — add/edit form with title, description, date, type, image URL
- `app/routes/parents_space.py` — medical + exercices queries per child
- `app/templates/parents_space.html` — medical dossier + exercices sections per child, "Paiement" button in hero
- `app/routes/pedagogy.py` — `add_exercice()`, `edit_exercice()`, `delete_exercice()`, `download_exercice()` routes
- `app/templates/pedagogy/exercices.html` — admin listing with Ajouter, file download, actions
- `app/templates/pedagogy/exercice_form.html` — add/edit form with file upload
- `db.py` — added `'staff'` to role CHECK, added `linked_staff_id` column to `users` table
- `app/routes/staff.py` — `add_staff` creates user account; `edit_staff` updates credentials; `delete_staff` removes linked user; list query LEFT JOINs users for account_username
- `app/auth.py` — `login_required` redirects `staff` role to `staff_space.index`
- `app/routes/auth.py` — login POST redirects `staff` role to `staff_space.index`
- `app/templates/staff/list.html` — added "Identifiant" column showing username or "Pas de compte"
- `app/templates/staff/form.html` — added username/password fields in edit mode, auto-generation note in add mode
- `app/routes/settings.py` — added `reset_staff_password` action; queries staff_members for the credentials table
- `app/templates/settings/index.html` — added "Comptes personnel" section with password reset
- `app/routes/online_payments.py` — new blueprint `online_payments` with dashboard, payment initiation, transaction history, request approve/reject, webhook, and receipt routes at `/paiements`
- `app/templates/online_payments/dashboard.html` — modern dashboard with 4 KPI cards, revenue line chart, payment method doughnut, recent transactions feed, pending requests, payment type breakdown bars
- `app/templates/online_payments/effectuer_paiement.html` — payment form with student/type/amount/method selectors, instructions sidebar, tariff list
- `app/templates/online_payments/transactions.html` — filterable/searchable transaction table with status badges, method icons, pagination, CSV export
- `app/templates/online_payments/requetes.html` — pending payment request management with approve/reject actions
- `app/templates/online_payments/recu.html` — print-friendly receipt matching existing receipt design
- `app/__init__.py` — registered `online_payments_bp` and `biometric_bp` blueprints; CSRF exempt for biometric webhook and API status
- `app/templates/components/sidebar.html` — added "Paiements en ligne", "Transactions", "Demandes" under Comptabilité group; added "Paiements en ligne" for parent role; added "Pointage biométrique" under RH group
- `db.py` — added `online_transactions` table for tracking payment gateway lifecycle; added `biometric_devices` and `biometric_logs` tables
- `app/routes/biometric.py` — new blueprint with 13 routes: dashboard with KPI cards, terminal CRUD with TCP ping test, webhook endpoint for ZKTeco/other terminals, filtered attendance history, monthly report, manual pointage fallback, enrollment guide page
- `app/templates/biometric/` — 5 templates: `index.html` (dashboard KPI + recent logs + manual pointage), `terminal.html` (add/list/test/delete terminals with status badges), `historique.html` (filterable log table with staff/date/type), `rapport.html` (monthly report table with presence rate), `enrollment.html` (setup guide + staff list)

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run
from app.db import get_db
from auth import hash_password

EMP = "audit_employe_temp"
EMP2 = "audit_employe2_temp"
client = run.app.test_client()
ctx = run.app.app_context()
ctx.push()
db = get_db()

for u in (EMP, EMP2):
    db.execute("DELETE FROM users WHERE username = ?", (u,))
# deux employes distincts, relies a deux fiches staff differentes
db.execute(
    "INSERT INTO users (username, school_id, full_name, password_hash, role, linked_staff_id, role_id) "
    "VALUES (?, 1, ?, ?, 'staff', 4, NULL)", (EMP, "Employe A", hash_password("audit123"))
)
db.execute(
    "INSERT INTO users (username, school_id, full_name, password_hash, role, linked_staff_id, role_id) "
    "VALUES (?, 1, ?, ?, 'staff', 5, NULL)", (EMP2, "Employe B", hash_password("audit123"))
)
db.commit()

ok = True
def check(label, got, expected):
    global ok
    good = got == expected
    if not good:
        ok = False
    print(f"  {'OK ' if good else 'ECHEC'} {label}: {got} (attendu {expected})")

def token(u, p):
    return client.post("/api/mobile/login", json={"username": u, "password": p, "school_id": 1}).get_json()["token"]

try:
    h_emp = {"Authorization": f"Bearer {token(EMP, 'audit123')}"}
    h_emp2 = {"Authorization": f"Bearer {token(EMP2, 'audit123')}"}
    h_par = {"Authorization": f"Bearer {token('parent1', 'parent123')}"}
    h_adm = {"Authorization": f"Bearer {token('admin', 'admin123')}"}

    autre = db.execute(
        "SELECT m.id, m.parent_id FROM messages m WHERE m.parent_id != 1 ORDER BY m.id LIMIT 1"
    ).fetchone()
    m1 = db.execute("SELECT id FROM messages WHERE parent_id = 1 ORDER BY id LIMIT 1").fetchone()

    print("=== A. employe : cloisonnement des fils parents ===")
    r = client.get("/api/mobile/messages", headers=h_emp).get_json().get("messages", [])
    check("liste vide pour un employe", len(r), 0)
    check("lecture du message d'un autre parent", client.get(f"/api/mobile/messages/{autre['id']}", headers=h_emp).status_code, 403)
    check("marque-lu d'un message d'autrui", client.patch(f"/api/mobile/messages/{autre['id']}", headers=h_emp).status_code, 403)
    check("suppression d'un message d'autrui", client.delete(f"/api/mobile/messages/{autre['id']}", headers=h_emp).status_code, 403)
    check("ecriture dans le fil d'un parent", client.post("/api/mobile/messages", json={"parent_id": autre['parent_id'], "body": "test", "subject": "x"}, headers=h_emp).status_code, 403)

    print("=== B. parent : son fil uniquement ===")
    msgs = client.get("/api/mobile/messages", headers=h_par).get_json().get("messages", [])
    pids = {m.get("parent_id") for m in msgs}
    check("tous les messages lui appartiennent", pids, {1})
    check("lecture de son propre message", client.get(f"/api/mobile/messages/{m1['id']}", headers=h_par).status_code, 200)
    check("lecture du message d'un autre parent", client.get(f"/api/mobile/messages/{autre['id']}", headers=h_par).status_code, 403)
    check("suppression du message d'un autre parent", client.delete(f"/api/mobile/messages/{autre['id']}", headers=h_par).status_code, 403)

    print("=== C. administration : acces complet conserve ===")
    r = client.get("/api/mobile/messages", headers=h_adm).get_json().get("messages", [])
    check("voit toutes les conversations", len(r) > 1, True)
    check("lit un message de n'importe quel parent", client.get(f"/api/mobile/messages/{autre['id']}", headers=h_adm).status_code, 200)

    print("=== D. piece jointe ===")
    att = db.execute("SELECT id, message_id FROM message_attachments WHERE message_id IS NOT NULL LIMIT 1").fetchone()
    if att:
        owner = db.execute("SELECT parent_id FROM messages WHERE id = ?", (att['message_id'],)).fetchone()['parent_id']
        check("sans aucun token (interdit)", client.get(f"/api/mobile/attachments/{att['id']}/download").status_code, 401)
        check("avec un faux token (interdit)", client.get(f"/api/mobile/attachments/{att['id']}/download", headers={"Authorization": "Bearer bidon"}).status_code, 401)
        if owner == 1:
            check("le parent legitime telecharge", client.get(f"/api/mobile/attachments/{att['id']}/download", headers=h_par).status_code, 200)
        else:
            check("le parent du fil telecharge", client.get(f"/api/mobile/attachments/{att['id']}/download", headers=h_par).status_code, 403)
        check("un employe ne telecharge rien du cote parents", client.get(f"/api/mobile/attachments/{att['id']}/download", headers=h_emp).status_code, 403)
        check("l'administration telecharge", client.get(f"/api/mobile/attachments/{att['id']}/download", headers=h_adm).status_code, 200)

    print("=== E. employe : acces a son PROPRE fil employe ===")
    db.execute("DELETE FROM staff_messages WHERE subject = 'Fil employe test'")
    db.execute(
        "INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role, is_read, is_draft, archived, created_at) "
        "VALUES (1, 4, 'Fil employe test', 'contenu prive', 'staff', 0, 0, 0, strftime('%Y-%m-%d %H:%M:%S','now'))"
    )
    db.execute(
        "INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role, is_read, is_draft, archived, created_at) "
        "VALUES (1, 5, 'Fil autre employe', 'secret', 'staff', 0, 0, 0, strftime('%Y-%m-%d %H:%M:%S','now'))"
    )
    db.commit()
    # /api/mobile/messages/<id> ne lit que la table `messages` (fils parents).
    # Un employe doit donc y obtenir 403, meme si son propre fil existe :
    # sa messagerie passe par staff_messages, exposee par d'autres routes.
    check("employe sur un fil parent -> 403", client.get("/api/mobile/messages/1", headers=h_emp).status_code, 403)
    from app.routes.api_mobile import _can_access_staff_thread
    u_emp = db.execute("SELECT linked_staff_id FROM users WHERE username = ?", (EMP,)).fetchone()[0]
    u_emp2 = db.execute("SELECT linked_staff_id FROM users WHERE username = ?", (EMP2,)).fetchone()[0]
    check("employe A -> fil 4 autorise", _can_access_staff_thread({"role": "staff", "linked_staff_id": u_emp}, 4), True)
    check("employe A -> fil 5 refuse", _can_access_staff_thread({"role": "staff", "linked_staff_id": u_emp}, 5), False)
    check("employe B -> fil 5 autorise", _can_access_staff_thread({"role": "staff", "linked_staff_id": u_emp2}, 5), True)
    check("admin -> n'importe quel fil", _can_access_staff_thread({"role": "admin"}, 99), True)
    check("parent -> aucun fil employe", _can_access_staff_thread({"role": "parent", "linked_parent_id": 1}, 4), False)
    db.execute("DELETE FROM staff_messages WHERE subject IN ('Fil employe test','Fil autre employe')")
    db.commit()
finally:
    for u in (EMP, EMP2):
        db.execute("DELETE FROM users WHERE username = ?", (u,))
    db.commit()

print()
print("RESULTAT :", "TOUS LES CONTROLES PASSENT" if ok else "DES CONTROLES ONT ECHOUE")

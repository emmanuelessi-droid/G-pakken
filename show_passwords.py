import sqlite3, hashlib, secrets

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
    return f"{salt}${digest.hex()}"

conn = sqlite3.connect('data/maison_pakken.db')
conn.row_factory = sqlite3.Row

new_pass = "admin123"
new_hash = hash_password(new_pass)

users = conn.execute("SELECT id, username, role, school_id FROM users WHERE role != 'parent' ORDER BY school_id, role").fetchall()

for u in users:
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, u['id']))
    print(f"  {u['username']} (role={u['role']}, school_id={u['school_id']}) -> mot de passe: {new_pass}")

conn.commit()
conn.close()

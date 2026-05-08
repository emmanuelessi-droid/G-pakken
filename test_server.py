import sys
sys.path.insert(0, '.')

import app as myapp
from http.server import ThreadingHTTPServer
import threading, time, requests, re

server = ThreadingHTTPServer(('127.0.0.1', 8001), myapp.AppHandler)
server_thread = threading.Thread(target=server.serve_forever, daemon=True)
server_thread.start()
time.sleep(1)

def login(username, password, school_id=None):
    session = requests.Session()
    data = {'username': username, 'password': password}
    if school_id:
        data['school_id'] = str(school_id)
    resp = session.post('http://127.0.0.1:8001/login', data=data, allow_redirects=False)
    if resp.status_code == 302:
        loc = resp.headers.get('Location')
        session.get(f'http://127.0.0.1:8001{loc}')
    return session

print("=== Test 1: Settings save for school 2 ===")
s2 = login('admin_et001', 'admin123')
resp = s2.post('http://127.0.0.1:8001/settings/save', data={
    'school_name': 'Ecole Test MODIFIED',
    'school_year': '2025-2026',
    'school_slogan': 'Test slogan',
})
print(f'Save settings: {resp.status_code}')

# Check school 1 was NOT affected
s1 = login('admin', 'admin123')
resp = s1.get('http://127.0.0.1:8001/dashboard')
h1 = re.search(r'<h1[^>]*>(.*?)</h1>', resp.text, re.DOTALL)
print(f'School 1 dashboard h1: {h1.group(1).strip() if h1 else "N/A"}')
print(f'School 1 still Maison Pakken: {"Maison Pakken" in resp.text}')

# Check school 2 was modified
s2b = login('admin_et001', 'admin123')
resp = s2b.get('http://127.0.0.1:8001/dashboard')
h1 = re.search(r'<h1[^>]*>(.*?)</h1>', resp.text, re.DOTALL)
print(f'School 2 dashboard h1: {h1.group(1).strip() if h1 else "N/A"}')

print("\n=== Test 2: Add parent to school 2 ===")
resp = s2.post('http://127.0.0.1:8001/parents/add', data={
    'full_name': 'Test Parent S2',
    'phone': '0700000002',
    'email': 'test2@test.com',
    'address': 'Test Addr 2',
})
print(f'Add parent: {resp.status_code}')

# Check school 1 parents page does NOT have school 2 parent
resp = s1.get('http://127.0.0.1:8001/parents')
print(f'School 1 parents contains "Test Parent S2": {"Test Parent S2" in resp.text}')

# Check school 2 parents page DOES have it
s2c = login('admin_et001', 'admin123')
resp = s2c.get('http://127.0.0.1:8001/parents')
print(f'School 2 parents contains "Test Parent S2": {"Test Parent S2" in resp.text}')

print("\n=== Test 3: Add staff to school 4 ===")
s4 = login('admin_pe', 'admin123')
resp = s4.post('http://127.0.0.1:8001/staff/add', data={
    'full_name': 'Test Staff S4',
    'position': 'Test Post',
    'phone': '0700000004',
    'email': 'staff4@test.com',
})
print(f'Add staff: {resp.status_code}')

# Check school 1 does NOT have school 4 staff
resp = s1.get('http://127.0.0.1:8001/staff')
print(f'School 1 staff contains "Test Staff S4": {"Test Staff S4" in resp.text}')

# Check school 4 DOES have it
s4b = login('admin_pe', 'admin123')
resp = s4b.get('http://127.0.0.1:8001/staff')
print(f'School 4 staff contains "Test Staff S4": {"Test Staff S4" in resp.text}')

print("\n=== Test 4: Add communication to school 3 ===")
s3 = login('admin_es999', 'admin123')
resp = s3.post('http://127.0.0.1:8001/communications/add', data={
    'title': 'Test Comm S3',
    'content': 'This is a test from school 3',
    'target': 'all',
})
print(f'Add comm: {resp.status_code}')

# Check school 1 does NOT have school 3 comm
resp = s1.get('http://127.0.0.1:8001/communications')
print(f'School 1 comms contains "Test Comm S3": {"Test Comm S3" in resp.text}')

# Check school 3 DOES have it
s3b = login('admin_es999', 'admin123')
resp = s3b.get('http://127.0.0.1:8001/communications')
print(f'School 3 comms contains "Test Comm S3": {"Test Comm S3" in resp.text}')

server.shutdown()
print("\n=== All isolation tests done ===")

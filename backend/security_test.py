import urllib.request, json, urllib.error, sqlite3, bcrypt

BASE = "http://127.0.0.1:8005"

# Reset KYC Admin password to known value
conn = sqlite3.connect('agentflow.db')
conn.execute(
    "INSERT OR REPLACE INTO employees (email, password_hash, role, is_active) VALUES (?, ?, ?, 1)",
    ("kyc@agentflow.com", bcrypt.hashpw("Admin@123456".encode(), bcrypt.gensalt()).decode(), "KYC Admin"),
)
conn.commit()
conn.close()

def login(email, password):
    data_bytes = json.dumps({"email": email, "password": password}).encode()
    r = urllib.request.Request(BASE + "/api/employees/login", data=data_bytes, headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(r)
        return json.loads(resp.read().decode())["access_token"]
    except urllib.error.HTTPError as e:
        print(f"Login failed for {email}: {e.code} {e.read().decode()}")
        return None

def req_raw(method, path, token=None):
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    r = urllib.request.Request(BASE + path, headers=headers, method=method)
    try:
        resp = urllib.request.urlopen(r)
        return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)

admin_token = login("admin@agentflow.com", "Admin@123456")
print("Admin token:", admin_token[:30] if admin_token else None)

kyc_token = login("kyc@agentflow.com", "Admin@123456")
print("KYC token:", kyc_token[:30] if kyc_token else None)

bd_token = login("bd@agentflow.com", "Admin@123456")
print("BD token:", bd_token[:30] if bd_token else None)

# Test 1: No token (expired session / unauthenticated)
print("\n=== TEST 1: Expired session / no token ===")
status, body, _ = req_raw("GET", "/api/admin/documents/80/view")
print(f"No token view status: {status} (expected 401)")

status, body, _ = req_raw("GET", "/api/admin/documents/80/download")
print(f"No token download status: {status} (expected 401)")

# Test 2: KYC Admin trying to access document from another member
print("\n=== TEST 2: Cross-agent document access (KYC Admin) ===")
if kyc_token:
    status, body, _ = req_raw("GET", "/api/admin/documents/1/view", token=kyc_token)
    print(f"KYC Admin viewing doc 1 (another member's doc) status: {status} (expected 403/404)")
    
    status, body, _ = req_raw("GET", "/api/admin/documents/4/view", token=kyc_token)
    print(f"KYC Admin viewing doc 4 (another member's doc) status: {status} (expected 403/404)")
else:
    print("Skipped - KYC token not available")

# Test 3: BD Executive trying to access documents
print("\n=== TEST 3: BD Executive document access (should be 403) ===")
if bd_token:
    status, body, _ = req_raw("GET", "/api/admin/documents/80/view", token=bd_token)
    print(f"BD Executive viewing doc 80 status: {status} (expected 403)")
else:
    print("Skipped - BD token not available")

# Test 4: Admin can view any document
print("\n=== TEST 4: Admin access to documents ===")
if admin_token:
    status, body, _ = req_raw("GET", "/api/admin/documents/80/view", token=admin_token)
    print(f"Admin viewing doc 80 status: {status} (expected 200)")
    
    status, body, headers = req_raw("GET", "/api/admin/documents/80/download", token=admin_token)
    print(f"Admin downloading doc 80 status: {status}")
    print(f"  Content-Disposition: {headers.get('Content-Disposition')}")

# Test 5: Document access with wrong ID
print("\n=== TEST 5: Non-existent document ID ===")
status, body, _ = req_raw("GET", "/api/admin/documents/999999/view", token=admin_token)
print(f"Admin viewing doc 999999 status: {status} (expected 404)")

print("\n=== SECURITY TESTS COMPLETE ===")

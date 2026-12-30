import urllib.request, json, base64, os

BASE = "http://127.0.0.1:8005"

def req(method, path, data=None, token=None):
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data:
        data = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        resp = urllib.request.urlopen(r)
        return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers

# Login
data = json.dumps({"email": "admin@agentflow.com", "password": "Admin@123456"}).encode()
r = urllib.request.Request(BASE + "/api/employees/login", data=data, headers={"Content-Type": "application/json"})
resp = urllib.request.urlopen(r)
token = json.loads(resp.read().decode())["access_token"]

# Documents to test: (id, member_id, doc_type, filename)
tests = [
    (1, "TRV-7845212", "aadhaar", "Aadhar Card.jpeg"),
    (2, "TRV-7845212", "personal_pan", "20230518_071614.jpg"),
    (4, "MF-1A500943D6", "aadhaar", "aadhaar.pdf"),
    (5, "MF-1A500943D6", "personal_pan", "personal_pan.pdf"),
    (6, "MF-1A500943D6", "company_pan", "company_pan.pdf"),
    (7, "MF-1A500943D6", "incorporation_certificate", "incorporation_certificate.pdf"),
    (8, "MF-1A500943D6", "gst_certificate", "gst_certificate.pdf"),
]

print("=" * 70)
print("VIEW & DOWNLOAD TESTS (documents 4-8 from DB)")
print("=" * 70)

for doc_id, member_id, doc_type, fname in tests:
    # View endpoint
    status, body, headers = req("GET", f"/api/admin/documents/{doc_id}/view", token=token)
    cd = headers.get("Content-Disposition", "")
    ct = headers.get("Content-Type", "")
    print(f"\nDoc {doc_id} [{doc_type}] '{fname}':")
    print(f"  VIEW status={status} Content-Type={ct} Content-Disposition={cd} size={len(body)}")

    # Download endpoint
    status2, body2, headers2 = req("GET", f"/api/admin/documents/{doc_id}/download", token=token)
    cd2 = headers2.get("Content-Disposition", "")
    print(f"  DL   status={status2} Content-Disposition={cd2} size={len(body2)}")

    # Save downloaded file to verify it opens
    out_dir = os.path.join(os.path.dirname(__file__), "downloads")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"doc_{doc_id}_{fname}")
    with open(out_path, "wb") as f:
        f.write(body2)
    print(f"  Saved to {out_path}")

print("\n" + "=" * 70)
print("ALL VIEW/DOWNLOAD TESTS COMPLETE")
print("=" * 70)

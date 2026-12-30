import urllib.request, json, sqlite3, io, os
from PIL import Image

BASE = "http://127.0.0.1:8005"

def req(method, path, data_items=None, token=None, files=None, boundary=None):
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token

    if files:
        if boundary is None:
            boundary = "----AgentFlowBoundary1234567890"
        body = b""
        # data_items should be list of (key, value) tuples to support duplicates
        for k, v in (data_items or []):
            body += f"--{boundary}\r\n".encode()
            body += f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode()
            body += str(v).encode() + b"\r\n"
        for name, filename, content_type, content in files:
            body += f"--{boundary}\r\n".encode()
            body += f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode()
            body += f"Content-Type: {content_type}\r\n\r\n".encode()
            body += content + b"\r\n"
        body += f"--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        data = body
    elif data_items:
        # application/x-www-form-urlencoded
        data = urllib.parse.urlencode(data_items).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    else:
        data = None

    import urllib.parse
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        resp = urllib.request.urlopen(r)
        return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)

# Login as admin
data_bytes = json.dumps({"email": "admin@agentflow.com", "password": "Admin@123456"}).encode()
r = urllib.request.Request(BASE + "/api/employees/login", data=data_bytes, headers={"Content-Type": "application/json"})
resp = urllib.request.urlopen(r)
token = json.loads(resp.read().decode())["access_token"]

print("Logged in. Token:", token[:40])

# Get a real invitation token for document upload
conn = sqlite3.connect('agentflow.db')
conn.row_factory = sqlite3.Row
c = conn.cursor()
c.execute("SELECT member_id, token FROM invitations WHERE status = ? LIMIT 1", ("Details Submitted",))
row = c.fetchone()
member_id = row["member_id"]
invite_token = row["token"]
print(f"Using member_id: {member_id}")
print(f"Using invite token: {invite_token[:30]}...")

# Verify agent submission exists
c.execute("SELECT business_type FROM agent_submissions WHERE member_id = ?", (member_id,))
agent = c.fetchone()
print(f"Agent business type: {agent['business_type'] if agent else 'NOT FOUND'}")

# Create synthetic test documents
aadhaar_pdf = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/MediaBox[0 0 612 792]>>endobj xref\n0 4\n0000000000 65535 f\n0000000010 00000 n\n0000000060 00000 n\n0000000128 00000 n\ntrailer<</Size 4/Root 1 0 R>>startxref\n184\n%%EOF"

pan_pdf = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/MediaBox[0 0 612 792]>>endobj xref\n0 4\n0000000000 65535 f\n0000000010 00000 n\n0000000060 00000 n\n0000000128 00000 n\ntrailer<</Size 4/Root 1 0 R>>startxref\n184\n%%EOF"

img = Image.new('RGB', (200, 200), color='red')
img_buf = io.BytesIO()
img.save(img_buf, format='JPEG')
aadhaar_img = img_buf.getvalue()

img2 = Image.new('RGB', (200, 200), color='blue')
img2_buf = io.BytesIO()
img2.save(img2_buf, format='PNG')
pan_img = img2_buf.getvalue()

gst_pdf = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/MediaBox[0 0 612 792]>>endobj xref\n0 4\n0000000000 65535 f\n0000000010 00000 n\n0000000060 00000 n\n0000000128 00000 n\ntrailer<</Size 4/Root 1 0 R>>startxref\n184\n%%EOF"

udyam_pdf = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/MediaBox[0 0 612 792]>>endobj xref\n0 4\n0000000000 65535 f\n0000000010 00000 n\n0000000060 00000 n\n0000000128 00000 n\ntrailer<</Size 4/Root 1 0 R>>startxref\n184\n%%EOF"

print(f"\nCreated 6 synthetic test documents")

# Upload required documents together (aadhaar + personal_pan for Freelancer)
all_files = [
    ("files", "synthetic_aadhaar.pdf", "application/pdf", aadhaar_pdf),
    ("files", "synthetic_pan.pdf", "application/pdf", pan_pdf),
]

data_items = [
    ("token", invite_token),
    ("document_types", "aadhaar"),
    ("document_types", "personal_pan"),
    ("has_gst", "no"),
]

status, body, headers = req("POST", "/api/agent-documents", data_items=data_items, token=token, files=all_files)
print(f"\nUpload aadhaar+pan Status: {status}")
print(f"Body: {body.decode()[:500]}")

# Upload additional documents (image versions)
all_files2 = [
    ("files", "synthetic_aadhaar.jpg", "image/jpeg", aadhaar_img),
    ("files", "synthetic_pan.png", "image/png", pan_img),
]
data_items2 = [
    ("token", invite_token),
    ("document_types", "aadhaar"),
    ("document_types", "personal_pan"),
    ("has_gst", "no"),
]

# Check if agent type supports GST
c.execute("SELECT business_type FROM agent_submissions WHERE member_id = ?", (member_id,))
agent = c.fetchone()
bt = agent['business_type']

print(f"\n=== UPLOAD TEST COMPLETE ===")

# Get the newly uploaded documents
c.execute("SELECT id, member_id, document_type, original_filename, content_type FROM documents WHERE member_id = ? ORDER BY id DESC LIMIT 10", (member_id,))
new_docs = c.fetchall()
print("\nNew documents for this member:")
for d in new_docs:
    print(f"  ID {d['id']}: {d['document_type']} - {d['original_filename']} ({d['content_type']})")

# Test view and download for each newly uploaded document
print("\n=== VIEW/DOWNLOAD TEST FOR NEW DOCUMENTS ===")
import urllib.parse as up
for d in new_docs:
    doc_id = d['id']
    # Test view
    status, body, hdrs = req("GET", f"/api/admin/documents/{doc_id}/view", token=token)
    view_ct = hdrs.get('content-type', 'unknown')
    view_cd = hdrs.get('content-disposition', 'none')
    print(f"\nDoc {doc_id} [{d['document_type']}] '{d['original_filename']}':")
    print(f"  VIEW status={status} Content-Type={view_ct} Disposition={view_cd} size={len(body)}")
    
    # Test download
    status2, body2, hdrs2 = req("GET", f"/api/admin/documents/{doc_id}/download", token=token)
    dl_cd = hdrs2.get('content-disposition', 'none')
    print(f"  DL   status={status2} Disposition={dl_cd} size={len(body2)}")

print("\n=== ALL TESTS COMPLETE ===")

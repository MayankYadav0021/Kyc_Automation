import sqlite3, os

conn = sqlite3.connect('agentflow.db')
c = conn.cursor()

c.execute('SELECT id, member_id, document_type, file_path, original_filename FROM documents')
all_docs = c.fetchall()

missing_files = []
public_files = []
valid_files = 0

for doc in all_docs:
    doc_id, member_id, doc_type, file_path, orig_name = doc
    abs_path = os.path.abspath(os.path.join('.', file_path))
    if not os.path.exists(abs_path):
        abs_path = os.path.abspath(os.path.join('..', file_path))
    if os.path.exists(abs_path):
        valid_files += 1
    else:
        missing_files.append((doc_id, member_id, doc_type, file_path))

    if 'frontend' in abs_path.lower():
        public_files.append((doc_id, file_path))

print(f'Total documents in DB: {len(all_docs)}')
print(f'Valid physical files on disk: {valid_files}')
print(f'Missing physical files: {len(missing_files)}')
if missing_files:
    print('Sample missing:', missing_files[:5])

print(f'Files inside frontend directory: {len(public_files)}')

# Check frontend directory directly for any documents (.pdf, .png, .jpg, .jpeg)
frontend_dir = os.path.abspath('../frontend')
frontend_docs = []
for root, dirs, files in os.walk(frontend_dir):
    for f in files:
        if f.lower().endswith(('.pdf', '.png', '.jpg', '.jpeg')):
            frontend_docs.append(os.path.join(root, f))
print(f'Documents/images found in frontend directory: {len(frontend_docs)}')
if frontend_docs:
    print('Frontend docs:', frontend_docs[:10])

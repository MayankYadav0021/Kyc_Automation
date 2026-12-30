// ==========================================
// AGENTFLOW EMPLOYEE DASHBOARD
// ==========================================

const totalAgents = document.getElementById("totalAgents");
const pendingKyc = document.getElementById("pendingKyc");
const documentsReceived = document.getElementById("documentsReceived");
const totalDocuments = document.getElementById("totalDocuments");
const agentTableBody = document.getElementById("agentTableBody");
const searchInput = document.getElementById("searchInput");
const dashboardMessage = document.getElementById("dashboardMessage");
const createAgentModal = document.getElementById("createAgentModal");
const detailsModal = document.getElementById("detailsModal");
const previewModal = document.getElementById("previewModal");

let allAgents = [];

// ==========================================
// SECTION MANAGEMENT
// ==========================================

const SECTION_WELCOME = "welcome";
const SECTION_STATS = "stats";
const SECTION_AGENTS = "agents";
const SECTION_KYC = "kyc";
const SECTION_DOCUMENTS = "documents";

const sectionIds = [SECTION_WELCOME, SECTION_STATS, SECTION_AGENTS, SECTION_KYC, SECTION_DOCUMENTS];

function hideAllSections() {
    sectionIds.forEach(id => {
        const el = document.getElementById(id);
        if (el) el.hidden = true;
    });
}

function showDashboard() {
    hideAllSections();
    const welcome = document.getElementById(SECTION_WELCOME);
    const stats = document.getElementById(SECTION_STATS);
    const agents = document.getElementById(SECTION_AGENTS);
    if (welcome) welcome.hidden = false;
    if (stats) stats.hidden = false;
    if (agents) agents.hidden = false;
    loadStatistics();
    loadAgents();
}

function navigateToSection(hash) {
    if (hash === '#kyc') {
        hideAllSections();
        const section = document.getElementById(SECTION_KYC);
        if (section) section.hidden = false;
        updateActiveButton(document.querySelector('.sidebar a[href="#kyc"]'));
        loadKyc();
    } else if (hash === '#documents') {
        hideAllSections();
        const section = document.getElementById(SECTION_DOCUMENTS);
        if (section) section.hidden = false;
        updateActiveButton(document.querySelector('.sidebar a[href="#documents"]'));
        loadDocuments();
    } else {
        showDashboard();
        updateActiveButton(document.querySelector('.sidebar a[href="/admin"]'));
    }
}

const sidebarLinks = document.querySelectorAll('.sidebar a');

function updateActiveButton(targetLink) {
    sidebarLinks.forEach(link => link.classList.remove('active'));
    if (targetLink) {
        targetLink.classList.add('active');
    }
}

// ==========================================
// INITIALIZE NAVIGATION
// ==========================================

function initSidebarNavigation() {
    sidebarLinks.forEach(link => {
        link.addEventListener('click', function (e) {
            e.preventDefault();
            const hash = this.getAttribute('href');
            window.location.hash = hash;
            navigateToSection(hash);
            updateActiveButton(this);
        });
    });

    window.addEventListener('hashchange', () => {
        const hash = window.location.hash || '/admin';
        navigateToSection(hash);
        sidebarLinks.forEach(link => {
            if (link.getAttribute('href') === hash) {
                updateActiveButton(link);
            }
        });
    });

    const initialHash = window.location.hash || '/admin';
    navigateToSection(initialHash);
}

setupLogout();
initSidebarNavigation();
checkSession();

function getToken() {
    return localStorage.getItem('agentflow_token');
}

async function apiRequest(url, options = {}) {
    const token = getToken();
    const headers = {
        ...(options.headers || {})
    };

    if (token) {
        headers.Authorization = 'Bearer ' + token;
    }

    const response = await fetch(url, { ...options, headers });
    let data = {};

    try {
        data = await response.json();
    } catch {
        data = {};
    }

    if (response.status === 401 || response.status === 403) {
        localStorage.removeItem('agentflow_token');
        localStorage.removeItem('agentflow_employee');
        sessionStorage.clear();
        window.location.href = '/static/login.html';
        throw new Error('Session expired. Please sign in again.');
    }

    if (!response.ok) {
        throw new Error(
            data.detail || data.message || `Request failed (${response.status})`
        );
    }

    return data;
}

function jsonOptions(body) {
    return {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(body)
    };
}

// ==========================================
// AUTHENTICATION STATE
// ==========================================

async function checkSession() {
    const token = getToken();

    if (!token) {
        window.location.href = '/static/login.html';
        return;
    }

    try {
        const data = await apiRequest('/api/employees/me');
        const nameEl = document.getElementById('userName');
        const roleEl = document.getElementById('userRole');
        const avatarEl = document.getElementById('userAvatar');

        if (nameEl) nameEl.textContent = data.name || data.email;
        if (roleEl) roleEl.textContent = data.role || 'Employee';
        if (avatarEl) avatarEl.textContent = (data.name || data.email || 'U').charAt(0).toUpperCase();
    } catch {
        localStorage.removeItem('agentflow_token');
        localStorage.removeItem('agentflow_employee');
        sessionStorage.clear();
        window.location.href = '/static/login.html';
    }
}

window.addEventListener('pageshow', function (event) {
    const token = localStorage.getItem('agentflow_token');
    if (!token) {
        window.location.replace('/static/login.html');
        return;
    }
    if (event.persisted) {
        window.location.reload();
    }
});

function setupLogout() {
    const btn = document.getElementById('logoutBtn');

    if (btn) {
        btn.addEventListener('click', function () {
            localStorage.removeItem('agentflow_token');
            localStorage.removeItem('agentflow_employee');
            sessionStorage.clear();
            window.location.href = '/static/login.html';
        });
    }
}

// ==========================================
// LOAD DASHBOARD STATISTICS
// ==========================================

async function loadStatistics() {
    try {
        const data = await apiRequest("/api/admin/dashboard");

        if (totalAgents) totalAgents.innerText = data.total_agents ?? 0;
        if (pendingKyc) pendingKyc.innerText = data.pending_kyc ?? 0;
        if (documentsReceived) documentsReceived.innerText = data.documents_received ?? 0;
        if (totalDocuments) totalDocuments.innerText = data.total_documents ?? 0;

    } catch (error) {
        if (dashboardMessage) dashboardMessage.innerText = error.message;
    }
}

// ==========================================
// LOAD AGENT LIST
// ==========================================

async function loadAgents() {
    if (!agentTableBody) return;

    agentTableBody.innerHTML = `
        <tr>
            <td colspan="6">Loading agents...</td>
        </tr>
    `;

    try {
        allAgents = await apiRequest("/api/admin/agents");
        displayAgents(allAgents);
        if (dashboardMessage) dashboardMessage.innerText = "";
    } catch (error) {
        agentTableBody.innerHTML = `
            <tr>
                <td colspan="6">${escapeHTML(error.message)}</td>
            </tr>
        `;
    }
}

// ==========================================
// LOAD KYC SUBMISSIONS
// ==========================================

const kycTableBody = document.getElementById("kycTableBody");

async function loadKyc() {
    if (!kycTableBody) return;

    kycTableBody.innerHTML = `
        <tr>
            <td colspan="7">Loading KYC submissions...</td>
        </tr>
    `;

    try {
        const submissions = await apiRequest("/api/admin/kyc-submissions");
        displayKyc(submissions);
    } catch (error) {
        kycTableBody.innerHTML = `
            <tr>
                <td colspan="7">${escapeHTML(error.message)}</td>
            </tr>
        `;
    }
}

function displayKyc(submissions) {
    if (!kycTableBody) return;

    kycTableBody.innerHTML = "";

    if (!submissions.length) {
        kycTableBody.innerHTML = `
            <tr>
                <td colspan="7">No KYC submissions found.</td>
            </tr>
        `;
        return;
    }

    submissions.forEach(s => {
        const row = document.createElement("tr");
        row.innerHTML = `
            <td>${escapeHTML(s.member_id)}</td>
            <td>${escapeHTML(s.owner_name || "Not Submitted")}</td>
            <td>${escapeHTML(s.business_name || "Not Submitted")}</td>
            <td>${escapeHTML(s.business_type || "-")}</td>
            <td>${escapeHTML(s.status)}</td>
            <td>${escapeHTML(s.document_count || 0)}</td>
            <td>${escapeHTML(s.created_at || "-")}</td>
        `;
        kycTableBody.appendChild(row);
    });
}

// ==========================================
// LOAD DOCUMENTS
// ==========================================

const documentsTableBody = document.getElementById("documentsTableBody");

function displayDocuments(docs) {
    if (!documentsTableBody) return;

    documentsTableBody.innerHTML = "";

    if (!docs.length) {
        documentsTableBody.innerHTML = `
            <tr>
                <td colspan="6">No documents found.</td>
            </tr>
        `;
        return;
    }

    docs.forEach(d => {
        const row = document.createElement("tr");
        row.innerHTML = `
            <td>${escapeHTML(d.id)}</td>
            <td>${escapeHTML(d.member_id)}</td>
            <td>${escapeHTML(d.document_type)}</td>
            <td>${escapeHTML(d.original_filename)}</td>
            <td>${escapeHTML(d.uploaded_at || "-")}</td>
            <td>
                <button class="view-document-btn" type="button" data-id="${d.id}">View</button>
                <button class="download-document-btn" type="button" data-id="${d.id}" data-file="${escapeHTML(d.original_filename)}">Download</button>
            </td>
        `;
        row.querySelector(".view-document-btn").addEventListener("click", () => previewDocument(d.id));
        row.querySelector(".download-document-btn").addEventListener("click", () => downloadDocument(d.id, d.original_filename));
        documentsTableBody.appendChild(row);
    });
}

async function previewDocument(documentId) {
    const previewModal = document.getElementById("previewModal");
    const previewContainer = document.getElementById("previewContainer");
    const previewLoading = document.getElementById("previewLoading");
    const previewError = document.getElementById("previewError");
    const previewContent = document.getElementById("previewContent");
    const previewErrorMessage = document.getElementById("previewErrorMessage");
    const previewRetryBtn = document.getElementById("previewRetryBtn");
    const previewTitle = document.getElementById("previewTitle");
    const closePreviewBtn = document.getElementById("closePreviewBtn");

    if (!previewModal) return;

    // Reset UI state
    previewLoading.hidden = false;
    previewError.hidden = true;
    previewContent.hidden = true;
    previewContent.innerHTML = "";
    previewTitle.textContent = "Loading document...";

    previewModal.hidden = false;

    let retries = 0;
    const maxRetries = 2;

    async function tryPreview() {
        try {
            const token = getToken();
            const baseUrl = window.location.origin;
            const url = `${baseUrl}/api/admin/documents/${documentId}/view`;
            const response = await fetch(url, {
                method: "GET",
                headers: token ? { Authorization: "Bearer " + token } : {}
            });

            if (!response.ok) {
                throw new Error("Server returned " + response.status);
            }

            const blob = await response.blob();
            const contentType = response.headers.get("content-type") || blob.type || "";
            const blobUrl = URL.createObjectURL(blob);

            previewLoading.hidden = true;
            previewError.hidden = true;
            previewContent.hidden = false;
            previewTitle.textContent = "Document Preview";

            if (contentType.startsWith("image/")) {
                const img = document.createElement("img");
                img.src = blobUrl;
                img.style.maxWidth = "100%";
                img.style.maxHeight = "70vh";
                img.style.display = "block";
                img.style.margin = "0 auto";
                previewContent.appendChild(img);
                return;
            }

            if (contentType.includes("pdf")) {
                const embed = document.createElement("embed");
                embed.src = blobUrl;
                embed.type = "application/pdf";
                embed.width = "100%";
                embed.height = "70vh";
                previewContent.appendChild(embed);
                return;
            }

            // Fallback: try displaying as an object
            const obj = document.createElement("object");
            obj.data = blobUrl;
            obj.type = contentType || "application/octet-stream";
            obj.width = "100%";
            obj.height = "70vh";
            previewContent.appendChild(obj);
        } catch (err) {
            retries++;
            if (retries <= maxRetries) {
                previewLoading.hidden = false;
                setTimeout(tryPreview, 800);
                return;
            }
            previewLoading.hidden = true;
            previewContent.hidden = true;
            previewError.hidden = false;
            previewErrorMessage.textContent = "Could not preview document: " + err.message;
        }
    }

    tryPreview();

    if (closePreviewBtn) {
        closePreviewBtn.onclick = function () {
            previewModal.hidden = true;
            previewContent.innerHTML = "";
            previewLoading.hidden = false;
            previewError.hidden = true;
            previewContent.hidden = true;
        };
    }

    previewRetryBtn.onclick = function () {
        previewError.hidden = true;
        previewLoading.hidden = false;
        previewContent.hidden = true;
        previewContent.innerHTML = "";
        retries = 0;
        tryPreview();
    };

    previewModal.onclick = function (e) {
        if (e.target === previewModal) {
            previewModal.hidden = true;
            previewContent.innerHTML = "";
            previewLoading.hidden = false;
            previewError.hidden = true;
            previewContent.hidden = true;
        }
    };
}

async function downloadDocument(documentId, filename) {
    const token = getToken();
    const baseUrl = window.location.origin;
    const url = `${baseUrl}/api/admin/documents/${documentId}/download`;
    const response = await fetch(url, {
        method: "GET",
        headers: token ? { Authorization: "Bearer " + token } : {}
    });
    if (!response.ok) {
        const text = await response.text().catch(() => "");
        alert("Could not download document (" + response.status + "): " + text);
        return;
    }
    const blob = await response.blob();
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = blobUrl;
    a.download = filename || "document";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(blobUrl);
}

// ==========================================
// DISPLAY AGENTS
// ==========================================

function displayAgents(agents) {
    if (!agentTableBody) return;

    agentTableBody.innerHTML = "";

    if (!agents.length) {
        agentTableBody.innerHTML = `
            <tr>
                <td colspan="6">No agents found.</td>
            </tr>
        `;
        return;
    }

    agents.forEach(agent => {
        const row = document.createElement("tr");

        const statusClass =
            agent.status === "Approved" ? "status-completed" :
            agent.status === "Rejected" ? "status-pending" :
            "status-completed";

        row.innerHTML = `
            <td>${escapeHTML(agent.member_id)}</td>
            <td>${escapeHTML(agent.owner_name)}</td>
            <td>${escapeHTML(agent.business_name)}</td>
            <td>${escapeHTML(agent.documents || 0)}</td>
            <td><span class="status-badge ${statusClass}">${escapeHTML(agent.status)}</span></td>
            <td>
                <button class="view-agent-btn" type="button" data-id="${escapeHTML(agent.member_id)}">View</button>
            </td>
        `;

        row.querySelector(".view-agent-btn").addEventListener("click", function () {
            const memberId = this.getAttribute("data-id");
            showAgentDetails(memberId);
        });

        agentTableBody.appendChild(row);
    });
}

// ==========================================
// SEARCH FUNCTIONALITY
// ==========================================

if (searchInput) {
    searchInput.addEventListener("input", function () {
        const term = this.value.toLowerCase().trim();
        const filtered = allAgents.filter(agent => {
            const memberId = (agent.member_id || "").toLowerCase().includes(term);
            const ownerName = (agent.owner_name || "").toLowerCase().includes(term);
            const businessName = (agent.business_name || "").toLowerCase().includes(term);
            return memberId || ownerName || businessName;
        });
        displayAgents(filtered);
    });
}

const searchBtn = document.getElementById("searchBtn");
if (searchBtn) {
    searchBtn.addEventListener("click", function () {
        const term = searchInput ? searchInput.value.toLowerCase().trim() : "";
        const filtered = allAgents.filter(agent => {
            const memberId = (agent.member_id || "").toLowerCase().includes(term);
            const ownerName = (agent.owner_name || "").toLowerCase().includes(term);
            const businessName = (agent.business_name || "").toLowerCase().includes(term);
            return memberId || ownerName || businessName;
        });
        displayAgents(filtered);
    });
}

const clearSearchBtn = document.getElementById("clearSearchBtn");
if (clearSearchBtn) {
    clearSearchBtn.addEventListener("click", function () {
        if (searchInput) searchInput.value = "";
        displayAgents(allAgents);
    });
}

const refreshBtn = document.getElementById("refreshBtn");
if (refreshBtn) {
    refreshBtn.addEventListener("click", function () {
        if (searchInput) searchInput.value = "";
        loadAgents();
    });
}

// ==========================================
// CREATE AGENT FORM
// ==========================================

const createAgentBtn = document.getElementById("createAgentBtn");
if (createAgentBtn) {
    createAgentBtn.addEventListener("click", function () {
        if (createAgentModal) createAgentModal.hidden = false;
    });
}

const closeModalBtn = document.getElementById("closeModalBtn");
if (closeModalBtn) {
    closeModalBtn.addEventListener("click", function () {
        if (createAgentModal) createAgentModal.hidden = true;
    });
}

const createAgentForm = document.getElementById("createAgentForm");
if (createAgentForm) {
    createAgentForm.addEventListener("submit", async function (e) {
        e.preventDefault();
        const memberIdInput = document.getElementById("memberIdInput");
        const member_id = memberIdInput ? memberIdInput.value.trim() : "";
        const btn = document.getElementById("generateLinkBtn");
        if (btn) {
            btn.disabled = true;
            btn.innerText = "Creating...";
        }

        try {
            const response = await apiRequest("/api/admin/create-agent", jsonOptions({ member_id }));
            const linkInput = document.getElementById("generatedLink");
            const box = document.getElementById("generatedLinkBox");

            if (linkInput) linkInput.value = response.upload_url || response.upload_link || "";
            if (box) box.hidden = false;

            loadAgents();
        } catch (error) {
            alert(error.message);
        } finally {
            if (btn) {
                btn.disabled = false;
                btn.innerText = "Generate Link";
            }
        }
    });
}

// ==========================================
// COPY INVITATION LINK
// ==========================================

const copyLinkBtn = document.getElementById("copyLinkBtn");
if (copyLinkBtn) {
    copyLinkBtn.addEventListener("click", function () {
        const generatedLink = document.getElementById("generatedLink");
        if (generatedLink && generatedLink.value) {
            navigator.clipboard.writeText(generatedLink.value);
            alert("Upload link copied to clipboard!");
        }
    });
}

// ==========================================
// MODAL CLOSE LISTENERS
// ==========================================

const closeDetailsBtn = document.getElementById("closeDetailsBtn");
const closeDetailsFloating = document.getElementById("closeDetailsFloating");
function closeDetailsModal() {
    if (detailsModal) {
        detailsModal.hidden = true;
        detailsModal.classList.remove("details-modal-open");
    }
    if (closeDetailsFloating) closeDetailsFloating.style.display = "none";
}
if (closeDetailsBtn) {
    closeDetailsBtn.addEventListener("click", closeDetailsModal);
}
if (closeDetailsFloating) {
    closeDetailsFloating.addEventListener("click", closeDetailsModal);
}

const closePreviewBtn = document.getElementById("closePreviewBtn");
if (closePreviewBtn) {
    closePreviewBtn.addEventListener("click", function () {
        if (previewModal) previewModal.hidden = true;
    });
}

// ==========================================
// AGENT DETAILS MODAL
// ==========================================

async function showAgentDetails(memberId) {
    if (!detailsModal) return;

    detailsModal.hidden = false;
    detailsModal.classList.add("details-modal-open");
    const closeDetailsFloating = document.getElementById("closeDetailsFloating");
    if (closeDetailsFloating) closeDetailsFloating.style.display = "flex";
    const detailsContent = document.getElementById("agentDetailsContent");

    if (detailsContent) {
        detailsContent.innerHTML = "<p>Loading agent details...</p>";
    }

    try {
        const agent = await apiRequest(`/api/admin/agents/${memberId}`);
        if (detailsContent) {
            detailsContent.innerHTML = `
                <div class="agent-details-view">
                    <h3>Member ID: ${escapeHTML(agent.member_id)}</h3>
                    <p><strong>Owner Name:</strong> ${escapeHTML(agent.owner_name || "N/A")}</p>
                    <p><strong>Business Name:</strong> ${escapeHTML(agent.business_name || "N/A")}</p>
                    <p><strong>Business Type:</strong> ${escapeHTML(agent.business_type || "N/A")}</p>
                    <p><strong>Email:</strong> ${escapeHTML(agent.email || "N/A")}</p>
                    <p><strong>Phone:</strong> ${escapeHTML(agent.phone || "N/A")}</p>
                    <p><strong>Status:</strong> ${escapeHTML(agent.status || "N/A")}</p>
                    <hr>
                    <h4>Uploaded Documents</h4>
                    ${renderDocumentList(agent.documents)}
                </div>
            `;
        }
    } catch (error) {
        if (detailsContent) {
            detailsContent.innerHTML = `<p class="error">${escapeHTML(error.message)}</p>`;
        }
    }
}

function renderDocumentList(documents) {
    if (!documents || !documents.length) {
        return "<p>No documents uploaded yet.</p>";
    }

    return `
        <table class="documents-table">
            <thead>
                <tr>
                    <th>Type</th>
                    <th>Filename</th>
                    <th>Uploaded At</th>
                    <th>Action</th>
                </tr>
            </thead>
            <tbody>
                ${documents.map(doc => `
                    <tr>
                        <td>${escapeHTML(doc.document_type)}</td>
                        <td>${escapeHTML(doc.original_filename)}</td>
                        <td>${escapeHTML(doc.uploaded_at || "-")}</td>
                        <td>
                            <button class="view-document-btn" onclick="previewDocument('${doc.id}')">View</button>
                            <button class="download-document-btn" onclick="downloadDocument('${doc.id}', '${escapeHTML(doc.original_filename)}')">Download</button>
                        </td>
                    </tr>
                `).join("")}
            </tbody>
        </table>
    `;
}

// ==========================================
// UTILITY FUNCTIONS
// ==========================================

function escapeHTML(str) {
    if (str === null || str === undefined) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

// ==========================================
// DOCUMENT MANAGEMENT - MEMBER ID SEARCH
// ==========================================

const docSearchInput = document.getElementById("docSearchInput");
const docSearchBtn = document.getElementById("docSearchBtn");
const docClearSearchBtn = document.getElementById("docClearSearchBtn");
const documentsMessage = document.getElementById("documentsMessage");
let allDocuments = [];

async function loadDocuments() {
    if (!documentsTableBody) return;

    documentsTableBody.innerHTML = `
        <tr>
            <td colspan="6">Loading documents...</td>
        </tr>
    `;

    try {
        const docs = await apiRequest("/api/admin/documents");
        allDocuments = docs;
        displayDocuments(allDocuments);
    } catch (error) {
        documentsTableBody.innerHTML = `
            <tr>
                <td colspan="6">${escapeHTML(error.message)}</td>
            </tr>
        `;
    }
}

function displayDocuments(docs) {
    if (!documentsTableBody) return;

    documentsTableBody.innerHTML = "";

    if (!docs.length) {
        documentsTableBody.innerHTML = `
            <tr>
                <td colspan="6">No documents found.</td>
            </tr>
        `;
        return;
    }

    docs.forEach(d => {
        const row = document.createElement("tr");
        row.innerHTML = `
            <td>${escapeHTML(d.id)}</td>
            <td>${escapeHTML(d.member_id)}</td>
            <td>${escapeHTML(d.document_type)}</td>
            <td>${escapeHTML(d.original_filename)}</td>
            <td>${escapeHTML(d.uploaded_at || "-")}</td>
            <td>
                <button class="view-document-btn" type="button" data-id="${d.id}">View</button>
                <button class="download-document-btn" type="button" data-id="${d.id}" data-file="${escapeHTML(d.original_filename)}">Download</button>
            </td>
        `;
        row.querySelector(".view-document-btn").addEventListener("click", () => previewDocument(d.id));
        row.querySelector(".download-document-btn").addEventListener("click", () => downloadDocument(d.id, d.original_filename));
        documentsTableBody.appendChild(row);
    });
}

function setupDocumentSearch() {
    if (!docSearchInput || !docSearchBtn || !documentsTableBody) return;

    docSearchBtn.addEventListener("click", function () {
        const term = docSearchInput.value.trim().toLowerCase();
        if (!term) {
            documentsMessage.textContent = "";
            displayDocuments(allDocuments);
            return;
        }
        const filtered = allDocuments.filter(d =>
            (d.member_id || "").toLowerCase().includes(term)
        );
        if (documentsMessage) {
            documentsMessage.textContent = filtered.length
                ? `${filtered.length} document(s) found for "${escapeHTML(docSearchInput.value.trim())}".`
                : `No documents found for "${escapeHTML(docSearchInput.value.trim())}".`;
        }
        displayDocuments(filtered);
    });

    if (docClearSearchBtn) {
        docClearSearchBtn.addEventListener("click", function () {
            docSearchInput.value = "";
            documentsMessage.textContent = "";
            displayDocuments(allDocuments);
        });
    }
}

setupDocumentSearch();

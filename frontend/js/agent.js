const params = new URLSearchParams(window.location.search);
const token = params.get("token");

const statusBox = document.getElementById("pageStatus");
const agentForm = document.getElementById("agentForm");
const documentForm = document.getElementById("documentForm");

const documentFields = document.getElementById("documentFields");
const uploadStatus = document.getElementById("uploadStatus");

let agentData = {};

async function validateInvitation() {

    if (!token) {
        statusBox.innerText = "Invalid registration link.";
        return;
    }

    try {

        const response = await fetch(
            `/api/agent-invitation/validate?token=${encodeURIComponent(token)}`
        );

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail);
        }

        statusBox.innerText =
            "Registration link verified. Complete your details.";

        agentForm.hidden = false;

    } catch (error) {
        statusBox.innerText = error.message;
    }
}

validateInvitation();


// ===================================
// STAGE 1: SUBMIT AGENT DETAILS
// ===================================

agentForm.addEventListener("submit", async function(event) {

    event.preventDefault();

    const submitButton = agentForm.querySelector("button");

    submitButton.disabled = true;
    submitButton.innerText = "Saving details...";

    agentData = Object.fromEntries(
        new FormData(agentForm).entries()
    );

    agentData.token = token;

    try {

        const response = await fetch("/api/agent-submission", {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify(agentData)

        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail);
        }

        agentForm.hidden = true;
        documentForm.hidden = false;

        statusBox.innerText =
            "Your details have been saved. Now upload your documents.";

        generateDocumentFields(agentData.business_type);

    } catch (error) {

        alert(error.message);

        submitButton.disabled = false;
        submitButton.innerText = "Continue to Documents";

    }
});


// ===================================
// STAGE 2: DYNAMIC DOCUMENT FIELDS
// ===================================

function generateDocumentFields(businessType) {

    const requirements = {

        "Freelancer": [
            ["aadhaar", "Aadhaar Card", "id"],
            ["personal_pan", "Personal PAN Card", "id"]
        ],

        "Sole Proprietorship": [
            ["aadhaar", "Aadhaar Card", "id"],
            ["personal_pan", "Personal PAN Card", "id"],
            ["udyam_certificate", "Udyam Certificate", "certificate"]
        ],

        "Partnership": [
            ["aadhaar", "Aadhaar Card", "id"],
            ["personal_pan", "Personal PAN Card", "id"],
            ["partnership_deed", "Partnership Deed", "certificate"],
            ["company_pan", "Company PAN", "certificate"],
            ["gst_certificate", "GST Certificate", "certificate"]
        ],

        "Company": [
            ["aadhaar", "Aadhaar Card", "id"],
            ["personal_pan", "Personal PAN Card", "id"],
            ["company_pan", "Company PAN", "certificate"],
            ["incorporation_certificate", "Certificate of Incorporation", "certificate"],
            ["gst_certificate", "GST Certificate", "certificate"]
        ]

    };

    documentFields.innerHTML = "";

    const documents = requirements[businessType];

    documents.forEach(([name, label, type]) => {

        documentFields.innerHTML += `
            <div class="document-field">

                <label>${label} *</label>

                <input
                    type="file"
                    name="${name}"
                    data-document="${name}"
                    accept="${type === "id"
                        ? ".pdf,.jpg,.jpeg,.png"
                        : ".pdf"}"
                    required
                >

                <small>
                    ${type === "id"
                        ? "PDF, JPG, JPEG or PNG"
                        : "PDF only"}
                </small>

            </div>
        `;

    });

    // GST selection for Freelancer and Sole Proprietorship

    if (
        businessType === "Freelancer" ||
        businessType === "Sole Proprietorship"
    ) {

        documentFields.innerHTML += `
            <div class="document-field">

                <label>Do you have GST Registration? *</label>

                <select id="hasGST" required>
                    <option value="">Select</option>
                    <option value="yes">Yes</option>
                    <option value="no">No</option>
                </select>

            </div>

            <div id="gstCertificateField"></div>
        `;

        document.getElementById("hasGST").addEventListener(
            "change",
            updateGSTField
        );
    }

}


function updateGSTField() {

    const gstValue = document.getElementById("hasGST").value;

    const gstField = document.getElementById("gstCertificateField");

    const declarationBox = document.getElementById("gstDeclarationBox");

    if (gstValue === "yes") {

        gstField.innerHTML = `
            <label>GST Certificate *</label>
            <input
                type="file"
                name="gst_certificate"
                data-document="gst_certificate"
                accept=".pdf"
                required
            >
        `;

        declarationBox.hidden = true;

    } else if (gstValue === "no") {

        gstField.innerHTML = "";

        const declaration =
            `Mr. ${agentData.owner_name} (Name of Owner) is an authorized signatory of ${agentData.business_name} (Company Name) and The entity is not registered in GST. The Registered Address of the entity is ${agentData.registered_address}`;

        document.getElementById("gstDeclarationText").innerText =
            declaration;

        declarationBox.hidden = false;

    } else {

        gstField.innerHTML = "";
        declarationBox.hidden = true;

    }

}


// ===================================
// FILE VALIDATION
// ===================================

function validateFile(file, documentType) {

    const extension = "." + file.name.split(".").pop().toLowerCase();

    const idExtensions = [".pdf", ".jpg", ".jpeg", ".png"];

    const certificateExtensions = [".pdf"];

    const allowed =
        documentType === "aadhaar" ||
        documentType === "personal_pan"
            ? idExtensions
            : certificateExtensions;

    if (!allowed.includes(extension)) {
        throw new Error(`Invalid file format: ${file.name}`);
    }

    if (file.size > 10 * 1024 * 1024) {
        throw new Error(`${file.name} exceeds the 10 MB limit.`);
    }

    if (file.size === 0) {
        throw new Error(`${file.name} is empty.`);
    }
}


// ===================================
// FINAL DOCUMENT SUBMISSION
// ===================================

documentForm.addEventListener("submit", async function(event) {

    event.preventDefault();

    const submitButton =
        document.getElementById("finalSubmitButton");

    submitButton.disabled = true;
    submitButton.innerText = "Uploading Documents...";

    uploadStatus.innerText = "";

    try {

        const uploadData = new FormData();

        uploadData.append("token", token);

        const hasGSTElement = document.getElementById("hasGST");

        const hasGST = hasGSTElement
            ? hasGSTElement.value
            : "";

        uploadData.append("has_gst", hasGST);

        const fileInputs = documentForm.querySelectorAll(
            'input[type="file"]'
        );

        for (const input of fileInputs) {

            if (!input.files.length) {
                throw new Error(
                    `Please upload ${input.dataset.document}.`
                );
            }

            const file = input.files[0];

            validateFile(file, input.dataset.document);

            uploadData.append(
                "document_types",
                input.dataset.document
            );

            uploadData.append("files", file);

        }

        const response = await fetch("/api/agent-documents", {

            method: "POST",
            body: uploadData

        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail);
        }

        documentForm.hidden = true;

        statusBox.innerHTML = `
            <div class="success-box">
                <h2>KYC Documents Submitted Successfully!</h2>
                <p>Your documents have been received.</p>
                <p>Your submission is now ready for KYC review.</p>
            </div>
        `;

    } catch (error) {

        uploadStatus.innerText = error.message;

        submitButton.disabled = false;
        submitButton.innerText = "Submit KYC Documents";

    }

});
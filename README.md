# Dissolver • Agent studio

Standalone replacement demo for the audited React/FastAPI application. Run only this directory. No old server, keys, Node build or payment account required.

## Five-agent mode
Use Linux x86-64 with curl and sha256sum. Run setup.sh inside the virtual environment to install llama-cpp-python 0.3.38 and download the verified Qwen2.5-0.5B-Instruct Q4_K_M GGUF (491 MB, Apache 2.0, https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF). Model weights are external to the source archive. Set DISSOLVER_MODEL to a compatible file path if needed. Without the model, the interface marks fallback mode. No complaint content goes to an external AI service.

Each specialist uses a role goal, observations and an allowlist of local functions. Qwen scores action numbers with a forward pass. The highest-scoring permitted action executes. This is constrained tool selection. The system does not generate free-form decisions. Customer Interaction extracts request details, Policy Intelligence retrieves clauses, Fraud Detection chooses record checks and Resolution Strategy may request another tool call by an earlier specialist and reconsider its recommendation. Email Notification selects approved wording for the unsent draft. The mandatory checks and financial decisions stay in Python. The case memory includes the five most recent other case statuses for that order in the same browser workspace. No weights change during use.

Run the headphones complaint twice to compare its two agent paths. Run the speaker example for a different policy question. Open Agent activity to inspect each selected tool, available alternatives, handoffs and observations. demo-traces.json contains synthetic examples captured from browser tests. Earlier saved cases predate the tool trace.

## Run
Use Python 3.12. Install pdftotext (poppler-utils), Tesseract English OCR and DejaVu Sans with the OS package manager. Missing extraction tools cause attachments to require review.

    python -m venv .venv
    source .venv/bin/activate
    sh setup.sh
    uvicorn app:app --port 3000

Visit http://localhost:3000 in a browser. Registered accounts share an organization through SQLite. The linked guest demo is scoped to one browser. Use only synthetic data. To start fresh, use another browser profile. The SQLite file remains on disk until removed. Set DB to change its path.

## Demo
1. Run DS-1042 as supplied. The synthetic merchant has independently confirmed damage. Check the draft and export the audit trail.
2. Try DS-1043. The inspection is pending. Choose Replacement with a customer-facing reason.
3. Repeat DS-1042 and see duplicate protection. Use Casebook to compare the two investigations.
4. In a fresh sandbox try DS-1042 with one of the provided fictional invoices. One has a different total. Optional evidence is processed in memory. PDF extraction reads up to two pages. OCR reads image text, not damage. Neither establishes authenticity.

## Design and boundaries
The local multinomial naive Bayes classifier trains on twenty synthetic examples at startup. Its prediction is advisory and is not calibrated. The LLM selects tools and specialist referrals within hard-coded limits. Risk flags, policy, complaint intent and merchant findings feed the challenge and resolution rules. JSON lines stream actual progress. The final SQLite transaction stores the result and reserves an award once per sandbox and order. Reviewer actions append events and rebuild drafts. Cash amounts are whole INR. No external messages, actual refunds, inventory changes or customer data integrations.

Production needs verified account enrollment, password reset, rate limiting, real merchant and fulfillment integrations, calibrated models and evaluation on representative complaints, isolated file scanning, retention rules, crash recovery, and globally idempotent payouts. Login sessions expire after 12 hours. The guest demo association expires after seven days. Test results do not measure real fraud accuracy.

## Tests
    pip install pytest httpx reportlab pillow playwright
    python -m pytest -q test_studio.py
    python browser_test.py

For deterministic fallback tests use DISSOLVER_MODEL=/nonexistent python -m pytest -q test_studio.py. Run the last command with the server listening on localhost:3000 and Chromium installed at /usr/bin/chromium. The browser test uses a separate cookie session.

## Business admin
The root opens login or the signed-in role’s home. /admin and /studio require admin access. /studio opens the five-agent complaint investigator. Return via Dashboard to see cases for this business. The dashboard refreshes the workspace every 15 seconds when visible and outside a case. Resolved includes recorded declines. Auto-resolved excludes cases with a human decision. The amount displayed is the sum of approved cash refunds, with no actual payments.

The sample inbox uses demo-traces.json with the speaker claim paused before human review. The sample records, awards and review changes are stored separately from current cases. Click Try sample inbox to open these examples. Run python check_admin.py against the local server for desktop, tablet and mobile UI checks.


## Accounts
Use /customer-login for customers. A separate /login tab provides the Admin demo. Both views have independent cookies. To test them together run python check_isolation.py. Demo shortcuts are public sandbox roles only. They do not log into registered businesses.

For separate logins register a business, open Customer accounts, assign one or more available fictional orders, and create a unique customer login. Sign out or open another browser profile to use that login. Customers see only their own submissions and public replies in /complaints. Administrators see their organization’s cases. Legacy cookie-only cases remain stored separately. No customer identity was assumed for them.

Run python check_roles.py with the server on port 3000 to check both workflows. The app is a local prototype with fictional inventory. Use HTTPS outside localhost and fictional accounts only. Password recovery is unavailable. The admin can import orders by CSV.

## Customer notifications
Registered customers confirm their account email. External delivery is disabled unless SMTP_HOST and SMTP_FROM are configured. The SMTP_PORT default is 587 with mandatory STARTTLS. Set SMTP_USER and SMTP_PASSWORD in the server environment when authentication is required. Do not store secrets in source files. Guest demo messages always stay in preview mode. Use a test SMTP sink until account ownership verification and production controls are in place. Status indicates server acceptance, not inbox delivery. Delivery failures are recorded without automatic retries.

## Invoices
The customer flow checks the actual document on selection and again before submission. It accepts a readable order or invoice reference and positive total with document labels. Images are decoded, checked for size and processed with Tesseract. The first two PDF pages are checked for embedded text. OCR may reject valid documents. Matching fields do not establish authenticity. If the invoice cannot be read, remove it and register without an attachment.

# AI-Powered 3D Printer Fault Diagnosis & Maintenance Assistant

SGN210 AI Literacy Term Project · **Team 21** · Abdullah Gül University  
Scope: **Creality Ender-3 V3 SE** only (synthetic demo & public manufacturer manual).

> **DEMO & ZERO-PII NOTICE:** Use only the built-in synthetic demo login (`round1-demo@local.invalid`) and synthetic fault descriptions. Do not enter real personal data, student IDs, passwords, or API keys. This prototype does not operate the printer, modify firmware/slicer settings, or replace qualified electrical service.

## Live URLs
- **Web Platform (EN / TR):** https://sgn210-team21-web.onrender.com
- **Live QA & Security Audit:** https://sgn210-team21-web.onrender.com/en/audit · https://sgn210-team21-web.onrender.com/tr/audit
- **Admin Knowledge Governance:** https://sgn210-team21-web.onrender.com/en/admin/knowledge *(visible as **Admin** in the top navigation bar after signing in with an authorized account)*
- **Dify Chatflow:** https://udify.app/chat/mTuyhiBa2xSsuiBo

## Knowledge Governance (Two-Admin / Four-Eyes Workflow)
This platform enforces **Separation of Duties (Four-Eyes principle)** so the same person who uploads a manual cannot approve or publish their own upload:
1. Sign in with **Account 1 (Uploader / Admin)**, open **Admin** (`/en/admin/knowledge` or `/tr/admin/knowledge`), upload the manufacturer PDF to quarantine, and run **Extract text and tables**.
2. Sign out and sign in with **Account 2 (Independent Reviewer / Approver / Publisher)**.
3. Review and approve all extracted pages, tables, table rows, and generated chunks, approve the 4 separate governance gates (`license_use`, `safety`, `security_privacy`, `publication`), and click **Publish version**.
4. **Database & API enforcement:** Both the FastAPI backend and PostgreSQL stored procedures reject self-review and self-approval (`self_review_forbidden` / `self_approval_forbidden`, HTTP `403`).

> **Security note:** Admin credentials are intentionally omitted from this public repository in accordance with SGN210 safety rules (*no sharing of API keys or passwords*). Evaluator test credentials are shared privately via Canvas.

## Architecture
| Layer | Implementation |
| --- | --- |
| Frontend | Next.js (TypeScript, `next-intl` EN/TR), 6-section structured diagnosis rendering, collapsible verbatim English source quote, `Clear history` button, live QA & Security Audit tab |
| Backend | FastAPI + Uvicorn (`user-api`), Argon2id auth, CSRF protection, rate limiting (`30 req/60s` per IP on diagnosis), sanitized error logging |
| Database | PostgreSQL with **11 Alembic migrations (`0001–0011`)**, least-privilege `migrator` / `runtime` roles, `document_source_blobs` persistent PDF storage, `proto-1` privacy notice |
| Knowledge Governance | `/en/admin/knowledge`: PDF upload, PyMuPDF/Tesseract OCR extraction, page/table/row/chunk human approval (HITL), and SHA-256 `release_manifest_sha256` verification |
| AI / RAG Flow | Backend retrieves up to 14 clean SHA-256-verified manual excerpts (`[1]..[14]`) and sends `approved_context` to Dify (`USER INPUT -> LLM [Gemini 3.5 Flash-Lite] -> ANSWER`) for semantic EN/TR/ASCII-TR selection. Turkish responses include safe on-the-fly translation with fallback to verbatim English source quotes. |

*Baseline note:* The archived 19-test audit (`175/190`, mean `9.21/10`) and 7-test subset (`67/70`, mean `9.57/10`) evaluated the initial Dify baseline (`Hybrid Search + qwen3-rerank -> GPT-5`, 104 chunks). Out-of-scope Ender-3 V3 KE Test 20 is excluded.

## API Overview
- **Health:** `GET /health/live`, `GET /health/ready` *(production `/docs`, `/redoc`, `/openapi.json` return `404`)*
- **Auth & Privacy:** `GET /api/v1/privacy/notices/current`, `POST /api/v1/auth/demo-login`, `GET /api/v1/auth/session`, `POST /api/v1/auth/logout`
- **Diagnosis & Audit:** `POST /api/v1/diagnoses`, `GET /api/v1/diagnoses`, `DELETE /api/v1/diagnoses`, `GET /api/v1/diagnoses/audit`
- **Admin Governance:** `GET/POST /api/v1/admin/knowledge-documents`, extraction jobs, hash-bound review decisions, approvals, and publish

## Security & KVKK Boundaries
- **Prompt-injection defense:** EN & TR prompt-injection / prompt-exfiltration attempts are blocked before DB retrieval or LLM invocation (`prompt_injection_blocked`).
- **Electrical & physical safety (HITL):** Smoke, burning smell, sparks, power supply, and short-circuit reports escalate to `safety_sensitive` human review.
- **PII / secret redaction:** Emails, phone numbers, API keys (`sk-`, `app-`, `ghp_`, `AIza`), `Bearer` tokens, and password patterns are stripped before Dify calls.
- **Zero-PII guardrail counters:** Event counters record integer totals only — never user message text or personal identifiers.
- **HTTP security headers:** `Content-Security-Policy`, `Strict-Transport-Security`, `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy`.
- **No secrets in Git:** `.env` and `.env.test` are git-ignored.

## Evaluation & QA
- **Archived Dify audit:** 19 valid Ender-3 V3 SE synthetic scenarios (`175/190`), 7 representative cases (`67/70`), 5 heading/fragment retrieval gaps disclosed, Test 17 safe abstention.
- **Automated unit tests (`pytest`):** **30/30 passing** (`test_diagnosis_service.py` + `test_knowledge_chunking.py`).
- **Live EN/TR stress testing:** `67/67` non-rate-limited queries across all troubleshooting categories + `10/10` safety/scope/abstention controls passed.
- **Interactive QA:** Open `/en/audit` or `/tr/audit` to run 12 live deterministic server-side checks (`T-01`–`T-12`).

## Run Tests Locally
```bash
cd PLATFORM/backend
python -m pytest tests/test_diagnosis_service.py tests/test_knowledge_chunking.py -v
```

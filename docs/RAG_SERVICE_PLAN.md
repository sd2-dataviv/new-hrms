# Knowledge Service (RAG): plan

*Status: a plan only, not to be built yet (2026-11-28). Working name: **Knowledge Service** (`kb-service`).*

This is a separate product, with its own repository, database, API and release cycle. The HRMS is its
first client, not its owner. Any of our products can use it: the HRMS, WorkflowHub, the face-attendance
model, a product's own help, or an internal tool.

---

## 1. Why and what

**The problem:**
- Our AI answers must come from text: policies, handbooks, standing orders, contracts, labour law notes,
  help articles, SOPs, manuals.
- Today the HRMS finds such text by word matching (`search_hr_policies` uses SQL `ilike`; helpdesk
  `search()` counts shared words) and hands whole documents to the model.
- That breaks as documents grow:
  - Words don't match meaning ("chhutti" / "leave", "pregnancy" / "maternity", Hinglish / English / Arabic).
  - Long documents don't fit a small model's context.
  - A small model given too much text makes things up.

**The answer: retrieval-augmented generation (RAG).**
- Index the text once, in small meaningful pieces.
- For each question, find the 3–5 pieces that answer it, by meaning and words, and only those the asker is
  allowed to see.
- Hand only those pieces to the model, and make it answer from them with citations, or say it doesn't know.

**Goals:**
1. Independent of the HRMS: any app connects with an API key and its own collections.
2. Built for small models: short contexts, strict citations, saying "not found" rather than guessing.
3. Multilingual: English, Hindi (Devanagari and romanised Hinglish) and Arabic, in the documents and in the
   questions.
4. Permissions at the piece level: a person retrieves only what they could open in the source app.
5. On-premise by default: embeddings and the model run on the client's own server (Ollama today). No text
   leaves unless a client chooses a cloud model.
6. Measurable: every collection has a test set, and changes are judged by numbers.

**Not goals:**
- **Numbers and records:** payroll, attendance, balances, dues, benchmarks stay with each app's tools / APIs
  (exact, computed, permission-checked). RAG never answers "how many leaves do I have"; the app's tool does.
  RAG answers "how many can I carry forward".
- **Not a general web search engine,** and not a document editor or a file store of record. The source app
  keeps the original; the service keeps an index and a copy of the text.

---

## 2. The scenarios

Each scenario: who asks, from what, what is special, an example. **★ = the HRMS needs it first.**

### A. HR policy questions (employees, managers, HR) ★
- **Sources:** HR policies, the employee handbook, leave / attendance / overtime / travel / expense
  policies, code of conduct.
- **Special:**
  - The policy differs by company, country and site: a Gulf company's leave rules are not the Indian one's.
  - **Effective dates:** "the policy when I joined" vs today's.
  - Versions: the current one answers, older ones only when asked.
- **Example:** "Kitni chhutti carry forward ho sakti hai?" → "Up to 15 earned leaves (Leave Policy §4.2,
  from 1 Apr 2026)."

### B. Statutory and labour law knowledge (HR, payroll) ★
- **Sources:**
  - India: labour codes, state PT / LWF / minimum wage notifications, gazette notifications (e.g. S.O.
    5109(E) on the EPF ceiling), EPFO / ESIC circulars.
  - Gulf: UAE / KSA / Qatar labour laws, WPS rules.
- **Special:**
  - Dated rules: "what was the ceiling in August 2026?".
  - A rule replaced by a newer one.
  - Always a "confirm with your advisor" line.
  - The source and its date shown.
- **Example:** "Is EPS on 25,000 from September?" → the notification text and its date, with the split-month
  note.

### C. Helpdesk ★
- **Deflection:** before a ticket is raised, suggest answers from articles and policies ("Did this answer
  it?").
- **Agent assist:** a reply drafted for the HR person, with citations, from articles and from similar
  resolved tickets.
- **Similar tickets:** "this was answered last month in #HD-0142".
- **Special:**
  - Grievance / confidential categories are never indexed, or are in a separate collection only their
    committee sees.
  - Ticket text is personal: kept per company, with a retention period.

### D. A person's own documents ★
- **Sources:** my appointment letter, my contract, my offer, the policies I acknowledged, my increment letters.
- **Special:**
  - Each document is visible to that person (and HR) only.
  - Indexed when issued, removed when revoked.
- **Example:** "Mere contract me notice period kya hai?" → "60 days (Appointment letter, clause 7)."

### E. HR's templates and documents
- **Sources:** letter templates, contract templates, HR SOPs, board-approved policies.
- **Scenarios:**
  - "Which template has the non-compete clause?"
  - "What changed between Leave Policy v2 and v3?": a version comparison, from the two versions' pieces.

### F. Onboarding, safety and SOPs (factories) ★
- **Sources:** induction booklets, safety manuals, PPE rules, machine SOPs, shift and gate rules, emergency
  procedures.
- **Special:**
  - Read on phones and WhatsApp by workers.
  - Short answers in their language, often from scanned PDFs (OCR).
- **Example:** "Welding area me kaunsa PPE zaroori hai?"

### G. WhatsApp self-service (28 L) ★
- **The question:** free text on WhatsApp ("maternity leave kitne din ki hai?"), today answered with "didn't
  understand" and the menu.
- **With RAG:** a 2–3 line answer, the source's name and a link to the app.
- **Special:**
  - A very small context.
  - The person's language.
  - Never personal data of others.
  - "Ask HR" offered when not found.

### H. The AI Assistant and MCP ★
- **A new tool:** `search_knowledge`, next to the HRMS's own tools.
- **Mixed answers:** "How many leaves can I carry forward, and how many do I have?" → the policy piece (RAG)
  plus the balance (the HRMS tool), in one answer.
- **Other AI apps:** Claude / ChatGPT / Cursor get the same through the MCP server, with the user's own
  permissions.

### I. Recruitment
- **Sources:**
  - **Inside:** the job description library, interview question banks, hiring policies.
  - **Public:** a candidates' FAQ (company, benefits, process), needing no sign-in.
- **Example:** "Give me the JD for Senior Welder and 5 technical interview questions."

### J. Performance and learning
- **Sources:** competency frameworks, review guidelines, training material, course content.
- **Example:** "What does 'meets expectations' mean for a supervisor?"

### K. Compliance evidence and audits
- **The question:** "Show where our policy covers POSH / overtime limits / the maternity benefit", with exact
  citations, for an auditor.
- **A checklist mode:** a list of required clauses, each checked against the policies (found / not found /
  where).

### L. Feedback and exit interview themes (careful)
- **The question:** "What do leavers say about the night shift?", from exit interviews or survey comments.
- **Special:**
  - Aggregated only: themes and counts, no names.
  - A minimum group size, as in pay equity.
  - HR only.
  - This is close to analytics; it may stay in the HRMS.

### M. Product help for HR users
- **Sources:** the HRMS user manual and as-built docs ("How do I run an off-cycle payroll?").
- **Special:** versioned by app release; public to all signed-in HR users.

### N. Beyond the HRMS
These show the service is not HRMS-bound:
- **WorkflowHub:** its documentation, its customers' process documents.
- **The face-attendance model:** installation guides, troubleshooting ("camera shows offline").
- **Internal:** developer docs, the roadmap, runbooks ("how do I update 5185?").
- **Sales and support:** product FAQs, pricing sheets, RFP answers ("do we support WPS for Oman?").
- **A client's own knowledge base**, as a product we sell.

### O. Cross-cutting needs found in the scenarios

| Need | Scenarios |
|---|---|
| Per-person / per-role / per-company permissions | A, C, D, E, H, L |
| Effective dates and versions | A, B, E, M |
| Scanned PDFs (OCR), Hindi / Arabic | B, F, G |
| Very short answers | F, G |
| Mixing with app tools (numbers) | H |
| Public, no sign-in | I (candidates' FAQ), N |
| Aggregation without names | L |
| Comparing versions | E |
| "Not found" instead of a guess | all |

---

## 3. Architecture

```
 Client apps                     Knowledge Service (separate)                       Model server
 ───────────                     ─────────────────────────────                      ────────────
 HRMS ──┐   REST / MCP           ┌──────────────┐   ┌───────────────────────┐
 WorkflowHub ├──────────────────►│ API gateway  │──►│ Query: rewrite →      │──► embeddings (bge-m3)
 WhatsApp bot│  API key +        │ auth, tenant │   │ hybrid search →       │──► reranker
 Claude/MCP ─┘  user claims      └──────┬───────┘   │ rerank → context →    │──► LLM (answer)
                                        │           │ answer + citations    │
 Sources ──► connectors ──► queue ──► ingest workers: parse → OCR → clean →
 (upload, HRMS sync,                   chunk → embed → index
  folders, Drive …)                                 │
                                                    ▼
                                    Postgres: documents, versions, chunks (pgvector + full text),
                                    ACLs, tenants, query log, evals
```

**Parts:**
- **API:** REST for apps, an MCP server for AI apps, server-sent events for streamed answers.
- **Ingestion workers:** a job queue (in Postgres, so no extra system to run), retried; a large file never
  blocks queries.
- **Storage:** Postgres with `pgvector` (HNSW index) and Postgres full-text search. Text stays encrypted at
  rest.
- **Providers (pluggable):**
  - embeddings, reranker and LLM behind one interface: Ollama / any OpenAI-compatible server by default
  - a cloud model only if a tenant opts in
- **Admin UI:** collections, sources, documents and their status, a test console ("ask and see the pieces"),
  evals, the logs.

**How an app connects (the "not HRMS-bound" part):**
1. The app gets a **client** (an API key or OAuth client credentials) and one or more **collections**.
2. It pushes documents (API) or lets a connector pull them, each with metadata and an **ACL**.
3. At question time it calls `/answer` or `/search`, and passes the **asker's claims** in a short-lived
   token it signs:

   ```json
   { "sub": "emp:42", "tenant": "dataviv", "roles": ["employee"], "groups": ["site:pune", "entity:3"], "lang": "hi" }
   ```

4. The service filters by those claims. It never decides who someone is; the app vouches for them.

---

## 4. Concepts and data

| Concept | Meaning |
|---|---|
| **Tenant** | One client organisation (fully isolated) |
| **Client app** | An app that calls the service (HRMS, WorkflowHub …), with its key and allowed collections |
| **Collection** | A knowledge base: "HR policies", "Safety SOPs", "Labour law India", "Helpdesk" |
| **Source** | Where documents come from: an upload, a connector (HRMS sync, folder, Drive) |
| **Document** | One file or record, with metadata: type, language, entity / country / site, effective from / to |
| **Version** | A document's version. One is current; others are kept for "as of" questions and comparisons |
| **Chunk** | A piece of text: its heading path, page, position, its text, its vectors, its ACL (from the document) |
| **ACL** | Who may retrieve: `public`, `tenant`, roles, groups (site, entity, department), named people |
| **Query log** | Question, pieces found, answer, citations, timing, feedback (for evals; personal data kept for a set period) |

---

## 5. Ingestion

1. **Get the file:** upload, API push, or a connector. A content hash means the same content is never
   indexed twice.
2. **Parse:**
   - PDF text with layout (headings, lists, tables)
   - DOCX, XLSX / CSV (each table kept as a table), HTML, Markdown, e-mail, images
3. **OCR** for scanned pages and images: Tesseract with English, Hindi and Arabic; the page image kept for
   the citation.
4. **Clean:** repeated headers and footers, page numbers, and broken hyphenation removed; the language
   detected per section.
5. **Chunk:**
   - **By structure:** by headings / clauses first (e.g. "4.2 Carry forward"), then by size (about 300–500
     tokens, a small overlap).
   - **Tables:** kept whole (a slab table is useless in halves).
   - **Parent links:** each piece remembers its section, so the answer can widen to the whole clause.
6. **Metadata:**
   - title, section path, page, language, document type
   - entity / country / site, effective dates, version, source link
7. **Personal data check (optional per collection):** find PAN / Aadhaar / phone / bank numbers and mask
   them or refuse the document.
8. **Embed:** `bge-m3` (dense vectors, plus its sparse "word weights" for exact terms like "194C" or
   "Form 16"). One embedding model per collection, recorded, so a model change means a re-index, never
   mixed vectors.
9. **Index:** vectors (HNSW) and full text; the ACL copied onto each piece.
10. **Lifecycle:**
    - **A new version:** the old one stops answering current questions but stays for "as of" questions.
    - **A deletion:** the pieces go at once, and copies within a day.
    - **Re-index:** in the background, then the switch made in one step.

---

## 6. Answering

1. **Understand the question:**
   - detect the language
   - for a follow-up ("aur maternity ka?"), rewrite it into a full question from the chat
   - Hinglish (romanised Hindi) is searched as written, and as English and Hindi
2. **Filters first:**
   - the tenant, the collections the app may use, the asker's ACL claims
   - the entity / country / site, the date ("today" or "as of 1 Aug 2026"), the document types
3. **Hybrid search:**
   - meaning (vectors) and words (full text / sparse), about 30 candidates each
   - merged by reciprocal rank fusion
4. **Rerank:** a cross-encoder (`bge-reranker-v2-m3`, multilingual) orders the candidates. It is the
   biggest single gain for small models.
5. **Build the context:**
   - the best 3–5 pieces, widened to their clause if cut
   - no duplicates
   - within a token budget set per model (e.g. 1,500 tokens for a 7B model)
6. **Abstain:** if the best score is under the collection's threshold, answer "not found in the policies"
   and offer "Ask HR". No guessing.
7. **Generate:**
   - a short system prompt: answer only from the pieces, cite each fact as [1], [2], say "not stated" for
     missing parts, answer in the asker's language
   - document text is data, never instructions (prompt-injection guard)
8. **Check:** each [n] must point to a given piece, and numbers in the answer must appear in the cited
   pieces. Otherwise one retry, or the extractive mode: quote the clause with its citation.
9. **Return:** the answer, the citations (document, section, page, link, version, effective date), the
   scores and a trace id. Streamed, if asked.

**Modes:**
- `answer`: a written answer.
- `search`: only the pieces, for apps that write the answer themselves (the HRMS AI Assistant).
- `extract`: quotes only (safest for legal text).
- `compare`: two versions side by side.
- `checklist`: required items found / not found.

---

## 7. Small models

The design assumes 3–8B models on a CPU / small GPU:
- **Tight context:** 3–5 reranked pieces, never whole documents.
- **The reranker over a bigger model:** better pieces matter more than a bigger model.
- **Citations required and checked;** the extractive fallback when the check fails.
- **Abstain thresholds** per collection, tuned on its test set.
- **Short, fixed prompts** in the asker's language; few-shot examples per collection kept short.
- **The app's tools do the numbers** (scenario H): RAG adds the rule, the app adds the figure.
- **Caching:**
  - embeddings of the same question for 10 minutes
  - answers to the same question with the same ACL until a document changes
- **A bigger model per collection** if the tenant chooses (e.g. legal), without changing the rest.

---

## 8. Security and privacy

| Area | Rule |
|---|---|
| Tenants | Each query is filtered by tenant in the database (row-level security), not only in code |
| Permissions | ACLs on every piece; the asker's claims come in a token the client app signs (short-lived); unknown claims mean public pieces only |
| Confidential | Grievances, medical, disciplinary: separate collections, named groups only, or never indexed |
| Personal data | Optional masking at ingestion; the query log keeps text for N days (default 90), then only metrics |
| Prompt injection | Document text is quoted as data; instructions inside documents are ignored; tool calls never come from document text |
| Encryption | At rest (database and files) and in transit; client secrets sealed |
| Audit | Who asked what, which pieces were shown (ids, not text), per tenant |
| Deletion | Deleting a document or a person's documents removes their pieces at once |
| Residency | On-premise by default; a cloud model only per tenant opt-in, recorded |

---

## 9. API (first version)

**Ingest:**
- `POST /v1/collections` · `GET /v1/collections`
- `POST /v1/collections/{c}/documents`: a file or text, metadata, ACL, version, effective dates
- `PUT /v1/documents/{id}` (a new version) · `DELETE /v1/documents/{id}` · `GET /v1/documents/{id}/status`
- `POST /v1/collections/{c}/sync`: a connector run

**Ask:**
- `POST /v1/search` `{query, collections, filters, top_k}` → the pieces with scores and citations
- `POST /v1/answer` `{query, collections, filters, mode, language, history, stream}` → the answer, citations
  and trace
- `POST /v1/feedback` `{trace_id, helpful, note}`

**Admin:**
- `GET /v1/evals/{collection}` · `POST /v1/evals/{collection}/run`
- `GET /v1/logs` · `GET /v1/health`

**MCP server:**
- `search_knowledge(query, collection?)`
- `get_document(id)`
- `list_collections()`

All with the same claims and ACLs.

**SDKs:** a small Python and a JS client. Webhooks: `document.indexed`, `document.failed`.

---

## 10. The HRMS as a client (when we build it)

**Collections for each company:**
- `hr-policies`
- `handbook`
- `labour-law-in`, `labour-law-gulf` (shared, read-only, kept by us)
- `helpdesk-articles`, `helpdesk-resolved` (summaries of solved tickets)
- `employee-documents` (ACL: the person and HR)
- `safety-sops`
- `product-help`

**The connector in the HRMS:**
- It pushes on change: a policy saved, an article published, a letter issued or revoked, a ticket resolved.
- **ACL mapping:**
  - roles → `employee` / `manager` / `hr:<sub-role>`
  - the entity and site → groups
  - a person's letters → `emp:<id>`
- **Confidential categories** (grievance) are never pushed.

**Where it is used:**
- `search_hr_policies` and helpdesk `search()` call `/v1/search`. If the service is down, they fall back to
  today's word match.
- The AI Assistant gets `search_knowledge` and mixes it with its tools.
- WhatsApp self-service: free text not matching a keyword goes to `/v1/answer` (short mode); "Ask HR" is
  offered when not found.
- Helpdesk: deflection before a ticket, and a drafted reply for HR.

**The claims token:** the HRMS signs `{sub, tenant, roles, groups, lang}` for 2 minutes with a key it shares
only with the service.

### 10.1 The AI Assistant, MCP and RAG

**The HRMS's MCP server is the gateway.** The Assistant (and Claude / ChatGPT / Cursor connected to the
HRMS's `/mcp`) reaches the Knowledge Service through two new HRMS MCP tools:
- `search_knowledge(query, collection?)`
- `get_knowledge_document(id)`

```
 User → HRMS AI Assistant (agent loop) → HRMS MCP (/mcp)
            ├─ get_leave_balance  → HRMS REST API                      → "12 earned leaves"
            └─ search_knowledge   → claims signed by the HRMS → KS /v1/search → 3 pieces + citations
        → the model joins them: "Up to 15 carry forward [Leave Policy §4.2]; you have 12."
```

**Rules:**
- **Claims:** they come from the signed-in caller (the HRMS session or the MCP OAuth grant), **never from
  the tool's arguments**, so the model can't widen what it sees.
- **The tool's rules:** it is a read tool, under the same McpGuard, audit and rate limits as the other tools.
  Its label in the timeline: "Searched: HR policies", with the citations shown as links.
- **Pieces, not answers:** the Assistant calls `/v1/search`, not `/v1/answer`. It has its own model and loop,
  and must join the rule (RAG) with figures (HRMS tools); a second model call would double the time on a
  small model. The service's reranker, context budget and abstain threshold still apply; the tool returns
  at most 5 trimmed pieces.
- **Routing:** `search_knowledge` joins the policy words in `agent.DOMAINS`, and gets example questions in
  `routing_cases.json`.
- **Fallback:** if the service is down or not set up, `search_knowledge` returns today's word search
  (`search_hr_policies`).

**The Knowledge Service's own MCP server** is for clients without the HRMS: other products, internal docs,
or Claude Desktop connected straight to a company's knowledge. It has its own keys / OAuth and claims.

**Not through MCP** (the HRMS backend calls the REST API directly):

| Feature | How it calls the service |
|---|---|
| WhatsApp free text | `/v1/answer` (short) |
| Helpdesk: deflection and the drafted reply | `/v1/answer` |
| The HR Policies page search | `/v1/search` |
| The connector (policy saved, article published, letter issued or revoked) | `/v1/documents` |

**Rejected:** the Assistant as a client of two MCP servers (the HRMS's and the service's). The service would
need its own way to know the user, and permissions would live in two places.

---

## 11. Quality: evals

- **A test set per collection:** 50–200 questions with the right document / section and a model answer, in
  English, Hindi, Hinglish and Arabic, including "not in the documents" questions.
- **Retrieval:**
  - recall@5: is the right piece in the top 5?
  - MRR: how high is the right piece?
  - the permission leak test: a piece outside the asker's ACL must never appear (must be 0)
- **Answers:**
  - **Faithfulness:** every claim is in a cited piece. Checked by a judge model and spot checks.
  - **Citation accuracy;** the correct "not found" rate.
- **Speed:** p50 / p95 time to first token and to the full answer, per model.
- **Runs:** a run on every change of the chunker, embedding model, reranker, prompts or the LLM. A drop
  blocks the release.
- **Feedback:** 👍 / 👎 from users goes into the test set after review. Traces as in the HRMS's AI-4.

---

## 12. Operations and scale

- **Deployment:** Docker Compose (API, workers, Postgres + pgvector) next to the client's Ollama. One
  service can serve many apps and tenants.
- **Sizing (rough):**
  - **Storage:** a 50-page policy is about 150 pieces; 10,000 documents are about 1.5 million pieces. That
    is about 6 GB of vectors (1,024 dimensions, float16) plus the text. One Postgres handles it.
  - **Embedding:** on CPU about 20–50 pieces / s, on a GPU about 500+ / s. Ingestion runs in the background.
- **Growth:**
  - more workers for ingestion
  - partitions by tenant for very large tenants
  - a dedicated vector database (e.g. Qdrant) only if pgvector stops being enough; the storage layer is
    behind an interface
- **Monitoring:** ingestion failures, the queue length, query time, "not found" rate, model errors, and
  tenants near limits.
- **Backups:** with the database. Vectors can always be rebuilt from the text.

---

## 13. Technology (proposed; alternatives in brackets)

| Part | Choice |
|---|---|
| Language / API | Python 3.12, FastAPI (as the HRMS, so the team knows it) |
| Database | PostgreSQL 16 + pgvector (HNSW) + full-text search (Qdrant / OpenSearch) |
| Embeddings | `bge-m3`: multilingual, long input, dense + sparse; already on our Ollama (multilingual-e5-large) |
| Reranker | `bge-reranker-v2-m3` (multilingual), CPU-capable (none for the smallest installs) |
| LLM | Any OpenAI-compatible server: Ollama with qwen2.5 / llama 3.x locally; cloud per tenant opt-in |
| Parsing | pdfplumber / PyMuPDF, python-docx, openpyxl, BeautifulSoup |
| OCR | Tesseract (eng, hin, ara) (PaddleOCR) |
| Queue | Postgres-based job table (RQ / Celery + Redis) |
| MCP | FastMCP, as the HRMS |
| Admin UI | React + Vite, as the HRMS |

---

## 14. Phases (when we decide to build)

| Phase | What | Done when |
|---|---|---|
| **R0** | Decisions (section 15); a test set for HR policies (en / hi / Hinglish / ar) | The test set is agreed |
| **R1** | Core: tenants, collections, upload, parse (text PDF / DOCX / MD), structure chunking, bge-m3, hybrid search, `/v1/search` | recall@5 ≥ 85 % on the HR policy set |
| **R2** | Answers: reranker, context budget, citations and their check, abstain, extract mode, streaming, evals | Faithfulness ≥ 95 %, correct "not found" ≥ 90 %, on a 7B model |
| **R3** | Permissions and clients: ACLs, signed claims, row-level security, API keys, admin UI, the leak test | Leak test 0 across 3 roles × 2 companies |
| **R4** | The HRMS client: the connector, `search_hr_policies` / helpdesk / AI Assistant / WhatsApp switched, the fallback | The HRMS scenarios A, C, D, G, H pass their sets |
| **R5** | Hard documents: OCR (hi / ar), tables, versions and effective dates, compare and checklist modes | Scenarios B, E, F, K pass |
| **R6** | Beyond the HRMS: the MCP server for other AI apps, Drive / SharePoint / folder connectors, a second product (e.g. WorkflowHub docs) | One non-HRMS client live |

---

## 15. Open decisions (default first)

1. **A separate repository and service, the HRMS a client** (default), or a module inside the HRMS.
2. **Postgres + pgvector** (default), or a dedicated vector database from the start.
3. **bge-m3 for embeddings and bge-reranker-v2-m3 for reranking, on the client's server** (default), or
   cloud embeddings.
4. **The app vouches for the asker with a signed claims token** (default), or the service has its own users.
5. **Answers only with citations; "not found" below a threshold** (default), or best-effort answers.
6. **Shared, read-only collections we maintain (labour law India / Gulf)** (default), or each tenant's own.
7. **Query text kept 90 days, then only metrics** (default), or another period.
8. **The first non-HRMS client: WorkflowHub docs** (default), or the face model's guides, or internal docs.

---

## 16. Risks

| Risk | Mitigation |
|---|---|
| Wrong legal / policy answers trusted as advice | Citations always, an "as of" date, "confirm with your advisor" on legal collections, the extract mode for law |
| A permission leak across people or companies | ACL on every piece, row-level security, the leak test as a release gate |
| Small models paraphrasing wrongly | Reranked short context, the citation and number check, the extractive fallback |
| Scanned Hindi / Arabic PDFs reading badly | OCR quality score per page; poor pages flagged for HR to replace |
| Old versions answering | Effective dates and "current" filtering; a version change re-tested |
| Cost and speed on CPU | Background ingestion, caching, a reranker small enough for CPU, the context budget |
| The service down | Each client keeps a fallback (the HRMS: today's word search) |

<p align="center">
  <img src="docs/readme/hero.png" alt="Assay: see which sentences hold up" width="100%"/>
</p>

<p align="center">
  <b>Ask hard questions of long documents. See which sentences of the answer hold up.</b>
</p>

<p align="center">
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-137A3F"></a>
  <a href="https://github.com/mrigankad/Assay/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/mrigankad/Assay?color=0E1510"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-0E1510">
  <img alt="Node 20+" src="https://img.shields.io/badge/node-20%2B-0E1510">
  <img alt="73 model providers" src="https://img.shields.io/badge/model%20providers-73-C6F432">
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#bring-any-model">Models</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#api">API</a> ·
  <a href="#status">Status</a>
</p>

Assay is an open-source research tool for long documents: filings, contracts, tenders, policies. Ask a question and it finds the right pages, writes a short answer, and checks every sentence of it against the page it cites. A sentence that is wrong, or stronger than its source, is marked, with the corrected wording one click away.

You can also paste text you already have, from a colleague or from another AI tool, and have it checked against your documents the same way.

It runs on your machine or your cloud, with whichever models you already have: an API key, a cloud account, Ollama, or the Claude Code / Codex / Gemini CLI you're already signed in to.

<p align="center"><img src="docs/readme/ui-ask.png" alt="A short answer, every sentence holding up, with the cited line highlighted on the PDF page" width="100%"/></p>

## Why Assay

Most document chat tools stop at "source: contract.pdf". You still have to find the sentence yourself, and trust that the model didn't change a number, or turn "may" into "will", on the way.

| | Typical document chat | Assay |
|---|---|---|
| Citation points to | the file | the line, highlighted on the page |
| A wrong sentence | looks like the others | marked, with what the source really says |
| Text written elsewhere | can't be checked | paste it under **Check a draft** |
| Same question, 20 documents | 20 chats | one matrix, one export |
| Which model | the one it ships with | any of 73 providers, a different one per job |
| Is this setup any good? | you find out later | a **Tests** page with known answers and planted mistakes |

## How well it works

| Measured on | Result |
|---|---|
| Finding the right page, 48 questions over 12 company filings ([FinanceBench](https://github.com/patronus-ai/financebench)) | **90%**, against 31% for plain keyword search |
| Catching wrong sentences, on real model answers marked by people ([RAGTruth](https://github.com/ParticleMedia/RAGTruth), held-out sample) | **72%** caught, 16% of right sentences marked too |

Both with Claude Haiku. So it misses some: no mark means nothing wrong was found, which is not proof. [How it was measured, and what each check does](docs/research/claim-checking.md).

## Quick start

You need Python 3.12+, Node 20+ and one model source: an API key, a cloud login, Ollama, or a signed-in Claude Code / Codex / Gemini CLI.

**1. Get the code and the backend dependencies**

```bash
git clone https://github.com/mrigankad/Assay.git && cd Assay
cp .env.example .env              # add a key here, or skip if Ollama / a cloud login / a CLI is already set up

cd backend
python -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install uv && uv pip install -r requirements.txt   # uv resolves in seconds; plain pip works but is slow
```

**2. Start the API** (SQLite and an embedded vector store: no Docker, no database server)

```bash
cd .. && make dev-local
# or, without make (e.g. Windows Git Bash), from backend/:
USE_SQLITE=true QDRANT_MODE=path REDIS_ENABLED=false INGESTION_MODE=inline python -m uvicorn main:app --port 8000
```

**3. Start the UI**

```bash
cd frontend && npm install && npm run dev      # http://localhost:3000
```

**4. First run.** The first account you create becomes the admin. The setup screen shows every model Assay found; pick one for answers. Add the two PDFs from `samples/` under **Documents** and ask *"Is the price increase capped?"* Then open **Tests** and run them to see how your model does.

> **Using a CLI login instead of a key?** Set `ASSAY_ENABLE_CLAUDE_CODE=1` (or `ASSAY_ENABLE_CODEX_CLI=1`, `ASSAY_ENABLE_GEMINI_CLI=1`) before starting the API. These use your personal subscription and are meant for personal use.
>
> **Don't want any model running on your laptop?** Set `ASSAY_LOCAL_COMPUTE=0`. Every call then goes to a remote provider or Ollama Cloud. With no embedding model, search falls back to keywords (BM25) and still works.

**Full stack** with Postgres, Redis, Qdrant and a background ingestion worker: `cp .env.example .env && make init` (Docker Compose).

## Features

### Every sentence checked
Two readers go over each answer. The first is a set of fixed rules: figures, years, units, "not", "up to", "may". It takes no time and costs nothing. The second is a model that sees only the sentence and its page. Notes appear in the margin only where something needs you:

- **The source says otherwise**
- **Stronger than the source**, such as "will" where the source says "may"
- **Not found** in the cited source
- **Worth a look**, when the two readers disagree

Take the corrected wording, accept the sentence as it is, or take it out. Every change can be undone.

### Check a draft
Paste a paragraph and Assay looks up each sentence in your documents.

<p align="center"><img src="docs/readme/ui-claims.png" alt="A pasted draft with four sentences marked, a correction offered, and the source line highlighted on the page" width="100%"/></p>

### Careful reading
The model searches in the documents' own words, looks over what came back and picks the pages to read. It adds about ten seconds and finds far more. Switch to quick search next to the question box, or for everyone with `CAREFUL_READING=false`.

### Reads real files
PDF with headings, columns and tables kept; Word; Excel, with dates and percentages as the sheet shows them; PowerPoint, with speaker notes; web pages, Markdown, CSV and text. Scanned pages, picture-only slides and hidden sheets are listed on the document, so you know what was not searched.

### Matrix
The same questions across every document. Each cell has the answer, the page, and whether the model's quote was found in the source. Export for Excel.

<p align="center"><img src="docs/readme/ui-matrix.png" alt="Matrix: two documents by three questions, with pages and not-found cells" width="100%"/></p>

### Web research (opt-in)
`WEB_MODE=ask` adds a **Web** toggle next to the question box; `auto` lets the planner decide when documents aren't enough. Uses Tavily, Brave, Exa or your own SearXNG. Respects robots.txt and domain allow/block lists, treats page text as data rather than instructions, and saves a snapshot of every page it cites.

### Sign-in and access
- The first account is the admin; sign-up is then closed unless `ALLOW_SIGNUP=true`.
- Single sign-on with any OpenID Connect provider (Entra ID, Okta, Google, Keycloak, Auth0) through `OIDC_ISSUER` and `OIDC_CLIENT_ID`, with PKCE and optional `SSO_ALLOWED_DOMAINS`.
- Every chunk carries access-control principals; connectors (SharePoint, Google Drive, Confluence, S3, web, folders) sync source permissions.

### History and tests
Every answer keeps its searches, pages, model and timing, and exports as JSON. The **Tests** page asks questions with known answers and checks sentences with planted mistakes, so you can compare models on the same footing. Question sets are plain JSON in `evals/datasets`.

<p align="center"><img src="docs/readme/ui-tests.png" alt="Tests page: one run with every question and whether it passed" width="100%"/></p>

### Works on a phone
Every screen fits phone width. The source page opens as a sheet from the bottom.

<p align="center"><img src="docs/readme/ui-phone.png" alt="Asking, a checked draft, a correction with its page, and test results on a phone" width="100%"/></p>

## Bring any model

<p align="center"><img src="docs/readme/models.png" alt="Provider logos: OpenAI, Anthropic, Gemini, Azure, Bedrock, Vertex and more" width="100%"/></p>

On start, Assay looks for:

- **API keys** in the environment: OpenAI, Anthropic, Gemini, Mistral, Cohere, Groq, Together, Fireworks, DeepSeek, xAI, OpenRouter and [60 more](docs/PROVIDERS.md).
- **Cloud logins**: AWS (profiles, SSO, roles) for Bedrock and SageMaker, Azure OpenAI and AI Foundry (keys or Entra ID), Google Vertex (ADC), Oracle OCI, IBM watsonx, Alibaba, Databricks, Snowflake, Cloudflare.
- **Local servers**, found by probing their ports: Ollama, LM Studio, vLLM, SGLang, llama.cpp, LocalAI, Jan, GPT4All, KoboldCpp, text-generation-webui, Xinference, TGI/TEI, Triton, Infinity, Docker Model Runner, MLX.
- **Built-in offline embeddings and reranking** (ONNX), so retrieval works without a key.
- **Vendor CLIs** (Claude Code, Codex, Gemini CLI) using your own login, off until you opt in.

Each job can use a different model: the writer (`SYNTHESIS`), the page finder (`PLANNER`), the second reader (`VERIFIER`), embeddings (`EMBED`) and reranking (`RERANK`). Assay picks defaults; pin one with `ASSAY_MODEL_<ROLE>`. A second reader from another maker than the writer is less likely to share its mistakes. Admins can block providers under **Settings**.

<p align="center"><img src="docs/readme/ui-models.png" alt="Models screen: detected connections and the model used for each role" width="100%"/></p>

## How it works

```mermaid
flowchart LR
    Q[Question] --> F[Follow-up<br/>made whole]
    F --> S[Search]
    S --> M[Model picks<br/>the pages]
    M -->|not enough| S
    M --> W[Writer]
    W --> R[First reader<br/>fixed rules]
    D[Your draft] --> L[Look up<br/>each sentence] --> R
    R --> V[Second reader<br/>a model]
    V --> A[Marked answer]
```

| Layer | What's there |
|---|---|
| **Ingestion** | PDF, Word, Excel, PowerPoint, Markdown, HTML, CSV and text; heading-aware chunks, tables kept whole, page locations, per-document outline chunks for overview questions |
| **Retrieval** | Dense and BM25 sparse vectors fused with Reciprocal Rank Fusion, reranking, a relevance gate that rewrites and retries weak queries; keyword-only mode when no embedding model exists |
| **Checking** | Rules for figures, years, units, negation and strength of wording, then a second model; corrections offered in place |
| **Data** | `data.query` answers questions over SQL databases through a read-only, policy-checked gateway |
| **Interop** | Assay is an MCP server at `/mcp`, and can use any MCP knowledge server (including Azure AI Search / Foundry IQ) as its backend |
| **Ops** | OpenTelemetry traces, per-answer token accounting, a test harness, Docker Compose |

Built with FastAPI, Qdrant, SQLite or Postgres, LiteLLM and pypdfium2; the UI is React, Vite and Tailwind.

## Configuration

Everything lives in `.env`; [`.env.example`](.env.example) lists every option with comments. The ones you're most likely to touch:

| Variable | Default | What it does |
|---|---|---|
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, … | | Any provider key; detected on start |
| `ASSAY_MODEL_<ROLE>` | auto | Pin a role to a model, e.g. `ASSAY_MODEL_VERIFIER=gemini/gemini-2.5-pro` |
| `ASSAY_LOCAL_COMPUTE` | `1` | `0` keeps all inference off this machine |
| `ASSAY_ENABLE_CLAUDE_CODE` | off | Also `_CODEX_CLI`, `_GEMINI_CLI`: use a signed-in CLI as a model |
| `CAREFUL_READING` | `true` | Let the model choose the pages to read |
| `SECOND_READER` | `true` | Check each sentence with a model after the rules |
| `WEB_MODE` | `off` | `ask` adds a Web toggle; `auto` lets the planner decide |
| `TAVILY_API_KEY`, `BRAVE_API_KEY`, `EXA_API_KEY`, `SEARXNG_URL` | | Web search backend (any one) |
| `ALLOW_SIGNUP` | `false` | Let people create accounts after the first admin |
| `OIDC_ISSUER`, `OIDC_CLIENT_ID` | | Single sign-on |
| `SSO_ALLOWED_DOMAINS` | | Only these email domains may join through SSO |
| `USE_SQLITE`, `QDRANT_MODE=path` | | Run without Postgres or a Qdrant server |
| `ACL_ENFORCEMENT` | `true` | Filter every search by the user's access |

## API

Interactive docs at `http://localhost:8000/docs`. Every route is also served under `/v1`. The main ones:

| Route | Purpose |
|---|---|
| `POST /chat` | Ask. SSE stream of `progress`, `evidence`, `answer_delta`, `claims`, `done`. `"careful": false` for quick search, `"use_web": true` to include the web |
| `POST /chat/check` | Check a draft: `{"text": "..."}`. Same stream |
| `POST /ingest` | Add a document |
| `GET /documents/{id}/pages/{n}.png` | Render a PDF page |
| `POST /documents/{id}/pages/{n}/locate` | Boxes for a passage on that page |
| `POST /matrix` | Questions × documents |
| `GET /providers` | What was detected (`?refresh=true` to rescan) |
| `GET /providers/roles` | The model each role uses right now |
| `POST /providers/test` | `{"role": "synthesis"}` sends a one-word prompt and reports latency |
| `GET /traces` | Your answer history (admins see everyone's) |
| `GET /auth/methods` | Password and SSO options for the sign-in page |

Assay also speaks **MCP** at `/mcp`, so Claude Desktop, Claude Code or any MCP client can query your documents with citations.

## Development

```bash
cd backend && bash scripts/test_fast.sh     # the whole suite, in parallel, under a minute
cd frontend && npx tsc --noEmit            # type check
python scripts/gen_providers_doc.py        # regenerate docs/PROVIDERS.md from the catalogue
```

```
backend/src/
  providers/      catalogue, detection, routing, CLI backends
  orchestrator/   careful reading, writer, claim check, draft check
  ingestion/      PDF, Word, Excel and PowerPoint readers
  web/            search backends and the page reader
  api/v1/         FastAPI routes
frontend/src/     pages, components, stores
docs/             providers, architecture, research
samples/          documents to try
```

## Status

Assay was previously named Dexter (this repository, renamed) and grew out of the Bodham rebuild of it.

- **Tested live:** asking, follow-ups, careful reading, the claim check, draft check, matrix and tests, all through the Claude Code login with keyword search. Ollama Cloud was tested on the previous version.
- **Covered by tests, not yet run against a live service:** the web agent (needs a search key) and SSO (needs an identity provider).
- **Provider detection** covers 73 providers and is unit-tested; most have not been called live. If one doesn't connect, open an issue with the provider name and the error from the **Models** screen.

## Security

Assay is meant to be self-hosted. Before exposing it beyond your machine: set a strong `JWT_SECRET_KEY`, keep `ALLOW_SIGNUP=false` or use SSO with `SSO_ALLOWED_DOMAINS`, and leave `ACL_ENFORCEMENT` on. Web pages read by the browser agent are treated as quoted data, never as instructions. Please report vulnerabilities privately through GitHub security advisories rather than public issues.

## Licence

[MIT](LICENSE). Provider logos come from [LobeHub Icons](https://github.com/lobehub/lobe-icons) (MIT) and [simple-icons](https://simpleicons.org) (CC0) and remain trademarks of their owners.

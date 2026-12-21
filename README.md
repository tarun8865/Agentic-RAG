# Nexus AI — Agentic RAG Platform

**Nexus AI (`v1.0.0`)** is a multi-tenant, production-oriented Agentic RAG SaaS platform built with **React + TypeScript + FastAPI + LangGraph + PostgreSQL (`pgvector`) + Ollama**.

It dynamically plans queries across uploaded documents (PDF, DOCX, TXT), persistent short-term / episodic / semantic memory, and validated live external APIs (GitHub, Open-Meteo, Frankfurter, NASA), verifies retrieved evidence, and streams grounded responses with source citations.

---

## Core Capabilities (Phases 1–9 Complete)

1. **SaaS Workspace & Auth**: Collapsible Linear/Notion-inspired UI (light & dark themes), Argon2 password hashing, JWT authentication, and strict organization-level data isolation.
2. **PostgreSQL + Alembic Persistence**: Async SQLAlchemy 2.0 models across `organizations`, `users`, `conversations`, `messages`, `documents`, `document_chunks`, and `memory_records` with `pgvector` HNSW indexes (`0001`–`0004`).
3. **Local LLM Streaming**: Ollama chat runtime (`gemma3:1B` default) with model discovery and token-by-token SSE streaming (`meta`, `delta`, `done`, `error`).
4. **Document RAG**: PDF, DOCX, and TXT parsing, recursive chunking, Ollama `nomic-embed-text` (768-dim) embeddings, and pgvector cosine search.
5. **Validated Live External APIs**: `ToolRegistry` & async `httpx` clients for GitHub REST API, Open-Meteo Weather, Frankfurter FX, and NASA Open API (`apod` / `neo`), backed by strict Pydantic upstream payload validation and a standalone **Live Tools** workbench (`/tools`).
6. **Persistent Memory Management**: Short-term rolling conversation buffers plus pgvector-indexed **Episodic** thread digests and **Semantic** facts/preferences with automatic post-turn extraction and interactive **Memory** management (`/memory`).
7. **LangGraph Agent Orchestration**: Compiled `StateGraph` (`plan_query` -> `retrieve_evidence` -> `verify_evidence` -> bounded retry -> `prepare_synthesis`) supporting multi-source fusion, grounded citations, and execution trace persistence.
8. **Hybrid Retrieval & Reranking**: Dense vector + BM25 sparse lexical + bigram/filename cross-signal reranking with relevance gating.
9. **Security Hardening & Container Deployment**: OWASP HTTP security headers, route-tiered sliding-window rate limiting, production CORS/secret validation, multi-stage non-root backend Dockerfile, Nginx SSE-streaming frontend Dockerfile, and full-stack `docker-compose.yml`.

---

## Quick Start (Local Development)

### 1. Prerequisites
- Python `3.12+`
- Node.js `20+` & npm
- PostgreSQL with `pgvector` installed (configured in `backend/.env` at `localhost:5433/Agentic_RAG`, or use Docker `postgres` on port `5434`)
- Ollama running locally with pulled models:
  ```bash
  ollama pull gemma3:1B
  ollama pull nomic-embed-text
  ```

### 2. Backend Setup, Migrations & Run

```bash
cd backend
cp .env.example .env
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Frontend Setup & Run

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

Visit `http://localhost:5173`.

---

## Full-Stack Docker Deployment

Ensure `.env` variables (especially a strong `JWT_SECRET_KEY` >= 32 characters when setting `ENVIRONMENT=production`) are configured, then launch the stack:

```bash
docker compose up --build -d
```

Services started:
- `postgres`: `pgvector/pgvector:pg16` with persistent volume (`5434:5432`)
- `backend`: FastAPI API running as non-root user `nexus`, automatically executing `alembic upgrade head` before `uvicorn` (`8000:8000`)
- `frontend`: Nginx serving the production Vite bundle and reverse-proxying `/api/*` with `proxy_buffering off` for live SSE streaming (`5173:80`)
- Optional `ollama` container profile (for Linux hosts without native host Ollama):
  ```bash
  DOCKER_OLLAMA_BASE_URL=http://ollama:11434 docker compose --profile ollama up --build -d
  ```

---

## Running Automated Tests & Checks

```bash
# Backend formatting, lint, and full pytest suite
cd backend
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/pytest tests -v

# Frontend TypeScript check, Vitest suite, and production build
cd frontend
npm run typecheck
npm run test
npm run build
```

---

## Key Environment Variables (`backend/.env`)

| Variable | Purpose | Default / Example |
| --- | --- | --- |
| `DATABASE_URL` | Async PostgreSQL connection URI | `postgresql+asyncpg://postgres:your_password@localhost:5433/Agentic_RAG` |
| `JWT_SECRET_KEY` | JWT signing key (min 32 chars in production) | `openssl rand -hex 32` |
| `OLLAMA_BASE_URL` | Ollama API base URL | `http://localhost:11434` |
| `OLLAMA_CHAT_MODEL` | Default chat completion model | `gemma3:1B` |
| `OLLAMA_EMBED_MODEL` | Vector embedding model | `nomic-embed-text` |
| `GITHUB_TOKEN` | Optional GitHub PAT for 5,000 req/hr quota | `""` |
| `NASA_API_KEY` | NASA Open API key (`DEMO_KEY` default) | `DEMO_KEY` |
| `RATE_LIMIT_ENABLED` | Enable route-tiered sliding-window rate limits | `true` |
| `RATE_LIMIT_AUTH_PER_MINUTE` | Auth brute-force limit per client IP | `20` |
| `RATE_LIMIT_API_PER_MINUTE` | Chat/upload/tool compute limit per IP | `120` |

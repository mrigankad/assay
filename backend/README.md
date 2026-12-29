# Backend

FastAPI service for the Assay Retrieval Engine. See [`../docs/ARCHITECTURE_V3.md`](../docs/ARCHITECTURE_V3.md) for the design.

```
main.py                 application entry point
src/contracts/          shared Pydantic contracts
src/core/               config, logging, security, dependencies
src/infrastructure/     database, vector_store (Qdrant hybrid), cache
src/services/llm/       chat, embedding and reranker clients
src/ingestion/          parsers, chunker, pipeline, worker
src/retrieval/          hybrid retriever, fusion, context builder
src/knowledge/          knowledge adapters (local, foundry_iq, mock) + registry
src/orchestrator/       follow-ups, router, planner, careful reading, writer, claim check, draft check
src/evaluation/         eval harness
src/api/v1/             routes
tests/                  pytest suite (unit, integration)
scripts/                run_eval.py, test_fast.sh (the whole suite in parallel)
```

## Run

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt            # + requirements-optional.txt for Docling, local reranker, MinIO, Neo4j
USE_SQLITE=true QDRANT_MODE=path REDIS_ENABLED=false INGESTION_MODE=inline uvicorn main:app --reload
python -m src.ingestion.worker             # queue worker (needs Redis, INGESTION_MODE=queue)
python -m pytest -q                        # tests
python scripts/run_eval.py --dataset ../evals/datasets/sample.json
```

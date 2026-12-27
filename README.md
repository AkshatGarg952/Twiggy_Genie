# Twiggy Genie

AI-assisted food ordering demo with a FastAPI commerce backend, an authenticated Streamable HTTP MCP endpoint, and a Next.js chat/cart UI.

## Status

This repository is a local implementation scaffold based on the supplied implementation plan. The plan references `twiggy_genie_v1.zip`, but that dataset was not present in the workspace. `backend/app/data/sample_catalog.json` is clearly marked demo data; evaluation results below are intentionally blank until the real dataset and cases are supplied. Deployment URLs and credentials also need to be configured.

## Local setup

1. Copy `backend/.env.example` to `backend/.env` and set a strong `JWT_SECRET`.
2. Install backend dependencies: `python -m pip install -r backend/requirements.txt`.
3. Run the API: `cd backend && uvicorn app.main:app --reload`.
4. Install frontend dependencies and run: `cd frontend && npm install && npm run dev`.
5. Open `http://localhost:3000`. API docs are at `http://localhost:8000/docs`.

SQLite is the default local database. Tables are created on startup for the local baseline. For PostgreSQL, run `cd backend && alembic upgrade head` before starting the service and set `SEED_DEMO_CATALOG=false`; then load the real catalog with `python ../scripts/ingest_catalog.py <catalog.json-or-zip>` from `backend/` after adapting the importer to the archive's actual schema.

## Authentication and MCP

Create a token with `POST /api/eval/token` using JSON such as `{"diet":"veg","allergens":[],"city":"Bengaluru","budget":700}`. The response is `{"token":"..."}`. Use that token as `Authorization: Bearer <token>` for `/mcp` and protected API routes. MCP uses the official Python SDK Streamable HTTP transport and exposes `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order`.

For MCP Inspector, connect to `http://localhost:8000/mcp` and configure the bearer token in the Authorization header. Never put real tokens in source control.

## Features

- Signup/login, profiles, evaluation tokens and user-scoped data.
- Restaurant/menu search, an active single-restaurant cart, dietary/allergen and budget checks.
- Expiring cart-bound order preview, explicit placement, high-value acknowledgement, cancellation, and persisted lifecycle timestamps.
- MCP tools call the same commerce policy as REST routes.
- Chat UI with cart view and backend tools. Agent model integration is optional and is not enabled without credentials; the local UI provides a safe deterministic flow.
- Evaluation runner accepts case JSON and emits JSON/CSV; real intent cases are required for meaningful results.

## Evaluation

Run focused backend checks with `cd backend && python -m pytest`. Run the evaluation harness with `python scripts/run_evals.py --help`. No supplied intents were available, so no pass rate or model cost is claimed.

## Limitations

Demo catalog only; no real payment or delivery provider. SSE chat/order notifications, production migration lifecycle, deployment, and live external-client verification require the missing dataset and deployment environment. Order status advances deterministically when read.

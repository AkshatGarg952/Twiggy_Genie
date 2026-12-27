# Architecture and trust boundaries

The browser authenticates with the FastAPI API. The UI never writes commerce tables directly. REST handlers and authenticated MCP tools invoke `CommerceService`, which validates profile restrictions, prices, operating status, cart version and confirmation state on the server.

```text
Next.js UI ── REST /api ──┐
                          ├─ FastAPI → CommerceService → SQLAlchemy → SQLite/PostgreSQL
MCP client ── /mcp ───────┘        └─ per-request bearer JWT identity
```

Passwords are Argon2id hashed. JWT identity is resolved from a signed token; tool arguments cannot select a user. Cart, preview, and order reads are user-scoped. Confirmation IDs are random, stored as hashes, expire, and bind to cart version and quote. Placement rechecks policy and atomically consumes the confirmation.

The catalog is data, not instructions. Policy decisions use typed fields only. The default catalog is demo content because the planned source archive was not supplied. Restaurant travel estimates are a documented constant speed estimate from coordinates; dish prep uses the maximum prep duration across a cart. Status changes are persisted on reads in order: PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED. This is a simulator, not a delivery integration.

Known gaps before deployment: load and validate the supplied dataset, add Alembic revisions, configure managed PostgreSQL and secrets, implement SSE notifications and a configured Gemini/LangGraph tool executor, then run the provided real intent suite and an external MCP client against the public URL.

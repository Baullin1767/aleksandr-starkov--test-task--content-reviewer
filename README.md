# approval-service

Backend service for managing content approval requests before publication.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[test]"
alembic upgrade head
uvicorn app.main:app --reload
```

For Docker with PostgreSQL:

```bash
docker compose up --build
```

## Migrations

```bash
alembic upgrade head
alembic revision --autogenerate -m "describe change"
```

`DATABASE_URL` controls the database. Docker uses PostgreSQL. The default local URL is SQLite.

## Tests

```bash
pytest
```

## Auth Stub

Every protected endpoint expects:

- `X-User-Id`: current user id
- `X-Workspace-Id`: current workspace id, must match the path workspace
- `X-Actions`: comma-separated permissions such as `approval:read,approval:create`

Required actions are `approval:read`, `approval:create`, `approval:decide`, and `approval:cancel`.

## Idempotency

Create requests require `Idempotency-Key`. The key is scoped by workspace and operation. Replaying the same key and same payload returns the original approval request. Reusing the same key with a different payload returns `409 Conflict`.

Decision endpoints also accept `Idempotency-Key`. Replaying the same decision returns the stored result without adding duplicate audit log rows or outbox events.

## Example Requests

```bash
curl -X POST http://localhost:8000/api/v1/workspaces/ws_1/approval-requests \
  -H "Content-Type: application/json" \
  -H "X-User-Id: usr_creator" \
  -H "X-Workspace-Id: ws_1" \
  -H "X-Actions: approval:create" \
  -H "Idempotency-Key: create-001" \
  -d '{"sourceType":"publication","sourceId":"pub_123","title":"Instagram reel draft","description":"Needs final approval","reviewerUserIds":["usr_1","usr_2"]}'
```

```bash
curl http://localhost:8000/api/v1/workspaces/ws_1/approval-requests \
  -H "X-User-Id: usr_reader" \
  -H "X-Workspace-Id: ws_1" \
  -H "X-Actions: approval:read"
```

```bash
curl -X POST http://localhost:8000/api/v1/workspaces/ws_1/approval-requests/{request_id}/approve \
  -H "Content-Type: application/json" \
  -H "X-User-Id: usr_approver" \
  -H "X-Workspace-Id: ws_1" \
  -H "X-Actions: approval:decide" \
  -H "Idempotency-Key: approve-001" \
  -d '{"comment":"Approved"}'
```


# Design

## Service Boundaries

`approval-service` owns approval request state, reviewer assignments, audit records, idempotency records, and outbox rows. Publications, scenarios, edits, users, and workspaces are external and represented only by string identifiers.

## Data Model

The main aggregate is `approval_requests`. Reviewers are stored in `approval_reviewers`. Mutations append rows to `audit_log` and `outbox_events`. `idempotency_keys` records the scoped key, operation, request hash, related request id, and stored response.

## Status Transitions

Requests start as `pending`. They may transition once to `approved`, `rejected`, or `cancelled`. Those final statuses cannot transition to another final status.

## Idempotency Strategy

Create requires `Idempotency-Key`. Decision endpoints accept it optionally. Keys are scoped by workspace and operation. The service hashes a canonical JSON representation of the body. A matching replay returns the stored response; a hash mismatch returns `409 Conflict`.

## Audit Log Strategy

Every successful mutation inserts one audit row in the same transaction as the aggregate change. Audit metadata is intentionally small and sanitized so raw external payloads or secrets are not stored.

## Outbox/Events Strategy

Every successful mutation inserts an outbox row in the same transaction. Events are not published by this service yet; `published_at` is reserved for future dispatchers.

## Security and Sanitization Rules

The auth layer is a local header stub. The workspace header must match the path workspace and actions are checked per endpoint. Public responses, audit metadata, and event payloads pass through sanitization that redacts emails, URLs, token-like key/value pairs, and long key-like strings. The service does not store raw provider payloads.

## Known Compromises

The auth stub is not real authentication. SQLite is supported for local tests, while Docker uses PostgreSQL. Idempotency is implemented at the database layer with a unique constraint, but high-concurrency retry handling is intentionally minimal for this test task.


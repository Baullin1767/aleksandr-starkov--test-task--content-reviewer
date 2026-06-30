import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.models.approval import ApprovalRequest, AuditLog, OutboxEvent


@pytest.fixture()
def client(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    Base.metadata.create_all(engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        test_client.db_session_factory = TestingSessionLocal
        yield test_client


def headers(workspace_id="ws_1", actions="approval:read,approval:create,approval:decide,approval:cancel"):
    return {
        "X-User-Id": "usr_current",
        "X-Workspace-Id": workspace_id,
        "X-Actions": actions,
    }


def create_payload(**overrides):
    payload = {
        "sourceType": "publication",
        "sourceId": "pub_123",
        "title": "Instagram reel draft",
        "description": "Needs final approval",
        "reviewerUserIds": ["usr_1", "usr_2"],
    }
    payload.update(overrides)
    return payload


def create_request(client, workspace_id="ws_1", key="create-1", payload=None, request_headers=None):
    merged_headers = headers(workspace_id=workspace_id)
    if request_headers:
        merged_headers.update(request_headers)
    merged_headers["Idempotency-Key"] = key
    return client.post(
        f"/api/v1/workspaces/{workspace_id}/approval-requests",
        headers=merged_headers,
        json=payload or create_payload(),
    )


def count_rows(client, model):
    with client.db_session_factory() as db:
        return len(db.execute(select(model)).scalars().all())


def test_health_and_ready(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}


def test_create_approval_request(client):
    response = create_request(client)

    assert response.status_code == 201
    data = response.json()
    assert data["sourceType"] == "publication"
    assert data["sourceId"] == "pub_123"
    assert data["status"] == "pending"
    assert data["reviewerUserIds"] == ["usr_1", "usr_2"]


def test_create_normalizes_whitespace(client):
    response = create_request(
        client,
        payload=create_payload(
            sourceId="  pub_123  ",
            title="  Instagram reel draft  ",
            reviewerUserIds=[" usr_1 ", "usr_2  "],
        ),
    )

    assert response.status_code == 201
    data = response.json()
    assert data["sourceId"] == "pub_123"
    assert data["title"] == "Instagram reel draft"
    assert data["reviewerUserIds"] == ["usr_1", "usr_2"]


def test_create_requires_permission(client):
    response = client.post(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers={**headers(actions="approval:read"), "Idempotency-Key": "create-1"},
        json=create_payload(),
    )

    assert response.status_code == 403


def test_workspace_isolation(client):
    created = create_request(client, workspace_id="ws_1")
    request_id = created.json()["id"]

    mismatch = client.get(
        f"/api/v1/workspaces/ws_2/approval-requests/{request_id}",
        headers=headers(workspace_id="ws_1", actions="approval:read"),
    )
    isolated = client.get(
        f"/api/v1/workspaces/ws_2/approval-requests/{request_id}",
        headers=headers(workspace_id="ws_2", actions="approval:read"),
    )

    assert mismatch.status_code == 403
    assert isolated.status_code == 404


def test_list_requests_only_from_workspace(client):
    create_request(client, workspace_id="ws_1", key="create-ws1")
    create_request(client, workspace_id="ws_2", key="create-ws2")

    response = client.get(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers=headers(workspace_id="ws_1", actions="approval:read"),
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["workspaceId"] == "ws_1"


def test_get_one_request(client):
    created = create_request(client)
    request_id = created.json()["id"]

    response = client.get(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}",
        headers=headers(actions="approval:read"),
    )

    assert response.status_code == 200
    assert response.json()["id"] == request_id


def test_approve_success(client):
    request_id = create_request(client).json()["id"]

    response = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/approve",
        headers=headers(actions="approval:decide"),
        json={"comment": "Approved"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert response.json()["decisionComment"] == "Approved"


def test_reject_success(client):
    request_id = create_request(client).json()["id"]

    response = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/reject",
        headers=headers(actions="approval:decide"),
        json={"reason": "Brand tone is wrong"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["decisionReason"] == "Brand tone is wrong"


def test_cancel_success(client):
    request_id = create_request(client).json()["id"]

    response = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/cancel",
        headers=headers(actions="approval:cancel"),
        json={"reason": "Draft was removed"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


def test_cannot_change_final_status(client):
    request_id = create_request(client).json()["id"]
    client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/approve",
        headers=headers(actions="approval:decide"),
        json={"comment": "Approved"},
    )

    response = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/reject",
        headers=headers(actions="approval:decide"),
        json={"reason": "Changed mind"},
    )

    assert response.status_code == 409


def test_audit_log_created_on_successful_mutations(client):
    request_id = create_request(client).json()["id"]
    client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/approve",
        headers=headers(actions="approval:decide"),
        json={"comment": "Approved"},
    )

    with client.db_session_factory() as db:
        logs = db.execute(select(AuditLog).order_by(AuditLog.created_at)).scalars().all()

    assert [log.action for log in logs] == ["approval_request.created", "approval_request.approved"]


def test_outbox_event_created_on_successful_mutations(client):
    request_id = create_request(client).json()["id"]
    client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/cancel",
        headers=headers(actions="approval:cancel"),
        json={"reason": "Draft was removed"},
    )

    with client.db_session_factory() as db:
        events = db.execute(select(OutboxEvent).order_by(OutboxEvent.created_at)).scalars().all()

    assert [event.event_type for event in events] == ["ApprovalRequestCreated", "ApprovalRequestCancelled"]


def test_idempotent_create_does_not_duplicate(client):
    first = create_request(client, key="same-create")
    second = create_request(client, key="same-create")

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert count_rows(client, ApprovalRequest) == 1
    assert count_rows(client, AuditLog) == 1
    assert count_rows(client, OutboxEvent) == 1


def test_same_idempotency_key_with_different_payload_returns_409(client):
    create_request(client, key="same-create")

    response = create_request(
        client,
        key="same-create",
        payload=create_payload(title="Different title"),
    )

    assert response.status_code == 409


def test_idempotent_decision_does_not_duplicate_side_effects(client):
    request_id = create_request(client).json()["id"]
    endpoint = f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/approve"

    first = client.post(
        endpoint,
        headers={**headers(actions="approval:decide"), "Idempotency-Key": "approve-once"},
        json={"comment": "Approved"},
    )
    second = client.post(
        endpoint,
        headers={**headers(actions="approval:decide"), "Idempotency-Key": "approve-once"},
        json={"comment": "Approved"},
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()
    assert count_rows(client, AuditLog) == 2
    assert count_rows(client, OutboxEvent) == 2


def test_decision_idempotency_key_is_scoped_to_request(client):
    first_request_id = create_request(client, key="first-create").json()["id"]
    second_request_id = create_request(client, key="second-create").json()["id"]
    request_headers = {**headers(actions="approval:decide"), "Idempotency-Key": "approve-once"}
    payload = {"comment": "Approved"}

    first = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{first_request_id}/approve",
        headers=request_headers,
        json=payload,
    )
    second = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{second_request_id}/approve",
        headers=request_headers,
        json=payload,
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["id"] == first_request_id
    assert second.json()["id"] == second_request_id
    assert count_rows(client, AuditLog) == 4
    assert count_rows(client, OutboxEvent) == 4


def test_sensitive_fields_are_not_leaked_in_response_or_event_payload(client):
    payload = create_payload(
        sourceId="https://provider.example.com/file?token=abc123",
        title="Draft for alice@example.com api_key=supersecretvalue",
        description="signed_url=https://storage.example.com/object?signature=secret token=abcdef1234567890abcdef1234567890",
    )

    response = create_request(client, payload=payload)

    assert response.status_code == 201
    serialized_response = json.dumps(response.json())
    assert "alice@example.com" not in serialized_response
    assert "provider.example.com" not in serialized_response
    assert "supersecretvalue" not in serialized_response
    assert "abcdef1234567890abcdef1234567890" not in serialized_response

    with client.db_session_factory() as db:
        event = db.execute(select(OutboxEvent)).scalar_one()

    serialized_event = json.dumps(event.payload_json)
    assert "alice@example.com" not in serialized_event
    assert "provider.example.com" not in serialized_event
    assert "supersecretvalue" not in serialized_event
    assert "abcdef1234567890abcdef1234567890" not in serialized_event

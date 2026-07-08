import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


# --- 1. Monitoring Tests ---

async def test_health_check(client: AsyncClient):
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_check(client: AsyncClient):
    response = await client.get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}


# --- 2. Auth & Isolation Tests ---

async def test_auth_missing_headers(client: AsyncClient):
    response = await client.post(
        "/api/v1/workspaces/ws_1/approval-requests",
        json={
            "sourceType": "publication",
            "sourceId": "pub_1",
            "title": "Test Title",
        },
    )
    assert response.status_code == 401
    assert "Missing X-User-Id or X-Workspace-Id" in response.json()["detail"]


async def test_workspace_isolation_denied(client: AsyncClient):
    # Calling workspace ws_1 with header X-Workspace-Id: ws_2 should be forbidden
    response = await client.post(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers={
            "X-User-Id": "usr_1",
            "X-Workspace-Id": "ws_2",  # Mismatch
            "X-User-Actions": "approval:create",
        },
        json={
            "sourceType": "publication",
            "sourceId": "pub_1",
            "title": "Test Title",
        },
    )
    assert response.status_code == 403
    assert "Data of one workspace is not accessible" in response.json()["detail"]


async def test_insufficient_permissions(client: AsyncClient):
    response = await client.post(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers={
            "X-User-Id": "usr_1",
            "X-Workspace-Id": "ws_1",
            "X-User-Actions": "approval:read",  # Missing approval:create
        },
        json={
            "sourceType": "publication",
            "sourceId": "pub_1",
            "title": "Test Title",
        },
    )
    assert response.status_code == 403
    assert "Action 'approval:create' is required" in response.json()["detail"]


# --- 3. CRUD & State Machine Tests ---

async def test_create_and_get_approval_request(client: AsyncClient):
    headers = {
        "X-User-Id": "usr_creator",
        "X-Workspace-Id": "ws_1",
        "X-User-Actions": "approval:create,approval:read",
    }
    
    # Create request
    create_payload = {
        "sourceType": "publication",
        "sourceId": "pub_123",
        "title": "Instagram reel draft",
        "description": "Needs final approval",
        "reviewerUserIds": ["usr_1", "usr_2"]
    }
    
    response = await client.post(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers=headers,
        json=create_payload
    )
    assert response.status_code == 201
    data = response.json()
    assert data["status"] == "pending"
    assert data["sourceType"] == "publication"
    assert data["sourceId"] == "pub_123"
    assert data["title"] == "Instagram reel draft"
    assert data["reviewerUserIds"] == ["usr_1", "usr_2"]
    assert "id" in data
    
    request_id = data["id"]
    
    # Get request
    get_response = await client.get(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}",
        headers=headers
    )
    assert get_response.status_code == 200
    get_data = get_response.json()
    assert get_data["id"] == request_id
    assert get_data["status"] == "pending"
    
    # List requests
    list_response = await client.get(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers=headers
    )
    assert list_response.status_code == 200
    list_data = list_response.json()
    assert len(list_data) == 1
    assert list_data[0]["id"] == request_id


async def test_approve_transition(client: AsyncClient):
    headers = {
        "X-User-Id": "usr_creator",
        "X-Workspace-Id": "ws_1",
        "X-User-Actions": "approval:create,approval:decide",
    }
    
    # Create request with a designated reviewer
    create_response = await client.post(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers=headers,
        json={
            "sourceType": "scenario",
            "sourceId": "scen_123",
            "title": "Scenario Approval Request",
            "reviewerUserIds": ["usr_reviewer_1"]
        }
    )
    request_id = create_response.json()["id"]
    
    # Try to approve as a non-designated reviewer -> should fail
    approve_non_reviewer_response = await client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/approve",
        headers={
            "X-User-Id": "usr_non_reviewer",
            "X-Workspace-Id": "ws_1",
            "X-User-Actions": "approval:decide",
        },
        json={"comment": "Approve comment"}
    )
    assert approve_non_reviewer_response.status_code == 403
    assert "You are not on the reviewer list" in approve_non_reviewer_response.json()["detail"]
    
    # Approve as designated reviewer -> should succeed
    approve_response = await client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/approve",
        headers={
            "X-User-Id": "usr_reviewer_1",
            "X-Workspace-Id": "ws_1",
            "X-User-Actions": "approval:decide",
        },
        json={"comment": "Approved!"}
    )
    assert approve_response.status_code == 200
    data = approve_response.json()
    assert data["status"] == "approved"
    assert data["comment"] == "Approved!"
    assert data["decidedBy"] == "usr_reviewer_1"
    assert "decidedAt" in data
    
    # Try to change final approved state by rejecting -> should fail 409
    reject_response = await client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/reject",
        headers={
            "X-User-Id": "usr_reviewer_1",
            "X-Workspace-Id": "ws_1",
            "X-User-Actions": "approval:decide",
        },
        json={"reason": "Changing my mind"}
    )
    assert reject_response.status_code == 409


async def test_reject_transition(client: AsyncClient):
    headers = {
        "X-User-Id": "usr_creator",
        "X-Workspace-Id": "ws_1",
        "X-User-Actions": "approval:create",
    }
    
    # Create request with no specific reviewers -> anyone with permission can decide
    create_response = await client.post(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers=headers,
        json={
            "sourceType": "edit",
            "sourceId": "edit_123",
            "title": "Edit Approval Request",
            "reviewerUserIds": []
        }
    )
    request_id = create_response.json()["id"]
    
    # Reject request
    reject_response = await client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/reject",
        headers={
            "X-User-Id": "usr_decider",
            "X-Workspace-Id": "ws_1",
            "X-User-Actions": "approval:decide",
        },
        json={"reason": "Brand tone is wrong"}
    )
    assert reject_response.status_code == 200
    data = reject_response.json()
    assert data["status"] == "rejected"
    assert data["reason"] == "Brand tone is wrong"
    assert data["decidedBy"] == "usr_decider"


async def test_cancel_transition(client: AsyncClient):
    headers = {
        "X-User-Id": "usr_creator",
        "X-Workspace-Id": "ws_1",
        "X-User-Actions": "approval:create,approval:cancel",
    }
    
    create_response = await client.post(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers=headers,
        json={
            "sourceType": "external",
            "sourceId": "ext_123",
            "title": "External Request",
            "reviewerUserIds": ["usr_reviewer"]
        }
    )
    request_id = create_response.json()["id"]
    
    # Cancel request (Note: cancel does not enforce reviewer checks)
    cancel_response = await client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{request_id}/cancel",
        headers=headers,
        json={"reason": "Draft was removed"}
    )
    assert cancel_response.status_code == 200
    data = cancel_response.json()
    assert data["status"] == "cancelled"
    assert data["reason"] == "Draft was removed"
    assert data["decidedBy"] == "usr_creator"


# --- 4. Idempotency Tests ---

async def test_idempotency_keys(client: AsyncClient):
    headers = {
        "X-User-Id": "usr_creator",
        "X-Workspace-Id": "ws_1",
        "X-User-Actions": "approval:create",
        "X-Idempotency-Key": "id_key_123"
    }
    
    create_payload = {
        "sourceType": "publication",
        "sourceId": "pub_uniq",
        "title": "Uniq publication request",
    }
    
    # First request
    response_1 = await client.post(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers=headers,
        json=create_payload
    )
    assert response_1.status_code == 201
    assert "X-Cache-Idempotent" not in response_1.headers
    id_1 = response_1.json()["id"]
    
    # Repeat request with same idempotency key
    response_2 = await client.post(
        "/api/v1/workspaces/ws_1/approval-requests",
        headers=headers,
        json=create_payload
    )
    assert response_2.status_code == 201
    assert response_2.headers.get("X-Cache-Idempotent") == "true"
    assert response_2.json()["id"] == id_1

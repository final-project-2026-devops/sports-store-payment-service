import os
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

os.environ["JWT_SECRET"] = "test-secret"
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-table")

import jwt
import pytest
from fastapi.testclient import TestClient

from database import get_db_table
from main import app


def make_token(user_id="507f1f77bcf86cd799439011", email="user@test.com",
               role="customer", expires_minutes=60):
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=expires_minutes),
    }
    return jwt.encode(payload, "test-secret", algorithm="HS256")


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def auth_headers():
    return {"Authorization": f"Bearer {make_token()}"}


@pytest.fixture
def admin_headers():
    return {"Authorization": f"Bearer {make_token(role='admin')}"}


@pytest.fixture
def mock_table():
    """Stand in for the DynamoDB Table dependency (get_db_table).

    `scan` and `put_item` are AsyncMocks returning DynamoDB-shaped
    responses; tests configure return values per case. Installed as a
    dependency override for the duration of the test.
    """
    table = MagicMock()
    table.scan = AsyncMock(return_value={"Items": []})
    table.put_item = AsyncMock(return_value={})

    async def _override_get_db_table():
        yield table

    app.dependency_overrides[get_db_table] = _override_get_db_table
    yield table
    app.dependency_overrides.pop(get_db_table, None)

import uuid

PAYMENT_ID = "3fa85f64-5717-4562-b3fc-2c963f66afa6"

CHARGE_PAYLOAD = {
    "idempotency_key": "ORD-2026-000123",
    "order_number": "ORD-2026-000123",
    "amount": 269.98,
    "currency": "USD",
    "card_number": "4242424242424242",
}

STORED_PAYMENT = {
    "payment_id": PAYMENT_ID,
    "idempotency_key": "ORD-2026-000123",
    "order_number": "ORD-2026-000123",
    "user_id": "507f1f77bcf86cd799439011",
    "amount": 269.98,
    "currency": "USD",
    "card_last4": "4242",
    "status": "succeeded",
}


def test_charge_success(client, auth_headers, mock_table):
    mock_table.scan.return_value = {"Items": []}
    response = client.post(
        "/api/payments/charge", json=CHARGE_PAYLOAD, headers=auth_headers
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["card_last4"] == "4242"
    # payment_id is a server-generated UUID, never trusted from the client.
    assert uuid.UUID(body["payment_id"])
    inserted = mock_table.put_item.call_args.kwargs["Item"]
    assert "card_number" not in inserted


def test_charge_failure_suffix(client, auth_headers, mock_table):
    mock_table.scan.return_value = {"Items": []}
    payload = dict(CHARGE_PAYLOAD, card_number="4242424242420000")
    response = client.post(
        "/api/payments/charge", json=payload, headers=auth_headers
    )

    assert response.status_code == 200
    assert response.json()["status"] == "failed"


def test_charge_idempotent_replay(client, auth_headers, mock_table):
    # Simulates a concurrent replay of the same idempotency_key: the
    # scan-first check (the only idempotency guard in the DynamoDB
    # single-PK design) finds the already-stored item and short-circuits
    # before any new charge/put_item.
    mock_table.scan.return_value = {"Items": [STORED_PAYMENT.copy()]}
    response = client.post(
        "/api/payments/charge", json=CHARGE_PAYLOAD, headers=auth_headers
    )

    assert response.status_code == 200
    assert response.json()["payment_id"] == PAYMENT_ID
    mock_table.put_item.assert_not_called()


def test_charge_invalid_amount_422(client, auth_headers, mock_table):
    payload = dict(CHARGE_PAYLOAD, amount=0)
    response = client.post(
        "/api/payments/charge", json=payload, headers=auth_headers
    )
    assert response.status_code == 422


def test_charge_requires_token(client):
    response = client.post("/api/payments/charge", json=CHARGE_PAYLOAD)
    assert response.status_code == 401


def test_get_payment_found(client, auth_headers, mock_table):
    mock_table.scan.return_value = {"Items": [STORED_PAYMENT.copy()]}
    response = client.get(
        "/api/payments/ORD-2026-000123", headers=auth_headers
    )

    assert response.status_code == 200
    assert response.json()["status"] == "succeeded"


def test_get_payment_missing_404(client, auth_headers, mock_table):
    # No "Items" key at all is a valid empty-scan shape from DynamoDB.
    mock_table.scan.return_value = {}
    response = client.get("/api/payments/GHOST", headers=auth_headers)

    assert response.status_code == 404

from datetime import datetime, timezone
from decimal import Decimal
from os import environ
from uuid import uuid4

from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, HTTPException

from database import payments_table
from models import ChargeRequest, ChargeResponse
from security import get_current_user

router = APIRouter(
    prefix="/payments",
    tags=["payments"],
    dependencies=[Depends(get_current_user)],
)

FAILURE_SUFFIX = environ.get("PAYMENT_FAILURE_SUFFIX", "0000")


def to_response(doc: dict) -> ChargeResponse:
    return ChargeResponse(
        payment_id=doc["payment_id"],
        idempotency_key=doc["idempotency_key"],
        order_number=doc["order_number"],
        amount=float(doc["amount"]) if isinstance(doc["amount"], Decimal) else doc["amount"],
        currency=doc["currency"],
        card_last4=doc["card_last4"],
        status=doc["status"],
    )


@router.post("/charge", response_model=ChargeResponse)
async def charge(payload: ChargeRequest, user: dict = Depends(get_current_user)):
    # Check idempotency: look up existing record first
    existing_result = payments_table.get_item(Key={"idempotency_key": payload.idempotency_key})
    existing = existing_result.get("Item")
    if existing:
        return to_response(existing)

    status = "failed" if payload.card_number.endswith(FAILURE_SUFFIX) else "succeeded"
    payment_id = str(uuid4())
    doc = {
        "idempotency_key": payload.idempotency_key,
        "payment_id": payment_id,
        "order_number": payload.order_number,
        "user_id": user["sub"],
        "amount": Decimal(str(payload.amount)),
        "currency": payload.currency,
        "card_last4": payload.card_number[-4:],
        "status": status,
        "provider": "mock",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        payments_table.put_item(
            Item=doc,
            ConditionExpression="attribute_not_exists(idempotency_key)",
        )
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            # Concurrent replay of the same key — return the stored outcome
            existing_result = payments_table.get_item(
                Key={"idempotency_key": payload.idempotency_key}
            )
            doc = existing_result["Item"]
        else:
            raise
    return to_response(doc)


@router.get("/{idempotency_key}", response_model=ChargeResponse)
async def get_payment(idempotency_key: str):
    result = payments_table.get_item(Key={"idempotency_key": idempotency_key})
    doc = result.get("Item")
    if doc is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    return to_response(doc)

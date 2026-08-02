import uuid
from datetime import datetime, timezone
from decimal import Decimal
from os import environ

from boto3.dynamodb.conditions import Attr
from fastapi import APIRouter, Depends, HTTPException

from database import get_db_table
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
        amount=float(doc["amount"]),
        currency=doc["currency"],
        card_last4=doc["card_last4"],
        status=doc["status"],
    )


@router.post("/charge", response_model=ChargeResponse)
async def charge(
    payload: ChargeRequest,
    user: dict = Depends(get_current_user),
    table=Depends(get_db_table),
):
    # Scan-then-write is the only idempotency guard here (no unique secondary
    # index in this single-PK schema), which leaves a TOCTOU race between two
    # concurrent requests for the same idempotency_key that the old Mongo
    # unique index + DuplicateKeyError catch did not have.
    existing_result = await table.scan(
        FilterExpression=Attr("idempotency_key").eq(payload.idempotency_key)
    )
    existing_items = existing_result.get("Items", [])
    if existing_items:
        return to_response(existing_items[0])

    status = "failed" if payload.card_number.endswith(FAILURE_SUFFIX) else "succeeded"
    doc = {
        "payment_id": str(uuid.uuid4()),
        "idempotency_key": payload.idempotency_key,
        "order_number": payload.order_number,
        "user_id": user["sub"],
        "amount": Decimal(str(payload.amount)),
        "currency": payload.currency,
        "card_last4": payload.card_number[-4:],
        "status": status,
        "provider": "mock",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await table.put_item(Item=doc)
    return to_response(doc)


@router.get("/{idempotency_key}", response_model=ChargeResponse)
async def get_payment(idempotency_key: str, table=Depends(get_db_table)):
    result = await table.scan(
        FilterExpression=Attr("idempotency_key").eq(idempotency_key)
    )
    items = result.get("Items", [])
    doc = items[0] if items else None
    if doc is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    return to_response(doc)

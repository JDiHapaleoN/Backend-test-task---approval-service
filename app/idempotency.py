import json
from typing import Optional, Any
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models import IdempotencyKey


async def find_idempotent_response(
    db: AsyncSession, key: Optional[str], workspace_id: str
) -> Optional[JSONResponse]:
    """
    Checks if a request with this idempotency key and workspace has been executed before.
    If so, returns the cached JSONResponse.
    """
    if not key:
        return None

    full_key = f"{workspace_id}:{key}"
    result = await db.execute(
        select(IdempotencyKey).filter(
            IdempotencyKey.key == full_key,
            IdempotencyKey.workspace_id == workspace_id
        )
    )
    idem_record = result.scalars().first()
    if idem_record:
        try:
            body_data = json.loads(idem_record.response_body)
        except Exception:
            body_data = idem_record.response_body
            
        return JSONResponse(
            status_code=idem_record.response_code,
            content=body_data,
            headers={"X-Cache-Idempotent": "true"}
        )
    return None


def register_idempotency_record(
    db: AsyncSession, key: Optional[str], workspace_id: str, status_code: int, response_data: Any
) -> Optional[IdempotencyKey]:
    """
    Prepares an IdempotencyKey record to be added to the session.
    It will be saved atomically as part of the current transaction.
    """
    if not key:
        return None

    full_key = f"{workspace_id}:{key}"
    serialized_body = json.dumps(jsonable_encoder(response_data))
    
    idem_record = IdempotencyKey(
        key=full_key,
        workspace_id=workspace_id,
        response_code=status_code,
        response_body=serialized_body
    )
    db.add(idem_record)
    return idem_record

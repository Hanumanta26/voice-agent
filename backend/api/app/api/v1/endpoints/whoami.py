"""Public API: which org an API key belongs to."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import (
    ApiKeyContext,
    require_api_key,
)
from app.schemas.tenancy import (
    ApiKeyIdentity,
)

router = APIRouter(tags=["public api"])


@router.get("/whoami", response_model=ApiKeyIdentity)
async def whoami(ctx: Annotated[ApiKeyContext, Depends(require_api_key)]) -> ApiKeyIdentity:
    """Check an API key. Customer developers call this first to confirm their key works."""
    return ApiKeyIdentity(org_id=ctx.org.id, key_id=ctx.key.id, scopes=ctx.key.scopes)

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import OrgContext, SessionDep, require_org_role
from app.modules.tenancy.models import Role
from app.modules.webhooks import service
from app.modules.webhooks.schemas import DeliveryDetail, DeliveryOut, SigningSecretOut, WebhookCreate, WebhookOut

# Same people who manage API keys.
Developer = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.DEVELOPER))]

router = APIRouter(prefix="/v1/orgs/{org_id}/webhooks", tags=["webhooks"])


@router.get("", response_model=list[WebhookOut])
async def list_webhooks(ctx: Developer, session: SessionDep) -> list[WebhookOut]:
    return [WebhookOut.model_validate(w) for w in await service.list_webhooks(session, ctx.org.id)]


@router.post("", response_model=WebhookOut, status_code=status.HTTP_201_CREATED)
async def create_webhook(body: WebhookCreate, ctx: Developer, session: SessionDep) -> WebhookOut:
    return WebhookOut.model_validate(await service.create_webhook(session, ctx.org, body, ctx.user))


@router.get("/signing-secret", response_model=SigningSecretOut)
async def get_signing_secret(ctx: Developer, session: SessionDep) -> SigningSecretOut:
    return SigningSecretOut(secret=await service.signing_secret(session, ctx.org))


@router.post("/signing-secret/rotate", response_model=SigningSecretOut)
async def rotate_signing_secret(ctx: Developer, session: SessionDep) -> SigningSecretOut:
    """New secret for every delivery from now on. Update your receivers first."""
    return SigningSecretOut(secret=await service.rotate_secret(session, ctx.org, ctx.user))


@router.get("/deliveries", response_model=list[DeliveryOut])
async def list_deliveries(
    ctx: Developer, session: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[DeliveryOut]:
    return [DeliveryOut.model_validate(d) for d in await service.list_deliveries(session, ctx.org.id, limit)]


@router.get("/deliveries/{delivery_id}", response_model=DeliveryDetail)
async def get_delivery(delivery_id: uuid.UUID, ctx: Developer, session: SessionDep) -> DeliveryDetail:
    return DeliveryDetail.model_validate(await service.get_delivery(session, ctx.org.id, delivery_id))


@router.post("/{webhook_id}/test", response_model=DeliveryOut, status_code=status.HTTP_202_ACCEPTED)
async def send_test(webhook_id: uuid.UUID, ctx: Developer, session: SessionDep) -> DeliveryOut:
    """Queue a `ping` event to this endpoint, to check the URL and your signature check."""
    hook = await service.get_webhook(session, ctx.org.id, webhook_id)
    [delivery] = await service.enqueue(
        session, org_id=ctx.org.id, event="ping", data={"message": "Test from Voice Agent Platform"}, only_webhook=hook
    )
    await session.commit()
    return DeliveryOut.model_validate(delivery)


@router.delete("/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_webhook(webhook_id: uuid.UUID, ctx: Developer, session: SessionDep) -> None:
    await service.delete_webhook(session, await service.get_webhook(session, ctx.org.id, webhook_id), ctx.user)

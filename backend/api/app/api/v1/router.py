"""Every /v1 endpoint, mounted on one router."""

from fastapi import APIRouter, Depends

from app.api.deps import require_customer
from app.api.v1.endpoints import (
    admin,
    agent_designer,
    agents,
    auth,
    calls,
    campaigns,
    internal,
    knowledge,
    orgs,
    phone_numbers,
    phone_verification,
    public_calls,
    telephony,
    trials,
    usage,
    webhooks,
    whoami,
)

api_router = APIRouter(prefix="/v1")

# Order matters: it is the order of paths in the OpenAPI schema (and the generated web client).
api_router.include_router(auth.router)
api_router.include_router(trials.router)
api_router.include_router(orgs.router)
api_router.include_router(whoami.router)  # public API: X-API-Key
api_router.include_router(agents.router)
api_router.include_router(agents.templates_router)
api_router.include_router(phone_verification.router)
api_router.include_router(agent_designer.router)
api_router.include_router(calls.router)
api_router.include_router(internal.router)  # voice runtime
api_router.include_router(internal.telephony_router)  # call controller: AGENT_SECRET, hidden from the schema
api_router.include_router(phone_numbers.admin_router)
api_router.include_router(phone_numbers.org_router, dependencies=[Depends(require_customer)])
api_router.include_router(telephony.router)
api_router.include_router(telephony.lines)
api_router.include_router(public_calls.router)  # public API: X-API-Key
api_router.include_router(webhooks.router, dependencies=[Depends(require_customer)])
api_router.include_router(campaigns.router, dependencies=[Depends(require_customer)])
api_router.include_router(campaigns.dnd_router, dependencies=[Depends(require_customer)])
api_router.include_router(usage.router)
api_router.include_router(knowledge.router, dependencies=[Depends(require_customer)])
api_router.include_router(admin.router)  # platform admins only
api_router.include_router(telephony.admin_router)  # platform admins only

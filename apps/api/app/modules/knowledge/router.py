import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from app.core.deps import OrgContext, SessionDep, require_org_role
from app.modules.knowledge import service
from app.modules.knowledge.service import Hit, KbCreate, KbOut, SearchIn, TextAdd
from app.modules.tenancy.models import Role

AnyMember = Annotated[OrgContext, Depends(require_org_role())]
Builder = Annotated[OrgContext, Depends(require_org_role(Role.OWNER, Role.ADMIN, Role.BUILDER))]

router = APIRouter(prefix="/v1/orgs/{org_id}/knowledge-bases", tags=["knowledge"])
MAX_UPLOAD = 10 * 1024 * 1024


@router.get("", response_model=list[KbOut])
async def list_kbs(ctx: AnyMember, session: SessionDep) -> list[KbOut]:
    return [await service.to_out(session, kb) for kb in await service.list_kbs(session, ctx.org.id)]


@router.post("", response_model=KbOut, status_code=status.HTTP_201_CREATED)
async def create_kb(body: KbCreate, ctx: Builder, session: SessionDep) -> KbOut:
    return await service.to_out(session, await service.create_kb(session, ctx.org, body, ctx.user))


@router.get("/{kb_id}", response_model=KbOut)
async def get_kb(kb_id: uuid.UUID, ctx: AnyMember, session: SessionDep) -> KbOut:
    return await service.to_out(session, await service.get_kb(session, ctx.org.id, kb_id))


@router.delete("/{kb_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_kb(kb_id: uuid.UUID, ctx: Builder, session: SessionDep) -> None:
    await service.delete_kb(session, await service.get_kb(session, ctx.org.id, kb_id), ctx.user)


@router.post("/{kb_id}/documents", response_model=KbOut)
async def upload_document(
    kb_id: uuid.UUID, ctx: Builder, session: SessionDep, file: Annotated[UploadFile, File()]
) -> KbOut:
    """Upload a PDF, .txt, .md or .csv. Uploading the same file name again replaces it."""
    kb = await service.get_kb(session, ctx.org.id, kb_id)
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        from fastapi import HTTPException

        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Files can be at most 10 MB")
    text = service.extract_text(file.filename or "document.txt", data)
    await service.add_text(session, kb, file.filename or "document", text, ctx.user)
    return await service.to_out(session, kb)


@router.post("/{kb_id}/text", response_model=KbOut)
async def add_text(kb_id: uuid.UUID, body: TextAdd, ctx: Builder, session: SessionDep) -> KbOut:
    """Add pasted text such as an FAQ."""
    kb = await service.get_kb(session, ctx.org.id, kb_id)
    await service.add_text(session, kb, body.title, body.text, ctx.user)
    return await service.to_out(session, kb)


@router.delete("/{kb_id}/documents", response_model=KbOut)
async def remove_document(
    kb_id: uuid.UUID, source: Annotated[str, Query(min_length=1)], ctx: Builder, session: SessionDep
) -> KbOut:
    kb = await service.get_kb(session, ctx.org.id, kb_id)
    await service.remove_document(session, kb, source, ctx.user)
    return await service.to_out(session, kb)


@router.post("/{kb_id}/search", response_model=list[Hit])
async def search(kb_id: uuid.UUID, body: SearchIn, ctx: AnyMember, session: SessionDep) -> list[Hit]:
    """Try a question against the knowledge base, the way an agent would."""
    kb = await service.get_kb(session, ctx.org.id, kb_id)
    return await service.search(session, ctx.org.id, [kb.id], body.query)

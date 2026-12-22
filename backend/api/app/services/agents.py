import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent, AgentMode, AgentVersion
from app.models.knowledge import KnowledgeBase
from app.models.tenancy import Organization, Plan, User
from app.schemas.agent import (
    AgentConfig,
    AgentCreate,
    AgentOut,
    AgentUpdate,
    AgentVersionOut,
    LlmConfig,
    RealtimeConfig,
    SttConfig,
    TtsConfig,
)
from app.schemas.agent_tools import seal
from app.schemas.playground import VOICES
from app.services.entitlements import denied
from app.services.tenancy import audit


def validate_plan(org: Organization, config: AgentConfig | AgentVersionOut) -> None:
    if org.plan == Plan.CUSTOMER:
        return
    if (
        config.mode != AgentMode.PROMPT
        or len(config.prompt) > 4000
        or config.kb_ids
        or any(tool.type != "end_call" or org.plan == Plan.DEMO for tool in config.tools)
        or config.stt.model != SttConfig().model
        or config.llm.model != LlmConfig().model
        or config.tts.model != TtsConfig().model
        or config.realtime.model != RealtimeConfig().model
        or config.tts.voice not in {v.id for v in VOICES if config.language in v.languages}
    ):
        raise denied("PLAN_FEATURE", "Choose a supported prompt, model, voice and tools for this plan.")


async def get_agent(session: AsyncSession, org_id: uuid.UUID, agent_id: uuid.UUID) -> Agent:
    agent = await session.scalar(select(Agent).where(Agent.id == agent_id, Agent.org_id == org_id))
    if agent is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    return agent


async def current_version(session: AsyncSession, agent: Agent) -> AgentVersion | None:
    if agent.current_version_id is None:
        return None
    return await session.get(AgentVersion, agent.current_version_id)


async def to_out(session: AsyncSession, agent: Agent) -> AgentOut:
    version = await current_version(session, agent)
    return AgentOut(
        id=agent.id,
        name=agent.name,
        use_case=agent.use_case,
        created_at=agent.created_at,
        current_version=AgentVersionOut.model_validate(version) if version else None,
    )


async def list_agents(session: AsyncSession, org_id: uuid.UUID) -> list[Agent]:
    return list(await session.scalars(select(Agent).where(Agent.org_id == org_id).order_by(Agent.created_at.desc())))


async def _check_kbs(session: AsyncSession, org_id: uuid.UUID, kb_ids: list[uuid.UUID]) -> None:
    if not kb_ids:
        return
    found = await session.scalar(
        select(func.count())
        .select_from(KnowledgeBase)
        .where(KnowledgeBase.org_id == org_id, KnowledgeBase.id.in_(kb_ids))
    )
    if found != len(set(kb_ids)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown knowledge base")


async def _add_version(session: AsyncSession, agent: Agent, config: AgentConfig, actor: User | None) -> AgentVersion:
    org = await session.get(Organization, agent.org_id)
    assert org is not None
    validate_plan(org, config)
    previous = await current_version(session, agent)
    last = await session.scalar(select(func.max(AgentVersion.version)).where(AgentVersion.agent_id == agent.id))
    sealed = seal(config.tools, previous.tools if previous else [])
    for tool in sealed:
        if tool["type"] == "db_lookup" and not tool["dsn"]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Tool {tool['name']}: enter the database url")
    await _check_kbs(session, agent.org_id, config.kb_ids)
    version = AgentVersion(
        org_id=agent.org_id,
        agent_id=agent.id,
        version=(last or 0) + 1,
        mode=config.mode,
        prompt=config.prompt,
        flow_graph=config.flow_graph.model_dump() if config.flow_graph else None,
        call_flow=config.call_flow.value,
        first_message=config.first_message,
        language=config.language,
        stt=config.stt.model_dump(),
        llm=config.llm.model_dump(),
        tts=config.tts.model_dump(),
        engine=config.engine,
        realtime=config.realtime.model_dump(),
        voicemail=config.voicemail.model_dump(),
        analysis_fields=[f.model_dump() for f in config.analysis_fields],
        kb_ids=[str(k) for k in config.kb_ids],
        tools=sealed,
        created_by=actor.id if actor else None,
    )
    session.add(version)
    await session.flush()
    agent.current_version_id = version.id
    return version


async def stage_agent(
    session: AsyncSession,
    org: Organization,
    body: AgentCreate,
    actor: User | None,
    *,
    agent_id: uuid.UUID | None = None,
) -> Agent:
    if org.plan == Plan.TRIAL:
        await session.refresh(org, with_for_update=True)
        count = await session.scalar(select(func.count(Agent.id)).where(Agent.org_id == org.id))
        if (count or 0) >= 2:
            raise denied("PLAN_FEATURE", "A trial workspace can have two agents.")
    agent = Agent(
        id=agent_id or uuid.uuid4(),
        org_id=org.id,
        name=body.name.strip(),
        use_case=body.use_case,
        created_by=actor.id if actor else None,
    )
    session.add(agent)
    await session.flush()
    await _add_version(session, agent, body.config, actor)
    audit(session, action="agent.create", actor=actor, org_id=org.id, target=str(agent.id))
    return agent


async def create_agent(session: AsyncSession, org: Organization, body: AgentCreate, actor: User) -> Agent:
    agent = await stage_agent(session, org, body, actor)
    await session.commit()
    return agent


async def update_agent(session: AsyncSession, agent: Agent, body: AgentUpdate, actor: User) -> Agent:
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in changes.items():
        setattr(agent, field, value)
    audit(session, action="agent.update", actor=actor, org_id=agent.org_id, target=str(agent.id), details=changes)
    await session.commit()
    return agent


async def save_config(session: AsyncSession, agent: Agent, config: AgentConfig, actor: User) -> AgentVersion:
    version = await _add_version(session, agent, config, actor)
    audit(
        session,
        action="agent.new_version",
        actor=actor,
        org_id=agent.org_id,
        target=str(agent.id),
        details={"version": version.version},
    )
    await session.commit()
    return version


async def activate_version(session: AsyncSession, agent: Agent, version_id: uuid.UUID, actor: User) -> AgentVersion:
    version = await session.scalar(
        select(AgentVersion).where(AgentVersion.id == version_id, AgentVersion.agent_id == agent.id)
    )
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version not found")
    org = await session.get(Organization, agent.org_id)
    assert org is not None
    validate_plan(org, AgentVersionOut.model_validate(version))
    agent.current_version_id = version.id
    audit(
        session,
        action="agent.activate_version",
        actor=actor,
        org_id=agent.org_id,
        target=str(agent.id),
        details={"version": version.version},
    )
    await session.commit()
    return version


async def list_versions(session: AsyncSession, agent: Agent) -> list[AgentVersion]:
    return list(
        await session.scalars(
            select(AgentVersion).where(AgentVersion.agent_id == agent.id).order_by(AgentVersion.version.desc())
        )
    )


async def delete_agent(session: AsyncSession, agent: Agent, actor: User) -> None:
    audit(session, action="agent.delete", actor=actor, org_id=agent.org_id, target=str(agent.id))
    await session.delete(agent)
    await session.commit()

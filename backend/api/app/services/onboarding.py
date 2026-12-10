"""The one-time workspace form after self-serve sign-up.

The answers name the workspace and turn the generic starter agent into one that already knows the business: its
name, what it does, the use case and the language. The owner can talk to it in the playground straight away.
"""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.models.agent import Agent
from app.models.tenancy import Organization, User
from app.prompts.agent_templates import TEMPLATES, AgentTemplate
from app.schemas.agent import AgentConfig, AgentCreate, TtsConfig
from app.schemas.playground import VOICES
from app.schemas.tenancy import OnboardingIn
from app.services.agents import _add_version, stage_agent
from app.services.tenancy import audit

# Which starter agent fits each answer to "What will you use it for?".
TEMPLATE_FOR_USE_CASE = {
    "sales": "sales_qualifier",
    "support": "customer_support",
    "booking": "appointment_booking",
    "reminders": "payment_reminder",
    "screening": "candidate_screening",
    "other": "customer_support",
}

# A voice that sounds native in each language; Katie (the default) covers the rest.
VOICE_FOR_LANGUAGE = {"hi": "Siya", "multi": "Siya"}


def template_for(use_case: str) -> AgentTemplate:
    wanted = TEMPLATE_FOR_USE_CASE.get(use_case, "customer_support")
    return next(t for t in TEMPLATES if t.id == wanted)


def voice_for(language: str) -> str:
    name = VOICE_FOR_LANGUAGE.get(language)
    voice = next((v for v in VOICES if v.name == name and language in v.languages), None)
    return voice.id if voice else TtsConfig().voice


def personalize(template: AgentTemplate, body: OnboardingIn) -> AgentConfig:
    """The template with the company filled in, the business described and the chosen language and voice."""
    company = body.org_name.strip()
    prompt = template.config.prompt.replace("{company}", company)
    about = body.business_description.strip()
    if about:
        prompt += f"\n\nAbout {company}: {about}"
    return template.config.model_copy(
        update={
            "prompt": prompt,
            "first_message": template.config.first_message.replace("{company}", company),
            "language": body.language,
            "tts": template.config.tts.model_copy(update={"voice": voice_for(body.language)}),
        }
    )


async def complete(session: AsyncSession, org: Organization, user: User, body: OnboardingIn) -> Agent:
    await session.refresh(org, with_for_update=True)
    if not org.needs_onboarding:
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": "ALREADY_ONBOARDED", "message": "This workspace is already set up."}
        )
    now = utcnow()
    org.name = body.org_name.strip()
    org.use_case = body.use_case
    org.business_description = body.business_description.strip()
    org.company_size = body.company_size or ""
    org.website = body.website.strip()
    org.needs_onboarding = False
    org.onboarded_at = now
    user.job_title = body.job_title.strip()
    user.phone = body.phone.strip()
    user.terms_accepted_at = now

    template = template_for(body.use_case)
    config = personalize(template, body)
    # Sign-up made a generic starter agent; reshape it rather than use up the trial's second agent.
    starter = await session.scalar(select(Agent).where(Agent.org_id == org.id).order_by(Agent.created_at).limit(1))
    if starter is None:
        starter = await stage_agent(
            session, org, AgentCreate(name=template.name, use_case=template.use_case, config=config), user
        )
    else:
        starter.name, starter.use_case = template.name, template.use_case
        await _add_version(session, starter, config, user)
    audit(
        session,
        action="org.onboarded",
        actor=user,
        org_id=org.id,
        target=org.name,
        details={"use_case": body.use_case, "language": body.language, "company_size": org.company_size},
    )
    await session.commit()
    await session.refresh(org)
    return starter

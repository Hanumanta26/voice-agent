"""SQLAlchemy models. Importing this package registers every table on Base.metadata (Alembic and tests rely on it)."""

from app.models import agent, call, campaign, knowledge, phone_number, tenancy, usage, webhook  # noqa: F401

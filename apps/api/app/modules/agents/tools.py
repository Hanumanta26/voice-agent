"""Tools an agent can use during a call, and how their secrets are stored."""

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core import crypto

RESERVED_NAMES = {"search_knowledge", "record_answer", "end_call", "transfer_call"}
_PARAM = re.compile(r"(?<![:\w]):([a-z][a-z0-9_]*)")
_FORBIDDEN_SQL = re.compile(r"--|/\*|;|\b(insert|update|delete|drop|alter|create|grant|truncate|copy|call|do)\b", re.I)


class ToolParam(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,29}$")
    description: str = Field(min_length=1, max_length=300)
    type: Literal["string", "number", "boolean"] = "string"
    required: bool = True


class ToolConfig(BaseModel):
    type: Literal["webhook", "transfer", "end_call", "db_lookup"]
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    description: str = Field(min_length=1, max_length=500, description="Tells the AI when to use this tool")
    parameters: list[ToolParam] = Field(default_factory=list, max_length=8)
    # webhook: we call this URL for the agent. Header values are secrets: encrypted when saved, shown as ********.
    url: str | None = Field(default=None, max_length=2000)
    method: Literal["GET", "POST"] = "POST"
    headers: dict[str, str] = Field(default_factory=dict, max_length=10)
    # transfer: hand the caller to this number
    phone: str | None = Field(default=None, pattern=r"^\+\d{8,15}$")
    # db_lookup: a read-only SELECT with :named parameters against the customer's database (secret)
    dsn: str | None = Field(default=None, max_length=500)
    query: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _by_type(self) -> "ToolConfig":
        if self.name in RESERVED_NAMES:
            raise ValueError(f"{self.name!r} is a built-in name")
        if self.type == "webhook" and not (self.url and self.url.startswith(("http://", "https://"))):
            raise ValueError("a webhook tool needs an http(s) url")
        if self.type == "transfer" and not self.phone:
            raise ValueError("a transfer tool needs a phone number like +919876543210")
        if self.type == "db_lookup":
            if not (self.dsn and self.query):
                raise ValueError("a db_lookup tool needs a dsn and a query")
            validate_query(self.query, {p.name for p in self.parameters})
        return self


def validate_query(query: str, allowed_params: set[str]) -> None:
    q = query.strip()
    if not re.match(r"(?is)^select\b", q) or _FORBIDDEN_SQL.search(q):
        raise ValueError("the query must be one plain SELECT (no comments, semicolons or data changes)")
    unknown = set(_PARAM.findall(q)) - allowed_params
    if unknown:
        raise ValueError(f"query uses parameters that are not declared: {', '.join(sorted(unknown))}")


def validate_tools(tools: list[ToolConfig]) -> list[ToolConfig]:
    names = [t.name for t in tools]
    if len(set(names)) != len(names):
        raise ValueError("tool names must be unique")
    return tools


class RuntimeTool(BaseModel):
    """What the voice agent gets: no URLs, headers or database details."""

    type: str
    name: str
    description: str
    parameters: list[ToolParam] = Field(default_factory=list)
    phone: str | None = None


def seal(tools: list[ToolConfig], previous: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Encrypt secrets for storage. A value that is still the mask keeps what was stored before."""
    before = {t.get("name"): t for t in previous}
    out: list[dict[str, Any]] = []
    for tool in tools:
        data = tool.model_dump()
        old = before.get(tool.name, {})
        data["headers"] = {
            k: (old.get("headers", {}).get(k, "") if v == crypto.MASK else crypto.encrypt(v))
            for k, v in tool.headers.items()
        }
        if tool.dsn is not None:
            data["dsn"] = old.get("dsn", "") if tool.dsn == crypto.MASK else crypto.encrypt(tool.dsn)
        out.append(data)
    return out


def mask(tools: Any) -> Any:
    """For API output: never show a stored secret."""
    if not isinstance(tools, list):
        return tools
    masked = []
    for t in tools:
        t = dict(t)
        t["headers"] = {k: crypto.MASK for k in (t.get("headers") or {})}
        if t.get("dsn"):
            t["dsn"] = crypto.MASK
        masked.append(t)
    return masked


class ToolsOutMixin(BaseModel):
    @field_validator("tools", mode="before", check_fields=False)
    @classmethod
    def _mask(cls, v: Any) -> Any:
        return mask(v)

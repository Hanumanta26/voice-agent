"""Knowledge base requests and responses."""

import uuid

from pydantic import BaseModel, Field


class KbCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class TextAdd(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=500_000)


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=1_000)


class Hit(BaseModel):
    source: str
    text: str
    score: float


class DocumentOut(BaseModel):
    source: str
    chunks: int


class KbOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    embedding_model: str
    documents: list[DocumentOut]

"""Pydantic schemas for responses."""

from pydantic import BaseModel, ConfigDict


class MapShort(BaseModel):
    """Short representation of a map for search results."""

    id: int
    path: str
    folder: str
    variant_name: str
    title: str | None = None
    tags: str | None = None
    anti_tags: str | None = None
    caption: str | None = None
    score: float = 0.0

    model_config = ConfigDict(from_attributes=True)

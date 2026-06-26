"""SQLAlchemy models."""

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text

from .db import Base


class Map(Base):
    """Represents a single map file on disk with metadata."""

    __tablename__ = "maps"

    id = Column(Integer, primary_key=True, index=True)
    path = Column(String, unique=True, nullable=False)
    folder = Column(String, nullable=False, default="")
    variant_name = Column(String, nullable=False, default="")
    file_mtime = Column(Float, nullable=False, default=0.0)
    file_size = Column(Integer, nullable=False, default=0)
    title = Column(String, nullable=True)
    tags = Column(Text, nullable=True)
    anti_tags = Column(Text, nullable=True)
    caption = Column(Text, nullable=True)
    deleted = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    indexed_at = Column(DateTime, nullable=True)

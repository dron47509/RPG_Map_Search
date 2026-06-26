"""Configuration for paths and application settings."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment or .env file."""

    MAPS_ROOT: Path = Field(default_factory=lambda: Path("maps_root"))
    DATA_DIR: Path = Field(default_factory=lambda: Path("data"))
    DB_PATH: Path = Field(default_factory=lambda: Path("data/maps.db"))
    INDEX_PATH: Path = Field(default_factory=lambda: Path("data/vectors_l14_336.faiss"))
    CLIP_MODEL_NAME: str = "ViT-L-14-336"
    CLIP_PRETRAINED: str = "openai"
    CLIP_DEVICE: str = "cpu"
    CLIP_EMBED_DIM: int = 768

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()

# Ensure paths exist for persistence.
settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
settings.MAPS_ROOT.mkdir(parents=True, exist_ok=True)

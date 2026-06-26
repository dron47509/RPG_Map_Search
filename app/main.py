"""FastAPI entrypoint for the map search SPA backend."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import search_router
from app.config import settings
from app.db import Base, SessionLocal, engine
from app.index import index_service
from app.services import rebuild_index_async

app = FastAPI(title="Map Search")


@app.on_event("startup")
def startup_event() -> None:
    """Initialize database and index on startup."""
    Base.metadata.create_all(bind=engine)
    index_service.load_or_create()
    rebuild_index_async()


app.include_router(search_router)
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", include_in_schema=False)
def root() -> FileResponse:
    """Serve the SPA entrypoint."""
    return FileResponse(Path("static/index.html"))

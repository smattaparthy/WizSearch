from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.logging_mw import LoggingMiddleware
from app import (
    auth,
    projects,
    sessions,
    chat,
    files,
    audio,
    export,
    templates,
    admin,
    health
)

# Create FastAPI app
app = FastAPI(
    title="WizSearch API",
    description="A locally hosted, multi-project AI workspace with Azure AI Foundry integration",
    version="1.0.0"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add logging middleware
app.add_middleware(LoggingMiddleware)

# Include routers
app.include_router(auth.router, prefix="/auth", tags=["Authentication"])
app.include_router(templates.router, tags=["Templates"])
app.include_router(projects.router, prefix="/projects", tags=["Projects"])
app.include_router(sessions.router, prefix="/sessions", tags=["Sessions"])
app.include_router(chat.router, tags=["Chat"])
app.include_router(files.router, tags=["Files"])
app.include_router(audio.router, tags=["Audio"])
app.include_router(export.router, tags=["Export/Import"])
app.include_router(admin.router, tags=["Admin"])
app.include_router(health.router, tags=["Health"])


@app.get("/")
def root():
    """Root endpoint."""
    return {
        "app": "WizSearch",
        "version": "1.0.0",
        "description": "AI workspace with local RAG and Azure AI Foundry"
    }

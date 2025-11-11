from fastapi import APIRouter
import httpx
from qdrant_client import QdrantClient

from app.settings import settings

router = APIRouter()


@router.get("/health")
def health():
    """Basic health check."""
    return {"status": "ok"}


@router.get("/health/deps")
def deps_health():
    """Check health of dependencies."""
    problems = []

    # Check Qdrant
    try:
        qc = QdrantClient(url=settings.qdrant_url)
        qc.get_collections()
    except Exception as e:
        problems.append({"service": "qdrant", "error": str(e)})

    # Check embeddings service
    try:
        with httpx.Client(timeout=3) as client:
            r = client.post(settings.embedding_url, json={"text": "ping"})
            r.raise_for_status()
    except Exception as e:
        problems.append({"service": "embeddings", "error": str(e)})

    status = "ok" if not problems else "degraded"

    return {
        "status": status,
        "problems": problems
    }

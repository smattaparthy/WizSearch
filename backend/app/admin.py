from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app import models
from app.deps import require_admin
from app.settings import settings

router = APIRouter()


@router.get("/admin/config")
def get_config(admin: models.User = Depends(require_admin)):
    """Get Azure configuration (admin only, no API key exposed)."""
    return {
        "azure_endpoint": settings.azure_openai_endpoint,
        "azure_api_version": settings.azure_openai_api_version,
        "deployments": {
            "chat": settings.azure_deployment_chat,
            "reasoning": settings.azure_deployment_reasoning,
            "audio": settings.azure_deployment_audio,
        },
        "qdrant_url": settings.qdrant_url,
        "embedding_url": settings.embedding_url
    }


@router.get("/admin/ingestions")
def list_ingestions(
    limit: int = 50,
    admin: models.User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """List recent ingestion jobs (admin only)."""
    jobs = (
        db.query(models.Job)
        .order_by(models.Job.created_at.desc())
        .limit(limit)
        .all()
    )

    return [
        {
            "id": str(j.id),
            "type": j.type,
            "status": j.status,
            "attempts": j.attempts,
            "last_error": j.last_error,
            "created_at": j.created_at.isoformat()
        }
        for j in jobs
    ]


@router.get("/admin/usage")
def get_usage(
    admin: models.User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Get Azure usage statistics (admin only)."""
    # Total calls
    total_calls = db.query(models.AzureCall).count()

    # Calls by model
    calls_by_model = {}
    results = db.query(
        models.AzureCall.model,
        db.func.count(models.AzureCall.id)
    ).group_by(models.AzureCall.model).all()

    for model, count in results:
        calls_by_model[model or "unknown"] = count

    # Top users by call count
    top_users = (
        db.query(
            models.User.username,
            db.func.count(models.AzureCall.id).label("call_count")
        )
        .join(models.AzureCall, models.User.id == models.AzureCall.user_id)
        .group_by(models.User.username)
        .order_by(db.func.count(models.AzureCall.id).desc())
        .limit(10)
        .all()
    )

    # Average duration
    avg_duration = db.query(
        db.func.avg(models.AzureCall.duration_ms)
    ).scalar()

    return {
        "total_calls": total_calls,
        "calls_by_model": calls_by_model,
        "top_users": [
            {"username": u, "calls": c}
            for u, c in top_users
        ],
        "avg_duration_ms": int(avg_duration) if avg_duration else 0
    }


@router.post("/admin/reindex-project/{project_id}")
def reindex_project(
    project_id: str,
    admin: models.User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """Re-ingest all files in a project (admin only)."""
    from app.ingest import ingest_file

    files = db.query(models.File).filter_by(project_id=project_id).all()
    reindexed = 0

    for f in files:
        try:
            ingest_file(f, db)
            reindexed += 1
        except Exception as e:
            print(f"Failed to reindex file {f.id}: {e}")

    return {"reindexed": reindexed, "total": len(files)}

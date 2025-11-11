from fastapi import APIRouter, UploadFile, File as FFile, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
from pathlib import Path
import uuid

from app.db import get_db
from app import models
from app.deps import ensure_project_member

router = APIRouter()

UPLOAD_DIR = Path("/data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


class AudioResponse(BaseModel):
    job_id: str
    status: str


@router.post("/projects/{project_id}/audio", response_model=AudioResponse)
async def upload_audio(
    project_id: str,
    upload: UploadFile = FFile(...),
    project: models.Project = Depends(ensure_project_member),
    db: Session = Depends(get_db)
):
    """Upload audio for transcription."""
    audio_id = uuid.uuid4()
    dest = UPLOAD_DIR / f"audio_{audio_id}_{upload.filename}"

    # Save audio file
    with dest.open("wb") as f:
        content = await upload.read()
        f.write(content)

    # Create transcription job
    job = models.Job(
        type="transcribe_audio",
        payload={
            "audio_path": str(dest),
            "project_id": str(project.id),
            "filename": upload.filename
        },
        status="pending"
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    return AudioResponse(
        job_id=str(job.id),
        status="pending"
    )

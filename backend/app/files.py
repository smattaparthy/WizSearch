from fastapi import APIRouter, UploadFile, File as FFile, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from pathlib import Path
import uuid
import json

from app.db import get_db
from app import models
from app.deps import get_current_user, ensure_project_member
from app.ingest import ingest_file

router = APIRouter()

UPLOAD_DIR = Path("/data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


class FileResponse(BaseModel):
    id: str
    filename: str
    mime_type: str | None
    tags: list[str]
    color: str
    status: str
    source: str
    created_at: str


class FileUpdate(BaseModel):
    tags: list[str] | None = None
    color: str | None = None


@router.post("/projects/{project_id}/files", response_model=FileResponse)
async def upload_file(
    project_id: str,
    upload: UploadFile = FFile(...),
    project: models.Project = Depends(ensure_project_member),
    db: Session = Depends(get_db)
):
    """Upload a file to a project."""
    file_id = uuid.uuid4()
    dest = UPLOAD_DIR / f"{file_id}_{upload.filename}"

    # Save file
    with dest.open("wb") as f:
        content = await upload.read()
        f.write(content)

    # Create file record
    file_row = models.File(
        id=file_id,
        project_id=project.id,
        filename=upload.filename,
        storage_path=str(dest),
        mime_type=upload.content_type,
        status="processing"
    )
    db.add(file_row)
    db.commit()
    db.refresh(file_row)

    # Create ingestion job
    job = models.Job(
        type="ingest_file",
        payload={"file_id": str(file_id)},
        status="pending"
    )
    db.add(job)
    db.commit()

    return FileResponse(
        id=str(file_row.id),
        filename=file_row.filename,
        mime_type=file_row.mime_type,
        tags=file_row.tags or [],
        color=file_row.color,
        status=file_row.status,
        source=file_row.source,
        created_at=file_row.created_at.isoformat()
    )


@router.get("/projects/{project_id}/files", response_model=list[FileResponse])
def list_files(
    project_id: str,
    project: models.Project = Depends(ensure_project_member),
    db: Session = Depends(get_db)
):
    """List all files in a project."""
    files = (
        db.query(models.File)
        .filter_by(project_id=project_id)
        .order_by(models.File.created_at.desc())
        .all()
    )

    return [
        FileResponse(
            id=str(f.id),
            filename=f.filename,
            mime_type=f.mime_type,
            tags=f.tags or [],
            color=f.color,
            status=f.status,
            source=f.source,
            created_at=f.created_at.isoformat()
        )
        for f in files
    ]


@router.patch("/files/{file_id}", response_model=FileResponse)
def update_file(
    file_id: str,
    payload: FileUpdate,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update file metadata (tags, color)."""
    file_row = db.query(models.File).filter_by(id=file_id).first()
    if not file_row:
        raise HTTPException(status_code=404, detail="File not found")

    # Check project ownership
    project = db.query(models.Project).filter_by(id=file_row.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    is_owner = project.user_id == user.id
    is_member = (
        db.query(models.ProjectMember)
        .filter_by(project_id=project.id, user_id=user.id)
        .first() is not None
    )

    if not is_owner and not is_member:
        raise HTTPException(status_code=403, detail="Not authorized")

    if payload.tags is not None:
        file_row.tags = payload.tags
    if payload.color is not None:
        file_row.color = payload.color

    db.add(file_row)
    db.commit()
    db.refresh(file_row)

    return FileResponse(
        id=str(file_row.id),
        filename=file_row.filename,
        mime_type=file_row.mime_type,
        tags=file_row.tags or [],
        color=file_row.color,
        status=file_row.status,
        source=file_row.source,
        created_at=file_row.created_at.isoformat()
    )


@router.get("/files/{file_id}/download")
def download_file(
    file_id: str,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Download the original file."""
    file_row = db.query(models.File).filter_by(id=file_id).first()
    if not file_row:
        raise HTTPException(status_code=404, detail="File not found")

    # Check project ownership
    project = db.query(models.Project).filter_by(id=file_row.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    is_owner = project.user_id == user.id
    is_member = (
        db.query(models.ProjectMember)
        .filter_by(project_id=project.id, user_id=user.id)
        .first() is not None
    )

    if not is_owner and not is_member:
        raise HTTPException(status_code=403, detail="Not authorized")

    path = Path(file_row.storage_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")

    return FileResponse(path, filename=file_row.filename)


@router.get("/files/{file_id}/meta", response_model=FileResponse)
def get_file_meta(
    file_id: str,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get file metadata."""
    file_row = db.query(models.File).filter_by(id=file_id).first()
    if not file_row:
        raise HTTPException(status_code=404, detail="File not found")

    # Check project ownership
    project = db.query(models.Project).filter_by(id=file_row.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    is_owner = project.user_id == user.id
    is_member = (
        db.query(models.ProjectMember)
        .filter_by(project_id=project.id, user_id=user.id)
        .first() is not None
    )

    if not is_owner and not is_member:
        raise HTTPException(status_code=403, detail="Not authorized")

    return FileResponse(
        id=str(file_row.id),
        filename=file_row.filename,
        mime_type=file_row.mime_type,
        tags=file_row.tags or [],
        color=file_row.color,
        status=file_row.status,
        source=file_row.source,
        created_at=file_row.created_at.isoformat()
    )

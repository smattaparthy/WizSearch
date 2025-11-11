from fastapi import APIRouter, UploadFile, File as FFile, Depends, HTTPException
from fastapi.responses import FileResponse as FastAPIFileResponse
from sqlalchemy.orm import Session
from pathlib import Path
import shutil
import json
import uuid
import tempfile
import zipfile

from app.db import get_db
from app import models
from app.deps import get_current_user, ensure_project_owner
from app.ingest import ingest_file

router = APIRouter()

EXPORT_DIR = Path("/data/exports")
EXPORT_DIR.mkdir(parents=True, exist_ok=True)


@router.get("/projects/{project_id}/export")
def export_project(
    project_id: str,
    project: models.Project = Depends(ensure_project_owner),
    db: Session = Depends(get_db)
):
    """Export a project as a ZIP file."""
    tmpdir = EXPORT_DIR / str(uuid.uuid4())
    tmpdir.mkdir(parents=True, exist_ok=True)

    # Export project metadata
    proj_json = {
        "id": str(project.id),
        "name": project.name,
        "project_instructions": project.project_instructions,
        "default_tags": project.default_tags or [],
        "default_use_reasoning": project.default_use_reasoning,
        "rag_top_k": project.rag_top_k
    }
    (tmpdir / "project.json").write_text(json.dumps(proj_json, indent=2))

    # Export sessions
    sessions = db.query(models.Session).filter_by(project_id=project.id).all()
    sessions_dir = tmpdir / "sessions"
    sessions_dir.mkdir()

    for s in sessions:
        msgs = (
            db.query(models.Message)
            .filter_by(session_id=s.id)
            .order_by(models.Message.created_at.asc())
            .all()
        )
        mjson = [{"role": m.role, "content": m.content} for m in msgs]
        (sessions_dir / f"{s.id}.json").write_text(
            json.dumps({
                "id": str(s.id),
                "title": s.title,
                "messages": mjson
            }, indent=2)
        )

    # Export files metadata
    files = db.query(models.File).filter_by(project_id=project.id).all()
    (tmpdir / "files.json").write_text(
        json.dumps([
            {
                "id": str(f.id),
                "filename": f.filename,
                "tags": f.tags or [],
                "color": f.color,
                "status": f.status,
                "source": f.source
            }
            for f in files
        ], indent=2)
    )

    # Create ZIP
    zip_path = EXPORT_DIR / f"{project.id}.zip"
    shutil.make_archive(
        str(zip_path).removesuffix(".zip"),
        "zip",
        tmpdir
    )

    # Cleanup temp dir
    shutil.rmtree(tmpdir)

    return FastAPIFileResponse(
        zip_path,
        filename=f"{project.name}.zip",
        media_type="application/zip"
    )


@router.post("/projects/import")
async def import_project(
    archive: UploadFile = FFile(...),
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Import a project from a ZIP file."""
    tmpdir = Path(tempfile.mkdtemp())
    zpath = tmpdir / archive.filename

    # Save uploaded ZIP
    with zpath.open("wb") as f:
        content = await archive.read()
        f.write(content)

    # Extract ZIP
    with zipfile.ZipFile(zpath, "r") as zf:
        zf.extractall(tmpdir)

    # Read project metadata
    project_json = json.loads((tmpdir / "project.json").read_text())

    # Create new project
    new_project = models.Project(
        id=uuid.uuid4(),
        user_id=user.id,
        name=project_json.get("name", "Imported project"),
        project_instructions=project_json.get("project_instructions", ""),
        default_tags=project_json.get("default_tags", []),
        default_use_reasoning=project_json.get("default_use_reasoning", False),
        rag_top_k=project_json.get("rag_top_k", 5)
    )
    db.add(new_project)
    db.commit()
    db.refresh(new_project)

    # Import sessions
    sessions_dir = tmpdir / "sessions"
    if sessions_dir.exists():
        for sfile in sessions_dir.glob("*.json"):
            sjson = json.loads(sfile.read_text())
            sess = models.Session(
                id=uuid.uuid4(),
                project_id=new_project.id,
                title=sjson.get("title", "Imported session")
            )
            db.add(sess)
            db.commit()
            db.refresh(sess)

            # Import messages
            for m in sjson.get("messages", []):
                msg = models.Message(
                    id=uuid.uuid4(),
                    session_id=sess.id,
                    role=m["role"],
                    content=m["content"]
                )
                db.add(msg)
            db.commit()

    # Import files metadata
    files_json_path = tmpdir / "files.json"
    if files_json_path.exists():
        files_meta = json.loads(files_json_path.read_text())
        for fm in files_meta:
            f = models.File(
                id=uuid.uuid4(),
                project_id=new_project.id,
                filename=fm["filename"],
                storage_path="",
                mime_type=None,
                tags=fm.get("tags", []),
                color=fm.get("color", "#38BDF8"),
                status="missing",
                source=fm.get("source", "upload")
            )
            db.add(f)
        db.commit()

    # Cleanup
    shutil.rmtree(tmpdir)

    return {"project_id": str(new_project.id)}

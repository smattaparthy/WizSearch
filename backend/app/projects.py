from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.db import get_db
from app import models
from app.deps import get_current_user, ensure_project_owner, ensure_project_member

router = APIRouter()


class ProjectCreate(BaseModel):
    name: str
    project_instructions: str = ""
    default_tags: list[str] = []
    default_use_reasoning: bool = False
    rag_top_k: int = 5


class ProjectUpdate(BaseModel):
    name: str | None = None
    project_instructions: str | None = None
    default_tags: list[str] | None = None
    default_use_reasoning: bool | None = None
    rag_top_k: int | None = None


class ProjectResponse(BaseModel):
    id: str
    name: str
    project_instructions: str
    default_tags: list[str]
    default_use_reasoning: bool
    rag_top_k: int
    created_at: str


class MemberAdd(BaseModel):
    username: str
    role: str = "editor"


@router.post("/", response_model=ProjectResponse)
def create_project(
    payload: ProjectCreate,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new project."""
    project = models.Project(
        user_id=user.id,
        name=payload.name,
        project_instructions=payload.project_instructions,
        default_tags=payload.default_tags,
        default_use_reasoning=payload.default_use_reasoning,
        rag_top_k=payload.rag_top_k
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    return ProjectResponse(
        id=str(project.id),
        name=project.name,
        project_instructions=project.project_instructions,
        default_tags=project.default_tags or [],
        default_use_reasoning=project.default_use_reasoning,
        rag_top_k=project.rag_top_k,
        created_at=project.created_at.isoformat()
    )


@router.get("/", response_model=list[ProjectResponse])
def list_projects(
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all projects owned by or shared with the user."""
    # Get owned projects
    owned = db.query(models.Project).filter_by(user_id=user.id).all()

    # Get shared projects
    member_projects = (
        db.query(models.Project)
        .join(models.ProjectMember)
        .filter(models.ProjectMember.user_id == user.id)
        .all()
    )

    all_projects = owned + member_projects

    return [
        ProjectResponse(
            id=str(p.id),
            name=p.name,
            project_instructions=p.project_instructions,
            default_tags=p.default_tags or [],
            default_use_reasoning=p.default_use_reasoning,
            rag_top_k=p.rag_top_k,
            created_at=p.created_at.isoformat()
        )
        for p in all_projects
    ]


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project: models.Project = Depends(ensure_project_member)
):
    """Get a single project by ID."""
    return ProjectResponse(
        id=str(project.id),
        name=project.name,
        project_instructions=project.project_instructions,
        default_tags=project.default_tags or [],
        default_use_reasoning=project.default_use_reasoning,
        rag_top_k=project.rag_top_k,
        created_at=project.created_at.isoformat()
    )


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(
    payload: ProjectUpdate,
    project: models.Project = Depends(ensure_project_owner),
    db: Session = Depends(get_db)
):
    """Update a project."""
    if payload.name is not None:
        project.name = payload.name
    if payload.project_instructions is not None:
        project.project_instructions = payload.project_instructions
    if payload.default_tags is not None:
        project.default_tags = payload.default_tags
    if payload.default_use_reasoning is not None:
        project.default_use_reasoning = payload.default_use_reasoning
    if payload.rag_top_k is not None:
        project.rag_top_k = payload.rag_top_k

    db.add(project)
    db.commit()
    db.refresh(project)

    return ProjectResponse(
        id=str(project.id),
        name=project.name,
        project_instructions=project.project_instructions,
        default_tags=project.default_tags or [],
        default_use_reasoning=project.default_use_reasoning,
        rag_top_k=project.rag_top_k,
        created_at=project.created_at.isoformat()
    )


@router.delete("/{project_id}")
def delete_project(
    project: models.Project = Depends(ensure_project_owner),
    db: Session = Depends(get_db)
):
    """Delete a project and all its data."""
    db.delete(project)
    db.commit()
    return {"status": "deleted"}


@router.post("/{project_id}/members")
def add_member(
    project_id: str,
    payload: MemberAdd,
    project: models.Project = Depends(ensure_project_owner),
    db: Session = Depends(get_db)
):
    """Add a member to a project."""
    target_user = db.query(models.User).filter_by(username=payload.username).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    # Check if already a member
    existing = (
        db.query(models.ProjectMember)
        .filter_by(project_id=project.id, user_id=target_user.id)
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="User is already a member")

    member = models.ProjectMember(
        project_id=project.id,
        user_id=target_user.id,
        role=payload.role
    )
    db.add(member)
    db.commit()

    return {"status": "added"}


@router.get("/{project_id}/stats")
def get_project_stats(
    project: models.Project = Depends(ensure_project_member),
    db: Session = Depends(get_db)
):
    """Get project statistics."""
    files_count = db.query(models.File).filter_by(project_id=project.id).count()
    sessions_count = db.query(models.Session).filter_by(project_id=project.id).count()
    messages_count = (
        db.query(models.Message)
        .join(models.Session)
        .filter(models.Session.project_id == project.id)
        .count()
    )

    # Collect tag counts
    files = db.query(models.File).filter_by(project_id=project.id).all()
    tag_counts = {}
    for f in files:
        if f.tags:
            for tag in f.tags:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1

    return {
        "files": files_count,
        "sessions": sessions_count,
        "messages": messages_count,
        "tags": tag_counts
    }

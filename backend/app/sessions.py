from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.db import get_db
from app import models
from app.deps import get_current_user, ensure_project_member, ensure_session_owner

router = APIRouter()


class SessionCreate(BaseModel):
    project_id: str
    title: str = "New session"


class SessionResponse(BaseModel):
    id: str
    project_id: str
    title: str
    created_at: str


class MessageResponse(BaseModel):
    id: str
    role: str
    content: str
    created_at: str


class SessionDetailResponse(BaseModel):
    session: SessionResponse
    messages: list[MessageResponse]


@router.post("/", response_model=SessionResponse)
def create_session(
    payload: SessionCreate,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new chat session in a project."""
    # Verify project access
    project = (
        db.query(models.Project)
        .filter_by(id=payload.project_id)
        .first()
    )

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Check if user is owner or member
    is_owner = project.user_id == user.id
    is_member = (
        db.query(models.ProjectMember)
        .filter_by(project_id=project.id, user_id=user.id)
        .first() is not None
    )

    if not is_owner and not is_member:
        raise HTTPException(status_code=403, detail="Not a project member")

    session = models.Session(
        project_id=payload.project_id,
        title=payload.title
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    return SessionResponse(
        id=str(session.id),
        project_id=str(session.project_id),
        title=session.title,
        created_at=session.created_at.isoformat()
    )


@router.get("/projects/{project_id}/sessions", response_model=list[SessionResponse])
def list_project_sessions(
    project_id: str,
    project: models.Project = Depends(ensure_project_member),
    db: Session = Depends(get_db)
):
    """List all sessions for a project."""
    sessions = (
        db.query(models.Session)
        .filter_by(project_id=project_id)
        .order_by(models.Session.created_at.desc())
        .all()
    )

    return [
        SessionResponse(
            id=str(s.id),
            project_id=str(s.project_id),
            title=s.title,
            created_at=s.created_at.isoformat()
        )
        for s in sessions
    ]


@router.get("/{session_id}", response_model=SessionDetailResponse)
def get_session(
    session: models.Session = Depends(ensure_session_owner),
    db: Session = Depends(get_db)
):
    """Get a session with all its messages."""
    messages = (
        db.query(models.Message)
        .filter_by(session_id=session.id)
        .order_by(models.Message.created_at.asc())
        .all()
    )

    return SessionDetailResponse(
        session=SessionResponse(
            id=str(session.id),
            project_id=str(session.project_id),
            title=session.title,
            created_at=session.created_at.isoformat()
        ),
        messages=[
            MessageResponse(
                id=str(m.id),
                role=m.role,
                content=m.content,
                created_at=m.created_at.isoformat()
            )
            for m in messages
        ]
    )

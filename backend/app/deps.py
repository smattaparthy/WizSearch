from fastapi import Header, Depends, HTTPException
from sqlalchemy.orm import Session
from app.auth import get_user_from_token_db
from app.db import get_db
from app import models


def get_current_user(
    authorization: str = Header(...),
    db: Session = Depends(get_db)
) -> models.User:
    """Dependency to get the current authenticated user."""
    return get_user_from_token_db(authorization, db)


def ensure_project_owner(
    project_id: str,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> models.Project:
    """Ensure the current user owns the project."""
    project = db.query(models.Project).filter_by(id=project_id, user_id=user.id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found or not yours")
    return project


def ensure_project_member(
    project_id: str,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> models.Project:
    """Ensure the current user is a member of the project (owner or added member)."""
    project = db.query(models.Project).filter_by(id=project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Check if owner
    if project.user_id == user.id:
        return project

    # Check if member
    member = (
        db.query(models.ProjectMember)
        .filter_by(project_id=project_id, user_id=user.id)
        .first()
    )
    if not member:
        raise HTTPException(status_code=403, detail="Not a project member")

    return project


def ensure_session_owner(
    session_id: str,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> models.Session:
    """Ensure the current user owns the session's project."""
    session = (
        db.query(models.Session)
        .join(models.Project, models.Session.project_id == models.Project.id)
        .filter(models.Session.id == session_id, models.Project.user_id == user.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Session not found or not yours")
    return session


def require_admin(user: models.User = Depends(get_current_user)):
    """Ensure the current user is an admin."""
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user

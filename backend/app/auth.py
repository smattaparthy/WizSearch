from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
import uuid

from app.db import get_db
from app import models

router = APIRouter()


class TempUserCreate(BaseModel):
    username: str


class TempUserResponse(BaseModel):
    token: str
    user_id: str
    username: str


@router.post("/temp", response_model=TempUserResponse)
def create_temp_user(payload: TempUserCreate, db: Session = Depends(get_db)):
    """Create a temporary user with a token for MVP authentication."""
    token = str(uuid.uuid4())
    user = models.User(
        username=payload.username,
        token=token,
        global_instructions=""
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    return TempUserResponse(
        token=token,
        user_id=str(user.id),
        username=user.username
    )


def get_user_from_token_db(authorization: str, db: Session) -> models.User:
    """Extract and validate user from Bearer token."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid authorization header")

    token = authorization.replace("Bearer ", "")
    user = db.query(models.User).filter_by(token=token).first()

    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    return user

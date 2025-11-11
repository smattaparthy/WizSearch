from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
import time

from app.db import get_db
from app import models
from app.deps import get_current_user
from app.azure_client import azure_chat
from app import rag
from app.rate_limit import check_rate

router = APIRouter()


class ChatRequest(BaseModel):
    session_id: str
    message: str
    use_reasoning: bool = False
    tags: list[str] | None = None


class ChatResponse(BaseModel):
    answer: str
    used_chunks: list[dict] | None = None


@router.post("/chat", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    authorization: str = Depends(lambda: None),  # Get from dependency
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Send a message to the AI and get a response.
    Uses project-scoped RAG and Azure OpenAI.
    """
    # Rate limiting
    check_rate(user.token)

    # Get session and verify access
    session = db.query(models.Session).filter_by(id=req.session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    # Get project
    project = db.query(models.Project).filter_by(id=session.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Verify access to project
    is_owner = project.user_id == user.id
    is_member = (
        db.query(models.ProjectMember)
        .filter_by(project_id=project.id, user_id=user.id)
        .first() is not None
    )

    if not is_owner and not is_member:
        raise HTTPException(status_code=403, detail="Not a project member")

    # Get chat history
    history = (
        db.query(models.Message)
        .filter_by(session_id=session.id)
        .order_by(models.Message.created_at.asc())
        .all()
    )

    # Determine tags and settings
    tags = req.tags or project.default_tags or []
    use_reasoning = req.use_reasoning or project.default_use_reasoning
    top_k = project.rag_top_k or 5

    # Retrieve context from RAG
    contexts = rag.retrieve(
        project_id=str(project.id),
        query=req.message,
        tags=tags if tags else None,
        top_k=top_k
    )

    # Build messages for Azure
    messages = [
        {"role": "system", "content": "You are WizSearch, an AI assistant that helps users with their documents and projects."}
    ]

    # Add global instructions
    if user.global_instructions:
        messages.append({"role": "system", "content": user.global_instructions})

    # Add project instructions
    if project.project_instructions:
        messages.append({"role": "system", "content": project.project_instructions})

    # Add chat history
    for msg in history:
        messages.append({"role": msg.role, "content": msg.content})

    # Add context from RAG
    if contexts:
        context_text = rag.build_context_message(contexts)
        messages.append({
            "role": "system",
            "content": f"Relevant documents:\n\n{context_text}"
        })

    # Add user message
    messages.append({"role": "user", "content": req.message})

    # Call Azure
    start = time.time()
    try:
        assistant_text = await azure_chat(messages, reasoning=use_reasoning)
    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=f"Azure LLM call failed: {str(e)}"
        )

    duration_ms = int((time.time() - start) * 1000)

    # Save messages
    user_msg = models.Message(
        session_id=session.id,
        role="user",
        content=req.message
    )
    assistant_msg = models.Message(
        session_id=session.id,
        role="assistant",
        content=assistant_text
    )
    db.add(user_msg)
    db.add(assistant_msg)
    db.commit()

    # Save chat run
    chat_run = models.ChatRun(
        session_id=session.id,
        user_message=req.message,
        assistant_message=assistant_text,
        used_chunks=[
            {
                "text": c["text"][:200],
                "file_id": c["file_id"],
                "source_name": c.get("source_name", "unknown")
            }
            for c in contexts
        ],
        azure_duration_ms=duration_ms
    )
    db.add(chat_run)

    # Log Azure call
    azure_call = models.AzureCall(
        user_id=user.id,
        project_id=project.id,
        model="gpt-5" if use_reasoning else "gpt-5-mini",
        duration_ms=duration_ms,
        input_chars=sum(len(m.get("content", "")) for m in messages),
        output_chars=len(assistant_text)
    )
    db.add(azure_call)
    db.commit()

    return ChatResponse(
        answer=assistant_text,
        used_chunks=[
            {
                "file_id": c["file_id"],
                "source_name": c.get("source_name", "unknown")
            }
            for c in contexts
        ] if contexts else None
    )

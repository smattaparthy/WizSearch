from fastapi import APIRouter

router = APIRouter()

TEMPLATES = [
    {
        "id": "research",
        "name": "Research space",
        "project_instructions": (
            "You are helping with research. Prefer summarization, source listing, and chronological ordering. "
            "When user mentions tags, retrieve only those documents."
        ),
        "default_tags": ["research", "summary"],
        "default_use_reasoning": False,
        "rag_top_k": 5
    },
    {
        "id": "engineering",
        "name": "Engineering / Architecture",
        "project_instructions": (
            "You are documenting and explaining software architecture. Prefer documents tagged 'architecture'. "
            "Use bullet points and code blocks when needed."
        ),
        "default_tags": ["architecture", "ops"],
        "default_use_reasoning": False,
        "rag_top_k": 7
    },
    {
        "id": "ops",
        "name": "Operations / SOPs",
        "project_instructions": (
            "You are answering using internal SOPs. Prefer latest documents. Always mention if a document was older."
        ),
        "default_tags": ["ops", "sop"],
        "default_use_reasoning": False,
        "rag_top_k": 5
    },
]


@router.get("/project-templates")
def list_templates():
    """List available project templates."""
    return TEMPLATES

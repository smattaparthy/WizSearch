from fastapi import FastAPI
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="WizSearch Embeddings Service")

# Load model on startup
logger.info("Loading embedding model: all-MiniLM-L6-v2...")
model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
logger.info("Model loaded successfully!")


class EmbedRequest(BaseModel):
    text: str


class EmbedResponse(BaseModel):
    embedding: list[float]


@app.post("/embed", response_model=EmbedResponse)
def embed(req: EmbedRequest):
    """Generate embeddings for text."""
    try:
        vec = model.encode(req.text).tolist()
        return EmbedResponse(embedding=vec)
    except Exception as e:
        logger.error(f"Embedding error: {e}")
        raise


@app.get("/health")
def health():
    """Health check endpoint."""
    return {"status": "ok", "model": "all-MiniLM-L6-v2", "dimensions": 384}

from qdrant_client import QdrantClient
from qdrant_client.models import (
    PointStruct,
    VectorParams,
    Distance,
    Filter,
    FieldCondition,
    MatchAny,
    MatchValue
)
import httpx
import uuid
from app.settings import settings

COLLECTION = "wizsearch_docs"

# Initialize Qdrant client
client = QdrantClient(url=settings.qdrant_url)


def init_collection():
    """Initialize the Qdrant collection if it doesn't exist."""
    collections = [c.name for c in client.get_collections().collections]
    if COLLECTION not in collections:
        client.create_collection(
            collection_name=COLLECTION,
            vectors_config=VectorParams(size=384, distance=Distance.COSINE)
        )


def embed_text(text: str) -> list[float]:
    """
    Get embeddings for text using the local embedding service.

    Args:
        text: Text to embed

    Returns:
        List of floats representing the embedding vector
    """
    try:
        with httpx.Client(timeout=30) as http_client:
            r = http_client.post(settings.embedding_url, json={"text": text})
            r.raise_for_status()
            return r.json()["embedding"]
    except Exception as e:
        # Fallback: return zero vector if embedding service is down
        print(f"Embedding service error: {e}")
        return [0.0] * 384


def upsert_chunks(
    project_id: str,
    file_id: str,
    chunks: list[str],
    tags: list[str],
    source_name: str
):
    """
    Upsert text chunks into Qdrant.

    Args:
        project_id: UUID of the project
        file_id: UUID of the file
        chunks: List of text chunks
        tags: List of tags for filtering
        source_name: Original filename
    """
    points = []

    for chunk in chunks:
        vec = embed_text(chunk)
        points.append(
            PointStruct(
                id=str(uuid.uuid4()),
                vector=vec,
                payload={
                    "project_id": project_id,
                    "file_id": file_id,
                    "tags": tags,
                    "text": chunk,
                    "source_name": source_name
                }
            )
        )

    if points:
        client.upsert(collection_name=COLLECTION, points=points)


def search(
    project_id: str,
    query: str,
    tags: list[str] | None = None,
    top_k: int = 5
) -> list[dict]:
    """
    Search for relevant chunks in Qdrant.

    Args:
        project_id: UUID of the project
        query: Search query text
        tags: Optional list of tags to filter by
        top_k: Number of results to return

    Returns:
        List of dicts with 'text', 'file_id', 'source_name'
    """
    query_vec = embed_text(query)

    # Build filter
    must = [FieldCondition(key="project_id", match=MatchValue(value=project_id))]
    if tags:
        must.append(FieldCondition(key="tags", match=MatchAny(any=tags)))

    flt = Filter(must=must)

    try:
        results = client.search(
            collection_name=COLLECTION,
            query_vector=query_vec,
            query_filter=flt,
            limit=top_k
        )

        return [
            {
                "text": r.payload["text"],
                "file_id": r.payload["file_id"],
                "source_name": r.payload.get("source_name", "unknown")
            }
            for r in results
        ]
    except Exception as e:
        print(f"Qdrant search error: {e}")
        return []


# Initialize collection on import
try:
    init_collection()
except Exception as e:
    print(f"Failed to initialize Qdrant collection: {e}")

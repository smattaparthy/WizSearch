from app import vector


def retrieve(
    project_id: str,
    query: str,
    tags: list[str] | None = None,
    top_k: int = 5
) -> list[dict]:
    """
    Retrieve relevant document chunks for a query.

    Args:
        project_id: UUID of the project
        query: User's query text
        tags: Optional list of tags to filter by
        top_k: Number of chunks to retrieve

    Returns:
        List of dicts with 'text', 'file_id', 'source_name'
    """
    return vector.search(project_id, query, tags, top_k)


def build_context_message(contexts: list[dict], max_chars: int = 2000) -> str:
    """
    Build a context message from retrieved chunks, respecting max length.

    Args:
        contexts: List of context dicts from retrieve()
        max_chars: Maximum characters to include

    Returns:
        Formatted context string
    """
    if not contexts:
        return ""

    out = []
    total = 0

    for c in contexts:
        text = c["text"]
        source = c.get("source_name", "unknown")

        # Add source prefix
        chunk_text = f"[{source}]\n{text}"

        if total + len(chunk_text) > max_chars:
            # Truncate this chunk
            remaining = max_chars - total
            if remaining > 50:  # Only add if meaningful space left
                chunk_text = chunk_text[:remaining] + "..."
                out.append(chunk_text)
            break

        out.append(chunk_text)
        total += len(chunk_text)

        if total >= max_chars:
            break

    return "\n\n---\n\n".join(out)

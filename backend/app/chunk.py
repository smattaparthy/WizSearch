def chunk_text(text: str, max_chars: int = 1200, overlap: int = 200) -> list[str]:
    """
    Split text into overlapping chunks.

    Args:
        text: Text to chunk
        max_chars: Maximum characters per chunk
        overlap: Number of characters to overlap between chunks

    Returns:
        List of text chunks
    """
    if not text or not text.strip():
        return []

    chunks = []
    start = 0
    length = len(text)

    while start < length:
        end = start + max_chars
        chunk = text[start:end]

        # Don't add empty chunks
        if chunk.strip():
            chunks.append(chunk)

        # Move to next chunk with overlap
        start = end - overlap
        if start >= length:
            break

    return chunks

from pathlib import Path
from sqlalchemy.orm import Session
from app import models, vector
from app.text_extract import extract_text
from app.chunk import chunk_text


def ingest_file(file_row: models.File, db: Session):
    """
    Ingest a file: extract text, chunk, embed, and upsert to vector DB.

    Args:
        file_row: The File model instance
        db: Database session
    """
    try:
        path = Path(file_row.storage_path)

        if not path.exists():
            file_row.status = "failed"
            db.add(file_row)
            db.commit()
            return

        # Extract text
        text = extract_text(path, file_row.mime_type)

        if not text or not text.strip():
            file_row.status = "failed"
            db.add(file_row)
            db.commit()
            return

        # Chunk text
        chunks = chunk_text(text)

        if not chunks:
            file_row.status = "failed"
            db.add(file_row)
            db.commit()
            return

        # Upsert to Qdrant
        vector.upsert_chunks(
            project_id=str(file_row.project_id),
            file_id=str(file_row.id),
            chunks=chunks,
            tags=file_row.tags or [],
            source_name=file_row.filename
        )

        # Mark as ingested
        file_row.status = "ingested"
        db.add(file_row)
        db.commit()

    except Exception as e:
        print(f"Ingestion error for file {file_row.id}: {e}")
        file_row.status = "failed"
        db.add(file_row)
        db.commit()

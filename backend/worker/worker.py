import time
import sys
import os
from pathlib import Path
import asyncio

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from sqlalchemy.orm import sessionmaker
from app.db import engine
from app import models
from app.ingest import ingest_file
from app.azure_client import azure_transcribe_audio
from app.audio_utils import split_audio

SessionLocal = sessionmaker(bind=engine)


async def process_transcribe_audio(payload: dict, db):
    """Process audio transcription job."""
    audio_path = Path(payload["audio_path"])
    project_id = payload["project_id"]
    filename = payload["filename"]

    if not audio_path.exists():
        raise Exception("Audio file not found")

    # Split audio into chunks if needed
    parts = split_audio(audio_path, chunk_seconds=300)

    # Transcribe each part
    transcripts = []
    for part in parts:
        audio_bytes = part.read_bytes()
        text = await azure_transcribe_audio(audio_bytes, part.name)
        transcripts.append(text)

    # Combine transcripts
    full_transcript = "\n\n".join(transcripts)

    # Create transcript file
    transcript_path = audio_path.parent / f"{audio_path.stem}_transcript.txt"
    transcript_path.write_text(full_transcript)

    # Create file record
    file_row = models.File(
        project_id=project_id,
        filename=f"{filename}.transcript.txt",
        storage_path=str(transcript_path),
        mime_type="text/plain",
        tags=["transcript"],
        status="processing",
        source="audio_transcript"
    )
    db.add(file_row)
    db.commit()
    db.refresh(file_row)

    # Ingest transcript
    ingest_file(file_row, db)

    # Cleanup audio chunks if split
    if len(parts) > 1:
        for part in parts:
            if part != audio_path:
                part.unlink()


def process_job(job: models.Job, db):
    """Process a single job."""
    try:
        if job.type == "ingest_file":
            file_id = job.payload["file_id"]
            file_row = db.query(models.File).filter_by(id=file_id).first()
            if file_row:
                ingest_file(file_row, db)

        elif job.type == "transcribe_audio":
            # Run async function
            asyncio.run(process_transcribe_audio(job.payload, db))

        # Mark job as done
        job.status = "done"
        db.add(job)
        db.commit()
        print(f"✓ Job {job.id} completed: {job.type}")

    except Exception as e:
        print(f"✗ Job {job.id} failed: {str(e)}")
        job.attempts += 1
        job.last_error = str(e)

        if job.attempts >= 3:
            job.status = "failed"
        else:
            job.status = "pending"

        db.add(job)
        db.commit()


def main():
    """Main worker loop."""
    print("WizSearch Worker started...")

    while True:
        db = SessionLocal()

        try:
            # Get next pending job
            job = (
                db.query(models.Job)
                .filter_by(status="pending")
                .order_by(models.Job.created_at.asc())
                .first()
            )

            if not job:
                db.close()
                time.sleep(2)
                continue

            # Mark as running
            job.status = "running"
            db.add(job)
            db.commit()
            db.refresh(job)

            print(f"→ Processing job {job.id}: {job.type}")

            # Process the job
            process_job(job, db)

        except Exception as e:
            print(f"Worker error: {e}")

        finally:
            db.close()


if __name__ == "__main__":
    main()

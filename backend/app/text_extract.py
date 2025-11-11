from pathlib import Path


def extract_text(path: Path, mime: str | None) -> str:
    """
    Extract text from a file based on its type.

    Args:
        path: Path to the file
        mime: MIME type of the file

    Returns:
        Extracted text content
    """
    suffix = path.suffix.lower()

    # PDF
    if mime == "application/pdf" or suffix == ".pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
            return text
        except Exception as e:
            print(f"PDF extraction error: {e}")
            return ""

    # DOCX
    elif mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document" or suffix == ".docx":
        try:
            from docx import Document
            doc = Document(str(path))
            text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
            return text
        except Exception as e:
            print(f"DOCX extraction error: {e}")
            return ""

    # Markdown and plain text
    elif suffix in [".md", ".txt", ".markdown"]:
        try:
            return path.read_text(errors="ignore")
        except Exception as e:
            print(f"Text file reading error: {e}")
            return ""

    # Default: try to read as text
    else:
        try:
            return path.read_text(errors="ignore")
        except Exception as e:
            print(f"Default text extraction error: {e}")
            return ""

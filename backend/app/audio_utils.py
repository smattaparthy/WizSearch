import subprocess
from pathlib import Path


def split_audio(path: Path, chunk_seconds: int = 300) -> list[Path]:
    """
    Split audio into chunks using ffmpeg.

    Args:
        path: Path to audio file
        chunk_seconds: Length of each chunk in seconds (default 5 minutes)

    Returns:
        List of paths to chunk files
    """
    out_files = []
    out_pattern = path.parent / (path.stem + "_%03d" + path.suffix)

    cmd = [
        "ffmpeg",
        "-i", str(path),
        "-f", "segment",
        "-segment_time", str(chunk_seconds),
        "-c", "copy",
        str(out_pattern),
    ]

    try:
        subprocess.run(cmd, check=True, capture_output=True)

        # Collect generated files
        for p in path.parent.glob(path.stem + "_*" + path.suffix):
            out_files.append(p)

        return sorted(out_files)

    except subprocess.CalledProcessError as e:
        print(f"Audio splitting error: {e}")
        # If splitting fails, return the original file
        return [path]

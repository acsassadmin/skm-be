import os
from django.core.exceptions import ValidationError
from mutagen import File as MutagenFile

def validate_video_duration(file):
    # Ensure we are at the start of the file stream
    file.seek(0)
    
    # Mutagen can read duration directly from file-like objects (including InMemoryUploadedFile / TemporaryUploadedFile)
    media = MutagenFile(file)
    file.seek(0)  # Reset pointer so Django can save the file properly afterward

    if media is None or not hasattr(media, "info") or not hasattr(media.info, "length"):
        raise ValidationError("Unsupported or corrupted video file.")

    duration_seconds = media.info.length
    max_seconds = 240  # 4 minutes (use 180 for 3 minutes)

    if duration_seconds > max_seconds:
        raise ValidationError(
            f"Video duration cannot exceed 4 minutes. Uploaded video is {int(duration_seconds // 60)}m {int(duration_seconds % 60)}s."
        )

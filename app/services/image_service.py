import io
import uuid

from fastapi import UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import settings

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
TARGET_SIZE = (300, 300)


async def save_player_photo(upload_file: UploadFile) -> str:
    """
    Valide, recadre en carré (300x300) et compresse la photo en JPEG.
    Retourne le nom du fichier enregistré dans UPLOAD_DIR.
    """
    content = await upload_file.read()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    if len(content) == 0:
        raise ValueError("Le fichier image envoyé est vide.")
    if len(content) > max_bytes:
        raise ValueError(f"La photo dépasse la taille maximale autorisée ({settings.MAX_UPLOAD_SIZE_MB} Mo).")

    try:
        image = Image.open(io.BytesIO(content))
        # Corrige automatiquement l'orientation EXIF des photos prises sur mobile
        image = ImageOps.exif_transpose(image)
        image = image.convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Format d'image invalide. Utilisez un fichier JPG, PNG ou WebP.") from exc

    # Recadrage centré au format carré 300x300
    image = ImageOps.fit(image, TARGET_SIZE, method=Image.Resampling.LANCZOS)

    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.jpg"
    destination = settings.UPLOAD_DIR / filename
    image.save(destination, format="JPEG", quality=85, optimize=True)

    return filename


def delete_player_photo(filename: str | None) -> None:
    """Supprime proprement un fichier photo du disque s'il existe."""
    if not filename:
        return
    file_path = settings.UPLOAD_DIR / filename
    if file_path.exists() and file_path.is_file():
        file_path.unlink()

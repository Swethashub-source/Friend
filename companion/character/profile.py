"""Safe local character-image validation and profile metadata."""

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}
MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 12_000_000


@dataclass(frozen=True)
class CharacterImage:
    path: Path
    format: str
    width: int
    height: int


class CharacterImageError(ValueError):
    """A safe validation message for the dashboard."""


def inspect_image(path: str | Path) -> CharacterImage:
    source = Path(path)
    if not source.is_file():
        raise CharacterImageError("Choose an existing image file.")
    try:
        if source.stat().st_size > MAX_BYTES:
            raise CharacterImageError("Character images must be 8 MB or smaller.")
        with Image.open(source) as image:
            image.verify()
        with Image.open(source) as image:
            format_name = (image.format or "").upper()
            width, height = image.size
            if width < 1 or height < 1 or width * height > MAX_PIXELS:
                raise CharacterImageError("Character images must be within a safe pixel limit.")
            image.load()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise CharacterImageError("That file is not a readable PNG, JPG, or WebP image.") from None
    if format_name not in ALLOWED_FORMATS:
        raise CharacterImageError("Use a PNG, JPG, or WebP character image.")
    return CharacterImage(source.resolve(), format_name, width, height)

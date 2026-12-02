"""Read visible text from one game frame with local Tesseract."""

import hashlib
import io
import math
import os
import subprocess

from PIL import Image


def read_screen_text(png: bytes, *, timeout: float) -> str:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("OCR timeout must be finite and positive")
    with Image.open(io.BytesIO(png)) as image:
        if image.format != "PNG" or image.size != (256, 224):
            raise ValueError("expected a native 256 by 224 campaign PNG")
        # Preserve the original pixel shapes; smoothing joins letters in the SNES font.
        scaled = image.convert("RGB").resize((768, 672), Image.Resampling.NEAREST)
        data = io.BytesIO()
        scaled.save(data, format="PNG")
    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "11"],
            input=data.getvalue(), capture_output=True, check=True, timeout=timeout,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
    except FileNotFoundError as error:
        raise RuntimeError("OCR perception requires local tesseract with English data") from error
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"OCR failed: {error.stderr.decode(errors='replace')[:300]}") from error
    lines = (line.strip() for line in result.stdout.decode("utf-8").splitlines())
    return "\n".join(line for line in lines if line)[:2000]


# Fingerprints cover only the light lettering of the two native menu headings.
# Other font art, screen sizes, and transitions fall back to ordinary vision.
_FILE_HEADING = "478bea87fca558f96e3dcd7bdeef75aad60205800eae81db2fd0b64ab3388c51"
_NAME_HEADING = "af200dc92d9e09d9694dd1c790b1f44de6b484b7fc5917b64de6a6e15acd9a0c"


def _letter_pixels(image, box):
    data = image.crop(box).tobytes()
    return bytes(r > 230 and g > 230 and b > 190
                 for r, g, b in zip(data[::3], data[1::3], data[2::3]))


def visible_controls(png: bytes) -> tuple[str, tuple[str, ...]] | None:
    """Read controller cues from known menus and blank frames."""
    with Image.open(io.BytesIO(png)) as frame:
        if frame.size != (256, 224):
            return None
        image = frame.convert("RGB")
    if image.getbbox() is None:
        return "Blank screen", ("neutral",)
    heading = _letter_pixels(image, (38, 23, 152, 37))
    if hashlib.sha256(heading).hexdigest() == _FILE_HEADING:
        # The heading draws before the file rows. Moving the cursor then wraps it
        # from file 1 past ERASE/COPY to file 3 and opens an empty file.
        if not any(_letter_pixels(image, (60, 72, 76, 148))):
            return "PLAYER SELECT, file rows still drawing", ("neutral",)
        # The blue cursor wings sit next to the active row. Confirm only a numbered file.
        for slot, y in enumerate((72, 104, 136), 1):
            colors = image.crop((25, y, 45, y + 20)).getcolors(400)
            if any(rgb == (148, 173, 239) for _, rgb in colors):
                return f"PLAYER SELECT, cursor on file {slot}", ("select_highlighted_file",)
        return "PLAYER SELECT, cursor outside the numbered files", ("up", "down", "neutral")
    heading = _letter_pixels(image, (38, 39, 201, 53))
    if hashlib.sha256(heading).hexdigest() == _NAME_HEADING:
        if any(_letter_pixels(image, (31, 96, 125, 110))):
            return "REGISTER YOUR NAME, the name field contains lettering", ("finish_name",)
        return "REGISTER YOUR NAME, empty name field", ("enter_highlighted_letter",)
    return None

"""Read visible text from one game frame with local Tesseract."""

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

"""Company name and logo shown on reports.

What: one row per organization in `report_branding`. Stored reports keep a marker instead of the
brand, so a new logo appears on every report, old ones included, while their numbers stay frozen.
Why re-encode: an uploaded picture ends up in emails and PDFs. Decoding it and writing a new, small
PNG proves it really is a picture and drops everything hidden in the file.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import warnings
from dataclasses import dataclass
from html import escape
from io import BytesIO
from typing import Any
from uuid import UUID

from PIL import Image

from src.utils.errors import AppError

BRAND_MARK = "<!--BRAND-->"
MAX_LOGO_BYTES = 500_000
_MAX_PIXELS = 20_000_000
# Shown at most this large, in CSS pixels; stored three times larger to stay sharp in print.
_SHOWN = (180, 48)
_SCALE = 3


@dataclass(frozen=True)
class Brand:
    name: str
    logo: bytes | None = None

    @property
    def logo_url(self) -> str | None:
        if self.logo is None:
            return None
        return f"data:image/png;base64,{base64.b64encode(self.logo).decode()}"

    def header(self) -> str:
        """The report's brand line: logo and name, or only the name."""
        name = f'<span class="brand">{escape(self.name)}</span>'
        if self.logo is None:
            return name
        with Image.open(BytesIO(self.logo)) as image:
            width, height = image.size
        scale = min(_SHOWN[0] / width, _SHOWN[1] / height, 1)
        return (
            f'<img src="{self.logo_url}" width="{max(1, round(width * scale))}" '
            f'height="{max(1, round(height * scale))}" alt=""/><br/>{name}'
        )


def _normalize(raw: bytes) -> bytes:
    bad = AppError("The logo must be a PNG or JPEG picture", status_code=400, code="bad_logo")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(BytesIO(raw), formats=("PNG", "JPEG"))
            if image.width * image.height > _MAX_PIXELS:
                raise AppError("The logo has too many pixels", status_code=400, code="bad_logo")
            rgba = image.convert("RGBA")
    except AppError:
        raise
    except Exception as exc:
        raise bad from exc
    # Cut away transparent borders, so every logo lines up with the text next to it.
    box = rgba.getchannel("A").getbbox()
    if box is None:
        raise bad
    rgba = rgba.crop(box)
    rgba.thumbnail((_SHOWN[0] * _SCALE, _SHOWN[1] * _SCALE))
    # Reports are white. A flat picture also survives PDF engines and dark-mode mail apps.
    flat = Image.new("RGB", rgba.size, "white")
    flat.paste(rgba, mask=rgba.getchannel("A"))
    out = BytesIO()
    flat.save(out, "PNG", optimize=True)
    return out.getvalue()


async def decode_logo(encoded: str) -> bytes:
    """A base64 picture from the browser as a clean PNG. Raises a 400 for anything else."""
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError("The logo could not be read", status_code=400, code="bad_logo") from exc
    if len(raw) > MAX_LOGO_BYTES:
        raise AppError("The logo must be smaller than 500 KB", status_code=400, code="bad_logo")
    return await asyncio.to_thread(_normalize, raw)


async def load_brand(db: Any, org_id: UUID) -> Brand:
    row = await db.fetchrow(
        """
        SELECT COALESCE(b.company_name, o.name) AS name, b.logo
        FROM organizations o LEFT JOIN report_branding b ON b.org_id = o.id WHERE o.id = $1
        """,
        org_id,
    )
    return Brand(row["name"], row["logo"])


def apply_brand(html: str, brand: Brand) -> str:
    return html.replace(BRAND_MARK, brand.header())

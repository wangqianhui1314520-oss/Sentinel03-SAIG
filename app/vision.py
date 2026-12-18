"""仅在内存中校验并解码静态图片，按 EXIF 方向校正。"""

import io
import warnings

import cv2
import numpy as np
from PIL import Image, ImageOps, WebPImagePlugin

MAX_BYTES = 20 * 1024 * 1024
MAX_SIDE = 8192
MAX_PIXELS = 24_000_000
FORMATS = ("JPEG", "PNG", "WEBP")
_STATIC = "仅支持单张静态 JPEG、PNG 或 WebP 图片，不接受动画、多帧图片或视频。"
_BROKEN = "图片损坏或数据不完整，请重新导出后再试。"
_LIMIT = "图片单边不得超过 8192 像素，总像素不得超过 2400 万。"


class _InvalidImage(ValueError):
    """Only explicitly user-facing errors cross the decoder boundary."""


def _size(width: int, height: int) -> None:
    if min(width, height) <= 0:
        raise _InvalidImage(_BROKEN)
    if max(width, height) > MAX_SIDE or width * height > MAX_PIXELS:
        raise _InvalidImage(_LIMIT)


def _header(raw: bytes) -> str:
    if raw.startswith(b"\xff\xd8\xff"):
        if not raw.endswith(b"\xff\xd9"):
            raise _InvalidImage(_BROKEN)
        if b"\xff\xd9\xff\xd8\xff" in raw:
            raise _InvalidImage(_STATIC)
        return "JPEG"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        if not raw.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82"):
            raise _InvalidImage(_BROKEN)
        # Walk chunks, not compressed image bytes. Reject a one-frame APNG too.
        pos = 8
        while pos + 12 <= len(raw):
            tag = raw[pos + 4:pos + 8]
            if tag in (b"acTL", b"fcTL", b"fdAT"):
                raise _InvalidImage(_STATIC)
            pos += 12 + int.from_bytes(raw[pos:pos + 4], "big")
            if tag == b"IEND":
                if pos != len(raw):
                    raise _InvalidImage(_BROKEN)
                return "PNG"
        raise _InvalidImage(_BROKEN)
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        if int.from_bytes(raw[4:8], "little") + 8 != len(raw):
            raise _InvalidImage(_BROKEN)
        if raw[12:16] == b"VP8X" and len(raw) > 20 and raw[20] & 2:
            raise _InvalidImage(_STATIC)
        # With the bundled Pillow version WebP can allocate its canvas at open().
        dimensions = WebPImagePlugin._get_size(raw[:30])
        if not dimensions:
            raise _InvalidImage(_BROKEN)
        _size(*dimensions)
        return "WEBP"
    raise _InvalidImage(_STATIC)


def _decode(raw: bytes) -> np.ndarray:
    if not 0 < len(raw) <= MAX_BYTES:
        raise _InvalidImage("请提供不超过 20 MB 的非空图片。")
    try:
        kind = _header(raw)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            if kind == "PNG":
                with Image.open(io.BytesIO(raw), formats=("PNG",)) as probe:
                    _size(*probe.size)
                    probe.verify()  # CRC checks include ancillary chunks.
            with Image.open(io.BytesIO(raw), formats=(kind,)) as image:
                _size(*image.size)
                if (image.format != kind or image.info.get("mp") is not None or
                        getattr(image, "n_frames", 1) != 1 or getattr(image, "is_animated", False)):
                    raise _InvalidImage(_STATIC)
                image.load()
                ImageOps.exif_transpose(image, in_place=True)
                if image.has_transparency_data:
                    rgba = image.convert("RGBA")
                    rgb = Image.new("RGB", rgba.size, (24, 32, 40))
                    rgb.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    rgb = image.convert("RGB")
                return cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR)
    except _InvalidImage:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise _InvalidImage(_LIMIT) from None
    except Exception:
        raise _InvalidImage(_BROKEN) from None

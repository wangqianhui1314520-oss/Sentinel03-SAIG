"""复核记录仅由人工提交，兼容原 local/events.db 的 review 表。"""

import base64
import io
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import cv2
from PIL import Image

from . import BASE, validation, vision

DATA = Path(os.environ.get("SENTINEL_TEST_DATA", BASE / "local"))
RESULTS = ("确认", "误报", "证据不足", "已处置")
PREFIXES = tuple(f"data:image/{fmt};base64," for fmt in ("jpeg", "png", "webp"))


def _db():
    cx = sqlite3.connect(DATA / "events.db", timeout=8)
    cx.row_factory = sqlite3.Row
    return closing(cx)


def initialize():
    DATA.mkdir(parents=True, exist_ok=True)
    with _db() as cx, cx:
        cx.execute("""
            CREATE TABLE IF NOT EXISTS review(
                id INTEGER PRIMARY KEY, ts TEXT, camera TEXT, captured TEXT,
                label TEXT, note TEXT, result TEXT, image BLOB
            )
        """)


def _picture(data):
    if not isinstance(data, str) or not data.startswith(PREFIXES):
        raise ValueError("请提供静态截图。")
    try:
        raw = base64.b64decode(data.split(",", 1)[1], validate=True)
    except ValueError:
        raise ValueError("截图数据不完整，请重新提交。") from None
    frame = vision._decode(raw)
    if frame.shape[0] * frame.shape[1] > 16_000_000:
        raise ValueError("截图不得超过 1600 万像素。")
    with Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)) as image:
        image.thumbnail((1440, 1080))
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=88)
        return buf.getvalue()


def record(data):
    result = data.get("result")
    if result not in RESULTS:
        raise ValueError("请选择有效的复核结果。")
    fields = (
        datetime.now().isoformat(timespec="seconds"),
        validation.camera(data.get("camera")),
        validation.timestamp(data.get("captured")),
        validation.text(data.get("label"), "分析描述", 260),
        validation.text(data.get("note", ""), "复核备注", 300, required=False),
        result,
        _picture(data.get("image")),
    )
    with _db() as cx, cx:
        row = cx.execute("""
            INSERT INTO review(ts, camera, captured, label, note, result, image)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, fields)
        return {"id": row.lastrowid}


def recent():
    with _db() as cx:
        rows = cx.execute("""
            SELECT id, ts, camera, captured, label, note, result
            FROM review ORDER BY id DESC LIMIT 200
        """)
        return [dict(row) for row in rows]


def photo(key):
    with _db() as cx:
        row = cx.execute("SELECT image FROM review WHERE id=?", (key,)).fetchone()
        if not row or not row["image"]:
            raise FileNotFoundError
        return row["image"]

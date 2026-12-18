"""工作台与复核接口共用的字段约束。"""

from datetime import datetime


def text(value, name, limit, required=True):
    if not isinstance(value, str):
        raise ValueError(f"{name}需为文字。")
    value = value.strip()
    if required and not value:
        raise ValueError(f"请输入{name}。")
    if len(value) > limit:
        raise ValueError(f"{name}最多 {limit} 字。")
    if "\x00" in value or any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        raise ValueError(f"{name}中包含无效字符。")
    return value


def camera(value):
    location = text(value, "点位名称", 48)
    if not location.isprintable():
        raise ValueError("点位名称应为单行文字。")
    return location


def timestamp(value):
    stamp = text(value, "采集时间", 35)
    try:
        if stamp[10:11] not in ("T", " "):
            raise ValueError
        datetime.fromisoformat(stamp)
    except ValueError:
        raise ValueError("请提供有效的采集日期和时间，例如 2026-01-01T08:00:00。") from None
    return stamp


def _seconds(value, name, lower, upper):
    if type(value) not in (float, int) or not lower <= value <= upper:
        raise ValueError(f"{name}需在 {lower} 至 {upper} 秒之间。")
    return float(value)


def config(data):
    return {
        "camera": camera(data.get("camera")),
        "stamp": timestamp(data.get("stamp")),
        "interval": _seconds(data.get("interval"), "采样间隔", 0.1, 5),
        "dwell": _seconds(data.get("dwell", 10), "持续阈值", 0.5, 3600),
    }

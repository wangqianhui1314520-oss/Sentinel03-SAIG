"""Simuletic D-FINE Nano：离线单图倒地检测，不跨人汇总类别分数。"""
import hashlib
import threading

import cv2
import numpy as np
import onnxruntime as ort

from . import MODELS

from .pose_local import iou

WEIGHTS = MODELS / "dfine_fall_nano.onnx"
SHA256 = "6c36f557c7351148218d7dc7e91aa6fd522ef66d94d20089d55a9e1bfdb45e49"
ASSIST_MIN = 0.30
DIRECT_MIN = 0.50
MAX_PEOPLE = 10
TILE_MIN = 0.30      # 切片补充检测的倒地分门槛
_lock = threading.Lock()
_session = None


def model():
    global _session
    with _lock:
        if _session is not None:
            return _session
        try:
            data = WEIGHTS.read_bytes()
        except OSError as exc:
            raise ValueError("缺少或无法读取专项模型 models/dfine_fall_nano.onnx，请恢复原件。") from exc
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise ValueError("D-FINE Nano 专项模型校验失败，请恢复 models/dfine_fall_nano.onnx。")
        ort.disable_telemetry_events()
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = 4
        opt.inter_op_num_threads = 1
        opt.add_session_config_entry("session.intra_op.allow_spinning", "0")
        _session = ort.InferenceSession(data, sess_options=opt, providers=["CPUExecutionProvider"])
        return _session


def _infer(bgr, floor=ASSIST_MIN):
    # 本权重使用 RGB 0..1、直接缩放而非 YOLOX 的等比填充。
    image = cv2.resize(bgr, (640, 640), interpolation=cv2.INTER_LINEAR)
    x = np.ascontiguousarray(image[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32)
    x /= 255.0
    logits, boxes = model().run(["logits", "pred_boxes"], {"pixel_values": x})
    if not (np.isfinite(logits).all() and np.isfinite(boxes).all()):
        raise ValueError("专项模型输出异常，本张未完成分析。")
    # 每个查询独立 sigmoid：0=person，1=fallen_person。仅保留同一查询的框与分类。
    scores = 1 / (1 + np.exp(-np.clip(logits[0], -70, 70)))
    chosen = scores.max(axis=1) >= floor
    result = []
    for (upright, fallen), (cx, cy, w, h) in zip(scores[chosen], boxes[0][chosen]):
        box = np.clip([cx-w/2, cy-h/2, cx+w/2, cy+h/2], 0, 1).tolist()
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        result.append((box, float(max(upright, fallen)), float(fallen)))
    return result


def detect(bgr):
    return _infer(bgr, ASSIST_MIN)


def _tiles(h, w):
    """2×2 重叠切片：向内侧各扩展 10% 边长，相邻切片重叠 20%。"""
    xs = [(0, min(w, int(w * .6))), (max(0, int(w * .4)), w)]
    ys = [(0, min(h, int(h * .6))), (max(0, int(h * .4)), h)]
    return [(x1, y1, x2, y2) for (y1, y2) in ys for (x1, x2) in xs]


def detect_tiles(bgr):
    """整图没有形成候选时的补充检测：2×2 切片再跑专项模型。

    真实场景里倒地者常只占画面一小块，或被施救者遮住；整图直接缩放到
    640 会漏检。切片把局部放大后再检，只回传倒地分达到 TILE_MIN 的框
    （整图 0..1 坐标）。切片框是否采纳仍由上层姿态复核决定。
    """
    h, w = bgr.shape[:2]
    if min(h, w) < 96:
        return []
    out = []
    for x1, y1, x2, y2 in _tiles(h, w):
        tile = bgr[y1:y2, x1:x2]
        for box, confidence, fallen in _infer(tile, ASSIST_MIN):
            if fallen < TILE_MIN:
                continue
            out.append(([(box[0] * (x2 - x1) + x1) / w, (box[1] * (y2 - y1) + y1) / h,
                         (box[2] * (x2 - x1) + x1) / w, (box[3] * (y2 - y1) + y1) / h],
                        confidence, fallen))
    # 同一人落在重叠区时会被两个切片各检一次，按倒地分保留重叠度低的一个。
    kept = []
    for row in sorted(out, key=lambda r: (r[2], r[1]), reverse=True):
        if not any(iou(row[0], other[0]) >= .5 for other in kept):
            kept.append(row)
    return kept


def combine(detections, people):
    """先保留倒地候选，再保留其余专项框，YOLOX 只补缺，不借用邻框的倒地分。"""
    def priority(row):
        _, confidence, score = row
        return (score >= ASSIST_MIN, score if score >= ASSIST_MIN else confidence)

    merged = []
    for box, confidence, score in sorted(detections, key=priority, reverse=True):
        if not any(iou(box, kept[0]) >= .5 for kept in merged):
            merged.append((box, confidence, score))
    for person in sorted(people, key=lambda p: -p[4]):
        box = person[:4]
        if not any(iou(box, kept[0]) >= .5 for kept in merged):
            merged.append((box, float(person[4]), None))
    return merged[:MAX_PEOPLE], len(merged) > MAX_PEOPLE

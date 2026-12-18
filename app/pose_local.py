"""RTMPose-t / SimCC，离线 CPU。仅解算 12 个肩至踝关键点。"""
import hashlib
import threading

import cv2
import numpy as np
import onnxruntime as ort

from . import MODELS

_lock = threading.Lock()
_net = None
_file = MODELS / "rtmpose_t.onnx"
_digest = "a6c2f6a3896a4d51131d14d7a80a3d08b50f559af5a58a45d5b098aef510a70f"
_mean = np.array([123.675, 116.28, 103.53], np.float32)
_std = np.array([58.395, 57.12, 57.375], np.float32)


def model():
    global _net
    with _lock:
        if _net is None:
            try:
                weights = _file.read_bytes()
            except OSError as exc:
                raise ValueError("请检查 models/rtmpose_t.onnx 是否完整且可读取。") from exc
            if hashlib.sha256(weights).hexdigest() != _digest:
                raise ValueError("本地 RTMPose-t 模型校验失败")
            ort.disable_telemetry_events()
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            opts.inter_op_num_threads = 1
            opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
            _net = ort.InferenceSession(weights, sess_options=opts,
                                        providers=["CPUExecutionProvider"])
        return _net


def poses(bgr, people, limit=10):
    """输入 0~1 归一化框。输出 (框, 行人置信度, 原图像素坐标及各点响应)。
    顺序: 左右肩、左右肘、左右腕、左右胯、左右膝、左右踝。
    """
    h, w = bgr.shape[:2]
    crops, indices = [], []
    for x1, y1, x2, y2, prob in sorted(people, key=lambda p: -p[4])[:limit]:
        box = [float(v) for v in [x1, y1, x2, y2]]
        width, height = (x2 - x1) * w, (y2 - y1) * h
        if min(width, height) < 9 or max(width, height) < 32:
            continue
        scale = 1.25 * max(width / 192, height / 256)
        ox, oy = (x1 + x2) * w / 2 - 96 * scale, (y1 + y2) * h / 2 - 128 * scale
        affine = np.array([[scale, 0, ox], [0, scale, oy]], np.float32)
        crop = cv2.warpAffine(bgr, affine, (192, 256), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        crops.append(((crop[:, :, ::-1] - _mean) / _std).transpose(2, 0, 1))
        indices.append((box, float(prob), ox, oy, scale))
    if not indices:
        return []
    x, y = model().run(["simcc_x", "simcc_y"], {"input": np.ascontiguousarray(crops)})
    x, y = x[:, 5:], y[:, 5:]  # 不解码脸部输出
    score = np.minimum(x.max(axis=2), y.max(axis=2)).clip(0, 1)
    answer = []
    for (box, prob, ox, oy, scale), sx, sy, quality in zip(indices, x, y, score):
        xy = np.column_stack((sx.argmax(axis=1) * scale / 2 + ox,
                              sy.argmax(axis=1) * scale / 2 + oy, quality))
        answer.append((box, prob, xy))
    return answer


def middle(points, index, minimum=0.28):
    pair = points[index:index + 2]
    good = pair[pair[:, 2] >= minimum]
    return good[:, :2].mean(axis=0) if len(good) else None


def iou(a, b):
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1])
    return w * h / max(area - w * h, 1e-8)

"""批次隔离及顺序约束。内存中仅保留计时状态和上一张的摘要。"""

import hashlib
import threading
import time
from dataclasses import dataclass, field
from uuid import uuid4

from . import analysis, validation, vision

MAX_BATCH_BYTES = 300 * 1024**2
MAX_FRAMES = 120
MAX_SESSIONS = 8


@dataclass
class Batch:
    cfg: dict
    state: dict = field(default_factory=dict)
    index: int = 0
    total: int = 0
    shape: tuple | None = None
    digest: bytes | None = None

    def process(self, index, raw):
        if self.index >= MAX_FRAMES:
            raise ValueError("每批最多 120 张图片，请新建批次。")
        if index != self.index:
            raise ValueError("图片顺序有误，请按采集时间排序并重新分析。")
        if self.total + len(raw) > MAX_BATCH_BYTES:
            raise ValueError("每批图片合计不得超过 300 MB，请分批导入。")

        start = time.perf_counter()
        digest = hashlib.sha256(raw).digest()
        if digest == self.digest:
            raise ValueError(f"第 {index+1} 张与上一张文件内容完全相同，"
                             "请核实采样时间并更换重复图片后再分析。")
        image = vision._decode(raw)
        if self.shape is not None and image.shape != self.shape:
            raise ValueError("连续图组请使用同机位、同尺寸图片。")

        # 只有本张成功分析后才推进序号、计时与总量；失败可按原序号重试。
        elapsed = round(index * self.cfg["interval"], 6)
        result = analysis.step("03", image, self.state, elapsed, self.cfg)
        result.update(ms=round(1000 * (time.perf_counter() - start)), t=elapsed)
        self.shape = image.shape
        self.index += 1
        self.total += len(raw)
        self.digest = digest
        return result


class Sessions:
    def __init__(self):
        self._lock = threading.Lock()
        self._batches = {}

    def create(self, data):
        cfg = validation.config(data)
        sid = uuid4().hex
        with self._lock:
            if len(self._batches) >= MAX_SESSIONS:
                del self._batches[next(iter(self._batches))]
            self._batches[sid] = Batch(cfg)
        return {"id": sid}

    def frame(self, sid, index, raw):
        # 统一串行推理，避免多个请求同时解码高分辨率图片或更新同一批状态。
        with self._lock:
            batch = self._batches.get(sid)
            if batch is None:
                raise ValueError("批次已失效，请重新开始分析。")
            return batch.process(index, raw)

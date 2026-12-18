"""仅保留 03 赛题的单帧分析入口。"""

from . import detector, motion


def step(project, im, state, t, cfg):
    if project != "03":
        raise ValueError("请选择 03 倒地持续观察项目。")
    return motion.step(im, detector.detect(im), state, t, cfg)

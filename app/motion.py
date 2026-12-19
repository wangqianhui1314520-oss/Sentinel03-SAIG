"""#03 单图专项检测、姿态辅助与同一机位的持续观察。"""
import math
from . import fall_detector
from .pose_local import poses, middle, iou

TASK = 3
ENGINE = "D-FINE Nano + RTMPose-t"


def _classify(points, width, height):
    # 0.15 而非默认 0.28：倒地/俯卧时部分关键点响应偏低，放宽单点门槛后
    # 仍会经过角度、跨度与折叠校验，不直接当作结论。
    shoulder, hip, knee, ankle = (middle(points, i, 0.15) for i in (0, 6, 8, 10))
    # 平卧/俯卧的人体框通常明显“宽大于高”。当姿态关键点因遮挡或非常规体态
    # 解不出时，宽幅框本身可作为补充证据；但只要能解出躯干角度且明显直立
    # （>38°，如蹲着系鞋带），仍以姿态为准。
    wide = width >= height * 1.25 and max(width, height) >= 40
    if shoulder is None or hip is None or max(width, height) < 40:
        if wide:
            return True, "疑似倒地体态（宽幅）", None
        return False, "姿态证据不足", None
    dx, dy = hip - shoulder
    length = math.hypot(dx, dy)
    if length < max(width, height) * .105:
        # 躯干投影过短常见于蹲/坐折叠，不能仅凭外框宽幅认定为倒地。
        return False, "躯干投影过短", None
    # 坐、蹲时躯干常直立；弯腰系鞋带则往往是下肢折叠，不能只看外框。
    angle = round(math.degrees(math.atan2(abs(dy), abs(dx))), 1)
    folded = knee is not None and knee[1] + height * .065 < hip[1]
    reason = "屈膝或坐蹲" if folded else "未见平卧体态"

    if angle <= 38 and width >= height * 1.08:
        # 横向躯干 + 宽幅外框：平卧/侧卧的常规校验。
        if ankle is None and knee is None:
            if wide:
                return True, "疑似倒地体态（宽幅）", angle
            return False, "下肢证据不足", angle
        end = ankle if ankle is not None else knee
        coherent = (end[0] - hip[0]) * dx > 0
        span = abs(end[0] - shoulder[0]) / width
        # 肩到腿有足够跨度，且髋以下没有大幅垂向支撑。
        if not coherent or span < (.46 if ankle is not None else .34):
            reason = "身体折叠或下肢回收"
        elif abs(end[1] - hip[1]) > width * .33 or (folded and width < 1.7 * height):
            reason = "屈膝或坐蹲"
        else:
            return True, "疑似倒地体态", angle

    if angle <= 52:
        # 斜向平卧（倒地者与施救者同框、外框偏竖，或躯干略斜）：
        # 以躯干方向为轴做旋转不变的“下肢沿躯干延伸”校验。
        # 坐、蹲、系鞋带、下蹲拍照的躯干接近竖直（多 >55°）或膝部回折。
        ux, uy = dx / length, dy / length
        if knee is not None:
            kx, ky = knee[0] - hip[0], knee[1] - hip[1]
            if (kx * ux + ky * uy) / length < .15:
                return False, "屈膝或坐蹲", angle
        if ankle is None and knee is None:
            if wide:
                return True, "疑似倒地体态（宽幅）", angle
            return False, "下肢证据不足", angle
        end = ankle if ankle is not None else knee
        rx, ry = end[0] - hip[0], end[1] - hip[1]
        along = (rx * ux + ry * uy) / length
        perp = abs(rx * uy - ry * ux)
        span = abs(end[0] - shoulder[0]) / width
        need = .46 if ankle is not None else .34
        if along >= .55 and span >= need and perp <= width * .22 and perp <= length * .45:
            return True, "疑似倒地体态（斜向）", angle
        reason = "身体折叠或下肢回收"

    return False, reason, angle


def _evidence(score, pose_support):
    if score is not None and score >= fall_detector.DIRECT_MIN:
        return "model"
    if score is not None and score >= fall_detector.ASSIST_MIN and pose_support:
        return "assisted"
    # 专项模型分数不足但姿态判定明确支持（水平躯干或宽幅卧姿）时，仍进入观察，
    # 只用于持续计时与人工复核，不单独下结论。
    if pose_support:
        return "pose"
    return "none"


def _row(box, prob, score, points, w, h):
    support, pose_label, angle = False, "姿态证据不足", None
    if points is not None:
        support, pose_label, angle = _classify(points, (box[2]-box[0])*w, (box[3]-box[1])*h)
    source = _evidence(score, support)
    label = "无专项框" if score is None else "未达观察条件"
    return {"box": box, "score": round(prob, 4), "fallScore": score,
            "label": label, "poseLabel": pose_label, "torsoDegrees": angle,
            "evidence": source, "candidate": source != "none",
            "hot": False, "duration": 0.0}


def _inspect(bgr, people):
    h, w = bgr.shape[:2]
    detections, limited = fall_detector.combine(fall_detector.detect(bgr), people)
    # 姿态解码会按分数重排并跳过小框；用原框坐标对齐，不能按返回下标拼接。
    inputs = [box + [prob] for box, prob, _ in detections]
    poses_by_box = {tuple(b): points for b, _, points in poses(bgr, inputs)}
    boxes = [_row(box, prob, score, poses_by_box.get(tuple(box)), w, h)
             for box, prob, score in detections]

    # 整图没有形成候选时，再做一次 2×2 重叠切片补充检测：真实场景中倒地者
    # 可能只占画面一小块，或被施救者遮挡，整图缩到 640 会漏掉。切片框必须
    # 同时得到姿态支持才采纳，避免把坐、蹲、系鞋带等局部放大误当倒地。
    if not any(b["candidate"] for b in boxes):
        kept_boxes = [b["box"] for b in boxes]
        extra = []
        for box, prob, score in fall_detector.detect_tiles(bgr):
            if any(iou(box, k) >= .5 for k in kept_boxes + [e[0] for e in extra]):
                continue
            extra.append((box, prob, score))
        if extra and len(boxes) < fall_detector.MAX_PEOPLE:
            room = fall_detector.MAX_PEOPLE - len(boxes)
            extra = extra[:room]
            extra_poses = {tuple(b): points for b, _, points in
                           poses(bgr, [list(box) + [prob] for box, prob, _ in extra])}
            for box, prob, score in extra:
                points = extra_poses.get(tuple(box))
                if points is None:
                    continue
                support, pose_label, angle = _classify(points, (box[2]-box[0])*w, (box[3]-box[1])*h)
                # 切片候选必须给出姿态支持；没有肩/髋关键点、只凭“宽幅框”
                # 的结论不采纳（切片边界容易把坐姿下半身框成宽幅）。
                if not support or (pose_label == "疑似倒地体态（宽幅）" and angle is None):
                    continue
                row = _row(box, prob, score, points, w, h)
                if row["evidence"] != "none":
                    boxes.append(row)
    return boxes, limited


def _track(boxes, old, t, dwell):
    # 只在相邻采样间做空间一对一匹配。优先重叠最大的框，不用身份信息。
    current = [b for b in boxes if b["candidate"]]
    pairs = [(iou(b["box"], prev["box"]), i, j)
             for i, b in enumerate(current) for j, prev in enumerate(old)]
    starts, used = {}, set()
    for overlap, i, j in sorted(pairs, reverse=True):
        if overlap >= .34 and i not in starts and j not in used:
            starts[i] = old[j]["since"]
            used.add(j)
    tracks = []
    for i, b in enumerate(current):
        since = starts.get(i, t)
        elapsed = round(t - since, 6)
        tracks.append({"box": b["box"], "since": since})
        b["duration"] = elapsed
        b["hot"] = elapsed >= dwell
        b["label"] = ("请复核" if b["hot"] else "倒地观察") + f" {elapsed:g}s"
    return tracks


def step(bgr, people, state, t, cfg):
    t, dwell = float(t), float(cfg.get("dwell", 10))
    if not (math.isfinite(t) and t >= 0 and math.isfinite(dwell) and dwell > 0):
        raise ValueError("请提供非负的图片相对时间和正数持续阈值。")
    h, w = bgr.shape[:2]
    boxes, limited = _inspect(bgr, people)
    prev = state.get("fall", {})
    gap = t - prev.get("time", t)
    # 大间断、逆序、切机位、分辨率改变均不能外推“持续倒地”。
    camera = str(cfg.get("camera", ""))
    continuous = (0 < gap <= 5 and prev.get("camera") == camera and
                  prev.get("size") == [w, h] and prev.get("dwell") == dwell)
    old = list(prev.get("tracks", [])) if continuous else []
    tracks = _track(boxes, old, t, dwell)
    state["fall"] = {"time": t, "size": [w,h], "dwell": dwell,
                     "camera": camera, "tracks": tracks}
    longest = max((b["duration"] for b in boxes), default=0)
    alarm = longest >= dwell
    if tracks:
        detail = f"疑似倒地持续 {longest:g} / {dwell:g} 秒。"
        detail += "已达阈值，请人工核实现场情况。" if alarm else "需后续图片确认持续时间。"
    elif boxes:
        detail = "已检出人体，但未达到倒地观察条件。"
    else:
        detail = "未检出人体，本张不计时。"
    if prev.get("tracks") and not continuous:
        detail = "采样不连续或设置已变更，计时重置。" + detail
    if limited:
        detail += "优先分析倒地候选，最多显示 10 个框。"
    return {"engine": ENGINE, "alarm": alarm, "detail": detail, "boxes": boxes,
            "duration": longest, "dwell": dwell, "candidates": len(tracks),
            "value": longest, "metrics": {"检出人数": len(boxes), "观察数": len(tracks),
                                         "已持续 / 秒": longest, "阈值 / 秒": dwell}}

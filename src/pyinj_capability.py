# -*- coding: utf-8 -*-
"""源能力卡：把测活结果整理为可比较的功能能力链。

能力卡只描述一次检测观察到的事实，不把"没测到"等同于"源不支持"。
六个阶段固定为：加载、分类、列表、详情、搜索、播放地址。
"""

CAPABILITY_VERSION = 1

CAPABILITY_STEPS = (
    ("load", "加载"),
    ("class", "分类"),
    ("list", "列表"),
    ("detail", "详情"),
    ("search", "搜索"),
    ("player", "播放地址"),
)

CAPABILITY_STATUS_TEXT = {
    "ok": "正常",
    "partial": "部分正常",
    "empty": "空结果",
    "fail": "失败",
    "missing": "未实现",
    "unsupported": "不适用",
    "not_tested": "未检测",
    "pending": "待检测",
}

_STEP_NAMES = dict(CAPABILITY_STEPS)
_VALID_STATUS = set(CAPABILITY_STATUS_TEXT)


def _step(status="pending", note="", count=None, via="", evidence=None):
    return {
        "status": status if status in _VALID_STATUS else "not_tested",
        "note": str(note or ""),
        "count": count,
        "via": str(via or ""),
        "evidence": evidence if isinstance(evidence, dict) else {},
    }


def set_step(cap, name, status, note="", count=None, via="", evidence=None):
    """设置能力卡中的一个阶段，返回同一个 cap，便于父进程链式构造。"""
    if name not in _STEP_NAMES:
        raise ValueError("未知能力阶段：%s" % name)
    cap.setdefault("steps", {})[name] = _step(
        status, note=note, count=count, via=via, evidence=evidence)
    return cap


def blank_capability(style="", ext_supplied=False):
    """空能力卡；所有阶段初始化为待检测。"""
    return {
        "version": CAPABILITY_VERSION,
        "style": str(style or ""),
        "ext_supplied": bool(ext_supplied),
        "steps": {name: _step() for name, _label in CAPABILITY_STEPS},
        "tags": [],
        "summary": "",
    }


def normalize_capability(raw, style="", ext_supplied=False, result=None):
    """规整 worker/CMS 返回的能力卡，并兼容旧版仅含 classes/videos 的结果。"""
    cap = blank_capability(style=style, ext_supplied=ext_supplied)
    if isinstance(raw, dict):
        cap["version"] = int(raw.get("version") or CAPABILITY_VERSION)
        cap["style"] = str(raw.get("style") or style or "")
        cap["ext_supplied"] = bool(raw.get("ext_supplied", ext_supplied))
        steps = raw.get("steps")
        if isinstance(steps, dict):
            for name, _label in CAPABILITY_STEPS:
                src = steps.get(name)
                if not isinstance(src, dict):
                    continue
                cap["steps"][name] = _step(
                    src.get("status", "not_tested"),
                    src.get("note", ""),
                    src.get("count"),
                    src.get("via", ""),
                    src.get("evidence"),
                )

    # 兼容旧结果：至少从 ok/classes/videos 还原已经能确定的部分。
    if not isinstance(raw, dict) and isinstance(result, dict):
        if result.get("ok"):
            cap["steps"]["load"] = _step("ok", via=result.get("style", ""))
            classes = result.get("classes") or []
            cap["steps"]["class"] = _step(
                "ok" if classes else "empty",
                count=len(classes),
                evidence={"classes": list(classes[:20])},
            )
            videos = int(result.get("videos") or 0)
            if result.get("via"):
                cap["steps"]["list"] = _step(
                    "ok" if videos else "empty",
                    count=videos,
                    via=result.get("via", ""),
                    evidence={"titles": list((result.get("titles") or [])[:12])},
                )
    cap["tags"] = capability_tags(cap)
    cap["summary"] = capability_summary(cap)
    return cap


def capability_of_result(result):
    """从完整测活结果中取能力卡；旧结果自动降级还原。"""
    if not isinstance(result, dict):
        return blank_capability()
    return normalize_capability(
        result.get("capability"),
        style=result.get("style", ""),
        ext_supplied=bool(result.get("_ext_supplied")),
        result=result,
    )


def step_label(name):
    return _STEP_NAMES.get(name, str(name))


def step_status(cap, name):
    try:
        return cap["steps"][name]["status"]
    except Exception:
        return "not_tested"


def status_text(status):
    return CAPABILITY_STATUS_TEXT.get(status, str(status or "未检测"))


def capability_tags(cap):
    """生成稳定、可读的能力标签。只标记本次确实达到的阶段。"""
    tags = []
    statuses = {
        name: step_status(cap, name)
        for name, _label in CAPABILITY_STEPS
    }
    if statuses.get("class") == "ok":
        tags.append("可分类")
    if statuses.get("list") == "ok":
        tags.append("可列表")
    if statuses.get("detail") == "ok":
        tags.append("可详情")
    if statuses.get("search") == "ok":
        tags.append("可搜索")
    elif statuses.get("search") == "empty":
        tags.append("搜索未命中")
    if statuses.get("player") == "ok":
        tags.append("可播放地址")

    probe_names = ("class", "list", "detail", "search", "player")
    reached = [n for n in probe_names if statuses.get(n) == "ok"]
    failed = [n for n in probe_names
              if statuses.get(n) in ("fail", "empty", "missing", "partial")]
    if reached and failed:
        tags.append("部分可用")
    if not reached and statuses.get("load") == "ok":
        tags.append("仅能加载")
    if cap.get("ext_supplied"):
        tags.append("带 ext")
    return tags


def capability_summary(cap):
    """一句可展示的摘要，例如「3/5 项能力正常 · 可列表、可详情」。"""
    steps = ("class", "list", "detail", "search", "player")
    ok_count = sum(1 for name in steps if step_status(cap, name) == "ok")
    tags = [t for t in capability_tags(cap)
            if t not in ("部分可用", "仅能加载", "带 ext", "搜索未命中")]
    head = "%d/%d 项能力正常" % (ok_count, len(steps))
    return head + ((" · " + "、".join(tags)) if tags else "")


def capability_brief(cap, limit=4):
    tags = capability_tags(cap)
    if not tags:
        return "待检测"
    if limit and len(tags) > limit:
        return " · ".join(tags[:limit]) + " …"
    return " · ".join(tags)


def capability_rows(cap):
    """供 GUI 直接渲染的稳定行模型。"""
    rows = []
    for name, label in CAPABILITY_STEPS:
        info = (cap.get("steps") or {}).get(name) or {}
        status = info.get("status", "not_tested")
        count = info.get("count")
        body = status_text(status)
        if count not in (None, ""):
            body += " · %s" % count
        note = str(info.get("note") or "").strip()
        via = str(info.get("via") or "").strip()
        evidence = info.get("evidence") or {}
        if via:
            body += " · %s" % via
        if note:
            body += " · %s" % note
        if isinstance(evidence, dict):
            for ev_key, ev_label in (("classes", "分类"),
                                     ("titles", "样例"),
                                     ("query", "查询"),
                                     ("title", "片名"),
                                     ("episodes", "剧集"),
                                     ("episode", "集名"),
                                     ("kind", "类型")):
                value = evidence.get(ev_key)
                if value in (None, "", [], {}):
                    continue
                if isinstance(value, (list, tuple)):
                    value = "、".join(str(x) for x in list(value)[:6])
                text = str(value)
                if len(text) > 100:
                    text = text[:97] + "…"
                body += " · %s：%s" % (ev_label, text)
        rows.append({
            "name": name,
            "label": label,
            "status": status,
            "status_text": status_text(status),
            "count": count,
            "via": via,
            "note": note,
            "text": body,
        })
    return rows

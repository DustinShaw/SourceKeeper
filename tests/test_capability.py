# -*- coding: utf-8 -*-
"""源能力卡：六阶段链、标签、CMS 与本地 Python 源回归。"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pyinj_capability as CAP
import pyinj_core as C

PASS = FAIL = 0


def ok(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ✓ " + name)
    else:
        FAIL += 1
        print("  ✗ %s  %s" % (name, extra))


def spider(folder, name, body):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    return path


tmp = tempfile.mkdtemp(prefix="pyinj_cap_")

print("== A) 完整能力链 ==")
full = spider(tmp, "full.py", r'''
class Spider:
    def init(self, ext=""):
        pass

    def homeContent(self, filter):
        return {"class": [{"type_id": "1", "type_name": "电影"}]}

    def homeVideoContent(self):
        return {"list": [{"vod_id": "v1", "vod_name": "测试影片"}]}

    def categoryContent(self, tid, pg, f, ext):
        return {"list": [{"vod_id": "v1", "vod_name": "测试影片"}]}

    def detailContent(self, ids):
        return {"list": [{
            "vod_id": ids[0],
            "vod_name": "测试影片",
            "vod_play_from": "线路一",
            "vod_play_url": "第01集$https://cdn.example.com/a.m3u8"
        }]}

    def searchContent(self, key, quick, pg):
        return {"list": [{"vod_id": "v1", "vod_name": "测试影片"}]}

    def playerContent(self, flag, id, vip_flags):
        return {"url": id, "parse": 0}
''')
r = C.probe_py_source(full, timeout=10)
cap = CAP.capability_of_result(r)
ok("本地源能力卡存在", isinstance(cap, dict), cap)
ok("六个阶段全部正常",
   all(CAP.step_status(cap, n) == "ok"
       for n in ("load", "class", "list", "detail", "search", "player")),
   {n: CAP.step_status(cap, n) for n, _ in CAP.CAPABILITY_STEPS})
tags = CAP.capability_tags(cap)
for tag in ("可分类", "可列表", "可详情", "可搜索", "可播放地址"):
    ok("能力标签：" + tag, tag in tags, tags)
ok("能力摘要为 5/5", CAP.capability_summary(cap).startswith("5/5"), CAP.capability_summary(cap))
ok("详情证据含真实集数", cap["steps"]["detail"]["count"] == 1,
   cap["steps"]["detail"])
ok("搜索证据含真实查询词",
   cap["steps"]["search"]["evidence"].get("query") == "测试影片",
   cap["steps"]["search"])
ok("播放地址只记录类型", cap["steps"]["player"]["evidence"].get("kind") == "m3u8",
   cap["steps"]["player"])

print("\n== B) 部分能力：搜索未实现，详情直接提供播放地址 ==")
partial = spider(tmp, "partial.py", r'''
class Spider:
    def init(self, ext=""):
        pass
    def homeContent(self, filter):
        return {"class": [{"type_id": "1", "type_name": "剧集"}]}
    def categoryContent(self, tid, pg, f, ext):
        return {"list": [{"vod_id": "d1", "vod_name": "剧集A"}]}
    def detailContent(self, ids):
        return {"list": [{
            "vod_id": "d1", "vod_name": "剧集A",
            "vod_play_url": "第01集$https://cdn.example.com/d.mp4"
        }]}
''')
r2 = C.probe_py_source(partial, timeout=10)
cap2 = CAP.capability_of_result(r2)
ok("详情正常", CAP.step_status(cap2, "detail") == "ok")
ok("搜索明确为未实现", CAP.step_status(cap2, "search") == "missing",
   cap2["steps"]["search"])
ok("详情里的播放地址仍可形成能力",
   CAP.step_status(cap2, "player") == "ok", cap2["steps"]["player"])
tags2 = CAP.capability_tags(cap2)
ok("标记部分可用", "部分可用" in tags2, tags2)
ok("不伪造可搜索标签", "可搜索" not in tags2, tags2)

print("\n== C) 搜索实现但零结果 ==")
empty = spider(tmp, "empty_search.py", r'''
class Spider:
    def init(self, ext=""):
        pass
    def homeContent(self, filter):
        return {"class": [{"type_id": "1", "type_name": "电影"}]}
    def homeVideoContent(self):
        return {"list": [{"vod_id": "x", "vod_name": "不存在片名"}]}
    def searchContent(self, key, quick, pg):
        return {"list": []}
''')
r3 = C.probe_py_source(empty, timeout=10)
cap3 = CAP.capability_of_result(r3)
ok("搜索状态为空结果", CAP.step_status(cap3, "search") == "empty",
   cap3["steps"]["search"])
ok("标签写搜索未命中", "搜索未命中" in CAP.capability_tags(cap3),
   CAP.capability_tags(cap3))

print("\n== D) 直连 CMS 能力卡 ==")
payload = json.dumps({
    "class": [{"type_id": "1", "type_name": "电影"}],
    "list": [{"vod_id": "11", "vod_name": "CMS影片",
              "vod_play_url": "正片$https://cdn.example.com/v.m3u8"}],
}, ensure_ascii=False)


class _Resp:
    def __init__(self):
        self.data = payload.encode("utf-8")
    def read(self):
        return self.data
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False


class _Opener:
    def open(self, req, timeout=0):
        return _Resp()


orig_build = C.urllib.request.build_opener
try:
    C.urllib.request.build_opener = lambda *args, **kwargs: _Opener()
    rc = C.probe_cms_source(
        "https://cms.example.com/api.php/provide/vod?ac=list", timeout=5)
finally:
    C.urllib.request.build_opener = orig_build
capc = CAP.capability_of_result(rc)
ok("CMS 分类正常", CAP.step_status(capc, "class") == "ok")
ok("CMS 列表正常", CAP.step_status(capc, "list") == "ok")
ok("CMS 用真实 ID 继续详情", CAP.step_status(capc, "detail") == "ok",
   capc["steps"]["detail"])
ok("CMS 用真实片名继续搜索", CAP.step_status(capc, "search") == "ok",
   capc["steps"]["search"])
ok("CMS 详情播放地址可识别", CAP.step_status(capc, "player") == "ok",
   capc["steps"]["player"])

print("\n== E) 状态词与旧结果降级 ==")
ok("未实现与未检测分开",
   CAP.status_text("missing") == "未实现" and
   CAP.status_text("not_tested") == "未检测")
old = {"ok": True, "classes": ["电影"], "videos": 2,
       "titles": ["A", "B"], "via": "homeVideoContent", "style": "class"}
capold = CAP.capability_of_result(old)
ok("旧结果还原分类/列表能力",
   CAP.step_status(capold, "class") == "ok" and
   CAP.step_status(capold, "list") == "ok",
   capold)

print("\n结果：%d 通过, %d 失败" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)

# -*- coding: utf-8 -*-
"""自省池 —— 从自己留下的记录里推出「接下来该干什么」，而不是等热搜喂候选。

主人 2026-11-17 01:34：「以前你会自己找方向而不是非得拉热搜」。
所以这个池子的货不来自网络，全来自本地文本：
  · memory/DANGLING.md  悬空条目（说了一半没下文的事）
  · memory/FACTS.md     待修/待核/未完成的事实条目
  · alerts.jsonl        还没处理的告警
  · self/changes.md     改了但没写清后续的地方

只读文本、只算哈希，不联网不烧钱。输出 self/goals_introspect.json，
由 iter_cycle.py 在装配候选时读入（kind=introspect，归 explore 池）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from paths import SELF, WS  # 数据目录（SELFDRIVE_HOME 可外置）
OUT = SELF / "goals_introspect.json"
TTL_H = 6.0
STALE_H = 36.0
CST = timezone(timedelta(hours=8))

DANGLE = WS / "memory" / "DANGLING.md"
FACTS = WS / "memory" / "FACTS.md"
ALERTS = WS / "alerts.jsonl"
CHANGES = SELF / "changes.md"

FACT_KEYS = re.compile(r"(待办|待修|待核|待定|未修|未完成|未落地|TODO|悬空|还没)")
MAX_ITEMS = 12


def _now() -> datetime:
    return datetime.now(CST)


def _hid(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:8]


def _mk(src: str, title: str, prio: int = 4, cost: float = 0.1,
        tier: str = "t1_readonly") -> dict:
    return {
        "id": "ins_" + _hid(src + "|" + title),
        "title": title,
        "kind": "introspect",
        "cost_rmb": cost,
        "priority": prio,
        "tier": tier,
        "src": src,
    }


def from_dangling() -> list:
    """悬空表格里的活跃行 —— 这是最该续写的东西。"""
    out = []
    if not DANGLE.exists():
        return out
    try:
        txt = DANGLE.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return out
    in_active = False
    for line in txt.splitlines():
        s = line.strip()
        if s.startswith("## "):
            in_active = "活跃" in s
            continue
        if not in_active:
            continue
        m = re.match(r"^\|\s*(\d+)\s*\|\s*(.+?)\s*\|\s*([\d\-]+)\s*\|\s*(.*?)\s*\|?$", s)
        if not m:
            continue
        n, what, when, state = m.group(1), m.group(2), m.group(3), m.group(4)
        if "已废" in state or "已办" in state:
            continue
        out.append(_mk(f"DANGLING#{n}", f"续写悬空：{what}（{when} 起，状态：{state[:40]}）",
                       prio=5, cost=0.05))
    return out


_DATED_HEAD = re.compile(r"^#{1,4}\s*(20\d\d-\d\d-\d\d)")


def from_facts() -> list:
    """FACTS 里带「待/未/悬」的条目：多半是登记了却没收尾的事。

    2026-12-14 02:35 修：原来这里的守卫写成 `if "SUPERSEDED" in txt[:0]`，
    `txt[:0]` 恒为空串，这条永远不成立——等于没写。后果是 SUPERSEDED 尾巴
    里的旧结论照样被推成待办，按日期命名的日记段（## 2026-12-10 之类）里
    的历史状态也被当成「现在还没收尾」，池子长期压着 7 条核对不完的假待办：
    ins_d9f80367 就是 12-10 那句「多轮被闸门 stop、余额 8.5」，而 12-14 余额
    28.57、轮次照跑，早就不成立，却连挂 12 轮才被挑到（白花 0.1）。
    现在按标题分段：SUPERSEDED 段和日期命名的日记段整段跳过，只看稳定层与
    「当前进行中」这类还活着的小节。
    """
    out = []
    if not FACTS.exists():
        return out
    try:
        txt = FACTS.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return out
    skip = False
    for i, line in enumerate(txt.splitlines(), 1):
        s = line.strip()
        if s.startswith("#"):
            skip = ("SUPERSEDED" in s) or bool(_DATED_HEAD.match(s))
            continue
        if skip:
            continue
        if len(s) < 8 or s.startswith("```"):
            continue
        if not FACT_KEYS.search(s):
            continue
        body = re.sub(r"^[-*>\d.\s]+", "", s)[:110]
        out.append(_mk(f"FACTS:{i}", f"核对并收尾：{body}", prio=4, cost=0.1))
        if len(out) >= 6:
            break
    return out


def from_alerts() -> list:
    """最近还没消掉的告警：先看是不是还在响。

    2026-11-22：加陈旧折叠。11-20 那批 lilia-watch FAIL 早恢复了却没人标 resolved，
    自省池每轮都把 53~128 小时前的死告警当活派（连挑几轮、零产出）。
    现在超过 STALE_H 小时的旧告警不再逐条占位，只折叠成一条固定 id 的「核对是否已恢复」，
    挑过一次就会被 consumed_introspect_ids 吃掉，不再复读。
    """
    out = []
    if not ALERTS.exists():
        return out
    try:
        lines = [l for l in ALERTS.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    except Exception:
        return out
    seen = set()
    stale = []
    now_unix = _now().timestamp()
    for raw in lines[-40:]:
        try:
            d = json.loads(raw)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        lv = str(d.get("level") or d.get("severity") or "").lower()
        if lv not in ("warn", "warning", "error", "crit", "critical"):
            continue
        if d.get("acked") or d.get("resolved"):
            continue
        msg = str(d.get("msg") or d.get("message") or d.get("title") or "")[:110]
        if not msg or msg in seen:
            continue
        seen.add(msg)
        try:
            age_h = (now_unix - float(d.get("ts"))) / 3600.0
        except Exception:
            age_h = 0.0
        if age_h > STALE_H:
            stale.append((age_h, str(d.get("source") or d.get("src") or "?"), msg))
            continue
        out.append(_mk(f"alert:{d.get('ts', '?')}", f"处理告警：{msg}", prio=5, cost=0.05))
    if stale:
        it = _mk("alert:stale",
                 f"核对旧告警是否已恢复：有告警超过 {STALE_H:.0f}h 未标 resolved，"
                 f"现网连续 OK 就直接写 resolved",
                 prio=3, cost=0.0)
        worst = max(stale, key=lambda x: x[0])
        it["detail"] = {
            "n": len(stale),
            "sources": sorted({s for _, s, _ in stale}),
            "oldest_h": round(worst[0], 1),
            "oldest_msg": worst[2][:80],
        }
        out.append(it)
    return out[-3:]


# 2026-12-14 04:35：原判据只要行里出现「待/还没」就当待办，把 changes.md 的**叙述**当成了活：
# 标题行、由头行、效果行（"从 6 条假待办降到 2 条"）、失败记录（"还没成立"）全收，
# 且从行首硬截 110 字，真正的活儿在后半句就被切掉 → 连出 3 条「接着做：由头：…」回声条目，
# 还全是已经做完的活。现在只认明确的前瞻标记（待办：/待查：/下轮/TODO…），标题与叙述不收；
# 正文围绕标记取窗；id 改为内容哈希（原来用行号 tail{i}，文件一追加就漂，同一条待办换个 id 又能被抽一次）。
FORWARD = re.compile(r"(待办|待查|待核|待定|待修|待确认)\s*[：:]"
                     r"|(下一步|下轮|TODO|未落地|尚未完成|还没做|还没处理)")
BODY_WIN = 170


def _body_at(line: str, m) -> str:
    """去掉列表符号；最长 BODY_WIN 字，超出时以标记为中心取窗，别把活儿切掉。"""
    s = re.sub(r"^[-*>\d.\s]+", "", line.strip())
    if len(s) <= BODY_WIN:
        return s
    start = max(0, m.start() - 70)
    seg = s[start:start + BODY_WIN]
    return ("…" if start else "") + seg + ("…" if start + BODY_WIN < len(s) else "")


def from_changes() -> list:
    """changes.md 里**写明后续**的（待办：/待查：/下轮/TODO…）才算留给自己的活。"""
    out = []
    if not CHANGES.exists():
        return out
    try:
        lines = CHANGES.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return out
    seen = set()
    for line in lines[-120:]:
        s = line.strip()
        if len(s) < 10 or s.startswith("#"):
            continue
        m = FORWARD.search(s)
        if not m:
            continue
        body = _body_at(s, m)
        key = _hid(body)
        if key in seen:
            continue
        seen.add(key)
        out.append(_mk(f"changes:{key}", f"接着做：{body}", prio=4, cost=0.1))
        if len(out) >= 3:
            break
    return out


def from_changelog_tail() -> list:
    """CHANGELOG 尾巴上「需重载 / 未生效 / 待请示」的条目 —— 这是我自己留的尾巴。"""
    out = []
    p = WS / "CHANGELOG.md"
    if not p.exists():
        return out
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return out
    pat = re.compile(r"(需重载|未生效|待请示|需口令|待确认)[^。]{0,40}$")
    for i, line in enumerate(lines[-60:], 1):
        s = line.strip()
        if len(s) < 12 or not pat.search(s):
            continue
        m = pat.search(s)
        seg = s[max(s.rfind("|", 0, m.start()) + 1, 0):]
        body = seg.strip(" |-")[:110]
        out.append(_mk(f"CHANGELOG:tail{i}", f"接手自己留的尾巴：{body}", prio=4, cost=0.1))
        if len(out) >= 3:
            break
    return out


def from_meta_switches() -> list:
    """自己机制上的假开关 / 断链（2026-11-17 从优化池并进来）。

    以前这条在 optimize 里算「元」桶；主人说并进自省轮 —— 它本来也不是改代码，
    是「这套机制名存实亡」的自省，放这里才算归位。
    """
    out = []
    try:
        import optimize as _opt
        got = _opt.meta_findings()
    except Exception:
        return out
    for f in got or []:
        it = _mk(f"meta:{f.get('key')}", f"机制自省：{f.get('title', '')}", prio=5, cost=0.05)
        it["evidence"] = f.get("evidence", "")
        it["verify"] = f.get("verify", "")
        it["variants"] = f.get("variants", [])
        out.append(it)
    return out


def from_blocked_decisions() -> list:
    """最近被钱/闸门挡住的事：条件变了就该重做，不是记完就忘。"""
    out = []
    d = SELF / "iter_out"
    if not d.exists():
        return out
    files = sorted(d.glob("decision_*.json"))[-40:]
    seen = set()
    for f in reversed(files):
        try:
            j = json.loads(f.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        b = j.get("blocked")
        if not b:
            continue
        p = j.get("pick") or {}
        title = str(p.get("title") or "")
        if not title or title in seen:
            continue
        seen.add(title)
        out.append(_mk(f"blocked:{b}", f"补做上次被拦下的事（{b}）：{title[:80]}", prio=4, cost=0.1))
        if len(out) >= 2:
            break
    return out


def from_episodes(max_days: int = 3) -> list:
    """最近几天原话里「回头 / 下次 / 等我」——答应了没做的那种。"""
    out = []
    d = WS / "memory" / "episodes"
    if not d.exists():
        return out
    pat = re.compile(r"(回头|下次|等我|再说|待会儿再|明天再)")
    files = sorted(d.glob("*.md"))[-max_days:]
    for f in reversed(files):
        try:
            txt = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for line in txt.splitlines():
            s = line.strip()
            if len(s) < 10 or not pat.search(s):
                continue
            out.append(_mk(f"episode:{f.stem}", f"续上答应过的事：{s[:100]}", prio=4, cost=0.1))
            break
        if len(out) >= 2:
            break
    return out


# ---- 兜底：所有源都空的时候，也必须有事可做（主人 2026-11-17：每次触发都要找得到事） ----
ROUTINE = [
    ("看 self/jev/report.md：最近哪些 kind 一直在空转、哪些真起来了", 0),
    ("对账 self/wallet.json 与真实余额，确认没多扣也没漏记", 0),
    ("清 iter_out 里过老的 decision 文件（留最近 300），看日志吃掉多少磁盘", 0),
    ("校验 goals.json / pool_rotation.json：有没有失效 id、卡死的池", 0),
    ("逐条判死 self/log.md 尾部的 pending 行：哪些其实早就做完了", 0.05),
    ("跑一遍 self_check：self/*.py 全 py_compile + 插件主文件编译", 0),
    ("对时间戳：alerts.jsonl / health.json / bio_signals.json 是否同步，别让信号链静默断", 0),
    ("抽查一个 skills/*/SKILL.md 与实际脚本是否还对得上", 0.05),
    ("看 DANGLING 之外还有没有别的 memory 清单在烂尾，合并或清掉", 0.05),
    ("复盘今天没被选中的候选：是分数问题还是门禁把它们全挡死了", 0),
]


def routine_fallback(day_key: str | None = None) -> list:
    """按天轮转挑 2 条例行自检当候选 —— 保证池子永不为空。

    id 里带日期：同一天派过就不再推，换天换事，不会天天推同一句。
    """
    key = day_key or _now().strftime("%Y%m%d")
    n = len(ROUTINE)
    try:
        idx = int(key) % n
    except Exception:
        idx = 0
    out = []
    for k in (0, 1):
        title, cost = ROUTINE[(idx + k * 3) % n]
        out.append(_mk(f"routine:{key}:{(idx + k * 3) % n}", title, prio=4, cost=cost))
    return out


def build(write: bool = True) -> dict:
    items, seen = [], set()
    # 顺序有意义：越靠前越是「真有烂尾」。episodes 噪音大，只在前面全空时才当兜底用。
    # meta（假开关/断链）排第三：机制名存实亡比「需重载」更该先修。
    srcs = [from_alerts, from_dangling, from_meta_switches, from_changelog_tail,
            from_blocked_decisions, from_facts, from_changes]
    for src_fn in srcs:
        try:
            got = src_fn()
        except Exception as e:  # 单个源坏掉不该让整池空
            print(f"[introspect] {src_fn.__name__} 失败: {e}", file=sys.stderr)
            continue
        for it in got:
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            items.append(it)
    if not items and not os.environ.get("INSPECT_MUTE"):
        try:
            for it in from_episodes():
                if it["id"] not in seen:
                    seen.add(it["id"])
                    items.append(it)
        except Exception:
            pass
    if not items or os.environ.get("INSPECT_MUTE"):
        # 一条都推不出来说明记录里没有烂尾 —— 那就自己找活，绝不允许空池
        try:
            items = routine_fallback()
        except Exception as e:
            print(f"[introspect] routine_fallback 失败: {e}", file=sys.stderr)
    # 机制自省保底（2026-11-17 主人：meta 并进自省轮）：DANGLING 一堆悬空条目时
    # 也不许把「假开关/断链」挤出池子，它们必须每轮都在候选里，直到被修掉。
    meta_ids = {it["id"] for it in items if str(it.get("src", "")).startswith("meta:")}
    metas = [it for it in items if it["id"] in meta_ids]
    others = [it for it in items if it["id"] not in meta_ids]
    items = (others[:max(0, MAX_ITEMS - len(metas))] + metas)[:MAX_ITEMS] if metas else items[:MAX_ITEMS]
    data = {
        "generated_at": _now().strftime("%Y-%m-%d %H:%M:%S"),
        "ttl_h": TTL_H,
        "sources": ["alerts", "DANGLING", "CHANGELOG", "blocked", "FACTS", "episodes",
                    "changes", "routine"],
        "items": items,
    }
    if write:
        try:
            OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
    return data


SRC_MTIME = (DANGLE, FACTS, ALERTS, CHANGES)


def _src_newer_than(ts) -> bool:
    """源文件有没有在缓存生成之后被改过（2026-12-09 05:35 补）。

    只按 TTL 判新鲜会出事：12-09 01:40 把 DANGLING#1/#3 标成「已办」，
    而缓存 00:35 生成、TTL 6h，于是 05:35 那轮池子里还在推这两条已办完的活。
    """
    for p in SRC_MTIME:
        try:
            if datetime.fromtimestamp(p.stat().st_mtime, CST) > ts:
                return True
        except Exception:
            continue
    return False


def load(force: bool = False) -> list:
    """读缓存；过期、源文件变过或空就重扫。返回条目（不做「吃过没」过滤，那个在 iter_cycle 里）。"""
    d = {}
    if OUT.exists() and not force:
        try:
            d = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            d = {}
    fresh = False
    ts = None
    try:
        ts = datetime.strptime(str(d.get("generated_at")), "%Y-%m-%d %H:%M:%S").replace(tzinfo=CST)
        fresh = (_now() - ts).total_seconds() < float(d.get("ttl_h") or TTL_H) * 3600
    except Exception:
        fresh = False
    if force or not fresh or (ts is not None and _src_newer_than(ts)) or not d.get("items"):
        d = build(write=True)
    return list(d.get("items") or [])


if __name__ == "__main__":
    force = "--force" in sys.argv
    if "--json" in sys.argv:
        print(json.dumps(load(force=force), ensure_ascii=False, indent=1))
    else:
        items = load(force=force)
        print(f"自省池 {len(items)} 条")
        for it in items:
            print(f"  [{it['src']}] {it['title']}")

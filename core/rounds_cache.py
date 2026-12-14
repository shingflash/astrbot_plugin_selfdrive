# -*- coding: utf-8 -*-
"""jev/rounds.jsonl 的进程内读缓存（2.0.1）。

一圈 --json 里同一份 rounds.jsonl 会被读三遍：convergence 读全量、fatigue 读最近
MAX_LINES 行两次、archive_pool 读全量。2.0.0 实测三次独立解析合计约 0.30s，
占公开形态一圈 0.58s 的一半。这里按 (路径, mtime_ns, size) 缓存，文件没动就只解析一次。

只读，不落盘；缓存只在当前进程里活，账本一改 mtime 就换。
"""
from __future__ import annotations

import json
from pathlib import Path

_CACHE: dict = {}


def _parsed(path) -> list:
    """逐行解析结果（空行/坏行是 None），保留行号对应，tail 语义和原来一致。"""
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return []
    sig = (st.st_mtime_ns, st.st_size)
    key = str(p)
    hit = _CACHE.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        text = ""
    out: list = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            out.append(None)
            continue
        try:
            j = json.loads(line)
        except Exception:
            out.append(None)
            continue
        out.append(j if isinstance(j, dict) else None)
    _CACHE[key] = (sig, out)
    return out


def rows(path) -> list[dict]:
    """整份 jsonl 的有效行（dict 列表）。"""
    return [r for r in _parsed(path) if isinstance(r, dict)]


def tail_rows(path, n: int) -> list[dict]:
    """最近 n 行里的有效行（对应 read_text().splitlines()[-n:] 再逐行解析）。"""
    if n <= 0:
        return []
    return [r for r in _parsed(path)[-n:] if isinstance(r, dict)]

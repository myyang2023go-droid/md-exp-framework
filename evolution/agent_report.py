#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent_report.py — 代理自报喂料 API(A4, 2026-10-05)

契约:
  append_report(type, signature, severity, title, detail, refs)
  - type ∈ 六类词表(3 基础 + 3 审计级); 加类走人工门(此处硬拒)
  - severity ∈ info|warning|audit
  - signature 必填(复发聚合/去重键)
  - ts 写秒(int), 毫秒归一(export_delta 教训)
  - 纯追加, 失败静默不炸主流程
  - 同步登记信任墙: 签名进 self_report_sigs.jsonl(路由层永久拒 auto)
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "mcp"))
import paths  # noqa: E402

ALLOWED_TYPES = {"data-inconsistency", "verification-verdict", "agent-repair",
                 "integrity-break", "security-weakening", "contract-violation"}
ALLOWED_SEV = {"info", "warning", "audit"}
MAX_DETAIL = 500
DENY_FILE = os.path.join(HERE, "self_report_sigs.jsonl")


def _register_deny(signature):
    """信任墙登记: 自报签名永远拒 auto 路由"""
    try:
        sigs = set()
        try:
            for line in open(DENY_FILE, encoding="utf-8"):
                if line.strip():
                    sigs.add(line.strip())
        except OSError:
            pass
        if signature not in sigs:
            with open(DENY_FILE, "a", encoding="utf-8") as f:
                f.write(signature + "\n")
    except OSError:
        pass


def append_report(type_, signature, severity, title, detail, refs=None):
    """追加一条自报事件。返回 True 成功 / False 静默失败。"""
    try:
        if type_ not in ALLOWED_TYPES:
            print("[agent_report] 拒绝: type %r 不在词表(加类走人工门)" % type_)
            return False
        if severity not in ALLOWED_SEV:
            print("[agent_report] 拒绝: severity %r 非法" % severity)
            return False
        if not signature or not isinstance(signature, str):
            print("[agent_report] 拒绝: signature 必填(聚合/去重键)")
            return False
        entry = {
            "ts": int(time.time()),  # 秒, 毫秒归一
            "type": type_,
            "source": "agent-self-report",
            "signature": signature,
            "severity": severity,
            "title": str(title)[:120],
            "detail": str(detail)[:MAX_DETAIL],
            "refs": list(refs or []),
        }
        p = paths.agent_reports_log()
        # 粘行自愈(提案丁回流, 2026-10-05): 前一撕行无换行尾时先补 \n,
        # 否则本事件粘在残行上被读者一起跳过, 事件被吞
        try:
            if os.path.getsize(p) > 0:
                with open(p, "rb") as f:
                    f.seek(-1, os.SEEK_END)
                    if f.read(1) != b"\n":
                        with open(p, "a", encoding="utf-8") as f2:
                            f2.write("\n")
        except OSError:
            pass
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        _register_deny(signature)
        return True
    except OSError as ex:
        print("[agent_report] warn: 写入失败(不炸主流程): %s" % ex)
        return False


if __name__ == "__main__":
    ok = append_report(*(sys.argv[1:6]), refs=sys.argv[6:])
    sys.exit(0 if ok else 1)

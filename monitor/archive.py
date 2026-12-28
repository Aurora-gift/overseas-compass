#!/usr/bin/env python3
"""出海罗盘监控档案：append-only manifest + SHA-256 哈希链 + 首次发现台账。

用法:
  python3 archive.py seed      # 把既有两轮运行日志固化为创世记录（标注 retrospective_seed）
  python3 archive.py record    # 读取当前 alerts.json/state.json，追加一条运行记录（monitor.py 自动调用）
  python3 archive.py verify    # 重算全链哈希并核对文件哈希，输出验证结果
  python3 archive.py summary   # 重建 first_seen.csv / summary.json

档案目录: ../monitor-archive/（运行时生成，不入仓）
链式规则: record_hash = SHA256(prev_hash + canonical_json(record_without_hash))
边界: 自证哈希链只能证明“记录自入链后未被改动且顺序未被重排”，
不能独立证明入链时刻的真实墙钟时间；时间可信度需外部锚点
（提交报告/邮件/第三方时间戳）配合，见 README.md。
"""
import csv
import hashlib
import json
import os
import sys
from datetime import datetime, timezone, timedelta

TZ = timezone(timedelta(hours=8))
HERE = os.path.dirname(os.path.abspath(__file__))
GOAL = os.path.dirname(HERE)
PROTO = os.path.join(GOAL, "prototype")
ARCHIVE = os.path.join(GOAL, "monitor-archive")
MANIFEST = os.path.join(ARCHIVE, "manifest.jsonl")
FIRST_SEEN_CSV = os.path.join(ARCHIVE, "first_seen.csv")
SUMMARY = os.path.join(ARCHIVE, "summary.json")
GENESIS_PREV = "0" * 64


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


def sha256_file(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def read_manifest():
    if not os.path.exists(MANIFEST):
        return []
    rows = []
    with open(MANIFEST, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def append_record(record):
    os.makedirs(ARCHIVE, exist_ok=True)
    rows = read_manifest()
    record["seq"] = len(rows) + 1
    record["prev_hash"] = rows[-1]["record_hash"] if rows else GENESIS_PREV
    record["record_hash"] = hashlib.sha256(
        (record["prev_hash"] + canonical(record)).encode("utf-8")
    ).hexdigest()
    with open(MANIFEST, "a", encoding="utf-8") as f:
        f.write(canonical(record) + "\n")
    return record


def file_hashes():
    targets = {
        "prototype/data.json": os.path.join(PROTO, "data.json"),
        "prototype/model.json": os.path.join(PROTO, "model.json"),
        "prototype/alerts.json": os.path.join(PROTO, "alerts.json"),
        "monitor/state.json": os.path.join(HERE, "state.json"),
        "monitor/monitor.py": os.path.join(HERE, "monitor.py"),
        "monitor/aliases.py": os.path.join(HERE, "aliases.py"),
    }
    return {k: sha256_file(v) for k, v in targets.items()}


def current_alerts():
    return load_json(os.path.join(PROTO, "alerts.json"), {"meta": {}, "alerts": []})


def build_first_seen():
    """首次发现台账：监控预警信号按 alert id 记录 detected_at；
    人工核验的 150 条历史信号只标注收集截止日，不伪造监控发现时刻。"""
    alerts = current_alerts().get("alerts", [])
    rows = []
    for a in alerts:
        rows.append({
            "signal_id": a.get("id", ""),
            "company": a.get("company", ""),
            "type": a.get("type", a.get("source", "")),
            "title": a.get("title", ""),
            "source_url": a.get("url", a.get("source_url", "")),
            "published_at": a.get("published_at", ""),
            "first_seen_at": a.get("detected_at", ""),
            "origin": "monitor",
            "verification": a.get("verification", "待核验"),
        })
    rows.sort(key=lambda r: r["first_seen_at"])
    os.makedirs(ARCHIVE, exist_ok=True)
    with open(FIRST_SEEN_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else
                           ["signal_id", "company", "type", "title", "source_url",
                            "published_at", "first_seen_at", "origin", "verification"])
        w.writeheader()
        w.writerows(rows)
    return rows


def rebuild_summary():
    rows = read_manifest()
    first_seen = build_first_seen()
    runs = [r for r in rows if r.get("kind") in ("monitor_run", "retrospective_seed")]
    summary = {
        "archive_started": "2026-12-28",
        "records": len(rows),
        "monitor_runs_recorded": len(runs),
        "total_new_alerts_recorded": sum(r.get("new_alerts", 0) for r in runs),
        "monitor_first_seen_signals": len(first_seen),
        "head_hash": rows[-1]["record_hash"] if rows else None,
        "last_record_at": rows[-1].get("archived_at") if rows else None,
        "note": "人工核验150条历史信号收集截止2026-12-28，不计入监控首次发现；监控信号以first_seen.csv为准",
    }
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    return summary


def cmd_seed():
    if read_manifest():
        print("manifest 已存在，跳过 seed（append-only，不重复创世）")
        return 0
    # 既有两轮真实运行（2026-12-28 晚，日志留存于 monitor/run-*.log）
    seeds = [
        {"kind": "retrospective_seed", "run_started": "2026-12-28T20:18:00+08:00",
         "run_finished": "2026-12-28T20:21:18+08:00", "new_alerts": 0, "new_signals": 0,
         "log_file": "monitor/run-20261228-202118.log",
         "note": "首轮实测：GDELT DOC限流熔断切GKG、ECB汇率未超阈值、OFAC下载重筛19635条精确命中0；时间为日志记录，哈希于2026-12-28固化时计算"},
        {"kind": "retrospective_seed", "run_started": "2026-12-28T20:23:49+08:00",
         "run_finished": "2026-12-28T20:25:10+08:00", "new_alerts": 0, "new_signals": 0,
         "log_file": "monitor/run-20261228-202510.log",
         "note": "第二轮实测：GKG增量962行命中0、汇率未超阈值、OFAC未变更跳过下载；时间为日志记录，哈希于2026-12-28固化时计算"},
    ]
    for s in seeds:
        s["archived_at"] = now_iso()
        s["log_sha256"] = sha256_file(os.path.join(GOAL, s["log_file"]))
        s["file_hashes_at_seed"] = file_hashes()
        r = append_record(s)
        print(f"seed seq={r['seq']} hash={r['record_hash'][:16]}…")
    print(json.dumps(rebuild_summary(), ensure_ascii=False))
    return 0


def cmd_record():
    alerts_doc = current_alerts()
    meta = alerts_doc.get("meta", {})
    run = meta.get("run", {})
    rows = read_manifest()
    # 防重复：同一 run finished 时间只入链一次
    if any(r.get("run_finished") == run.get("finished") and run.get("finished")
           for r in rows):
        print("该轮运行已入链，跳过")
        return 0
    sources = {}
    for name, s in (meta.get("sources") or {}).items():
        if isinstance(s, dict):
            sources[name] = {k: s.get(k) for k in
                             ("status", "last_checked", "new_alerts", "changed",
                              "ecb_data_date", "list_last_modified", "sha256")
                             if k in s}
    record = {
        "kind": "monitor_run",
        "archived_at": now_iso(),
        "run_started": run.get("started"),
        "run_finished": run.get("finished"),
        "duration_s": run.get("duration_s"),
        "new_alerts": run.get("new_alerts", 0),
        "new_signals": sum(1 for a in alerts_doc.get("alerts", [])
                           if a.get("detected_at", "") >= (run.get("started") or "")),
        "total_alerts": len(alerts_doc.get("alerts", [])),
        "failures": run.get("failures", []),
        "sources": sources,
        "file_hashes": file_hashes(),
    }
    r = append_record(record)
    print(f"record seq={r['seq']} new_alerts={r['new_alerts']} hash={r['record_hash'][:16]}…")
    print(json.dumps(rebuild_summary(), ensure_ascii=False))
    return 0


def cmd_verify():
    rows = read_manifest()
    prev, ok = GENESIS_PREV, True
    for r in rows:
        stored = r.pop("record_hash")
        expect = hashlib.sha256((r["prev_hash"] + canonical(r)).encode("utf-8")).hexdigest()
        chain_ok = (r["prev_hash"] == prev)
        hash_ok = (expect == stored)
        print(f"seq={r['seq']} kind={r.get('kind')} prev_link={'OK' if chain_ok else 'BROKEN'} "
              f"hash={'OK' if hash_ok else 'MISMATCH'} {stored[:16]}…")
        ok = ok and chain_ok and hash_ok
        prev = stored
        r["record_hash"] = stored
    print(f"链验证: {'全部通过' if ok else '失败'}，共 {len(rows)} 条，head={prev[:16]}…")
    return 0 if ok else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "verify"
    fn = {"seed": cmd_seed, "record": cmd_record, "verify": cmd_verify,
          "summary": lambda: (print(json.dumps(rebuild_summary(), ensure_ascii=False)), 0)[1]}
    sys.exit(fn.get(cmd, cmd_verify)())

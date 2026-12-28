#!/usr/bin/env python3
"""出海罗盘 · 准实时监控层（花旗杯赛道二）

增量拉取公开信号，生成预警，写入 prototype/alerts.json + alerts.js，
原型 index.html 读取后展示数据新鲜度与真实预警。仅用 Python 标准库，
全部数据源免费、无需 API Key。

数据源与频率（诚实口径：准实时 = 分钟~小时级，非毫秒级）：
  1. GDELT DOC 2.0 API —— 全球新闻索引，约每 15 分钟更新；
     本脚本按企业池英文名分组检索，遵守官方限频（≥5 秒/次，429 退避重试），
     只保存标题/链接/时间/来源（元数据），正文回链原文。
  2. 汇率 Frankfurter（ECB 参考汇率，每工作日发布一次）——
     计算最近两个发布日的单日波动，超阈值生成汇率预警。
     覆盖 USD/EUR/THB/MYR/SGD/PHP/IDR（ECB 币种范围）。
  3. 汇率 open.er-api.com（每日更新）——补 VND/AED/SAR/QAR/OMR 等
     ECB 不覆盖币种的即期值；与本地上一快照对比算波动（首跑只建基线）。
  4. OFAC SDN 名单 —— 先 HEAD 比对 Last-Modified/ETag，有变更才下载
     并做名称重筛；新增命中生成高优先级预警。无变更不重复下载。
  5. 上市公司公告（巨潮资讯）—— 无官方 API，本层不做高频抓取；
     设计为每日低频增量批处理 + 人工核验入库（见说明文档），
     此处只记录最近核验日期，不伪装实时。

预警规则：
  - 新信号命中（GDELT 新文章匹配企业池且链接未见过）
      → 企业时间线新增（待核验）+ 意向指数变化提示；含建厂/投资等
        强关键词时优先级提升。
  - 汇率单日波动 |Δ| ≥ 阈值（默认 0.5%）→ 汇率风险预警，
      列出受影响国家与企业池家数。
  - OFAC 名单变更后出现新的名称命中候选 → 高优先级合规预警，
      须人工复核，不自动定性。

用法：
  python3 monitor.py                # 全量跑一轮
  python3 monitor.py --skip-gdelt   # 跳过新闻（快速检查汇率/OFAC）
  python3 monitor.py --timespan 7d  # GDELT 回溯窗口（默认 3d）
  python3 monitor.py --fx-threshold 0.3
建议调度（由外部 cron 设置，本脚本不自建定时任务）：
  新闻+汇率每小时一轮；OFAC 检查随每轮 HEAD（无变更零下载）。
"""
import argparse
import csv
import hashlib
import html as html_mod
import zipfile
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
GOAL_DIR = os.path.dirname(HERE)
PROTO = os.path.join(GOAL_DIR, "prototype")
STATE_PATH = os.path.join(HERE, "state.json")
CACHE_SDN = os.path.join(HERE, "cache", "SDN.csv")
ALERTS_JSON = os.path.join(PROTO, "alerts.json")
ALERTS_JS = os.path.join(PROTO, "alerts.js")
UA = "CitiCup-ChuhaiLuopan-monitor/1.0 (student research; public data only)"
TZ = timezone(timedelta(hours=8))  # Asia/Shanghai

sys.path.insert(0, HERE)
from aliases import ALIASES  # noqa: E402

REGIONS_EN = ["Vietnam", "Thailand", "Malaysia", "Indonesia", "Philippines",
              "Singapore", "Saudi Arabia", "UAE", "Qatar", "Oman"]
STRONG_KW = ["factory", "plant", "invest", "expansion", "joint venture",
             "groundbreaking", "production", "gigafactory", "subsidiary",
             "acquisition", "contract", "tender", "bid"]
# 币种 -> (中文名, 关联国家)
CURRENCIES = {
    "USD": ("美元", ["跨境结算通用"]),
    "EUR": ("欧元", ["跨境结算通用"]),
    "THB": ("泰铢", ["泰国"]),
    "MYR": ("马来西亚令吉", ["马来西亚"]),
    "SGD": ("新加坡元", ["新加坡"]),
    "PHP": ("菲律宾比索", ["菲律宾"]),
    "IDR": ("印尼盾", ["印度尼西亚"]),
    "VND": ("越南盾", ["越南"]),
    "AED": ("阿联酋迪拉姆", ["阿联酋"]),
    "SAR": ("沙特里亚尔", ["沙特阿拉伯"]),
    "QAR": ("卡塔尔里亚尔", ["卡塔尔"]),
    "OMR": ("阿曼里亚尔", ["阿曼"]),
}
ECB_CCY = ["USD", "EUR", "THB", "MYR", "SGD", "PHP", "IDR"]
ERAPI_ONLY = ["VND", "AED", "SAR", "QAR", "OMR"]
OFAC_URL = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.csv"


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


class Log:
    def __init__(self):
        self.lines = []

    def __call__(self, msg):
        line = f"[{now_iso()}] {msg}"
        print(line, flush=True)
        self.lines.append(line)

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(self.lines) + "\n")


def http_get(url, timeout=45):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.headers, r.read()


def http_head(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA}, method="HEAD")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.headers


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def alert_id(*parts):
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- GDELT
def short_alias(variants):
    """检索用短别名：优先 4~18 字符的品牌名（如 LONGi/JinkoSolar/BYD）。"""
    for v in variants:  # 别名表按常用程度排序，取第一个长度适中的
        if 3 <= len(v) <= 18:
            return v
    return variants[0]


def gdelt_query(aliases, timespan):
    names = " OR ".join(f'"{a}"' for a in aliases)
    q = f"({names})"  # 区域相关性在标题后过滤，避免 AND 过严导致零召回
    url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode({
        "query": q, "mode": "artlist", "maxrecords": 25,
        "timespan": timespan, "sort": "datedesc", "format": "json"})
    last_err = None
    for attempt, wait in enumerate([0, 10]):  # 429 退避（DOC API 对共享出口IP常限流，熔断后走 GKG 流）
        if wait:
            time.sleep(wait)
        try:
            _, _, body = http_get(url, timeout=35)
            return json.loads(body).get("articles", []), None
        except urllib.error.HTTPError as e:
            last_err = f"HTTP {e.code}"
            if e.code != 429:
                break
        except Exception as e:  # noqa: BLE001
            last_err = f"{type(e).__name__}: {e}"
            break
    return None, last_err


def match_company(title, group):
    """group: [(中文名, [别名...])]；标题命中别名（词边界）才算。"""
    t = " " + re.sub(r"[^A-Z0-9 ]", " ", title.upper()) + " "
    for cn, variants in group:
        for v in variants:
            nv = re.sub(r"[^A-Z0-9 ]", " ", v.upper()).strip()
            if len(nv) >= 3 and f" {nv} " in t:
                return cn, v
    return None, None


def run_gdelt(companies, state, log, timespan, max_queries):
    src = {"last_checked": now_iso(), "status": "ok", "queries": 0,
           "queries_failed": 0, "articles_found": 0, "new_alerts": 0,
           "timespan": timespan,
           "note": "GDELT DOC API，索引约每15分钟更新；≥5秒/次限频，只存元数据"}
    alerts = []
    seen = set(state.get("seen_urls", []))
    pool = [(c["name"], ALIASES.get(c["name"], [])) for c in companies]
    pool = [(n, v) for n, v in pool if v]
    groups = [pool[i:i + 5] for i in range(0, len(pool), 5)]
    if max_queries:
        groups = groups[:max_queries]
    consecutive_fail = 0
    for gi, group in enumerate(groups):
        if consecutive_fail >= 2:
            log("GDELT DOC API 连续限流，熔断并切换 GKG 15分钟文件流")
            src["doc_circuit_breaker"] = True
            break
        if gi:
            time.sleep(6)  # 官方限频：1 次 / 5 秒，留余量
        primary = [short_alias(v) for _, v in group]
        articles, err = gdelt_query(primary, timespan)
        src["queries"] += 1
        if articles is None:
            consecutive_fail += 1
            src["queries_failed"] += 1
            log(f"GDELT 第{gi+1}/{len(groups)}组失败: {err}（{','.join(primary)}）")
            continue
        consecutive_fail = 0
        src["articles_found"] += len(articles)
        log(f"GDELT 第{gi+1}/{len(groups)}组: {len(articles)} 篇（{','.join(primary)}）")
        for a in articles:
            url = (a.get("url") or "").strip()
            title = (a.get("title") or "").strip()
            if not url or url in seen:
                continue
            cn, variant = match_company(title, group)
            if not cn:
                continue
            tl = title.lower()
            if not (any(r.lower() in tl for r in REGIONS_EN)
                    or any(k in tl for k in STRONG_KW)):
                continue  # 与出海无关的企业新闻不报，控噪
            seen.add(url)
            strong = [k for k in STRONG_KW if k in title.lower()]
            seendate = a.get("seendate", "")  # 20261228T123000Z
            try:
                dt = datetime.strptime(seendate, "%Y%m%dT%H%M%SZ").replace(
                    tzinfo=timezone.utc).astimezone(TZ)
                published = dt.isoformat(timespec="seconds")
            except Exception:
                published = seendate
            alerts.append({
                "id": alert_id("signal", url),
                "type": "new_signal",
                "priority": "high" if strong else "medium",
                "company": cn,
                "title": f"新信号：{cn} — {title}",
                "published_at": published,
                "detected_at": now_iso(),
                "source": f"GDELT 新闻索引 / {a.get('domain','')}",
                "evidence_url": url,
                "detail": (f"标题命中别名「{variant}」"
                           + (f"，强信号词：{', '.join(strong)}" if strong else "")
                           + "。待人工核验后入企业时间线；"
                             "意向指数提示：核验属实建议 +2~5 分（公告级 +5，新闻级 +2）。"),
                "suggested_action": "客户经理复核原文：确认项目/国家/阶段后更新企业档案，评估金融需求变化",
                "status": "待核验",
            })
    # GKG 15 分钟文件流：DOC 被限流时兜底，也是真正的准实时增量通道
    try:
        gkg_alerts, gkg_info = run_gkg(companies, state, seen, log)
        src.update(gkg_info)
        alerts += gkg_alerts
        if gkg_info.get("gkg_files"):
            src["last_success"] = now_iso()
    except Exception as e:  # noqa: BLE001
        src["gkg_error"] = f"{type(e).__name__}: {e}"
        log(f"GDELT GKG 流失败: {src['gkg_error']}")
    src["new_alerts"] = len(alerts)
    if src["queries_failed"] == src["queries"] and src["queries"] and not src.get("gkg_files"):
        src["status"] = "failed"
    elif src["queries_failed"]:
        src["status"] = "partial"  # DOC 限流但 GKG 流已兜底
    if src["status"] != "failed":
        src["last_success"] = now_iso()
    state["seen_urls"] = sorted(seen)[-5000:]
    return src, alerts


# GKG 文件流：每 15 分钟一个全量增量文件（data.gdeltproject.org），
# 无 API 限频问题；严格匹配（组织名精确/词边界 + 目标国地点）控误报。
GKG_COUNTRIES = {  # FIPS 代码 -> 中文名（V2Locations 字段）
    "VM": "越南", "TH": "泰国", "MY": "马来西亚", "ID": "印度尼西亚",
    "RP": "菲律宾", "SN": "新加坡", "SA": "沙特阿拉伯", "AE": "阿联酋",
    "QA": "卡塔尔", "MU": "阿曼",
}


def run_gkg(companies, state, seen, log, max_files=4):
    _, _, body = http_get("http://data.gdeltproject.org/gdeltv2/lastupdate.txt",
                          timeout=30)
    latest_url = None
    for line in body.decode().splitlines():
        parts = line.split()
        if parts and "gkg" in parts[-1]:
            latest_url = parts[-1]
    if not latest_url:
        raise RuntimeError("lastupdate.txt 未找到 GKG 文件")
    m = re.search(r"(\d{14})\.gkg", latest_url)
    latest_ts = datetime.strptime(m.group(1), "%Y%m%d%H%M%S").replace(
        tzinfo=timezone.utc)
    last_done = state.get("gkg_last_ts", "")
    stamps = []
    ts = latest_ts
    while len(stamps) < max_files:
        stamp = ts.strftime("%Y%m%d%H%M%S")
        if stamp <= last_done:
            break
        stamps.append(stamp)
        ts -= timedelta(minutes=15)
    info = {"gkg_files": 0, "gkg_rows": 0, "gkg_hits": 0,
            "gkg_latest_file": latest_ts.astimezone(TZ).isoformat(timespec="seconds")}
    alerts = []
    alias_map = []  # (norm alias, 中文名, 原别名)
    for c in companies:
        for v in ALIASES.get(c["name"], []):
            nv = norm(v)
            if len(nv) >= 4:  # 短缩写在组织字段误报高，GKG 流不用
                alias_map.append((nv, c["name"], v))
    for stamp in reversed(stamps):
        url = f"http://data.gdeltproject.org/gdeltv2/{stamp}.gkg.csv.zip"
        try:
            _, _, zb = http_get(url, timeout=90)
        except Exception as e:  # noqa: BLE001
            log(f"GKG {stamp} 下载失败: {e}")
            continue
        info["gkg_files"] += 1
        z = zipfile.ZipFile(io.BytesIO(zb))
        with z.open(z.namelist()[0]) as f:
            for line in io.TextIOWrapper(f, encoding="utf-8", errors="replace"):
                info["gkg_rows"] += 1
                cols = line.rstrip("\n").split("\t")
                if len(cols) < 27:
                    continue
                doc_url = cols[4].strip()
                if not doc_url or doc_url in seen:
                    continue
                # 目标国地点过滤
                loc_countries = set()
                for loc in cols[10].split(";"):
                    seg = loc.split("#")
                    if len(seg) > 2 and seg[2] in GKG_COUNTRIES:
                        loc_countries.add(GKG_COUNTRIES[seg[2]])
                if not loc_countries:
                    continue
                # 组织名严格匹配：V2Organizations "Name,offset;..."
                orgs = [norm(o.rsplit(",", 1)[0])
                        for o in cols[14].split(";") if o.strip()]
                title_m = re.search(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", cols[26])
                title = html_mod.unescape(title_m.group(1)).strip() if title_m else ""
                matched = None
                title_norm = " " + re.sub(r"[^A-Z0-9 ]", " ", title.upper()) + " "
                for nv, cn, variant in alias_map:
                    if (any(o == nv or f" {nv} " in f" {o} " for o in orgs)
                            or f" {nv} " in title_norm):
                        matched = (cn, variant)
                        break
                if not matched:
                    continue
                cn, variant = matched
                seen.add(doc_url)
                info["gkg_hits"] += 1
                strong = [k for k in STRONG_KW if k in title.lower()]
                alerts.append({
                    "id": alert_id("signal", doc_url),
                    "type": "new_signal",
                    "priority": "high" if strong else "medium",
                    "company": cn,
                    "title": f"新信号：{cn} — {title or '相关报道（无标题元数据）'}",
                    "published_at": latest_ts.astimezone(TZ).isoformat(timespec="seconds"),
                    "detected_at": now_iso(),
                    "source": f"GDELT GKG 15分钟流 / {cols[3]}",
                    "evidence_url": doc_url,
                    "detail": (f"组织字段命中「{variant}」，地点涉及{'、'.join(sorted(loc_countries))}"
                               + (f"，强信号词：{', '.join(strong)}" if strong else "")
                               + "。待人工核验后入企业时间线；意向指数提示：核验属实建议 +2~5 分。"),
                    "suggested_action": "客户经理复核原文：确认项目/国家/阶段后更新企业档案",
                    "status": "待核验",
                })
        log(f"GKG {stamp}: 累计扫描 {info['gkg_rows']} 行，命中 {info['gkg_hits']} 条")
    if stamps:
        state["gkg_last_ts"] = max(stamps)
    state["seen_urls"] = sorted(seen)[-5000:]
    return alerts, info


# ---------------------------------------------------------------- 汇率
def run_fx(companies, state, log, threshold):
    src = {"last_checked": now_iso(), "status": "ok", "new_alerts": 0,
           "threshold_pct": threshold,
           "note": "Frankfurter(ECB参考汇率,每工作日发布) + open.er-api(每日更新,补VND/AED/SAR/QAR/OMR)"}
    alerts, fx = [], {"base": "CNY", "rates": {}, "changes_pct": {}}
    affected = {}
    for ccy, (_, countries) in CURRENCIES.items():
        affected[ccy] = sum(1 for c in companies
                             if set(c.get("countries", [])) & set(countries))

    def maybe_alert(ccy, pct, rate, prev_rate, data_date, source_name, url):
        if pct is None or abs(pct) < threshold:
            return
        name, countries = CURRENCIES[ccy]
        alerts.append({
            "id": alert_id("fx", ccy, data_date),
            "type": "fx_volatility",
            "priority": "high" if abs(pct) >= 1.0 else "medium",
            "company": None,
            "title": f"汇率预警：人民币兑{name}({ccy}) 单日波动 {pct:+.2f}%",
            "published_at": data_date,
            "detected_at": now_iso(),
            "source": source_name,
            "evidence_url": url,
            "detail": (f"1 CNY = {rate} {ccy}（前值 {prev_rate}），波动 {pct:+.2f}%，"
                       f"超过阈值 {threshold}%。关联国家：{'、'.join(countries)}；"
                       f"企业池中在该国布局 {affected.get(ccy, 0)} 家。"),
            "suggested_action": "向相关企业推送汇率简报，评估远期/期权对冲与结算币种安排",
            "status": "待推送",
        })

    # Frankfurter：最近 12 天区间，取最后两个发布日算单日波动
    try:
        end = datetime.now(TZ).date()
        start = end - timedelta(days=12)
        url = (f"https://api.frankfurter.app/{start}..{end}"
               f"?from=CNY&to={','.join(ECB_CCY)}")
        _, _, body = http_get(url)
        data = json.loads(body)
        dates = sorted(data.get("rates", {}).keys())
        if len(dates) >= 2:
            d_prev, d_last = dates[-2], dates[-1]
            src["ecb_data_date"] = d_last
            src["ecb_prev_date"] = d_prev
            for ccy in ECB_CCY:
                r_last = data["rates"][d_last].get(ccy)
                r_prev = data["rates"][d_prev].get(ccy)
                if r_last and r_prev:
                    pct = (r_last / r_prev - 1) * 100
                    fx["rates"][ccy] = r_last
                    fx["changes_pct"][ccy] = round(pct, 3)
                    maybe_alert(ccy, pct, r_last, r_prev, d_last,
                                "Frankfurter / ECB 参考汇率", url)
            log(f"汇率 ECB: 数据日 {d_last}（前值 {d_prev}），"
                + " ".join(f"{c}{fx['changes_pct'].get(c, 0):+.2f}%" for c in ECB_CCY))
        else:
            src["status"] = "partial"
            log("汇率 ECB: 区间内发布日不足2天，无法算波动")
    except Exception as e:  # noqa: BLE001
        src["status"] = "partial"
        log(f"汇率 Frankfurter 失败: {type(e).__name__}: {e}")

    # open.er-api：补 ECB 不覆盖币种，与本地快照对比
    try:
        url = "https://open.er-api.com/v6/latest/CNY"
        _, _, body = http_get(url)
        data = json.loads(body)
        rates = data.get("rates", {})
        src["erapi_updated"] = data.get("time_last_update_utc", "")
        prev = state.get("fx_snapshot", {})
        prev_rates, prev_date = prev.get("rates", {}), prev.get("date", "")
        today = datetime.now(TZ).date().isoformat()
        for ccy in ERAPI_ONLY:
            r = rates.get(ccy)
            if not r:
                continue
            fx["rates"][ccy] = r
            if prev_rates.get(ccy) and prev_date and prev_date != today:
                pct = (r / prev_rates[ccy] - 1) * 100
                fx["changes_pct"][ccy] = round(pct, 3)
                maybe_alert(ccy, pct, r, prev_rates[ccy], today,
                            f"open.er-api（与 {prev_date} 本地快照对比）", url)
        state["fx_snapshot"] = {"date": today,
                                "rates": {c: rates.get(c) for c in ERAPI_ONLY}}
        log(f"汇率 er-api: 更新 {src['erapi_updated']}，"
            + " ".join(f"{c}={rates.get(c)}" for c in ERAPI_ONLY)
            + ("" if prev_rates else "（首跑建基线，无波动可算）"))
    except Exception as e:  # noqa: BLE001
        src["status"] = "partial"
        log(f"汇率 open.er-api 失败: {type(e).__name__}: {e}")

    src["new_alerts"] = len(alerts)
    if src["status"] == "ok":
        src["last_success"] = now_iso()
    return src, alerts, fx


# ---------------------------------------------------------------- OFAC
SUFFIXES = {"CO", "LTD", "LIMITED", "INC", "CORP", "CORPORATION", "COMPANY",
            "GROUP", "HOLDINGS", "PLC", "LLC", "SA", "AG", "GMBH", "THE", "AND"}


def norm(s):
    toks = re.sub(r"[^A-Z0-9 ]", " ", s.upper()).split()
    return " ".join(t for t in toks if t not in SUFFIXES)


def screen_sdn(raw_bytes, companies):
    entries = []
    text = raw_bytes.decode("utf-8", errors="replace")
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 4 or not row[0].strip().isdigit():
            continue
        entries.append((row[1].strip(), norm(row[1])))
    hits = []
    for c in companies:
        for variant in ALIASES.get(c["name"], []):
            nv = norm(variant)
            if not nv:
                continue
            for sdn_name, ne in entries:
                if not ne:
                    continue
                if nv == ne:
                    kind = "exact"
                elif len(nv) <= 4:
                    kind = "acronym_token" if nv in ne.split() else None
                elif f" {nv} " in f" {ne} ":
                    kind = "substring"
                else:
                    kind = None
                if kind:
                    hits.append({"company": c["name"], "variant": variant,
                                 "sdn_name": sdn_name, "match_type": kind})
    return len(entries), hits


def run_ofac(companies, state, log):
    src = {"last_checked": now_iso(), "status": "ok", "changed": False,
           "new_alerts": 0,
           "note": "OFAC SDN：HEAD比对变更，有变更才下载重筛（名称筛查，须人工复核）"}
    alerts = []
    prev = state.get("ofac", {})
    try:
        _, headers = http_head(OFAC_URL)
        last_mod = headers.get("Last-Modified", "")
        etag = headers.get("ETag", "")
        src["list_last_modified"] = last_mod
        unchanged = (prev.get("last_modified") == last_mod and last_mod
                     and os.path.exists(CACHE_SDN))
        if unchanged:
            src["sha256"] = prev.get("sha256", "")
            src["entries"] = prev.get("entries")
            src["exact_hits"] = prev.get("exact_hits", [])
            log(f"OFAC: 名单未变更（Last-Modified {last_mod}），跳过下载与重筛")
            src["last_success"] = now_iso()
            return src, alerts
        log(f"OFAC: 名单有变更或首跑（Last-Modified {last_mod}），下载重筛…")
        _, _, body = http_get(OFAC_URL, timeout=120)
        sha = hashlib.sha256(body).hexdigest()
        os.makedirs(os.path.dirname(CACHE_SDN), exist_ok=True)
        with open(CACHE_SDN, "wb") as f:
            f.write(body)
        n, hits = screen_sdn(body, companies)
        exact = [h for h in hits if h["match_type"] == "exact"]
        src.update({"changed": prev.get("sha256") not in (None, sha),
                    "sha256": sha, "entries": n, "candidates": len(hits),
                    "exact_hits": exact})
        prev_keys = {f"{h['company']}|{h['sdn_name']}"
                     for h in prev.get("hits", [])}
        for h in hits:
            key = f"{h['company']}|{h['sdn_name']}"
            if prev and key not in prev_keys:  # 首跑只建基线，不报警
                alerts.append({
                    "id": alert_id("ofac", key, sha[:8]),
                    "type": "ofac_hit", "priority": "high",
                    "company": h["company"],
                    "title": f"合规预警：{h['company']} 名称与 OFAC SDN 新增条目相似",
                    "published_at": last_mod, "detected_at": now_iso(),
                    "source": "OFAC SDN 名单（美国财政部）",
                    "evidence_url": OFAC_URL,
                    "detail": (f"别名「{h['variant']}」与 SDN 条目「{h['sdn_name']}」"
                               f"{h['match_type']} 匹配。名称筛查≠制裁认定，须合规人工复核。"),
                    "suggested_action": "立即暂停营销动作，交合规部门复核实体身份后再决定",
                    "status": "待合规复核",
                })
        state["ofac"] = {"last_modified": last_mod, "etag": etag, "sha256": sha,
                         "entries": n, "hits": hits, "exact_hits": exact,
                         "screened_at": now_iso()}
        src["new_alerts"] = len(alerts)
        log(f"OFAC: {n} 条，候选 {len(hits)}（精确命中 {len(exact)}），"
            f"新增候选预警 {len(alerts)}，sha256={sha[:12]}…")
        src["last_success"] = now_iso()
    except Exception as e:  # noqa: BLE001
        src["status"] = "failed"
        src["error"] = f"{type(e).__name__}: {e}"
        log(f"OFAC 失败: {src['error']}")
    return src, alerts


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="出海罗盘准实时监控")
    ap.add_argument("--timespan", default="3d", help="GDELT 回溯窗口，如 1d/3d/7d")
    ap.add_argument("--fx-threshold", type=float, default=0.5,
                    help="汇率单日波动预警阈值（%%，默认0.5）")
    ap.add_argument("--skip-gdelt", action="store_true")
    ap.add_argument("--skip-fx", action="store_true")
    ap.add_argument("--skip-ofac", action="store_true")
    ap.add_argument("--max-gdelt-queries", type=int, default=0,
                    help="限制 GDELT 查询组数（0=全部企业池）")
    args = ap.parse_args()

    log = Log()
    t0 = time.time()
    started = now_iso()
    data = load_json(os.path.join(PROTO, "data.json"), {"companies": [], "meta": {}})
    companies = data.get("companies", [])
    state = load_json(STATE_PATH, {})
    # 已有信号链接计入已见，避免把人工核验样本重复报为新信号
    seen = set(state.get("seen_urls", []))
    for c in companies:
        for s in c.get("signals", []):
            if s.get("source_url"):
                seen.add(s["source_url"])
    state["seen_urls"] = sorted(seen)
    log(f"监控启动：企业池 {len(companies)} 家，已见链接 {len(seen)} 条")

    sources, new_alerts, fx = {}, [], {}
    if not args.skip_gdelt:
        sources["gdelt"], a = run_gdelt(companies, state, log,
                                        args.timespan, args.max_gdelt_queries)
        new_alerts += a
    if not args.skip_fx:
        sources["fx"], a, fx = run_fx(companies, state, log, args.fx_threshold)
        new_alerts += a
    if not args.skip_ofac:
        sources["ofac"], a = run_ofac(companies, state, log)
        new_alerts += a
    sources["announcements"] = {
        "mode": "每日批处理（设计）",
        "last_verified": data.get("meta", {}).get("generated", ""),
        "note": "巨潮资讯无官方API：低频增量采集+人工核验入库，不做高频抓取，不伪装实时",
    }

    # 合并累计预警（按 id 去重，新预警在前，上限 500）
    prev_alerts = load_json(ALERTS_JSON, {}).get("alerts", [])
    merged, ids = [], set()
    for a in new_alerts + prev_alerts:
        if a["id"] not in ids:
            ids.add(a["id"])
            merged.append(a)
    merged = merged[:500]

    duration = round(time.time() - t0, 1)
    failures = [f"{k}:{v.get('status')}" for k, v in sources.items()
                if isinstance(v, dict) and v.get("status") in ("failed", "partial")]
    out = {
        "meta": {
            "generated_at": now_iso(),
            "monitor": "monitor/monitor.py（准实时：分钟~小时级）",
            "sources": sources,
            "run": {"started": started, "finished": now_iso(),
                    "duration_s": duration, "new_alerts": len(new_alerts),
                    "failures": failures},
        },
        "fx": fx,
        "alerts": merged,
    }
    with open(ALERTS_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    with open(ALERTS_JS, "w", encoding="utf-8") as f:
        f.write("window.ALERTS=" + json.dumps(out, ensure_ascii=False) + ";\n")
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    log(f"完成：新增预警 {len(new_alerts)} 条，累计 {len(merged)} 条，"
        f"耗时 {duration}s，失败/部分失败：{failures or '无'}")
    log.save(os.path.join(HERE, f"run-{datetime.now(TZ):%Y%m%d-%H%M%S}.log"))
    # 监控档案：append-only manifest + 哈希链（失败不影响监控主流程，但留痕）
    try:
        import archive as _archive
        _archive.cmd_record()
    except Exception as e:
        log(f"监控档案入链失败: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

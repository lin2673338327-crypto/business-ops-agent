#!/usr/bin/env python3
"""示例箱包周度运营指标切片脚本。

输入原始周度运营数据 JSON，输出唯一可信的数值事实源 weekly_facts.json。
周报中出现的任何数字都必须来自本文件，模型不得心算或补齐。

用法:
    python scripts/slice_metrics.py examples/demo_weekly_mock.json
    python scripts/slice_metrics.py input.json -o output/weekly_facts.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile
from datetime import datetime

EPS = 1e-9

LABELS = {
    "violation": "【需人工兜底核查】",
    "warn": "【预警】",
    "ok": "正常",
    "na": "数据缺失",
}

RATE_FIELDS = (
    "ctr",
    "engagement_rate",
    "fav_rate",
    "cvr",
    "return_rate",
    "gross_margin",
)
ABS_FIELDS = ("impressions", "gmv", "roi")
ALL_FIELDS = ("impressions", "ctr", "engagement_rate", "fav_rate", "cvr", "gmv", "roi", "gross_margin", "return_rate")

FIELD_LABELS = {
    "impressions": "曝光量",
    "ctr": "点击率",
    "engagement_rate": "互动率",
    "fav_rate": "收藏率",
    "cvr": "转化率",
    "gmv": "GMV",
    "roi": "ROI",
    "gross_margin": "毛利率",
    "return_rate": "退货率",
    "gmv_change_wow": "GMV 环比",
}

# 越小越好的指标：健康线方向固定为 max，不受配置 direction 影响
LOWER_IS_BETTER = {"return_rate"}


# ---------------------------------------------------------------- 基础工具


def num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def r4(value):
    if value is None:
        return None
    return round(value + 0.0, 4)


def r2(value):
    if value is None:
        return None
    return round(value + 0.0, 2)


def safe_div(a, b):
    if a is None or b is None or abs(b) < EPS:
        return None
    return a / b


def pct(value, digits=1):
    return "—" if value is None else f"{value * 100:.{digits}f}%"


def chg(now, prev):
    """相对变化率。任一值缺失或基期为 0 时返回 None（= 数据无法比较）。"""
    if now is None or prev is None or abs(prev) < EPS:
        return None
    return (now - prev) / abs(prev)


def pct_point(now, prev):
    if now is None or prev is None:
        return None
    return now - prev


def fmt_signed_pct(value, digits=1):
    if value is None:
        return "—"
    return f"{value * 100:+.{digits}f}%"


def fmt_signed_pp(value, digits=2):
    if value is None:
        return "—"
    return f"{(value * 100):+.{digits}f}pp"


def direction_for(field, health_lines):
    if field in LOWER_IS_BETTER:
        return "max"
    return (health_lines.get("direction") or {}).get(field, "min")


def deviation(field, value, line):
    """相对健康线的偏离度（正数 = 偏向不利方向）。缺失返回 None。"""
    if value is None or line is None:
        return None
    if field in LOWER_IS_BETTER:
        return (value - line) / line if abs(line) > EPS else None
    if line == 0:
        return -(value) if value < 0 else 0.0
    return (line - value) / abs(line)


# ---------------------------------------------------------------- 单条记录


def normalize_record(rec, index, health_lines, config):
    cur = rec.get("current_week") or {}
    prev = rec.get("previous_week") or {}
    missing = []

    def pick(src, field):
        value = num(src.get(field))
        if value is None:
            missing.append(field)
        return value

    values = {field: pick(cur, field) for field in ALL_FIELDS}
    prev_values = {field: pick(prev, field) for field in ALL_FIELDS}

    checks = []
    for field in ALL_FIELDS:
        line = num((health_lines or {}).get(field))
        value = values[field]
        if line is None:
            continue
        dev = deviation(field, value, line)
        status = LABELS["na"] if dev is None else (LABELS["ok"] if dev <= 0 else LABELS["warn"])
        delta_multiple = None
        if field == "return_rate" and norm_percent(value) > norm_percent(line):
            delta_multiple = r2((norm_percent(value) / norm_percent(line)))
        checks.append(
            {
                "field": field,
                "field_label": FIELD_LABELS.get(field, field),
                "value": r4(value),
                "line": r4(line),
                "direction": direction_for(field, health_lines or {}),
                "deviation": r4(dev),
                "deviation_label": (
                    "数据缺失" if dev is None
                    else ("达标" if dev <= 0 else f"偏离健康线 {dev * 100:.1f}%")
                ),
                "status": status,
                "multiple_of_line": delta_multiple,
            }
        )

    expected = [c for c in checks if c["deviation"] is not None]
    warnings = [c for c in expected if c["deviation"] > 0]
    hits = len(expected) - len(warnings)
    headroom = safe_div(sum(c["deviation"] for c in expected), len(expected)) if expected else None
    health_score = round(100 * hits / len(expected), 2) if expected else 0.0
    smax = config.get("health_score_max") or 1.0
    behavioral = [c for c in expected if c["field"] in ("ctr", "engagement_rate", "fav_rate")]
    bh_hits = len([c for c in behavioral if c["deviation"] <= 0])
    behavioral_health = round(100 * bh_hits / len(behavioral), 2) if behavioral else None

    gmv = values["gmv"]
    prev_gmv = prev_values["gmv"]
    if gmv is not None and prev_gmv is not None:
        gmv_delta = gmv - prev_gmv
        gmv_change = chg(gmv, prev_gmv)
    else:
        gmv_delta = None
        gmv_change = None

    priority = config.get("perfect_priority") or {}
    is_perfect = bool(expected) and not warnings
    if is_perfect and health_score >= num(priority.get("health_score_min")) is not None and (
        health_score >= (num(priority.get("health_score_min")) or 0)
        and (gmv_delta or 0) > (num(priority.get("gmv_delta_gt")) or 0)
    ):
        priority_label = priority.get("label") or "完美引流品"
    else:
        priority_label = ""

    return {
        "turnover": None,
        "sku": rec.get("sku") or f"ROW-{index}",
        "name": rec.get("name") or "",
        "category": rec.get("category") or "",
        "platform": rec.get("platform") or "",
        "store": rec.get("store") or "",
        "channel": rec.get("channel") or "电商",
        "content_type": rec.get("content_type") or "",
        "publish_slot": rec.get("publish_slot") or "",
        "notes": rec.get("notes") or "",
        "current": {k: r4(v) for k, v in values.items()},
        "previous": {k: r4(v) for k, v in prev_values.items()},
        "changes": {
            field: r4(pct_point(values[field], prev_values[field]))
            for field in RATE_FIELDS
        },
        "gmv_delta": r4(gmv_delta),
        "gmv_change_wow": r4(gmv_change),
        "missing_fields": sorted(set(missing)),
        "health_checks": checks,
        "health_score": health_score,
        "health_hits": hits,
        "health_expected": len(expected),
        "headroom_avg": r4(headroom),
        "behavioral_health": behavioral_health,
        "warnings": [c["field_label"] for c in warnings],
        "warn_count": len(warnings),
        "warn_fields": [c["field"] for c in warnings],
        "warn_labels": sorted(set(c["field_label"] for c in warnings)),
        "is_perfect": is_perfect,
        "priority": priority_label,
        "score": None,
    }


def norm_percent(value):
    return value or 0.0


# ---------------------------------------------------------------- 大盘汇总


def aggregate(records, health_lines, keys, label, facts_notes, config):
    present = [r for r in records if r["current"]["gmv"] is not None]
    if not present:
        return None
    gmv = sum(r["current"]["gmv"] for r in present)
    prev_present = [r for r in present if r["previous"]["gmv"] is not None]
    gmv_prev = sum(r["previous"]["gmv"] for r in prev_present) if prev_present else None
    missing = []
    if len(prev_present) != len(present):
        missing.append("previous.gmv")

    def weighted(field, src):
        total, weight = 0.0, 0.0
        for r in present:
            v = r[src][field]
            g = r[src]["gmv"]
            if v is None or g is None:
                continue
            if field in ("impressions", "gmv"):
                total += v
                weight += 1
            else:
                total += v * g
                weight += g
        if weight <= 0:
            return None
        return total if field in ("impressions", "gmv") else total / weight

    block = {"scope": label, "keys": dict(keys), "sku_count": len(present)}
    for field in ABS_FIELDS + RATE_FIELDS:
        now = weighted(field, "current")
        prev = weighted(field, "previous")
        block[field] = r4(now)
        block[f"{field}_prev"] = r4(prev)
        if field in RATE_FIELDS:
            block[f"{field}_pp"] = r4(pct_point(now, prev))
            block[f"{field}_chg"] = r4(chg(now, prev))
        else:
            block[f"{field}_chg"] = r4(chg(now, prev))
    block["gmv_prev"] = r4(gmv_prev)
    block["gmv_delta"] = r4(gmv - gmv_prev) if gmv_prev is not None else None
    block["gmv_change_wow"] = r4(chg(gmv, gmv_prev))
    parent_total = config.get("_grand_total") or gmv
    block["gmv_share"] = r4(gmv / parent_total) if parent_total else None

    checks = []
    lines = dict(health_lines or {})
    for field in ALL_FIELDS + ("gmv_change_wow",):
        line = num(lines.get(field))
        value = block.get(field)
        if line is None:
            continue
        if field == "gmv_change_wow":
            dev = round(value - line, 4) if value is not None else None
        else:
            dev = deviation(field, value, line)
        status = LABELS["na"] if dev is None else (LABELS["ok"] if dev <= 0 else LABELS["warn"])
        checks.append(
            {
                "field": field,
                "field_label": FIELD_LABELS.get(field, field),
                "value": r4(value),
                "line": r4(line),
                "deviation": r4(dev),
                "deviation_label": (
                    "数据缺失" if dev is None
                    else (f"偏离健康线 {dev * 100:.1f}%" if field != "gmv_change_wow"
                          else f"低于健康线 {abs(dev) * 100:.1f}pp")
                ),
                "status": status,
            }
        )
    block["health_checks"] = checks
    block["warn_fields"] = [c["field_label"] for c in checks if c["status"] == LABELS["warn"]]
    block["missing_fields"] = sorted(set(missing))
    return block


def build_inventory(records):
    by_channel = {}
    for r in records:
        c = by_channel.setdefault(r["channel"], {"channel": r["channel"], "sku_count": 0})
        c["sku_count"] += 1
    by_platform = {}
    for r in records:
        key = f"{r['channel']}|{r['platform']}"
        p = by_platform.setdefault(
            key,
            {
                "key": key,
                "channel": r["channel"],
                "platform": r["platform"],
                "sku_count": 0,
                "gmv": 0.0,
                "gmv_prev": 0.0,
                "gmv_prev_available": True,
                "impressions": 0.0,
                "sku_missing_fields": [],
            },
        )
        p["sku_count"] += 1
        if r["current"]["gmv"] is not None:
            p["gmv"] += r["current"]["gmv"]
        if r["previous"]["gmv"] is not None:
            p["gmv_prev"] += r["previous"]["gmv"]
        else:
            p["gmv_prev_available"] = False
        if r["current"]["impressions"] is not None:
            p["impressions"] += r["current"]["impressions"]
        if r["missing_fields"]:
            for f in r["missing_fields"]:
                p["sku_missing_fields"].append({"sku": r["sku"], "field": f})
    first_missing = {}
    for p in by_platform.values():
        fields = sorted({m["field"] for m in p["sku_missing_fields"]})
        for f in fields:
            first_missing.setdefault(f, []).append(f"{p['platform']} {p['sku_count']}条")
        p["missing_fields"] = fields
    inv = {
        "channels": sorted(by_channel.values(), key=lambda x: -x["sku_count"]),
        "platforms": sorted(by_platform.values(), key=lambda x: -x["gmv"]),
        "missing_field_summary": first_missing,
    }
    total_gmv = sum(p["gmv"] for p in inv["platforms"]) or 1.0
    for p in inv["platforms"]:
        p["gmv"] = r4(p["gmv"])
        p["gmv_prev"] = r4(p["gmv_prev"]) if p["gmv_prev_available"] else None
        p["gmv_change_wow"] = r4(chg(p["gmv"], p["gmv_prev"]))
        p["impressions"] = r4(p["impressions"])
        p["gmv_share"] = r4(p["gmv"] / total_gmv)
    for c in inv["channels"]:
        gmv = sum(p["gmv"] for p in inv["platforms"] if p["channel"] == c["channel"])
        c["gmv"] = r4(gmv)
        c["gmv_share"] = r4(gmv / total_gmv)
    return inv


# ---------------------------------------------------------------- 主流程


def slice_metrics(data, config):
    health_lines = data.get("health_lines") or {}
    raw_records = data.get("records") or []
    missing_fields_note = (data.get("meta") or {}).get("missing_fields_note", "")

    records = [normalize_record(r, i, health_lines, config) for i, r in enumerate(raw_records)]
    valid = [r for r in records if r["current"]["gmv"] is not None]

    # 综合得分：健康达标率(0-1) + GMV 增量可分为 + 库存/现金效率
    inv_cfg = config.get("inventory")
    if inv_cfg:
        inv_by_sku = {}
        for item in inv_cfg.get("items", []):
            inv_by_sku[item["sku"]] = item
        cash_gmv = sum((inv_by_sku.get(r["sku"], {}) or {}).get("gmv", 0) or 0 for r in valid) or None
        inventory = {
            "gmv_total": r4(cash_gmv),
            "turnover_enabled": True,
            "items": [],
        }
        for r in valid:
            item = inv_by_sku.get(r["sku"])
            r["turnover"] = None
            if not item:
                continue
            cost = r["current"]["gmv"] * (1 - (r["current"]["gross_margin"] or 0))
            monthly = r["current"]["gmv"] * 4.33
            avg_inv = (item["weekly_stock"] + item["week_end_stock"]) / 2
            turnover = safe_div(monthly, avg_inv)
            r["turnover"] = r4(turnover)
            inv_cfg_inventory = {
                "sku": r["sku"],
                "name": r["name"],
                "cost_of_goods_weekly": r2(cost),
                "monthly_cogs_run_rate": r2(monthly * (1 - (r["current"]["gross_margin"] or 0))),
                "avg_inventory_weekly_avg": r2(avg_inv),
                "turnaround_months": r4(safe_div(avg_inv, monthly * (1 - (r["current"]["gross_margin"] or 0))))
                if r["current"]["gross_margin"] is not None else None,
            }
            inventory["items"].append(inv_cfg_inventory)
        for item in inventory["items"]:
            record = next((r for r in valid if r["sku"] == item["sku"]), None)
            if record:
                item["turnover"] = record["turnover"]
        max_inv = max((i["turnaround_months"] or 0) for i in inventory["items"]) if inventory["items"] else None
        if max_inv is not None and max_inv >= (config.get("turnover_alert_months") or 6):
            alerts = [i for i in inventory["items"] if (i["turnaround_months"] or 0) >= (config.get("turnover_alert_months") or 6)]
            inventory["max_turnaround_months"] = r4(max_inv)
            inventory["alert_skus"] = [f"{i['sku']} {i['name']} {i['turnaround_months']}个月" for i in alerts]
        turns = [i["turnover"] for i in inventory["items"] if i.get("turnover")]
        inventory["turnover_span"] = max(turns) if turns else None
    else:
        inventory = None

    measured = [r for r in valid if r["health_expected"] > 0]
    if measured:
        # GMV 增量归一采用半衰减：同为负增长时，跌得少的商品反而更该进 Bottom，
        # 因此按 floor(最差值/2) 截断下界，让极端亏损者掉出 Bottom 候选而不是抢占名额。
        gd_values = [r["gmv_delta"] or 0 for r in valid]
        gd_min, gd_max = min(gd_values), max(gd_values)
        gd_floor = gd_min / 2 if gd_min < 0 else gd_min
        span = max(gd_max - gd_floor, EPS)
        s_max = config.get("health_score_max") or 1.0
        weights = config.get("score_weights") or {"health": 0.3, "gmv_delta": 0.4, "turnover": 0.3}
        base = weights["health"] + weights["gmv_delta"]
        measured = [r for r in valid if r["health_expected"] > 0]
        h_min = min((r["headroom_avg"] or 0) for r in measured) if measured else 0.0
        h_max = max((r["headroom_avg"] or 0) for r in measured) if measured else 0.0
        h_span = max(h_max - h_min, EPS)
        # 库存效率项：单位存货月产出越高越好，按最大值归一
        turns = [r["turnover"] for r in valid if r.get("turnover")]
        span_t = max(turns) if turns else None
        for r in valid:
            hs = (r["health_score"] / 100) / s_max if s_max else 0
            displaced = max(min((r["gmv_delta"] or 0), gd_max), gd_floor)
            gdisp = (displaced - gd_floor) / span
            r["gmv_delta_displaced"] = r4(displaced)
            headroom_disp = ((r["headroom_avg"] or 0) - h_min) / h_span if r["health_expected"] else 1.0
            turn = weights["turnover"] * (1 - (r["turnover"] or 0) / span_t) if span_t else 0.0
            if inventory:
                r["score"] = round(weights["health"] * (1 - hs) + weights["gmv_delta"] * gdisp + turn, 4)
            else:
                r["score"] = round(
                    weights["health"] * (1 - hs) + 0.3 * headroom_disp + weights["gmv_delta"] * gdisp,
                    4,
                )
            r["turnover_component"] = r4(turn)
            r["headroom_disp"] = r4(headroom_disp)

    ranked = sorted(valid, key=lambda r: (-(r["score"] or 0), -(r["gmv_delta"] or 0)))
    top_n = config.get("top_n", 3)
    bottom_n = config.get("bottom_n", 2)

    # 爆款池准入：GMV 必须增长，且健康分不低于 floor。
    # 只看健康分不看增长的链接是引流品/清库存品，混进 Top 会让负责人把预算压在不再增长的品上。
    min_hs = config.get("top_health_floor", 60)
    top_pool = [
        r for r in ranked
        if (r["gmv_change_wow"] is not None and r["gmv_change_wow"] > 0) and r["health_score"] >= min_hs
    ]
    if not top_pool:
        top_pool = [r for r in ranked if r["health_score"] >= min_hs] or ranked
    top = top_pool[:top_n]

    top_skus = {t["sku"] for t in top}
    bottom_pool = [r for r in valid if r["sku"] not in top_skus]
    bottom = sorted(
        bottom_pool,
        key=lambda r: (r["gmv_change_wow"] if r["gmv_change_wow"] is not None else 0, r["health_score"]),
    )[:bottom_n]

    perfect = [r for r in valid if r["is_perfect"] and r["sku"] not in top_skus]

    total_gmv = sum(r["current"]["gmv"] or 0 for r in valid) or 1.0
    for r in records:
        if r["current"]["gmv"] is not None:
            r["gmv_share"] = r4(r["current"]["gmv"] / total_gmv)

    # 异常预警
    anomalies = []
    roi_break = []
    alert_mult = health_lines.get("return_rate_alert_multiple") or 1.3
    for r in records:
        missing_heavy = [f for f in r["missing_fields"] if f in ("gmv", "cvr", "return_rate")]
        if missing_heavy:
            anomalies.append({
                "type": "数据缺失",
                "sku": r["sku"],
                "name": r["name"],
                "channel": r["channel"],
                "platform": r["platform"],
                "detail": "本周或上周缺 {0}，请核实对应统计周期，不按零处理".format(
                    "、".join(FIELD_LABELS[f] for f in missing_heavy)
                ),
                "label": LABELS["violation"],
            })
        rr = r["current"]["return_rate"]
        line_rr = num(health_lines.get("return_rate"))
        if rr is not None and line_rr is not None and rr > line_rr:
            is_outlier = rr >= line_rr * alert_mult
            if is_outlier:
                size_note = ""
                if r["current"]["gmv"] is not None and r["gmv_share"] < 0.05:
                    size_note = "；该链接 GMV 占比 {0}，影响面有限，但归因口径不能漏".format(pct(r["gmv_share"]))
                anomalies.append({
                    "type": "退货率统计异常",
                    "sku": r["sku"],
                    "name": r["name"],
                    "channel": r["channel"],
                    "platform": r["platform"],
                    "detail": "退货率 {0}，为健康线 {1} 的 {2} 倍，需核查是否统计口径/物流破损/标题描述误导{3}".format(
                        pct(rr), pct(line_rr), r2(rr / line_rr), size_note
                    ),
                    "label": LABELS["violation"],
                })
        roi = r["current"]["roi"]
        line_roi = num(health_lines.get("roi"))
        if roi is not None and line_roi is not None and roi < line_roi * (health_lines.get("roi_alert_ratio") or 0.5):
            roi_break.append(r["sku"])
        eng_now, eng_prev = r["current"]["engagement_rate"], r["previous"]["engagement_rate"]
        if eng_now is not None and eng_prev is not None:
            drop = chg(eng_now, eng_prev)
            if drop is not None and drop <= (health_lines.get("fatigue_alert_engagement_drop") or -0.25) and (r["current"]["gmv"] or 0) > 0:
                anomalies.append({
                    "type": "内容疲劳",
                    "sku": r["sku"],
                    "name": r["name"],
                    "channel": r["channel"],
                    "platform": r["platform"],
                    "detail": "互动率环比 {0}，建议核实素材与投放变化".format(fmt_signed_pct(drop)),
                    "label": LABELS["warn"],
                })
        gw = r["gmv_change_wow"]
        if gw is not None and gw <= (health_lines.get("gmv_drop_alert") or -0.2):
            anomalies.append({
                "type": "GMV 断崖",
                "sku": r["sku"],
                "name": r["name"],
                "channel": r["channel"],
                "platform": r["platform"],
                "detail": "GMV 环比 {0}，跌幅超过 {1} 的止损阈值，当日即需检查活动/库存/竞品动作".format(
                    fmt_signed_pct(gw), pct(abs(health_lines.get("gmv_drop_alert") or -0.2), 0)
                ),
                "label": LABELS["warn"],
            })

    if missing_fields_note:
        anomalies.append({
            "type": "数据缺失",
            "sku": "—",
            "name": "整表口径提示",
            "channel": "全域",
            "platform": "全域",
            "detail": missing_fields_note,
            "label": LABELS["violation"],
        })

    # 全部链接 ROI 同时跌破半线，单条解释不成立，应按系统性异常升级
    roi_total = len([r for r in records if r["current"]["roi"] is not None])
    if roi_total >= 3 and len(roi_break) == roi_total:
        anomalies.append({
            "type": "投放效率系统性异常",
            "sku": "—",
            "name": "全域 ROI 同步跌破半线",
            "channel": "全域",
            "platform": "全域",
            "detail": "全部 {0} 条链接 ROI 同时低于健康线一半（{1}），单条解释不成立，需优先核查计费口径、优惠券叠加或回传数据口径".format(
                roi_total, "、".join(roi_break)
            ),
            "label": LABELS["violation"],
        })

    market = aggregate(valid, health_lines, {"channel": "全部渠道"}, "大盘（电商+批发）", [], config)
    channel_cfg = dict(config)
    channel_cfg["_grand_total"] = (market or {}).get("gmv")
    channel_blocks = []
    for c in ("电商", "批发"):
        block = aggregate([r for r in valid if r["channel"] == c], health_lines, {"channel": c}, f"{c}渠道", [], channel_cfg)
        if block:
            channel_blocks.append(block)

    def compact(r):
        return {
            "sku": r["sku"],
            "name": r["name"],
            "category": r["category"],
            "platform": r["platform"],
            "store": r["store"],
            "channel": r["channel"],
            "content_type": r["content_type"],
            "publish_slot": r["publish_slot"],
            "metrics": r["current"],
            "previous_metrics": r["previous"],
            "changes": r["changes"],
            "gmv_delta": r["gmv_delta"],
            "gmv_change_wow": r["gmv_change_wow"],
            "gmv_change_wow_label": fmt_signed_pct(r["gmv_change_wow"]),
            "gmv_share": r["gmv_share"],
            "health_score": r["health_score"],
            "health_hits": r["health_hits"],
            "health_expected": r["health_expected"],
            "headroom_avg": r["headroom_avg"],
            "turnover": r["turnover"],
            "behavioral_health": r["behavioral_health"],
            "warn_count": r["warn_count"],
            "warn_fields": r["warn_fields"],
            "warn_labels": r["warn_labels"],
            "health_checks": r["health_checks"],
            "is_perfect": r["is_perfect"],
            "priority": r["priority"],
            "score": r["score"],
            "notes": r["notes"],
            "missing_fields": r["missing_fields"],
        }

    def fact_lines(r):
        out = []
        for c in r["health_checks"]:
            value = c["value"]
            line = c["line"]
            if c["field"] == "impressions":
                out.append(f"曝光 {int(value)}（无健康线口径）")
            elif c["field"] == "roi":
                out.append(f"ROI {value}（线上 {line}）")
            elif c["field"] == "gmv":
                out.append(f"GMV {value}（无健康线口径）")
            else:
                out.append(f"{c['field_label']} {pct(value)}（线上 {pct(line)}，{c['deviation_label']}）")
        return out

    def build_fact_block(r, index):
        return {
            "rank": index,
            "sku": r["sku"],
            "name": r["name"],
            "category": r["category"],
            "channel": r["channel"],
            "platform": r["platform"],
            "store": r["store"],
            "content_type": r["content_type"],
            "publish_slot": r["publish_slot"],
            "confidence": "事实（脚本计算）",
            "metrics_current": r["current"],
            "metrics_previous": r["previous"],
            "pp_changes": {k: v for k, v in r["changes"].items() if v is not None},
            "gmv_delta": r["gmv_delta"],
            "gmv_change_wow": r["gmv_change_wow"],
            "gmv_change_wow_label": fmt_signed_pct(r["gmv_change_wow"]),
            "gmv_share": r["gmv_share"],
            "score": r["score"],
            "health_score": r["health_score"],
            "health_hits": r["health_hits"],
            "health_expected": r["health_expected"],
            "headroom_avg": r["headroom_avg"],
            "turnover": r["turnover"],
            "behavioral_health": r["behavioral_health"],
            "warn_fields": [{"field": c["field"], "label": c["field_label"], "deviation": c["deviation"], "deviation_label": c["deviation_label"]} for c in r["health_checks"] if c["status"] == LABELS["warn"]],
            "fact_lines": fact_lines(r),
            "notes": r["notes"],
            "missing_fields": r["missing_fields"],
        }

    def labeled_block(r, index):
        block = build_fact_block(r, index)
        # 统一给模型可直接引用的"已格式化"字段，避免模型自己算格式化再出错
        m, p, ch = r["current"], r["previous"], r["changes"]
        block["display"] = {
            "曝光": "—" if m["impressions"] is None else f"{int(m['impressions']):,}",
            "CTR": pct(m["ctr"]),
            "互动率": pct(m["engagement_rate"]),
            "收藏率": pct(m["fav_rate"]),
            "CVR": pct(m["cvr"]),
            "GMV": "—" if m["gmv"] is None else f"{m['gmv']:,.0f}",
            "ROI": "—" if m["roi"] is None else f"{m['roi']:.2f}",
            "毛利率": pct(m["gross_margin"]),
            "退货率": pct(m["return_rate"]),
        }
        block["display_changes"] = {
            "CTR": fmt_signed_pp(ch["ctr"]),
            "互动率": fmt_signed_pp(ch["engagement_rate"]),
            "收藏率": fmt_signed_pp(ch["fav_rate"]),
            "CVR": fmt_signed_pp(ch["cvr"]),
            "毛利率": fmt_signed_pp(ch["gross_margin"]),
            "退货率": fmt_signed_pp(ch["return_rate"]),
            "GMV": fmt_signed_pct(r["gmv_change_wow"]),
            "GMV 增量": "—" if r["gmv_delta"] is None else f"{r['gmv_delta']:+,.0f}",
        }
        block["debt_flags"] = [] if r["warn_count"] == 0 else [f"{l} 未达标" for l in r["warn_labels"]]
        block["display"]["GMV占比"] = pct(r["gmv_share"])
        block["display"]["健康达标率"] = f"{r['health_hits']}/{r['health_expected']}"
        return block

    for i, r in enumerate(top, 1):
        r["fact_block"] = labeled_block(r, i)
    for i, r in enumerate(bottom, 1):
        r["fact_block"] = labeled_block(r, i)

    facts_notes = []
    if missing_fields_note:
        facts_notes.append(missing_fields_note)
    manual_review = [
        {"sku": a["sku"], "name": a["name"], "type": a["type"], "label": a["label"], "detail": a["detail"]}
        for a in anomalies
    ]

    eligible = [r["sku"] for r in perfect]
    inv_block = build_inventory(records)
    return {
        "meta": {
            "generated_by": "scripts/slice_metrics.py",
            "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "source_file": data.get("meta", {}).get("source_file", ""),
            "contract": "本文件是周报唯一数值来源；模型不得修改、补算或外推其中任何数字",
            "company": (data.get("meta") or {}).get("company", ""),
            "report_week": (data.get("meta") or {}).get("report_week", ""),
            "week_start": (data.get("meta") or {}).get("week_start", ""),
            "week_end": (data.get("meta") or {}).get("week_end", ""),
            "prev_week": (data.get("meta") or {}).get("prev_week", ""),
            "currency": (data.get("meta") or {}).get("currency", "CNY"),
            "owner": (data.get("meta") or {}).get("owner", ""),
            "data_note": (data.get("meta") or {}).get("data_note", ""),
            "record_count": len(records),
            "valid_record_count": len(valid),
            "ranking_method": "score = 健康度(0-1) + GMV增量归一 + 库存效率(有库存数据时)；Top 按 score 降序、同分按 GMV 增量；Bottom 按 GMV 环比升序、再按健康分升序；完美引流品（全项达标但 GMV 零增长）单独列出，不占 Top 名额",
            "weighting_method": "大盘比率为 GMV 加权（曝光与 GMV 为直接求和），与各平台 GMV 权重一致",
            "thresholds_used": health_lines,
            "demo_rules": {
                "labels": LABELS,
                "alert_multiple": alert_mult,
                "deviation_alert_threshold": health_lines.get("deviation_alert_threshold"),
            },
            "counts": {
                "channels": len({r["channel"] for r in records}),
                "platforms": len({r["platform"] for r in records}),
                "categories": len({r["category"] for r in records}),
                "top": len(top),
                "bottom": len(bottom),
                "perfect_excluded": len(perfect),
                "anomalies": len(anomalies),
            },
            "data_gaps": facts_notes,
        },
        "summary": {
            "market": market,
            "channels": channel_blocks,
            "health_check_lines": [c for c in (market or {}).get("health_checks", [])],
            "healthy_flags": {
                "gmv_change_wow_positive": bool((market or {}).get("gmv_change_wow") is not None and (market or {}).get("gmv_change_wow") > 0),
                "all_lines_pass": not [c for c in (market or {}).get("health_checks", []) if c["status"] == LABELS["warn"]],
            },
            "inventory": inventory,
        },
        "inventory": inventory,
        "top3": [r["fact_block"] for r in top],
        "bottom2": [r["fact_block"] for r in bottom],
        "perfect_products": [labeled_block(r, i) for i, r in enumerate(perfect, 1)],
        "perfect_eligible_skus": eligible,
        "anomalies": anomalies,
        "manual_review_required": manual_review,
        "all_skus": [compact(r) for r in records],
        "platform_inventory": {
            "channels": inv_block.get("channels"),
            "platforms": inv_block.get("platforms"),
            "missing_field_summary": inv_block.get("missing_field_summary"),
        },
        "integrity": {
            "check": "所有 metrics_current/metrics_previous 均为输入文件原值的四舍五入，未做任何估算",
            "rounding": "比率保留 4 位小数，金额保留 2 位整数部分，派生比率保留 4 位",
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="示例箱包周度运营指标切片")
    parser.add_argument("input", help="原始周度运营数据 JSON")
    parser.add_argument("-o", "--output", default="weekly_facts.json", help="输出事实 JSON 路径")
    parser.add_argument("--print", dest="do_print", action="store_true", help="同时打印摘要")
    args = parser.parse_args(argv)

    with open(args.input, "r", encoding="utf-8") as fh:
        data = json.load(fh)

    config = {
        "top_n": 3,
        "bottom_n": 2,
        "health_score_max": 1.0,
        "score_weights": {"health": 0.3, "gmv_delta": 0.4, "turnover": 0.3},
        "returns_alert_multiple": 1.3,
        "perfect_priority": {
            "label": "完美引流品",
            "health_score_min": 100,
            "gmv_delta_gt": 0,
        },
    }
    meta = data.get("meta") or {}
    if meta.get("health_score_max") is not None:
        config["health_score_max"] = meta["health_score_max"]
    if meta.get("score_weights"):
        config["score_weights"].update(meta["score_weights"])
    if meta.get("perfect_priority"):
        config["perfect_priority"].update(meta["perfect_priority"])
    if meta.get("inventory"):
        config["inventory"] = meta["inventory"]
    if meta.get("turnover_alert_months") is not None:
        config["turnover_alert_months"] = meta["turnover_alert_months"]
    if meta.get("returns_alert_multiple") is not None:
        config["returns_alert_multiple"] = meta["returns_alert_multiple"]

    facts = slice_metrics(data, config)
    out_dir = os.path.dirname(os.path.abspath(args.output))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump(facts, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    if args.do_print:
        m = facts["summary"]["market"]
        print(f"[OK] {args.output}")
        print(f"      大盘 GMV {m['gmv']:.0f} / 环比 {fmt_signed_pct(m['gmv_change_wow'])}")
        print(f"      Top{len(facts['top3'])}: " + ", ".join(f"{t['sku']}({t['score']:.2f})" for t in facts["top3"]))
        print(f"      Bottom{len(facts['bottom2'])}: " + ", ".join(f"{t['sku']}({fmt_signed_pct(t['gmv_change_wow'])})" for t in facts["bottom2"]))
        print(f"      预警 {len(facts['anomalies'])} 条")
    else:
        print(f"[OK] 已写出 {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

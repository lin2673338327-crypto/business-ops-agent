"""内置业务数据源：按指定 7 天生成示例箱包的结构化运营数据。

接入真实数据时，只要换掉 build_weekly_data 的实现（或改 BIZ_DATA_API_URL 指向真实接口），
其余流水线不用动。

输出结构：
  meta / health_lines / records[]  ← 与 weekly-ops-report 的 slice_metrics.py 输入契约一致
  daily[]  按日明细（GMV / 订单 / 客单价 / 退货率 / 各渠道占比 / SKU 表现 / 库存预警）
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta

COMPANY = "示例箱包"
HEALTH_LINES = {
    "gmv_change_wow": 0.0,
    "ctr": 0.045,
    "engagement_rate": 0.055,
    "fav_rate": 0.022,
    "cvr": 0.032,
    "roi": 2.6,
    "gross_margin": 0.42,
    "return_rate": 0.12,
    "direction": {
        "gmv_change_wow": "min",
        "ctr": "min",
        "engagement_rate": "min",
        "fav_rate": "min",
        "cvr": "min",
        "roi": "min",
        "gross_margin": "min",
        "return_rate": "max",
    },
    "fatigue_alert_engagement_drop": -0.25,
    "return_rate_alert_multiple": 1.3,
    "roi_alert_ratio": 0.5,
    "gmv_drop_alert": -0.2,
    "deviation_alert_threshold": 0.3,
}

# SKU 基准盘：曲线 = (基准曝光周量, 基准 GMV 周量)
SKUS = [
    # sku, name, category, platform, store, channel, content_type, publish_slot, notes
    ("DM-P004", "20寸铝框静音万向轮登机箱 · 莫兰迪雾蓝", "旅行箱/登机箱", "天猫", "示例官方旗舰店", "电商", "短视频", "20:30-22:00",
     "机场候机厅实拍 + 20寸舱门口径对比；小程序搜索加购联动"),
    ("DM-P006", "24寸铝框扩容托运箱 · 曜石黑", "旅行箱/登机箱", "抖音", "示例官方直播间", "电商", "直播切片", "20:30-22:00",
     "直播间现场装 15 天衣物压称；免托运尺寸口播 3 次/场"),
    ("DM-P002", "商务双肩包 15.6 寸防泼水通勤款 · 深灰", "商务双肩包", "京东", "示例旗舰店", "电商", "主图搜索", "19:00-20:30",
     "前开盖快取电脑位卖点；京东秒杀位同时段"),
    ("DM-P009", "大容量通勤托特包 · 燕麦色", "通勤托特包", "小红书", "示例官方账号", "电商", "图文种草", "12:00-13:30",
     "通勤装电脑 + 妈妈包双场景；素人博主占比 70%"),
    ("DM-P005", "28寸大容量托运箱 · 象牙白", "旅行箱/登机箱", "抖音", "示例官方直播间", "电商", "直播切片", "22:00-24:00",
     "机场托运摔箱暴力测试；标题写「可登机」但实为 28 寸托运规格，用户评论口径质疑集中"),
    ("DM-P007", "20寸前开盖登机箱 · 燕麦灰", "旅行箱/登机箱", "拼多多", "示例箱包官方店", "电商", "主图搜索", "20:30-22:00",
     "白牌同款压价至 199 元；我方价格带 329 元无赠品"),
    ("DM-P003", "轻量折叠双肩包 · 雾灰", "商务双肩包", "拼多多", "示例箱包官方店", "电商", "主图搜索", "22:00-24:00",
     "低价引流款，毛利率跌破 34%；素材两个月未换"),
    ("DM-P010", "小号腋下托特包 · 焦糖棕", "通勤托特包", "抖音", "示例官方直播间", "电商", "直播切片", "19:00-20:30",
     "秋冬焦糖色系上新；主播换人首周，互动话术尚未磨合"),
    ("DM-P011", "万向轮通用替换套件（批发）", "箱包配件", "1688", "示例箱包工厂店", "批发", "商品卡", "工作时段",
     "经销商补货周期 14 天；起订量 200 套，账期 30 天"),
    ("DM-P001", "商务双肩包大客户定制款（批发）", "商务双肩包", "1688", "示例箱包工厂店", "批发", "商品卡", "工作时段",
     "企业采购礼品单；打样周期 7 天，报价方式为阶梯价"),
    ("DM-P008", "硬壳拉杆箱企业团购款（批发）", "旅行箱/登机箱", "1688", "示例箱包工厂店", "批发", "商品卡", "工作时段",
     "校招季团购订单；交期 20 天，支持 LOGO 定制"),
]

# 每个 SKU 的两周基准比率（上周 → 本周）
BASE = {
    "DM-P004": dict(imp=1260000, imp_prev=1020000, gmv=486000, gmv_prev=352000, ctr=0.083, ctr_prev=0.072,
                      eng=0.071, eng_prev=0.064, fav=0.038, fav_prev=0.031, cvr=0.039, cvr_prev=0.034,
                      roi=3.8, roi_prev=3.2, gm=0.47, gm_prev=0.46, rr=0.081, rr_prev=0.089),
    "DM-P006": dict(imp=1580000, imp_prev=1410000, gmv=612000, gmv_prev=498000, ctr=0.079, ctr_prev=0.071,
                      eng=0.078, eng_prev=0.069, fav=0.029, fav_prev=0.025, cvr=0.042, cvr_prev=0.036,
                      roi=4.1, roi_prev=3.4, gm=0.44, gm_prev=0.42, rr=0.102, rr_prev=0.094),
    "DM-P002": dict(imp=760000, imp_prev=720000, gmv=318000, gmv_prev=301000, ctr=0.061, ctr_prev=0.059,
                      eng=0.058, eng_prev=0.056, fav=0.027, fav_prev=0.026, cvr=0.035, cvr_prev=0.034,
                      roi=3.1, roi_prev=3.0, gm=0.43, gm_prev=0.43, rr=0.062, rr_prev=0.066),
    "DM-P009": dict(imp=540000, imp_prev=505000, gmv=206000, gmv_prev=193000, ctr=0.058, ctr_prev=0.055,
                      eng=0.067, eng_prev=0.063, fav=0.033, fav_prev=0.030, cvr=0.031, cvr_prev=0.029,
                      roi=2.7, roi_prev=2.6, gm=0.46, gm_prev=0.45, rr=0.058, rr_prev=0.061),
    "DM-P005": dict(imp=980000, imp_prev=1180000, gmv=264000, gmv_prev=402000, ctr=0.049, ctr_prev=0.062,
                      eng=0.041, eng_prev=0.058, fav=0.019, fav_prev=0.024, cvr=0.024, cvr_prev=0.031,
                      roi=1.9, roi_prev=2.7, gm=0.36, gm_prev=0.40, rr=0.187, rr_prev=0.132),
    "DM-P007": dict(imp=1120000, imp_prev=1050000, gmv=238000, gmv_prev=246000, ctr=0.052, ctr_prev=0.056,
                      eng=0.049, eng_prev=0.056, fav=0.022, fav_prev=0.024, cvr=0.026, cvr_prev=0.029,
                      roi=2.2, roi_prev=2.5, gm=0.34, gm_prev=0.37, rr=0.112, rr_prev=0.098),
    "DM-P003": dict(imp=620000, imp_prev=640000, gmv=142000, gmv_prev=151000, ctr=0.044, ctr_prev=0.048,
                      eng=0.040, eng_prev=0.046, fav=0.018, fav_prev=0.020, cvr=0.022, cvr_prev=0.025,
                      roi=1.8, roi_prev=2.1, gm=0.31, gm_prev=0.33, rr=0.121, rr_prev=0.113),
    "DM-P010": dict(imp=860000, imp_prev=700000, gmv=276000, gmv_prev=255000, ctr=0.055, ctr_prev=0.057,
                      eng=0.052, eng_prev=0.061, fav=0.026, fav_prev=0.028, cvr=0.033, cvr_prev=0.034,
                      roi=2.6, roi_prev=2.6, gm=0.45, gm_prev=0.44, rr=0.071, rr_prev=0.068),
    "DM-P011": dict(imp=None, imp_prev=None, gmv=186000, gmv_prev=170000, ctr=None, ctr_prev=None,
                      eng=None, eng_prev=None, fav=None, fav_prev=None, cvr=0.048, cvr_prev=0.045,
                      roi=None, roi_prev=None, gm=0.38, gm_prev=0.37, rr=0.021, rr_prev=0.024),
    "DM-P001": dict(imp=None, imp_prev=None, gmv=148000, gmv_prev=139000, ctr=None, ctr_prev=None,
                      eng=None, eng_prev=None, fav=None, fav_prev=None, cvr=0.041, cvr_prev=0.039,
                      roi=None, roi_prev=None, gm=0.41, gm_prev=0.40, rr=0.017, rr_prev=0.019),
    "DM-P008": dict(imp=None, imp_prev=None, gmv=224000, gmv_prev=212000, ctr=None, ctr_prev=None,
                      eng=None, eng_prev=None, fav=None, fav_prev=None, cvr=0.036, cvr_prev=0.034,
                      roi=None, roi_prev=None, gm=0.35, gm_prev=0.34, rr=0.026, rr_prev=0.028),
}

PLATFORM_CHANNEL_SHARE = {"天猫": "电商", "抖音": "电商", "京东": "电商", "小红书": "电商", "拼多多": "电商", "1688": "批发"}
CATEGORY_PRICE = {"旅行箱/登机箱": 428, "商务双肩包": 259, "通勤托特包": 219, "箱包配件": 68}

# 库存可售天数：<10 天为爆款断货预警，>45 天为滞销预警
STOCK_DAYS = {
    "DM-P004": 6.5,
    "DM-P006": 8.2,
    "DM-P002": 19.0,
    "DM-P009": 27.5,
    "DM-P005": 58.0,
    "DM-P007": 63.0,
    "DM-P003": 71.0,
    "DM-P010": 22.0,
    "DM-P011": 34.0,
    "DM-P001": 41.0,
    "DM-P008": 52.0,
}


def _seed(start: date, end: date, salt: str = "") -> int:
    h = hashlib.md5(f"{start.isoformat()}|{end.isoformat()}|{salt}".encode()).hexdigest()
    return int(h[:8], 16)


def _iso_week(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def _round(value, digits=3):
    return None if value is None else round(value, digits)


def build_weekly_data(start: date, end: date, jitter: bool = True) -> dict:
    rng = random.Random(_seed(start, end))
    days = (end - start).days + 1
    if days != 7:
        raise ValueError("统计周期必须为 7 天")

    def wobble(base, pct=0.04):
        if base is None or not jitter:
            return base
        return base * (1 + rng.uniform(-pct, pct))

    records = []
    daily_gmv_total = 0.0
    for (sku, name, cat, platform, store, channel, ctype, slot, notes) in SKUS:
        b = BASE[sku]
        # 天猫旗舰店退货率数据延迟未回流（与 skill 的缺失字段口径示例一致）
        rr_current = None if (sku == "DM-P004" and jitter) else _round(wobble(b["rr"]))
        current = {
            "impressions": _round(wobble(b["imp"]), 0),
            "ctr": _round(wobble(b["ctr"], 0.05)),
            "engagement_rate": _round(wobble(b["eng"], 0.05)),
            "fav_rate": _round(wobble(b["fav"], 0.05)),
            "cvr": _round(wobble(b["cvr"], 0.05)),
            "gmv": _round(wobble(b["gmv"], 0.05), 0),
            "roi": _round(wobble(b["roi"], 0.05)),
            "gross_margin": _round(wobble(b["gm"], 0.03)),
            "return_rate": rr_current,
        }
        previous = {
            "impressions": _round(b["imp_prev"], 0),
            "ctr": b["ctr_prev"],
            "engagement_rate": b["eng_prev"],
            "fav_rate": b["fav_prev"],
            "cvr": b["cvr_prev"],
            "gmv": _round(b["gmv_prev"], 0),
            "roi": b["roi_prev"],
            "gross_margin": b["gm_prev"],
            "return_rate": b["rr_prev"],
        }
        records.append({
            "sku": sku, "name": name, "category": cat, "platform": platform, "store": store,
            "channel": channel, "content_type": ctype, "publish_slot": slot,
            "current_week": current, "previous_week": previous, "notes": notes,
        })
        daily_gmv_total += current["gmv"] or 0

    # 按日明细：工作日/周末权重 + 渠道占比
    day_rows = []
    weights = []
    for i in range(7):
        d = start + timedelta(days=i)
        weights.append(1.0 + (0.35 if d.weekday() >= 5 else 0.0) + rng.uniform(-0.06, 0.06))
    wsum = sum(weights)
    for i in range(7):
        d = start + timedelta(days=i)
        share = weights[i] / wsum
        gmv = round(daily_gmv_total * share, 0)
        aov = round(rng.uniform(238, 262), 2)
        orders = int(gmv / aov)
        daily_rows = {
            "date": d.isoformat(),
            "weekday": "周" + "一二三四五六日"[d.weekday()],
            "gmv": gmv,
            "orders": orders,
            "aov": aov,
            "return_orders": int(orders * rng.uniform(0.058, 0.079)),
            "after_sale_tickets": int(orders * rng.uniform(0.012, 0.022)),
            "visitors": int(orders / rng.uniform(0.030, 0.037)),
        }
        channel_split = {
            "天猫旗舰店": 0.30, "抖音自播": 0.27, "京东自营": 0.14,
            "拼多多": 0.10, "小红书": 0.05, "跨境独立站": 0.04, "1688批发": 0.10,
        }
        daily_rows["gmv_by_channel"] = {k: round(gmv * v, 0) for k, v in channel_split.items()}
        day_rows.append(daily_rows)

    # 周期汇总
    market_gmv = sum(r["current_week"]["gmv"] or 0 for r in records)
    prev_gmv = sum(r["previous_week"]["gmv"] or 0 for r in records)
    ecom = sum(r["current_week"]["gmv"] or 0 for r in records if r["channel"] == "电商")
    b2b = market_gmv - ecom
    platform_total: dict[str, float] = {}
    for r in records:
        platform_total[r["platform"]] = platform_total.get(r["platform"], 0) + (r["current_week"]["gmv"] or 0)
    channel_share = {k: round(v / market_gmv, 4) for k, v in platform_total.items()}

    sku_perf = sorted(
        [
            {
                "sku": r["sku"], "name": r["name"], "category": r["category"], "platform": r["platform"],
                "channel": r["channel"],
                "gmv": r["current_week"]["gmv"], "gmv_wow": round(
                    (r["current_week"]["gmv"] - r["previous_week"]["gmv"]) / r["previous_week"]["gmv"], 4)
                if r["previous_week"]["gmv"] else None,
                "cvr": r["current_week"]["cvr"], "roi": r["current_week"]["roi"],
                "gross_margin": r["current_week"]["gross_margin"],
                "return_rate": r["current_week"]["return_rate"],
                "stock_days": STOCK_DAYS[r["sku"]],
            }
            for r in records
        ],
        key=lambda x: x["gmv"],
        reverse=True,
    )

    summary = {
        "gmv": round(market_gmv, 0),
        "gmv_prev": round(prev_gmv, 0),
        "gmv_change_wow": round((market_gmv - prev_gmv) / prev_gmv, 4),
        "orders": sum(r["orders"] for r in day_rows),
        "aov": round(market_gmv / sum(r["orders"] for r in day_rows), 2),
        "return_orders": sum(r["return_orders"] for r in day_rows),
        "after_sale_tickets": sum(r["after_sale_tickets"] for r in day_rows),
        "visitors": sum(r["visitors"] for r in day_rows),
        "ecom_gmv": round(ecom, 0),
        "b2b_gmv": round(b2b, 0),
        "platform_share": channel_share,
        "top_sku": sku_perf[0]["sku"],
        "bottom_sku": sku_perf[-1]["sku"],
        "hot_stock_alerts": [s for s in sku_perf if s["stock_days"] < 10],
        "slow_stock_alerts": [s for s in sku_perf if s["stock_days"] > 45],
    }

    return {
        "meta": {
            "company": COMPANY,
            "brand": "DEMO / 示例",
            "report_week": _iso_week(end),
            "week_start": start.isoformat(),
            "week_end": end.isoformat(),
            "prev_week": _iso_week(start - timedelta(days=7)),
            "currency": "CNY",
            "owner": "运营负责人",
            "data_note": "内置模拟业务接口数据（/api/biz-data/weekly），字段与 weekly-ops-report 契约对齐，不代表真实经营结果",
            "missing_fields_note": "批发渠道不回流曝光/CTR/互动率/收藏率，统一以 GMV/CVR/毛利率/退货率为口径；天猫【示例官方旗舰店】本周退货率数据延迟未回流",
        },
        "health_lines": HEALTH_LINES,
        "records": records,
        "daily": day_rows,
        "summary_period": summary,
    }


if __name__ == "__main__":
    import json
    import sys

    s = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today() - timedelta(days=6)
    e = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date.today()
    out = build_weekly_data(s, e)
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)

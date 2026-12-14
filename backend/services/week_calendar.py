"""周报周期与触发方式的换算：默认统计周期、ISO 周、下次周五 17:00。"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from backend.config import TIMEZONE

TRIGGER_LABEL = {
    "manual": "手动生成",
    "cron_simulated": "模拟周五定时",
    "cron_friday": "周五定时",
}
TRIGGER_FILE_SUFFIX = {
    "manual": "manual",
    "cron_simulated": "friday_auto",
    "cron_friday": "friday_cron",
}


def default_period() -> tuple[str, str]:
    """最近完整 7 天（截至昨天）。"""
    today = datetime.now(TIMEZONE).date()
    end = today - timedelta(days=1)
    return (end - timedelta(days=6)).isoformat(), end.isoformat()


def validate_seven_days(start_date: str, end_date: str) -> tuple[date, date]:
    d_start, d_end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if (d_end - d_start).days != 6:
        raise ValueError("统计周期必须为连续 7 天")
    return d_start, d_end


def next_friday_1700(now: datetime | None = None) -> datetime:
    now = now or datetime.now(TIMEZONE)
    target = now.replace(hour=17, minute=0, second=0, microsecond=0)
    days_ahead = (4 - now.weekday()) % 7  # 周五 = 4
    if days_ahead == 0 and now >= target:
        days_ahead = 7
    return target + timedelta(days=days_ahead)

"""周五 17:00（Asia/Shanghai）自动生成周报的定时任务。"""

from __future__ import annotations

from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from backend.config import TIMEZONE
from backend.report_pipeline import generate_report_to_disk, job_state, log
from backend.services.week_calendar import TRIGGER_LABEL, default_period

JOB_ID = "weekly_ops_report_friday"
JOB_NAME = "每周五17:00 示例箱包周报"

scheduler = AsyncIOScheduler(timezone=TIMEZONE)


async def run_scheduled_report(payload: dict | None = None) -> dict:
    """定时任务入口：拉数 → Pi SDK → 落盘。"""
    payload = dict(payload or {})
    payload.setdefault("trigger_mode", "cron_friday")
    trigger_mode = payload["trigger_mode"]
    if not payload.get("start_date"):
        payload["start_date"], payload["end_date"] = default_period()
    tag = "CRON" if trigger_mode == "cron_friday" else "JOB"
    stamp = datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")
    log(tag, "=" * 60)
    log(tag, f"[{trigger_mode.upper()}][{TRIGGER_LABEL[trigger_mode]}] 触发时间 {stamp} "
             f"周期 {payload['start_date']} ~ {payload['end_date']}")
    job_state["running"] = True
    try:
        await generate_report_to_disk(payload)
    finally:
        job_state["running"] = False
    log(tag, f"[{trigger_mode.upper()}] 执行结束 {datetime.now(TIMEZONE):%H:%M:%S}")
    return job_state["last_run"] or {}


def start_scheduler() -> None:
    scheduler.add_job(
        run_scheduled_report,
        CronTrigger(day_of_week="fri", hour=17, minute=0, timezone=TIMEZONE),
        id=JOB_ID,
        name=JOB_NAME,
        kwargs={"payload": {"trigger_mode": "cron_friday"}},
        replace_existing=True,
        misfire_grace_time=3600,
        coalesce=True,
        max_instances=1,
    )
    scheduler.start()
    job = scheduler.get_job(JOB_ID)
    log("SCHEDULER", f"已注册 Cron 任务：每周五 17:00 (Asia/Shanghai) ｜ 下次触发 {job.next_run_time}")


def stop_scheduler() -> None:
    scheduler.shutdown(wait=False)
    log("SHUTDOWN", "调度器已停止")

"""FastAPI 应用入口：路由 + 前端托管。

启动：python -m backend.main    或    uvicorn backend.main:app --reload
"""

from __future__ import annotations

import shutil
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.services.sheet_import import router as imports_router
from backend.business_data.weekly_data_source import build_weekly_data
from backend.config import (
    BIZ_DATA_API_URL,
    FRONTEND_DIR,
    REPORTS_DIR,
    SKILL_DIR,
    SKILL_NAME,
)
from backend.report_pipeline import (
    job_state,
    log,
    normalize_payload,
    stream_pipeline_sse,
)
from backend.reporting.report_archive import (
    content_disposition,
    list_reports,
    metadata_for,
    resolve_report_file,
    sibling_html_path,
)
from backend.reporting.report_brief import split_report_brief
from backend.scheduler.friday_report_job import JOB_ID, scheduler, start_scheduler, stop_scheduler
from backend.services.week_calendar import next_friday_1700, validate_seven_days

SIMULATED_FRIDAY_CHANNELS = ["天猫旗舰店", "抖音自播", "京东自营", "跨境独立站", "售后与退换"]
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    start_scheduler()
    log("STARTUP", f"Serving http://127.0.0.1:8000/")
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(title="示例箱包周度运营周报 Agent", lifespan=lifespan)


app.include_router(imports_router)


class GenerateRequest(BaseModel):
    import_id: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    channels: list[str] | None = None
    focus_note: str | None = ""
    trigger_mode: str = "manual"


class SimulateRequest(BaseModel):
    start_date: str | None = None
    end_date: str | None = None


# ------------------------------------------------------------ 业务数据
@app.get("/api/biz-data/weekly")
async def get_weekly_business_data(start_date: str = Query(...), end_date: str = Query(...)):
    try:
        d_start, d_end = validate_seven_days(start_date, end_date)
    except ValueError as exc:
        raise HTTPException(400, f"日期格式应为 YYYY-MM-DD 且为连续 7 天：{exc}")
    return JSONResponse(build_weekly_data(d_start, d_end))


# ------------------------------------------------------------ 定时任务
@app.get("/api/scheduler/status")
async def get_scheduler_status():
    job = scheduler.get_job(JOB_ID)
    nxt = job.next_run_time if job else None
    return {
        "rule": "每周五 17:00 自动运行",
        "cron": "CronTrigger(day_of_week='fri', hour=17, minute=0, timezone='Asia/Shanghai')",
        "timezone": "Asia/Shanghai",
        "running": scheduler.running,
        "job_id": job.id if job else None,
        "job_name": job.name if job else None,
        "next_run_time": nxt.strftime("%Y-%m-%d %H:%M:%S") if nxt else None,
        "next_run_iso": nxt.isoformat() if nxt else None,
        "last_run": job_state["last_run"],
        "total_runs": job_state["runs"],
        "is_generating": job_state["running"],
        "fallback_next": next_friday_1700().strftime("%Y-%m-%d 17:00"),
    }


@app.post("/api/scheduler/simulate-friday")
async def simulate_friday_schedule(req: SimulateRequest):
    payload = normalize_payload({
        "trigger_mode": "cron_simulated",
        "start_date": req.start_date,
        "end_date": req.end_date,
        "channels": SIMULATED_FRIDAY_CHANNELS,
        "focus_note": "",
    })
    return StreamingResponse(
        stream_pipeline_sse(payload, mode_tag="[CRON-SIMULATED] 周五 17:00 自动任务已触发", log_tag="CRON-SIMULATED"),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


# ------------------------------------------------------------ 周报归档
@app.get("/api/reports")
async def list_report_archive():
    items = list_reports()
    return {"count": len(items), "items": items}


@app.post("/api/reports/generate")
async def generate_report(req: GenerateRequest):
    payload = req.model_dump(exclude_none=True)
    try:
        normalize_payload(payload)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    mode_tag = "手动生成" if payload["trigger_mode"] == "manual" else "模拟周五 17:00 定时"
    return StreamingResponse(
        stream_pipeline_sse(payload, mode_tag=mode_tag, log_tag="JOB"),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@app.get("/api/reports/{filename}/content")
async def get_report_content(filename: str):
    try:
        path = resolve_report_file(filename)
    except FileNotFoundError:
        raise HTTPException(404, "报告不存在")
    meta = metadata_for(path.name)
    if path.suffix == ".md":
        text = path.read_text(encoding="utf-8")
        return {"filename": path.name, "markdown": text, "brief": split_report_brief(text), "meta": meta}
    return {"filename": path.name, "html": path.read_text(encoding="utf-8"), "meta": meta}


@app.get("/api/reports/{filename}/download")
async def download_report(filename: str):
    try:
        path = resolve_report_file(filename)
    except FileNotFoundError:
        raise HTTPException(404, "报告不存在")
    return FileResponse(path, filename=path.name, media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": content_disposition("attachment", path.name)})


@app.get("/api/reports/{filename}/preview")
async def preview_report_html(filename: str):
    html_path = sibling_html_path(filename)
    if not html_path.exists():
        raise HTTPException(404, "HTML 预览不存在")
    return FileResponse(html_path, media_type="text/html; charset=utf-8",
                        headers={"Content-Disposition": content_disposition("inline", html_path.name)})


# ------------------------------------------------------------ 运行状态与前端
@app.get("/api/health")
async def health_check():
    return {"ok": True, "skill_name": SKILL_NAME, "scheduler_running": scheduler.running,
            "node_available": bool(shutil.which("node"))}


app.mount("/reports", StaticFiles(directory=REPORTS_DIR), name="reports")
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/", response_class=HTMLResponse)
async def index_page():
    return HTMLResponse((FRONTEND_DIR / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000)

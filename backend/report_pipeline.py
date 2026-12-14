"""周报生成主流水线：拉业务数据 → 跑 skill 切片脚本 → Pi Agent 撰写 → 落盘归档。

generate_report_pipeline 是唯一实现，手动生成、一键模拟、周五定时三个入口都走它。
"""

from __future__ import annotations

import asyncio
from uuid import uuid4
from backend.services.sheet_import import get_import
from backend.services.report_validation import validate_report
import json
import sys
import time
import traceback
from datetime import datetime
from typing import AsyncIterator

import httpx

from backend.config import (
    BIZ_DATA_API_URL,
    COMPANY_NAME,
    PROJECT_DIR,
    REPORTS_DIR,
    SKILL_DIR,
    SKILL_NAME,
    TIMEZONE,
    WORKSPACE_DIR,
)
from backend.reporting.html_renderer import render_report_html
from backend.reporting.report_archive import append_report_metadata
from backend.reporting.report_brief import split_report_brief
from backend.services.pi_agent_bridge import run_pi_agent_session
from backend.services.report_prompt import build_report_prompt, iso_week
from backend.services.week_calendar import (
    TRIGGER_FILE_SUFFIX,
    TRIGGER_LABEL,
    default_period,
    validate_seven_days,
)

SLICE_SCRIPT = SKILL_DIR / "scripts" / "slice_metrics.py"

# 前端进度条按这个顺序渲染
PIPELINE_STEPS = ("fetch_data", "load_skill", "pi_analyze", "save_files")

job_state: dict = {"last_run": None, "running": False, "runs": 0}


def log(tag: str, message: str) -> None:
    """控制台日志。Windows 控制台可能是 GBK，遇到 ¥ 等字符要降级而不是抛错中断流水线。"""
    ts = datetime.now(TIMEZONE).strftime("%H:%M:%S")
    line = f"[{ts}][{tag}] {message}"
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(line.encode(encoding, "replace").decode(encoding, "replace"), flush=True)


def sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def normalize_payload(payload: dict) -> dict:
    """补齐统计周期与触发方式；trigger_mode 非法时退回 manual。"""
    payload = dict(payload or {})
    trigger_mode = payload.get("trigger_mode") or "manual"
    if trigger_mode not in TRIGGER_LABEL:
        raise ValueError("trigger_mode 仅支持 manual / cron_simulated / cron_friday")
    payload["trigger_mode"] = trigger_mode
    if not payload.get("start_date") or not payload.get("end_date"):
        payload["start_date"], payload["end_date"] = default_period()
    return payload


async def _fetch_weekly_data(start_date: str, end_date: str) -> dict:
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.get(
            BIZ_DATA_API_URL, params={"start_date": start_date, "end_date": end_date}
        )
        resp.raise_for_status()
        return resp.json()


async def _run_slice_script(raw_path, facts_path) -> None:
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-X", "utf8", str(SLICE_SCRIPT), str(raw_path), "-o", str(facts_path),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    _, err = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"slice_metrics.py 失败：{err.decode('utf-8', 'replace')}")


async def generate_report_pipeline(payload: dict) -> AsyncIterator[tuple[str, dict]]:
    """一次完整的周报生成流水线，yield (event_name, data)。"""
    started = time.perf_counter()
    payload = normalize_payload(payload)
    start_date, end_date = payload["start_date"], payload["end_date"]
    d_start, d_end = validate_seven_days(start_date, end_date)
    week = iso_week(d_end)
    trigger_mode = payload["trigger_mode"]
    suffix = TRIGGER_FILE_SUFFIX[trigger_mode]

    # ---- 1) 拉取一周业务数据
    yield ("step", {"key": "fetch_data", "status": "running",
                    "message": "正在从业务数据接口拉取一周运营数据…"})
    run_id = uuid4().hex
    if payload.get("import_id"):
        if trigger_mode != "manual":
            raise ValueError("仅手动生成允许导入")
        raw = get_import(payload["import_id"], start_date, end_date)
        total = sum(row["current_week"]["gmv"] for row in raw["records"])
        yield ("step", {"key":"fetch_data", "status":"done", "message":f"导入 {len(raw['records'])} 个商品 · GMV ¥{total:,.2f}"})
    else:
        yield ("log", {"text": f"[HTTP Fetch] -> 业务数据接口?start_date={start_date}&end_date={end_date}"})
        t_fetch = time.perf_counter()
        raw = await _fetch_weekly_data(start_date, end_date)
        fetch_ms = (time.perf_counter() - t_fetch) * 1000
        period = raw["summary_period"]
        fetch_message = (
            f"已拉取 {len(raw['records'])} 条链接 × 7 天明细 ｜ GMV ¥{period['gmv']:,.0f}"
            f"（环比 {period['gmv_change_wow']:+.1%}）｜ 订单 {period['orders']:,} 单 ｜ 客单价 ¥{period['aov']:.2f}"
        )
        log("HTTP Fetch", f"业务数据接口 耗时 {fetch_ms:.0f}ms ｜ {fetch_message}")
        yield ("log", {"text": f"[HTTP Fetch] <- 200 OK, {fetch_ms:.0f}ms, {len(raw['records'])} records"})
        yield ("step", {"key": "fetch_data", "status": "done", "message": fetch_message,
                        "stats": {"gmv": period["gmv"], "orders": period["orders"], "aov": period["aov"],
                                  "gmv_change_wow": period["gmv_change_wow"], "elapsed_ms": round(fetch_ms)}})
    
    # ---- 2) 落原始数据 + 跑 skill 的确定性切片脚本
    week_dir = WORKSPACE_DIR / week / run_id
    week_dir.mkdir(parents=True, exist_ok=True)
    raw_path = week_dir / f"week_{week}_raw.json"
    facts_path = week_dir / "weekly_facts.json"
    raw_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    yield ("log", {"text": f"[Storage] 原始数据 -> {raw_path.relative_to(PROJECT_DIR)}"})

    yield ("step", {"key": "load_skill", "status": "running",
                    "message": f"正在运行 {SKILL_NAME}/scripts/slice_metrics.py 生成唯一数值事实源…"})
    await _run_slice_script(raw_path, facts_path)
    facts = json.loads(facts_path.read_text(encoding="utf-8"))
    yield ("log", {"text": f"[Skill] slice_metrics.py OK -> {facts_path.relative_to(PROJECT_DIR)} "
                           f"(top3={len(facts.get('top3', []))}, bottom2={len(facts.get('bottom2', []))}, "
                           f"manual_review_required={len(facts.get('manual_review_required', []))})"})

    # ---- 3) Pi Agent 会话
    # 外部表格仅向模型开放本次运行目录，避免跨任务查找数据。
    agent_dir = week_dir if payload.get("import_id") else PROJECT_DIR
    prompt = build_report_prompt(payload, raw, facts, raw_path.relative_to(agent_dir).as_posix(),
                                 facts_path.relative_to(agent_dir).as_posix())
    yield ("step", {"key": "load_skill", "status": "running",
                    "message": "正在初始化 Pi SDK (createAgentSession) 并加载 weekly-ops-report Skill…"})
    yield ("log", {"text": f"[Pi SDK] spawn node pi-runtime/pi_agent_runner.mjs"})

    chunks: list[str] = []
    final_markdown = ""
    skill_loaded = False
    model_info: dict = {}
    async for ev in run_pi_agent_session(prompt, cwd=agent_dir, job_id=run_id, read_only=bool(payload.get("import_id"))):
        etype = ev.get("type")
        if etype == "skill_loaded":
            skill_loaded = bool(ev.get("found"))
            names = [s["name"] for s in ev.get("skills", [])]
            yield ("log", {"text": f"[Pi SDK] skills discovered: {len(names)} · loaded skill: {ev.get('skillName')} "
                                   f"(found={ev.get('found')})"})
            yield ("step", {"key": "load_skill", "status": "done",
                            "message": f"已加载 {SKILL_NAME} Skill，Pi Agent 会话就绪"})
            yield ("step", {"key": "pi_analyze", "status": "running",
                            "message": "Pi SDK 正在按模板撰写周报（实时输出）…"})
        elif etype == "model":
            model_info = {"provider": ev.get("provider"), "id": ev.get("id"), "name": ev.get("name")}
            yield ("log", {"text": f"[Pi SDK] model={ev.get('provider')}/{ev.get('id')}"})
        elif etype == "sdk_event":
            yield ("log", {"text": f"[Pi SDK] session event: {ev.get('eventType')}"})
        elif etype == "tool_start":
            yield ("log", {"text": f"[Pi SDK] tool -> {ev.get('tool')}"})
        elif etype == "tool_end":
            yield ("log", {"text": f"[Pi SDK] tool <- {ev.get('tool')} (error={ev.get('isError')})"})
        elif etype == "delta":
            chunks.append(ev.get("text") or "")
            yield ("delta", {"text": ev.get("text") or ""})
        elif etype == "done":
            final_markdown = ev.get("markdown") or ""
        elif etype == "error":
            raise RuntimeError(f"Pi SDK 错误：{ev.get('message')}")
        elif etype == "log":
            yield ("log", {"text": ev.get("text")})

    markdown_text = (final_markdown or "".join(chunks)).strip()
    if markdown_text.startswith("```"):
        markdown_text = markdown_text.strip("`")
        markdown_text = markdown_text.split("\n", 1)[1] if "\n" in markdown_text else markdown_text
    if len(markdown_text) < 200:
        raise RuntimeError(f"Pi Agent 返回内容过短（{len(markdown_text)} 字符），请检查模型输出")
    errors = validate_report(markdown_text, facts, raw)
    audit = {"run_id":run_id,"source":"sheet" if payload.get("import_id") else "api",
             "passed":not errors,"errors":errors}
    (week_dir / "validation.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding="utf8")
    if errors:
        raise ValueError("未归档，报告核对失败："+"；".join(errors))
    yield ("log", {"text": "[校验通过] 大盘 GMV、环比、榜单与核查标记"})
    yield ("step", {"key": "pi_analyze", "status": "done",
                    "message": f"Pi Agent 已完成撰写，正文 {len(markdown_text):,} 字符"})

    # ---- 4) 落盘 .md + .html + metadata
    now = datetime.now(TIMEZONE)
    stamp = now.strftime("%Y%m%d_%H%M%S")
    base_name = f"{week}_{COMPANY_NAME}周度运营周报_{stamp}_{run_id[:8]}_{suffix}"
    md_path = REPORTS_DIR / f"{base_name}.md"
    html_path = REPORTS_DIR / f"{base_name}.html"
    yield ("step", {"key": "save_files", "status": "running", "message": "正在落盘 .md 与 .html 文件…"})
    md_path.write_text(markdown_text + "\n", encoding="utf-8")
    report_meta = {
        "week": week, "period": f"{d_start} ~ {d_end}", "trigger": TRIGGER_LABEL[trigger_mode],
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"), "start_date": start_date, "end_date": end_date,
    }
    html_path.write_text(render_report_html(markdown_text, report_meta), encoding="utf-8")

    elapsed = round(time.perf_counter() - started, 1)
    append_report_metadata({
        "id": base_name, "run_id":run_id, "source":audit["source"], "week": week, "start_date": start_date, "end_date": end_date,
        "generated_at": report_meta["generated_at"], "trigger": TRIGGER_LABEL[trigger_mode],
        "trigger_mode": trigger_mode, "md_file": md_path.name, "html_file": html_path.name,
        "md_size": md_path.stat().st_size, "html_size": html_path.stat().st_size,
        "elapsed_s": elapsed, "model": model_info.get("id", ""), "skill": SKILL_NAME,
        "channels": payload.get("channels") or [], "focus_note": payload.get("focus_note") or "",
    })
    yield ("log", {"text": f"[Storage] saved reports/{md_path.name} & reports/{html_path.name}"})
    yield ("step", {"key": "save_files", "status": "done",
                    "message": f"已保存 {md_path.name} / {html_path.name}"})

    job_state["last_run"] = {
        "generated_at": report_meta["generated_at"], "trigger": TRIGGER_LABEL[trigger_mode],
        "trigger_mode": trigger_mode, "file": md_path.name, "week": week, "elapsed_s": elapsed,
    }
    job_state["runs"] += 1
    log("DONE", f"{week} 周报已生成 {md_path.name} 耗时 {elapsed}s 触发方式={TRIGGER_LABEL[trigger_mode]}")

    yield ("completed", {
        "week": week,
        "filename": md_path.name,
        "html_file": html_path.name,
        "markdown": markdown_text,
        "brief": split_report_brief(markdown_text),
        "trigger": TRIGGER_LABEL[trigger_mode],
        "elapsed_s": elapsed,
        "md_size": md_path.stat().st_size,
        "html_size": html_path.stat().st_size,
        "preview_url": f"/api/reports/{md_path.name}/preview",
        "download_url": f"/api/reports/{md_path.name}/download",
        "skill": SKILL_NAME,
        "skill_loaded": skill_loaded,
        "model": model_info,
        "prompt_chars": len(prompt),
    })


async def stream_pipeline_sse(payload: dict, mode_tag: str, log_tag: str) -> AsyncIterator[str]:
    """把流水线事件包装成 SSE，异常也回传给前端，方便业务同学截图反馈。"""
    started = time.perf_counter()
    trigger_mode = payload.get("trigger_mode") or "manual"
    yield sse_event("start", {"jobId": f"job-{int(time.time())}", "trigger_mode": trigger_mode,
                              "trigger": TRIGGER_LABEL[trigger_mode], "message": f"{mode_tag} · 流水线启动"})
    try:
        log(log_tag, f"[{trigger_mode.upper()}] {mode_tag} · 周期 {payload.get('start_date')} ~ {payload.get('end_date')}")
        async for name, data in generate_report_pipeline(payload):
            yield sse_event(name, data)
    except Exception as exc:
        log("ERROR", traceback.format_exc(limit=3))
        yield sse_event("error", {"message": str(exc) if isinstance(exc, ValueError) else "生成未完成，请在本地检查数据源和模型配置", "elapsed_s": round(time.perf_counter() - started, 1)})


async def generate_report_to_disk(payload: dict) -> dict:
    """无界面的调用方式（定时任务、命令行）：跑完流水线只回摘要。"""
    async for name, data in generate_report_pipeline(payload):
        if name == "log":
            log("PIPELINE", data["text"])
        elif name == "step":
            log("STEP", f"{data.get('key')} -> {data.get('status')} · {data.get('message')}")
    return job_state["last_run"] or {}


__all__ = [
    "PIPELINE_STEPS",
    "generate_report_pipeline",
    "generate_report_to_disk",
    "job_state",
    "log",
    "normalize_payload",
    "sse_event",
    "stream_pipeline_sse",
]

"""Python 侧启动 Node 脚本 pi-runtime/pi_agent_runner.mjs，把 JSONL 事件流解析为异步事件。"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path
from typing import AsyncIterator

from backend.config import PI_RUNTIME_DIR, PI_SDK_ENTRY, SKILL_DIR, SKILL_NAME


def _node_command() -> str:
    return os.getenv("NODE_BIN") or shutil.which("node") or "node"


async def run_pi_agent_session(
    prompt: str,
    cwd: Path,
    job_id: str,
    timeout: int = 600,
    read_only: bool = False,
) -> AsyncIterator[dict]:
    """启动 Pi Agent 会话，逐行 yield 解析后的事件字典。"""
    payload = {
        "prompt": prompt,
        "skillName": SKILL_NAME,
        "skillDir": str(SKILL_DIR),
        "cwd": str(cwd),
        "jobId": job_id,
        "readOnly": read_only,
    }
    proc = await asyncio.create_subprocess_exec(
        _node_command(),
        str(PI_SDK_ENTRY),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(PI_RUNTIME_DIR),
    )
    assert proc.stdin and proc.stdout and proc.stderr
    proc.stdin.write(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    await proc.stdin.drain()
    proc.stdin.close()

    stderr_lines: list[str] = []

    async def drain_stderr() -> None:
        assert proc.stderr
        async for raw in proc.stderr:
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                stderr_lines.append(line)

    stderr_task = asyncio.create_task(drain_stderr())

    try:
        while True:
            try:
                raw = await asyncio.wait_for(proc.stdout.readline(), timeout=timeout)
            except asyncio.TimeoutError:
                proc.kill()
                yield {"type": "error", "message": f"Pi SDK 调用超时（{timeout}s）"}
                break
            if not raw:
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                yield {"type": "log", "text": f"[runner stdout] {line}"}
    finally:
        await proc.wait()
        await stderr_task
        for line in stderr_lines[-20:]:
            yield {"type": "log", "text": f"[runner stderr] {line}"}
        yield {"type": "exit", "code": proc.returncode}

"""全局路径、时区与环境变量配置。

其他后端模块只从这里取路径，避免各自拼 BASE_DIR。
"""

from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo("Asia/Shanghai")

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.parent

FRONTEND_DIR = PROJECT_DIR / "frontend"
SKILLS_DIR = PROJECT_DIR / "skills"
SKILL_DIR = Path(os.getenv("SKILL_DIR", str(SKILLS_DIR / "weekly-ops-report")))
SKILL_NAME = os.getenv("SKILL_NAME", "weekly-ops-report")

PI_RUNTIME_DIR = PROJECT_DIR / "pi-runtime"
PI_SDK_ENTRY = PI_RUNTIME_DIR / "pi_agent_runner.mjs"

REPORTS_DIR = Path(os.getenv("REPORTS_DIR", str(PROJECT_DIR / "reports")))
WORKSPACE_DIR = PROJECT_DIR / "workspace"
REPORTS_METADATA_FILE = REPORTS_DIR / "metadata.json"

COMPANY_NAME = "示例箱包"
SELF_BASE_URL = os.getenv("SELF_BASE_URL", "http://127.0.0.1:8000")
BIZ_DATA_API_URL = os.getenv("BIZ_DATA_API_URL", f"{SELF_BASE_URL}/api/biz-data/weekly")

for _dir in (REPORTS_DIR, WORKSPACE_DIR, FRONTEND_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

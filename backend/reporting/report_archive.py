"""周报归档检索：reports/metadata.json 读写、清单、内容、下载与预览的接口 URL。"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from backend.config import REPORTS_DIR, REPORTS_METADATA_FILE

MD_SUFFIX, HTML_SUFFIX = ".md", ".html"


def read_report_metadata() -> list[dict]:
    if not REPORTS_METADATA_FILE.exists():
        return []
    try:
        return json.loads(REPORTS_METADATA_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


def write_report_metadata(items: list[dict]) -> None:
    REPORTS_METADATA_FILE.write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def append_report_metadata(item: dict, keep: int = 200) -> None:
    items = read_report_metadata()
    items.append(item)
    write_report_metadata(items[-keep:])


def list_reports() -> list[dict]:
    """按生成时间倒序返回归档清单，并补上前端要用的 URL。"""
    items = sorted(read_report_metadata(), key=lambda x: x.get("generated_at", ""), reverse=True)
    for it in items:
        it["content_url"] = f"/api/reports/{it['md_file']}/content"
        it["preview_url"] = f"/api/reports/{it['md_file']}/preview"
        it["download_url"] = f"/api/reports/{it['md_file']}/download"
        it["html_url"] = f"/reports/{it['html_file']}"
    return items


def resolve_report_file(filename: str) -> Path:
    """只允许访问 reports/ 下已存在的 .md / .html，防目录穿越。"""
    name = Path(filename).name
    path = REPORTS_DIR / name
    if not path.exists() or path.suffix not in (MD_SUFFIX, HTML_SUFFIX):
        raise FileNotFoundError(name)
    return path


def sibling_html_path(markdown_file: str) -> Path:
    name = Path(markdown_file).name
    return REPORTS_DIR / (name[: -len(MD_SUFFIX)] + HTML_SUFFIX if name.endswith(MD_SUFFIX) else name)


def metadata_for(filename: str) -> dict:
    return next((m for m in read_report_metadata() if m["md_file"] == filename), {})


def content_disposition(kind: str, filename: str) -> str:
    """非 ASCII 文件名必须用 RFC 5987 编码，否则 Starlette 的 latin-1 头编码会 500。"""
    quoted = quote(filename, safe="")
    ascii_fallback = quoted.rsplit(".", 1)[-1] if "." in quoted else "report"
    return f"{kind}; filename=\"report.{ascii_fallback}\"; filename*=UTF-8''{quoted}"

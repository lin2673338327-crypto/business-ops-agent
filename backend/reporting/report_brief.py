"""周报正文拆解：抽「核心结论」与「优化建议」，供前端简略版展示。"""

from __future__ import annotations

CONCLUSION_TITLE = "本周核心经营结论"
SUGGESTION_TITLE = "下周优化建议"


def _section(markdown_text: str, keyword: str) -> str:
    lines = markdown_text.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.startswith("## ") and keyword in line), None
    )
    if start is None:
        return ""
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "\n".join(lines[start:end]).strip()


def split_report_brief(markdown_text: str) -> dict:
    """按模板两个固定板块标题切分；任一缺失时 ok=False，前端退回完整阅读版。"""
    conclusion = _section(markdown_text, CONCLUSION_TITLE)
    suggestion = _section(markdown_text, SUGGESTION_TITLE)
    return {
        "ok": bool(conclusion and suggestion),
        "conclusion": conclusion,
        "suggestion": suggestion,
        "chars": len(conclusion) + len(suggestion),
    }

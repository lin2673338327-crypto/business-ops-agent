"""周报 HTML 渲染：Markdown 正文 → 可直接分享的单文件 HTML。"""

from __future__ import annotations

import markdown as md_lib


def render_report_html(markdown_text: str, meta: dict) -> str:
    body = md_lib.markdown(markdown_text, extensions=["tables", "fenced_code", "sane_lists"])
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{meta['week']} 示例箱包周度运营周报</title>
<style>
  :root {{ --ink:#1b2a41; --muted:#5b6b7f; --line:#e3e7ee; --accent:#c87137; --bg:#f7f5f1; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
    font-family: -apple-system, "PingFang SC", "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
    line-height:1.75; font-size:15px; }}
  .page {{ max-width: 960px; margin: 32px auto 64px; background:#fff; border:1px solid var(--line);
    border-radius:14px; box-shadow:0 8px 30px rgba(27,42,65,.06); overflow:hidden; }}
  header {{ padding:26px 40px; border-bottom:3px solid var(--accent);
    background:linear-gradient(120deg,#12213a,#1b3556); color:#fff; }}
  header .brand {{ font-size:13px; letter-spacing:.18em; opacity:.8; }}
  header h1 {{ margin:6px 0 8px; font-size:24px; }}
  header .meta {{ display:flex; flex-wrap:wrap; gap:18px; font-size:13px; opacity:.85; }}
  main {{ padding: 12px 44px 48px; }}
  h1, h2, h3, h4 {{ color:var(--ink); line-height:1.35; }}
  main h1 {{ font-size:22px; margin:28px 0 10px; padding-bottom:8px; border-bottom:2px solid var(--line); }}
  main h2 {{ font-size:19px; margin:30px 0 12px; padding-left:12px; border-left:4px solid var(--accent); }}
  main h3 {{ font-size:16px; margin:22px 0 8px; }}
  blockquote {{ margin:14px 0; padding:12px 16px; background:#f4f7fb; border-left:3px solid #6f8cb0;
    border-radius:6px; color:var(--muted); }}
  blockquote p {{ margin:2px 0; }}
  table {{ width:100%; border-collapse:collapse; margin:14px 0 20px; font-size:13.5px; }}
  th, td {{ border:1px solid var(--line); padding:8px 10px; text-align:left; vertical-align:top; }}
  th {{ background:#f1f4f9; font-weight:600; white-space:nowrap; }}
  tbody tr:nth-child(even) {{ background:#fbfcfe; }}
  code {{ background:#f3f5f9; padding:1px 5px; border-radius:4px; font-size:12.5px; }}
  hr {{ border:0; border-top:1px solid var(--line); margin:28px 0; }}
  ul, ol {{ padding-left:22px; }}
  footer {{ padding:18px 40px; border-top:1px solid var(--line); color:var(--muted); font-size:12px;
    display:flex; justify-content:space-between; background:#fafbfd; }}
  @media print {{ body {{ background:#fff; }} .page {{ box-shadow:none; margin:0; border:0; border-radius:0; }} }}
</style>
</head>
<body>
<div class="page">
  <header>
    <div class="brand">示例箱包 · DEMO</div>
    <h1>示例箱包 · 周度运营周报</h1>
    <div class="meta">
      <span>报告周：{meta['week']}</span>
      <span>统计周期：{meta['period']}</span>
      <span>触发方式：{meta['trigger']}</span>
      <span>生成时间：{meta['generated_at']}</span>
    </div>
  </header>
  <main>
{body}
  </main>
  <footer>
    <span>示例箱包 · 周度运营周报</span>
    <span>由 Pi Agent + weekly-ops-report Skill 生成 · {meta['generated_at']}</span>
  </footer>
</div>
</body>
</html>"""

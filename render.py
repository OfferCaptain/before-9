#!/usr/bin/env python3
"""第三步：发。

把成稿排版成两个东西：
    index.html          一个网页，打开就能看，手机也好看
    out/2026-12-13.md   一份纯文本，方便复制到公众号或群里

用法：
    python render.py                    # 排版今天
    python render.py --date 2026-12-13
"""

import html
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"

BJ = ZoneInfo("Asia/Shanghai")

CSS = """
:root {
  --bg: #fbfbfa;
  --fg: #1f2328;
  --muted: #6b7280;
  --line: #e5e7eb;
  --accent: #1f6feb;
  --card: #ffffff;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #16181c;
    --fg: #e6e6e6;
    --muted: #9aa0a6;
    --line: #2c2f36;
    --accent: #6ea8fe;
    --card: #1c1f24;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 48px 20px 80px;
  background: var(--bg);
  color: var(--fg);
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC",
               "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  font-size: 16px;
  line-height: 1.78;
  -webkit-font-smoothing: antialiased;
}
main { max-width: 700px; margin: 0 auto; }
header { padding-bottom: 24px; border-bottom: 1px solid var(--line); margin-bottom: 36px; }
h1 { font-size: 26px; font-weight: 600; margin: 0 0 8px; letter-spacing: -0.3px; }
.date { color: var(--muted); font-size: 14px; }
.summary {
  margin-top: 24px;
  padding: 18px 20px;
  background: var(--card);
  border-left: 3px solid var(--accent);
  border-radius: 4px;
  font-size: 15px;
}
article { margin-bottom: 48px; }
h2 { font-size: 19px; font-weight: 600; margin: 0 0 20px; line-height: 1.5; }
h2 .num {
  color: var(--muted);
  font-weight: 400;
  margin-right: 10px;
  font-variant-numeric: tabular-nums;
}
.block { margin-bottom: 16px; }
.label {
  font-size: 12px;
  color: var(--muted);
  letter-spacing: 0.5px;
  display: block;
  margin-bottom: 4px;
}
.why { color: var(--muted); font-size: 14px; }
.key {
  background: var(--card);
  border-radius: 6px;
  padding: 14px 16px;
  border: 1px solid var(--line);
}
.src { margin-top: 12px; font-size: 14px; }
.src a { color: var(--accent); text-decoration: none; }
.src a:hover { text-decoration: underline; }
.action {
  margin-top: 8px;
  padding: 20px 22px;
  background: var(--card);
  border: 1px solid var(--line);
  border-left: 3px solid var(--accent);
  border-radius: 6px;
  font-size: 15px;
}
.action .label { color: var(--accent); }
footer {
  margin-top: 60px;
  padding-top: 24px;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: 13px;
}
@media (max-width: 520px) {
  body { padding: 32px 16px 60px; font-size: 15px; }
  h1 { font-size: 22px; }
  h2 { font-size: 17px; }
}
"""


def render_html(data):
    esc = html.escape

    parts = []
    for i, e in enumerate(data["条目"], 1):
        title = esc(e.get("标题") or "")
        why = esc(e.get("为什么选它") or "")
        what = esc(e.get("发生了什么") or "")
        rel = esc(e.get("跟你有什么关系") or "")
        watch = esc(e.get("盯什么") or "")
        src_name = esc(e.get("来源名称") or "来源")
        link = esc(e.get("链接") or "#")

        parts.append(f"""<article>
<h2><span class="num">{i:02d}</span>{title}</h2>
{f'<p class="why block">为什么选它：{why}</p>' if why else ''}
<div class="block"><span class="label">发生了什么</span>{what}</div>
<div class="block key"><span class="label">跟你有什么关系</span>{rel}</div>
{f'<div class="block"><span class="label">盯什么</span>{watch}</div>' if watch else ''}
<p class="src"><a href="{link}" target="_blank" rel="noopener">{src_name} ↗</a></p>
</article>""")

    action = data.get("今天能动的一步") or ""
    action_html = (f'<div class="action"><span class="label">今天能动的一步</span>'
                   f'{esc(action)}</div>') if action else ""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(data['标题'])}｜{esc(data['date'])}</title>
<style>{CSS}</style>
</head>
<body>
<main>
<header>
<h1>{esc(data['标题'])}</h1>
<div class="date">{esc(data['date'])}｜写给{esc(data.get('岗位') or '你')}</div>
{f'<div class="summary">{esc(data["总览"])}</div>' if data.get("总览") else ''}
</header>
{''.join(parts)}
{action_html}
<footer>
每天自动更新。内容由 AI 从公开新闻源筛选整理，事实以原文链接为准。
</footer>
</main>
</body>
</html>
"""


def render_md(data):
    lines = [f"# {data['标题']}｜{data['date']}", ""]
    if data.get("总览"):
        lines += [data["总览"], "", "---", ""]

    for i, e in enumerate(data["条目"], 1):
        lines.append(f"## {i:02d}｜{e.get('标题', '')}")
        lines.append("")
        if e.get("为什么选它"):
            lines += [f"**为什么选它**：{e['为什么选它']}", ""]
        if e.get("发生了什么"):
            lines += [f"**发生了什么**：{e['发生了什么']}", ""]
        if e.get("跟你有什么关系"):
            lines += [f"**跟你有什么关系**：{e['跟你有什么关系']}", ""]
        if e.get("盯什么"):
            lines += [f"**盯什么**：{e['盯什么']}", ""]
        name = e.get("来源名称") or "来源"
        link = e.get("链接") or ""
        lines += [f"[{name}]({link})", "", "---", ""]

    if data.get("今天能动的一步"):
        lines += [f"**今天能动的一步**：{data['今天能动的一步']}", ""]

    return "\n".join(lines)


def main():
    date = None
    if "--date" in sys.argv:
        date = sys.argv[sys.argv.index("--date") + 1]
    if not date:
        date = datetime.now(BJ).strftime("%Y-%m-%d")

    src = OUT / f"{date}.json"
    if not src.exists():
        sys.exit(f"找不到 {src}。先跑 judge.py。")

    data = json.loads(src.read_text(encoding="utf-8"))
    if not data.get("条目"):
        sys.exit("成稿里一条都没有，没什么可排版的。")

    (ROOT / "index.html").write_text(render_html(data), encoding="utf-8")
    (OUT / f"{date}.md").write_text(render_md(data), encoding="utf-8")

    print(f"发：{len(data['条目'])} 条")
    print(f"网页  → {ROOT / 'index.html'}")
    print(f"文本  → {OUT / f'{date}.md'}")


if __name__ == "__main__":
    main()

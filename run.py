#!/usr/bin/env python3
"""一条命令跑完全程：收 → 筛 → 发。

用法：
    python run.py                  # 跑今天
    python run.py --hours 48       # 看过去 48 小时
    python run.py --skip-fetch     # 不重新抓，用手上已有的候选清单

前提：
    1. 装好依赖：pip install -r requirements.txt
    2. 设置好密钥：export OPENAI_API_KEY=你的密钥
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def step(title, script, args):
    print(f"\n{'─' * 46}\n{title}\n{'─' * 46}")
    code = subprocess.run([sys.executable, str(ROOT / script), *args]).returncode
    if code != 0:
        print(f"\n{title} 没走通，停在这里。上面写了原因。")
        sys.exit(code)


def main():
    has = lambda flag: flag in sys.argv
    extra = []
    if has("--hours"):
        extra = ["--hours", sys.argv[sys.argv.index("--hours") + 1]]

    if not has("--skip-fetch"):
        step("第一步 · 收", "fetch.py", extra)
    else:
        print("\n（跳过抓取，用现有的候选清单）")

    step("第二步 · 筛", "judge.py", [])
    step("第三步 · 发", "render.py", [])

    print(f"\n好了。打开这个文件看今天的日报：\n  {ROOT / 'index.html'}")


if __name__ == "__main__":
    main()

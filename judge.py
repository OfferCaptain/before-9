#!/usr/bin/env python3
"""第二步：筛。

把候选清单交给 AI 看两遍：
    第一遍：在几百条标题里挑出十来个「可能跟你有关」的
    第二遍：在这十来个里定 3 条，写成能读的成稿

这一遍要花钱（调用 AI），但只花几分钱。

跑完会生成：
    out/2026-12-13.json   今天的成稿（给下一步排版用）

用法：
    python judge.py                    # 处理今天
    python judge.py --date 2026-12-13  # 处理指定日期
    python judge.py --dry              # 不发请求，只看要发什么给 AI
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "candidates"
OUT = ROOT / "out"

BJ = ZoneInfo("Asia/Shanghai")   # 日期一律按北京时间算，GitHub 的机器是 UTC 时区

MAX_TITLES = 300          # 一次最多喂多少条标题给 AI，太多没必要
SHORTLIST = 10            # 第一遍挑出几条备选

# 预筛用的词表。候选池里混着大量跟 AI 无关的东西（股评、科普、手机评测），
# 先用这份词表粗砍一遍，不花钱。只要求标题或摘要里出现任意一个词就留下，
# 目的是去掉明显无关的，不是精准，剩下的交给 AI 判断。
AI_WORDS = (
    "ai", "人工智能", "大模型", "模型", "智能体", "agent", "llm", "gpt", "claude",
    "gemini", "openai", "anthropic", "deepmind", "算力", "推理", "训练", "多模态",
    "生成式", "aigc", "rag", "transformer", "prompt", "机器学习", "深度学习",
    "神经网络", "具身", "机器人", "芯片", "gpu", "算法", "copilot", "mcp",
    "向量", "语料", "微调", "对齐", "agi", "自动化", "问答", "语音", "视觉",
)


def prefilter(items):
    """把标题和摘要里一个 AI 相关词都没有的条目去掉。"""
    keep = []
    for it in items:
        blob = (it.get("title", "") + " " + it.get("summary", "")).lower()
        if any(w in blob for w in AI_WORDS):
            keep.append(it)
    # 兜底：万一是英文源或者词表不合用，过滤完太少了，就不过滤
    if len(keep) < 30:
        return items, 0
    return keep, len(items) - len(keep)



def load_config():
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def call_llm(cfg, messages, temperature=0.2):
    """调用兼容 OpenAI 接口的模型。只用标准库，不装 openai 包。"""
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        sys.exit(
            "没有找到 AI 密钥。\n"
            "请先设置环境变量 OPENAI_API_KEY，再重新运行。\n"
            "  临时设置（关掉终端就失效）：export OPENAI_API_KEY=你的密钥\n"
            "  永久设置：把上面这行加进 ~/.zshrc"
        )

    model_cfg = cfg.get("模型") or {}
    base = str(model_cfg.get("接口地址") or "https://api.deepseek.com/v1").rstrip("/")
    model = str(model_cfg.get("名称") or "deepseek-chat")

    body = json.dumps({
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(
        base + "/chat/completions",
        data=body,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        sys.exit(f"AI 接口报错 {e.code}：{detail}\n检查密钥、模型名称、接口地址是否正确。")
    except Exception as e:
        sys.exit(f"连不上 AI 接口：{type(e).__name__}: {e}\n检查网络或接口地址。")

    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError):
        sys.exit(f"AI 返回的内容看不懂：{json.dumps(data, ensure_ascii=False)[:300]}")


def parse_json(text):
    """模型有时候会把 JSON 包在 ``` 里，或者前后加话，这里剥掉。"""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end == -1:
        sys.exit(f"AI 没有返回 JSON，内容是：\n{text[:500]}")
    try:
        return json.loads(t[start:end + 1])
    except json.JSONDecodeError as e:
        sys.exit(f"AI 返回的 JSON 格式有问题：{e}\n内容片段：{t[start:start + 300]}")


def identity(cfg):
    role = cfg.get("岗位") or "从业者"
    situation = cfg.get("处境") or ""
    care = cfg.get("关注") or []
    avoid = cfg.get("不看") or []
    return role, situation, care, avoid


def stage_one(cfg, items):
    """第一遍：只给标题，让它在几百条里挑十来个。便宜。"""
    role, situation, care, avoid = identity(cfg)

    listing = "\n".join(
        f"{i + 1}. [{it['source']}] {it['title']}"
        for i, it in enumerate(items)
    )

    prompt = f"""你是一个情报筛选员。下面是从几十个新闻源抓来的今日 AI 新闻标题，共 {len(items)} 条。

读者的身份：{role}
读者的处境：{situation or "未说明"}
他关心的方向：{"、".join(care) if care else "AI 行业动向"}
他不想看的：{"、".join(avoid) if avoid else "无特别排除"}

任务：挑出最多 {SHORTLIST} 条最值得他看的，按重要性从高到低排序。

按这个顺序判断：
1. 会改变他所在岗位的工作内容、验收标准、招聘要求、汇报对象
2. 会改变他手上产品的做法、成本结构、合规要求、交付方式
3. 是一个刚开始、还没被广泛报道的信号，而非已经被刷屏的共识
4. 明确排除：融资与估值、模型跑分、发布会通稿、纯观点评论、人事任命八卦

宁可少选，不要凑数。只有 2 条够格就只给 2 条。

只输出 JSON，不要任何解释文字。格式：
{{"入选": [{{"序号": 12, "理由": "一句话说清为什么对他重要"}}]}}

标题列表：
{listing}"""

    raw = call_llm(cfg, [{"role": "user", "content": prompt}])
    parsed = parse_json(raw)
    picked = parsed.get("入选") or []

    result = []
    for p in picked:
        try:
            idx = int(p.get("序号")) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= idx < len(items):
            result.append((items[idx], str(p.get("理由") or "")))
    if not result:
        sys.exit("AI 一条都没挑出来。可能是今天的候选太少，或者关注方向写得太窄。")
    return result


def stage_two(cfg, shortlist):
    """第二遍：给摘要，写成稿。贵一点，但只有十来条。"""
    role, situation, care, _ = identity(cfg)
    n = int(cfg.get("每天条数") or 3)
    today = datetime.now(BJ).strftime("%Y年%m月%d日")

    blocks = []
    for i, (it, reason) in enumerate(shortlist, 1):
        blocks.append(
            f"[{i}] 来源：{it['source']}\n"
            f"标题：{it['title']}\n"
            f"链接：{it['url']}\n"
            f"摘要：{it['summary'] or '（没有摘要）'}\n"
            f"初筛理由：{reason}"
        )
    material = "\n\n".join(blocks)

    prompt = f"""你在给一位{role}写 {today} 的日报。

他的处境：{situation or "未说明"}
他关心的方向：{"、".join(care) if care else "AI 行业动向"}

下面是从今天几百条新闻里筛出来的 {len(shortlist)} 条候选，含标题、来源、摘要、链接。

任务：写出 {n} 条。够格的不足 {n} 条就少写，绝不凑数。

每一条按这个结构：

## 序号｜标题

标题要求：不超过 25 字，要说清发生了什么，不要照抄原标题，不要用「重磅」「炸裂」这类词。

然后四个小段：

为什么选它：一句话，说清它凭什么进这几条。

发生了什么：2 到 3 句。只写事实——谁、什么时候、做了什么、关键数字。不写评价。

跟你有什么关系：3 到 4 句。这是整份日报最重要的部分。
要具体到：他的工作内容会怎么变、他要提前准备什么、他手上的产品要改哪里。
用第二人称「你」。禁止出现「值得关注」「需要重视」「影响深远」这类空话。
写不出具体影响，说明这条不该选。

盯什么：1 到 2 句，具体到可验证的后续动作——哪家公司会不会跟进、
哪份文件会不会落地、哪个数字会不会公布。

硬性规则：
- 只能使用上面给出的摘要作为事实依据。摘要里没有的信息一律不写，不要补充背景知识，不要编造数字
- 如果某条的摘要信息太少、写不出具体的「跟你有什么关系」，就跳过它，换下一条
- 开头写一段两句话的「今日总览」，说清这几条共同指向什么
- 最后写一句「今天能动的一步」：综合今天这几条，给出今天就能动手的一个小动作
  （改一句话、查一个设置、问一个同事）。不超过 40 字。
  不要写「持续关注」「多学习」「保持敏锐」这类空话
- 全部用中文
- 不要出现任何分数、评分、排名、权重

只输出 JSON，不要解释文字。格式：
{{"总览": "两句话", "今天能动的一步": "一句话，不超过 40 字", "条目": [{{"标题": "...", "为什么选它": "...", "发生了什么": "...", "跟你有什么关系": "...", "盯什么": "...", "来源名称": "...", "链接": "..."}}]}}

候选材料：
{material}"""

    raw = call_llm(cfg, [{"role": "user", "content": prompt}], temperature=0.4)
    return parse_json(raw)


def main():
    cfg = load_config()

    date = None
    if "--date" in sys.argv:
        date = sys.argv[sys.argv.index("--date") + 1]
    if not date:
        date = datetime.now(BJ).strftime("%Y-%m-%d")

    src = DATA / f"{date}.json"
    if not src.exists():
        sys.exit(f"找不到 {src}。先跑 fetch.py，或者把日期改成已有的那天。")

    payload = json.loads(src.read_text(encoding="utf-8"))
    items = payload.get("items") or []
    if not items:
        sys.exit("候选清单是空的。检查一下 sources.yaml 里的源是不是都失效了。")

    raw_count = len(items)
    items, dropped = prefilter(items)
    items = items[:MAX_TITLES]
    tail = f"，去掉 {dropped} 条明显无关的" if dropped else ""
    print(f"筛：候选 {raw_count} 条{tail} → 留给 AI 的 {len(items)} 条 "
          f"→ 挑 {SHORTLIST} 条 → 成稿 {cfg.get('每天条数') or 3} 条")

    if "--dry" in sys.argv:
        role, situation, care, avoid = identity(cfg)
        print("\n[演练模式] 不发请求。将要交给 AI 的信息：")
        print(f"  岗位：{role}")
        print(f"  关心：{care}")
        print(f"  不看：{avoid}")
        print(f"  候选：{len(items)} 条，最长的一条标题是：{max(items, key=lambda x: len(x['title']))['title']}")
        return

    shortlist = stage_one(cfg, items)
    print(f"  第一遍挑了 {len(shortlist)} 条：")
    for it, reason in shortlist:
        print(f"    · {it['title'][:40]}")

    result = stage_two(cfg, shortlist)
    entries = result.get("条目") or []
    if not entries:
        sys.exit("AI 没有写出任何条目。看看是不是候选质量太差，或者关注方向写得太窄。")

    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(BJ).strftime("%Y-%m-%d %H:%M")
    final = {
        "date": date,
        "岗位": cfg.get("岗位"),
        "标题": cfg.get("日报标题") or "9点前",
        "总览": result.get("总览") or "",
        "今天能动的一步": result.get("今天能动的一步") or "",
        "条目": entries[: int(cfg.get("每天条数") or 3)],
        "生成时间": stamp,
    }
    out = OUT / f"{date}.json"
    out.write_text(json.dumps(final, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"  成稿 {len(final['条目'])} 条 → {out}")


if __name__ == "__main__":
    main()

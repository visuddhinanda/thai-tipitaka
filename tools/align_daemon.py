#!/usr/bin/env python3
"""逐句对齐守护进程：喂任务给 LLM，用 check_align 逐字校验，失败带 diff 重试。

规则（按用户要求）：
  · 对齐由 LLM 做语义判断，直接给出每句泰译全文，**不得改变语序**；
    只有泰译语序与巴利不一致（或泰译压缩/缺文）时才允许把相邻巴利句并成一组。
  · 校验不过 → 把 difflib 的差异结果回灌给 LLM 重改，**最多 3 次**；
    仍不过就记录错误位置到 failures.jsonl，跳到下一个任务。
  · 撞配额/限流 → 等 30 分钟再重试同一个任务（不计入 3 次重试）。
  · 断点续跑：已完成的任务从输出文件读回，不重做。
"""
import argparse, json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_align import validate

# ⚠ claude CLI 撞周配额时输出的是「You've hit your weekly limit · resets …」，
# 不含 rate limit / 429 字样——漏掉它会把整批任务当普通失败烧掉重试次数。
QUOTA = re.compile(r"rate.?limit|quota|429|overloaded|529|resource_exhausted"
                   r"|(usage|weekly|daily|hourly) limit|hit your limit|limit .{0,20}resets",
                   re.I)
WAIT = 1800          # 撞配额等 30 分钟
MAX_FIX = 3          # 纠错重试次数

PROMPT = """你在做巴利三藏与泰译的逐句对齐。

下面给出同一段落的【巴利原句】（已编号，来自缅甸第六结集版）和【泰译原文】
（泰国 มหาจุฬาฯ 版，可能与巴利有字符级差异）。请把泰译按语义切成若干条，
与巴利句一一对应。

硬性要求：
1. **绝对不许改动泰译的任何一个字，也不许改变语序**。你只是在原文上划分界线，
   把它切成连续的片段；所有片段按顺序拼起来必须与【泰译原文】完全相同。
2. 每条给 `n` = 该条译文覆盖几个巴利句。默认 n=1（逐句对应）。
   **只有当泰译的语序与巴利不同、或泰译压缩/省略了若干巴利句，导致无法逐句切开时**，
   才允许 n>1 把相邻的几个巴利句并成一组。所有 n 相加必须等于巴利句总数。
3. 一条译文不能跨段落：合并只能发生在同一个段号 [xxx] 内部。
4. 反引号 `…` 包裹的是脚注，属于译文的一部分，原样保留在它所在的那条里。

只输出 JSON，不要任何解释、不要 markdown 代码块：
{"align":[{"n":1,"text":"…"},{"n":2,"text":"…"}]}

【巴利原句】
%(pali)s

【泰译原文】
%(thai)s
"""

FIX = """上一次的对齐没通过逐字校验。错误如下：

%(err)s

请修正后重新输出完整的 JSON（同样的格式，包含全部条目）。
记住：一个字都不能改、语序不能变，拼接起来必须与【泰译原文】完全一致。
"""


def call_llm(prompt, model, timeout=900):
    """调 claude -p。返回 (文本, 是否撞配额)。"""
    try:
        r = subprocess.run(["claude", "-p", "--model", model,
                            "--output-format", "text", prompt],
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "", False
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0 or not r.stdout.strip():
        return out, bool(QUOTA.search(out))
    # 撞配额时 CLI 也可能 rc=0、把提示当正文打印出来 → 同样按配额处理
    if QUOTA.search(r.stdout) and "{" not in r.stdout:
        return r.stdout, True
    return r.stdout, False


def parse(text):
    """从模型输出里抠出 align 数组。"""
    t = text.strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < 0:
        return None
    try:
        d = json.loads(t[i:j + 1])
    except json.JSONDecodeError:
        return None
    return d.get("align")


def fmt_task(t):
    pali = "\n".join(f"{i+1}. [{s['para']}] {s['text']}" for i, s in enumerate(t["pali"]))
    return PROMPT % {"pali": pali, "thai": t["thai"]}


def main(a):
    tasks = [json.loads(l) for l in open(a.tasks)]
    done = set()
    if os.path.exists(a.out):
        for l in open(a.out):
            done.add(tuple(json.loads(l)["paras"]))
    if os.path.exists(a.failures):
        for l in open(a.failures):
            done.add(tuple(json.loads(l)["paras"]))

    todo = [t for t in tasks if tuple(t["paras"]) not in done]
    log(f"任务 {len(tasks)}，已完成/已记错 {len(done)}，本轮待做 {len(todo)}")

    for k, t in enumerate(todo, 1):
        key = tuple(t["paras"])
        log(f"[{k}/{len(todo)}] {key[0]}–{key[-1]}  {t['n_sent']} 句 / {len(t['thai'])} 字")
        prompt, groups, err = fmt_task(t), None, "未取得模型输出"
        for attempt in range(1, MAX_FIX + 1):
            while True:                      # 撞配额就等，不计入重试次数
                text, quota = call_llm(prompt, a.model)
                if not quota:
                    break
                log(f"    撞配额，等 {WAIT//60} 分钟后重试")
                time.sleep(WAIT)
            groups = parse(text)
            if groups is None:
                err = "模型输出不是合法 JSON：" + text.strip()[:300]
            else:
                rows, err = validate(t, groups)
                if err is None:
                    with open(a.out, "a") as f:
                        f.write(json.dumps({"paras": t["paras"], "align": groups},
                                           ensure_ascii=False) + "\n")
                    with open(a.rows, "a") as f:
                        for r in rows:
                            f.write(json.dumps(r, ensure_ascii=False) + "\n")
                    log(f"    ✓ 第 {attempt} 次通过，{len(rows)} 条")
                    break
            log(f"    ✗ 第 {attempt} 次未过：{err.splitlines()[0][:80]}")
            prompt = fmt_task(t) + "\n\n" + FIX % {"err": err}
        else:
            with open(a.failures, "a") as f:
                f.write(json.dumps({"paras": t["paras"], "n_sent": t["n_sent"],
                                    "mcu_items": t["mcu_items"], "error": err,
                                    "last_align": groups}, ensure_ascii=False) + "\n")
            log(f"    ！{MAX_FIX} 次仍未过，记入 {a.failures}，跳过")
    log("全部结束")


def log(m):
    print(f"{time.strftime('%m-%d %H:%M:%S')} {m}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="data/tasks/213-all.jsonl")
    ap.add_argument("--out", default="data/align-llm/213-align.jsonl")
    ap.add_argument("--rows", default="data/aligned/213-vol01.jsonl")
    ap.add_argument("--failures", default="data/align-llm/failures.jsonl")
    ap.add_argument("--model", default="sonnet")
    a = ap.parse_args()
    for p in (a.out, a.rows, a.failures):
        os.makedirs(os.path.dirname(p), exist_ok=True)
    main(a)

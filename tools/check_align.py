#!/usr/bin/env python3
"""校验 LLM 的逐句对齐结果：译文必须与输入原文**一字不差**。

分工（与旧的「切点锚串」方案不同）：
  · 对齐由 LLM 做——语义逐句配对，直接给出每句的泰译全文。
  · 本脚本不切分、不猜测，只做机械比对与结构校验；不通过就把分歧点报回去让 LLM 改。

输入 align.jsonl 每行：
  {"paras":[5], "align":[{"n":1,"text":"泰译…"}, ...]}
  n = 该条译文覆盖几个巴利句。默认 1；**只有当泰译语序与巴利不一致、
  无法逐句切开时**才允许 n>1 把相邻巴利句并成一组。

校验（任一不过即整段打回）：
  1. sum(n) == 该任务的巴利句数；
  2. 句组不跨段（word_start/word_end 必须落在同一段）；
  3. 无空译文；
  4. **顺序拼接后去空白 == 原泰译去空白**——一字不差，且顺序不得改变。
     不一致时报出首个分歧点的双侧上下文。
"""
import argparse, json, os, re, sys

flat = lambda s: re.sub(r"\s+", "", s)


def diff_report(got, want):
    """定位首个分歧点，给出两侧上下文（供 LLM 定位修改）。"""
    g, w = flat(got), flat(want)
    i = 0
    while i < min(len(g), len(w)) and g[i] == w[i]:
        i += 1
    lo = max(0, i - 30)
    return (f"首个分歧在第 {i} 字（去空白计）\n"
            f"      原文: …{want and w[lo:i]}【{w[i:i+30]}】…\n"
            f"      对齐: …{g[lo:i]}【{g[i:i+30]}】…\n"
            f"      长度: 原文 {len(w)} / 对齐 {len(g)}")


def main(a):
    tasks = {tuple(json.loads(l)["paras"]): json.loads(l) for l in open(a.tasks)}
    out, bad, done = [], [], set()

    for line in open(a.align):
        sp = json.loads(line)
        key = tuple(sp["paras"])
        t = tasks.get(key)
        if not t:
            bad.append((key, "任务不存在")); continue

        groups = sp["align"]
        n_tot = sum(g.get("n", 1) for g in groups)
        if n_tot != t["n_sent"]:
            bad.append((key, f"句数不符：对齐 {n_tot} 条覆盖 vs 巴利 {t['n_sent']} 句")); continue
        if any(not g["text"].strip() for g in groups):
            bad.append((key, "有空译文")); continue

        joined = "".join(g["text"] for g in groups)
        if flat(joined) != flat(t["thai"]):
            bad.append((key, "译文与原文不一致——\n      " + diff_report(joined, t["thai"])))
            continue

        rows, k, err = [], 0, None
        for g in groups:
            seg = t["pali"][k:k + g.get("n", 1)]; k += g.get("n", 1)
            if len({s["para"] for s in seg}) != 1:
                err = f"句组跨段：{[s['para'] for s in seg]}"; break
            rows.append({"book": t["pali"][0].get("book", 213), "para": seg[0]["para"],
                         "word_start": seg[0]["ws"], "word_end": seg[-1]["we"],
                         "pali": " ".join(s["text"] for s in seg),
                         "text": g["text"].strip(),
                         "src": {"table": "thai_mcu", "volume": 1,
                                 "mcu_items": t["mcu_items"]},
                         "n_pali": len(seg), "conf": t["conf"]}
                        | ({"note": g["note"]} if g.get("note") else {}))
        if err:
            bad.append((key, err)); continue
        out += rows
        done.add(key)

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # 长度比异常：多半是源数据缺文或对齐串位，报出来供人工复核
    warn = [r for r in out
            if len(r["text"]) / max(1, len(r["pali"])) < 0.12 and r["n_pali"] == 1]
    for r in warn[:10]:
        print(f"  ! {r['para']}:{r['word_start']} 泰译异常短 "
              f"({len(r['text'])}/{len(r['pali'])} 字)：{r['text'][:30]}", file=sys.stderr)
    if warn:
        print(f"  ! 共 {len(warn)} 条泰译异常短，建议复核是否源数据缺文", file=sys.stderr)

    missing = [k for k in tasks if k not in done and k not in {b[0] for b in bad}]
    print(f"通过 {len(done)}/{len(tasks)} 个任务，{len(out)} 条 → {a.out}")
    if missing:
        print(f"未提交对齐：{[f'{k[0]}–{k[-1]}' for k in missing]}")
    for k, e in bad:
        print(f"  ✗ {k[0]}–{k[-1]}: {e}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--align", required=True)
    ap.add_argument("--out", required=True)
    sys.exit(main(ap.parse_args()))

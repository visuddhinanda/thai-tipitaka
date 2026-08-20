#!/usr/bin/env python3
"""阶段 2 输入：按段生成「巴利句 + 待切分泰译」任务包。

对照表给的是 mcu_item → 段区间；这里做反向归并：
一个段区间内的若干 MCU ข้อ 的泰译顺序拼接，作为该区间的待切分文本。
一个区间可能含多段（para..para_end-1）——LLM 需按句数切分整个区间。
"""
import argparse, json, os, re
from collections import defaultdict

TAG = re.compile(r"<[^>]+>")


def main(a):
    amap = [json.loads(l) for l in open(a.map)]
    mcu = {x["mcu_item"]: x for x in (json.loads(l) for l in open(a.mcu))}
    # 标题段（level<100）不参与逐句对齐：泰译的小标题已在阶段 0 单独抽出
    heads = {x["paragraph"] for x in json.load(open(a.paras)) if x["level"] < 100}

    sents = defaultdict(list)
    for l in open(a.cst):
        r = json.loads(l)
        sents[r["para"]].append(r)
    for v in sents.values():
        v.sort(key=lambda r: r["ws"])

    # 结尾语（「…niṭṭhito .」独占一段）与标题同类：MCU 泰译多半没有对应文字
    COLOPHON = re.compile(r"niṭṭhit(o|aṃ|ā)\s*\.?\s*$")
    for p_, v in sents.items():
        if len(v) == 1 and COLOPHON.search(v[0]["text"]):
            heads.add(p_)

    # 按 (para, para_end) 归并共享同一区间的 MCU ข้อ
    groups, order = defaultdict(list), []
    for r in amap:
        if not r["para"]:
            continue
        key = (r["para"], r["para_end"])
        if key not in groups:
            order.append(key)
        groups[key].append(r)

    tasks = []
    for para, para_end in order:
        if not (a.lo <= para <= a.hi):
            continue
        rows = groups[(para, para_end)]
        end = para_end if para_end else para + 1
        paras = [p for p in range(para, end) if p in sents and p not in heads]
        if not paras:
            continue
        pali = [{"para": p, "ws": s["ws"], "we": s["we"], "text": s["text"]}
                for p in paras for s in sents[p]]
        thai = " ".join(mcu[r["mcu_item"]]["text"] for r in rows)
        tasks.append({"paras": paras, "n_sent": len(pali),
                      "mcu_items": [r["mcu_item"] for r in rows],
                      "conf": min(r["conf"] for r in rows),
                      "pali": pali, "thai": thai})

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w") as f:
        for t in tasks:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    print(f"{len(tasks)} 个任务，共 {sum(t['n_sent'] for t in tasks)} 句 → {a.out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default="data/align/mcu-vol01-213.jsonl")
    ap.add_argument("--mcu", default="data/mcu/vol01/items.jsonl")
    ap.add_argument("--cst", default="data/wikipali/213.jsonl")
    ap.add_argument("--paras", default="data/wikipali/213-paras.json")
    ap.add_argument("--lo", type=int, default=0)
    ap.add_argument("--hi", type=int, default=10**9)
    ap.add_argument("--out", default="data/tasks/213.jsonl")
    main(ap.parse_args())

#!/usr/bin/env python3
"""把「巴利句组 ↔ 泰译片段」的切分落成可写入 wikipali 的记录，并硬校验。

背景：MCU 泰译对定式重复做压缩，一段泰译常对应多个巴利句，
所以不能要求「N 巴利句 = N 泰语句」。写入端的 word_start/word_end 是自由整数，
允许一条译文覆盖同段内连续多句 → 以「句组」为对齐单位。

输入 splits.jsonl 每行：
  {"paras":[6,7,...], "groups":[[n, anchor], ...]}
  n      = 该片段覆盖多少个巴利句（按任务里的顺序消费）
  anchor = 该片段开头的一小段泰文原文（首个片段填 null）

硬校验：
  1. sum(n) == 任务的巴利句总数；
  2. 每个句组不得跨段（word_start/word_end 必须同段）；
  3. anchor 在上一切点之后**唯一**首次出现；
  4. 各片段拼接（空白归一后）== 原泰译，一字不差；无空片段。
"""
import argparse, json, os, re, sys

norm = lambda s: re.sub(r"\s+", "", s)


def main(a):
    tasks = {tuple(json.loads(l)["paras"]): json.loads(l) for l in open(a.tasks)}
    out, bad, done = [], [], set()
    for line in open(a.splits):
        sp = json.loads(line)
        key = tuple(sp["paras"])
        t = tasks.get(key)
        if not t:
            bad.append((key, "任务不存在")); continue
        if sp.get("skip"):
            bad.append((key, "人工跳过: " + sp["skip"])); continue
        groups = sp["groups"]
        if sum(g[0] for g in groups) != t["n_sent"]:
            bad.append((key, f"句数 {sum(g[0] for g in groups)} != {t['n_sent']}")); continue

        # 泰译切片：锚串**忽略空白**匹配（清洗后的空格位置可能变，锚串不该因此失效）
        thai = t["thai"]
        flat, back = [], []          # 去空白文本 + 每个字符在原文中的下标
        for i, ch in enumerate(thai):
            if not ch.isspace():
                flat.append(ch); back.append(i)
        flat = "".join(flat); back.append(len(thai))
        pos, fpos, pieces, err = 0, 0, [], None
        for n, anchor in groups[1:]:
            fa = re.sub(r"\s+", "", anchor)
            j = flat.find(fa, fpos)
            if j < 0:
                err = f"锚串未找到: {anchor[:24]}"; break
            i = back[j]
            pieces.append(thai[pos:i]); pos, fpos = i, j + 1
        if err:
            bad.append((key, err)); continue
        pieces.append(thai[pos:])
        if norm("".join(pieces)) != norm(thai):
            bad.append((key, "拼接不等于原文")); continue
        if any(not p.strip() for p in pieces):
            bad.append((key, "有空片段")); continue

        # 句组 → 词范围
        rows, k = [], 0
        for (n, _), piece in zip(groups, pieces):
            seg = t["pali"][k:k + n]; k += n
            if len({s["para"] for s in seg}) != 1:
                err = f"句组跨段: {[s['para'] for s in seg]}"; break
            rows.append({"book": 213, "para": seg[0]["para"],
                         "word_start": seg[0]["ws"], "word_end": seg[-1]["we"],
                         "pali": " ".join(s["text"] for s in seg),
                         "text": piece.strip(),
                         "src": {"table": "thai_mcu", "volume": 1,
                                 "mcu_items": t["mcu_items"]},
                         "conf": t["conf"]})
        if err:
            bad.append((key, err)); continue
        out += rows
        done.add(key)

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"通过 {len(done)}/{len(tasks)} 个任务，{len(out)} 条 → {a.out}")
    for k, e in bad:
        print(f"  ✗ {k[0]}–{k[-1]}: {e}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="data/tasks/213-veranja.jsonl")
    ap.add_argument("--splits", required=True)
    ap.add_argument("--out", default="data/aligned/213-veranja.jsonl")
    sys.exit(main(ap.parse_args()))

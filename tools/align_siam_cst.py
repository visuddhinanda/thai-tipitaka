#!/usr/bin/env python3
"""阶段 1：pali_siam 的 ข้อ ↔ wikipali(CST) 的 book:paragraph 对照表。

方法（确定性，无 LLM）：
1. CST 段落文本内嵌 `<code>T册.页</code>` = สยามรัฐ 版页码 → 天然锚点，
   给出 siam(vol,page) → CST 句子序号 的粗定位。
2. 在锚点邻域内，用「折叠」后的词元 n-gram 匹配每个 ข้อ 的开头，
   把边界精确到 CST 的 (paragraph, word_start)。
   折叠吸收暹罗版与缅甸第六结集版的字符级差异（长短元音/鼻音/送气/叠辅音）。
"""
import argparse, json, re, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pali_th import to_iast, fold

K = 8          # 用 ข้อ 开头多少个词元做指纹
WIN = 400      # 锚点邻域（词元数）


def load_cst(path):
    sents = [json.loads(l) for l in open(path)]
    sents.sort(key=lambda r: (r["para"], r["ws"]))
    toks, meta, page_at = [], [], {}
    for s in sents:
        for m in s["marks"]:
            if m[0] == "T":
                page_at.setdefault((m[1], m[2]), len(toks))
        # 去掉 CST 的异读夹注 [ ... ]，它不属于正文，会污染指纹
        clean = re.sub(r"\[[^\]]*\]", " ", s["text"])
        for t in fold(clean).split():
            toks.append(t)
            meta.append((s["para"], s["ws"], s["we"]))
    return toks, meta, page_at


def score(a, b):
    return sum(x == y for x, y in zip(a, b))


def align(cst_path, siam_path, volume, out):
    toks, meta, page_at = load_cst(cst_path)
    items = [json.loads(l) for l in open(siam_path)]
    print(f"CST 词元 {len(toks)}，T 页锚点 {len(page_at)}，siam item {len(items)}")

    res, prev = [], 0
    for it in items:
        fp = fold(to_iast(it["text"])).split()[:K]
        anchor = page_at.get((volume, it["pages"][0]))
        lo = max(prev, (anchor - WIN) if anchor is not None else prev)
        hi = min(len(toks) - len(fp), (anchor + WIN) if anchor is not None else len(toks))
        best, bi = -1, None
        for i in range(max(0, lo), max(0, hi) + 1):
            s = score(fp, toks[i:i + len(fp)])
            if s > best:
                best, bi = s, i
        conf = best / max(1, len(fp))
        rec = {"volume": volume, "item": it["item"], "siam_pages": it["pages"],
               "conf": round(conf, 3)}
        if bi is not None and conf >= 0.5:
            rec.update(para=meta[bi][0], ws=meta[bi][1])
            prev = bi
        else:
            rec.update(para=None, ws=None)
        res.append(rec)

    with open(out, "w") as f:
        for r in res:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    ok = [r for r in res if r["para"]]
    print(f"对上 {len(ok)}/{len(res)}；conf>=0.9: {sum(1 for r in ok if r['conf']>=0.9)}")
    print(f"→ {out}")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cst", default="data/wikipali/213.jsonl")
    ap.add_argument("--siam", default="data/siam/vol01-items.jsonl")
    ap.add_argument("--volume", type=int, default=1)
    ap.add_argument("--out", default="data/align/siam-vol01-213.jsonl")
    a = ap.parse_args()
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    align(a.cst, a.siam, a.volume, a.out)

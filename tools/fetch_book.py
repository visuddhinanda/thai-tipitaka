#!/usr/bin/env python3
"""抓取 wikipali 某书全部段落的巴利原文句子，缓存成 JSONL（可断点续抓）。

每行一句：{"book":213,"para":5,"ws":2,"we":22,"text":"…","marks":[["T",1,1],…]}
`marks` 是 CST 内嵌的版本页码（T=สยามรัฐ, P=PTS, M=缅甸, V=VRI），
形如 <code>T1.1</code> → ("T", 册, 页)。
"""
import argparse, json, os, re, subprocess, sys

CODE = re.compile(r"<code>([A-Za-z])(\d+)\.(\d+)</code>")
TAG = re.compile(r"<[^>]+>")


def parse(html):
    marks = [(m.group(1), int(m.group(2)), int(m.group(3))) for m in CODE.finditer(html)]
    text = TAG.sub("", CODE.sub("", html))
    return re.sub(r"\s+", " ", text).strip(), marks


def run(coords):
    r = subprocess.run(["wikipali", "get", "--json"] + coords,
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[:800])
    return json.loads(r.stdout)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("book", type=int)
    ap.add_argument("start", type=int)
    ap.add_argument("end", type=int)
    ap.add_argument("--out", required=True)
    ap.add_argument("--batch", type=int, default=25)
    a = ap.parse_args()
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)

    done = set()
    if os.path.exists(a.out):
        done = {json.loads(l)["para"] for l in open(a.out)}
    todo = [p for p in range(a.start, a.end + 1) if p not in done]
    print(f"待抓 {len(todo)} 段（已有 {len(done)} 段）", flush=True)

    with open(a.out, "a") as f:
        for i in range(0, len(todo), a.batch):
            chunk = todo[i:i + a.batch]
            for rec in run([f"{a.book}:{p}" for p in chunk]):
                text, marks = parse(rec.get("content") or "")
                f.write(json.dumps({"book": rec["book"], "para": rec["paragraph"],
                                    "ws": rec["word_start"], "we": rec["word_end"],
                                    "text": text, "marks": marks},
                                   ensure_ascii=False) + "\n")
            f.flush()
            if i % (a.batch * 10) == 0:
                print(f"  …{chunk[-1]}", flush=True)

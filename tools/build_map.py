#!/usr/bin/env python3
"""阶段 1 产物：mcu_item → wikipali 段区间 的对照表。

链路：mcu_item --{}标记/顺序继承--> siam_item --对齐--> (para, ws) --取下一条--> 区间
"""
import json, os, sys

def load(p):
    return [json.loads(l) for l in open(p)]

def main(align_p, mcu_p, out):
    al = load(align_p)
    # 1. 未对上的 ข้อ：夹在两个已对上的之间 → 按相邻插值（标 interp）
    for i, x in enumerate(al):
        if x["para"]:
            continue
        prev = next((al[j] for j in range(i - 1, -1, -1) if al[j]["para"]), None)
        nxt = next((al[j] for j in range(i + 1, len(al)) if al[j]["para"]), None)
        if prev and nxt:
            x["para"], x["ws"], x["interp"] = prev["para"], prev["ws"], True

    idx = {x["item"]: x for x in al}

    # 3. MCU item：{} 给 siam_item，缺失的从前一条继承（同 siam ข้อ 内多个 MCU ข้อ）
    mcu = load(mcu_p)
    out_rows, last = [], None
    for m in mcu:
        s = m["siam_item"] or last
        last = s
        a = idx.get(s)
        if a is None and s is not None:
            # siam 版缺号（如 vol1 无 ข้อ 341/342）→ 用相邻已对齐 ข้อ 夹出区间
            lo = max([x for x in al if x["item"] < s and x["para"]],
                     key=lambda x: x["item"], default=None)
            hi = min([x for x in al if x["item"] > s and x["para"]],
                     key=lambda x: x["item"], default=None)
            if lo:
                a = {"para": lo["para"], "ws": 2, "conf": 0.0, "interp": True}
        row = {"volume": m["volume"], "mcu_item": m["mcu_item"], "siam_item": s,
               "mcu_pages": m["pages"]}
        if a and a["para"]:
            row.update(para=a["para"], ws=a["ws"], conf=a["conf"],
                       interp=a.get("interp", False),
                       inherited=m["siam_item"] is None)
        else:
            row.update(para=None, conf=0.0)
        out_rows.append(row)

    # 区间端点取「下一个**起点不同**的 MCU ข้อ」，而不是下一个 siam ข้อ：
    # 相邻 MCU ข้อ 常共享同一个 siam ข้อ（起点相同），按 siam 取端点会让区间塌成空，
    # 而 siam 版跳号的段落则会无人认领 → 段落覆盖出现空洞。
    for i, r in enumerate(out_rows):
        if not r["para"]:
            continue
        nxt = next((x["para"] for x in out_rows[i + 1:]
                    if x["para"] and x["para"] > r["para"]), None)
        r["para_end"] = nxt

    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        for r in out_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    ok = [r for r in out_rows if r["para"]]
    print(f"MCU item {len(out_rows)}；有段坐标 {len(ok)}；"
          f"conf>=0.875 {sum(1 for r in ok if r['conf']>=0.875)}；"
          f"插值 {sum(1 for r in ok if r.get('interp'))}；"
          f"继承 siam_item {sum(1 for r in ok if r.get('inherited'))}")
    print("→", out)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/align/siam-vol01-213.jsonl",
         sys.argv[2] if len(sys.argv) > 2 else "data/mcu/vol01/items.jsonl",
         sys.argv[3] if len(sys.argv) > 3 else "data/align/mcu-vol01-213.jsonl")

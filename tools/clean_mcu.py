#!/usr/bin/env python3
"""阶段 0：thai_mcu 页文本 → item 单元（跨页拼接、脚注内联）。

输出 JSONL，每行一个 MCU ข้อ：
  {"volume":1,"mcu_item":11,"siam_item":3,"pages":[5,6],"text":"…"}
脚注按用户要求折成单行、反引号包裹、插回引用位置：  词`注文`
"""
import argparse, json, re, sqlite3, sys, unicodedata

TH_DIGITS = "๐๑๒๓๔๕๖๗๘๙"
D2A = {c: str(i) for i, c in enumerate(TH_DIGITS)}


def th2int(s):
    return int("".join(D2A[c] for c in s))


def norm_ws(s):
    """折成单行，压缩空白。"""
    return re.sub(r"\s+", " ", s.replace("​", "")).strip()


TH_LETTER = r"[\u0e01-\u0e4e]"


def join_lines(s):
    """泰文不用空格分词：换行若夹在泰文字母之间，直接粘合，否则算空格。

    否则 `พระ\nสมณโคดม` 会被折成 `พระ สมณโคดม`（词中多出空格）。
    """
    s = s.replace("\u200b", "")
    s = re.sub(r"(?<=" + TH_LETTER + r")[ \t]*\n[ \t]*(?=" + TH_LETTER + r")", "", s)
    return re.sub(r"\s+", " ", s).strip()


# ── 脚注 ──────────────────────────────────────────────────────────────────
NOTE_HEAD = re.compile(r"^([" + TH_DIGITS + r"]+)\s+(.*)$")


def parse_notes(footer):
    """footer → [(注号, 注文)]；行首泰数字起新条，缩进行为续行。"""
    notes = []
    for line in (footer or "").splitlines():
        if not line.strip():
            continue
        m = NOTE_HEAD.match(line) if not line.startswith(" ") else None
        if m:
            notes.append([th2int(m.group(1)), m.group(2)])
        elif notes:
            notes[-1][1] += " " + line.strip()
    return [(n, norm_ws(t)) for n, t in notes]


def split_spill(content):
    """正文尾部的脚注续行（上页注文溢出到本页 content）→ (正文, 续文)。

    判据：正文行用 4 空格分词并顶格/缩进 12，脚注行用单空格分词且缩进 <= 9。
    """
    lines = content.splitlines()
    i = len(lines)
    while i > 0:
        ln = lines[i - 1]
        if not ln.strip():
            i -= 1
            continue
        indent = len(ln) - len(ln.lstrip(" "))
        # 脚注续行：单空格分词、缩进 2–9；正文行顶格或缩进 12，且多用 4 空格分词
        if "    " in ln.strip() or not 2 <= indent <= 9:
            break
        i -= 1
    spill = norm_ws("\n".join(lines[i:]))
    return "\n".join(lines[:i]), spill


# ── 正文 ──────────────────────────────────────────────────────────────────
MARK = re.compile(r"(?:\{([" + TH_DIGITS + r"]+)\}\s*)?\[([" + TH_DIGITS + r"]+)\]")
# 脚注引用：紧贴词尾的泰数字（前无空格），且后面不接泰数字
REF = re.compile(r"(?<![\s\[{(" + TH_DIGITS + r"])([" + TH_DIGITS + r"]+)(?![\]})" + TH_DIGITS + r"])")


def strip_header(content, header):
    """去页眉：header 列（去 BOM）逐行与 content 开头比对。"""
    hlines = [l.strip() for l in (header or "").lstrip("﻿").splitlines() if l.strip()]
    if not hlines:
        return content
    lines = content.splitlines()
    k = 0
    for l in lines[: len(hlines) + 2]:
        if l.strip() and l.strip() not in hlines:
            break
        k += 1
    return "\n".join(lines[k:])


SENT = "\u241f"   # 标题哨兵


def mark_headings(body):
    """居中小标题：缩进 >= 9、无 4 空格分词、短行 → 用哨兵包起来，稍后抽出。"""
    out = []
    for ln in body.splitlines():
        s = ln.strip()
        indent = len(ln) - len(ln.lstrip(" "))
        if s and indent >= 9 and "    " not in s and len(s) < 70 and "[" not in s:
            out.append(SENT + s + SENT)
        else:
            out.append(ln)
    return "\n".join(out)


def pull_headings(text):
    """从 item 文本抽出标题，返回 (正文, [[字符偏移, 标题], …])。"""
    heads, buf, pos = [], [], 0
    for i, part in enumerate(text.split(SENT)):
        if i % 2:
            heads.append([pos, part.strip()])
        else:
            buf.append(part)
            pos += len(part)
    return "".join(buf), heads


def inline_notes(text, notes):
    """把注文插回引用位置，形如 词`注文`；未匹配到的注单独返回。"""
    used = set()

    def sub(m):
        n = th2int(m.group(1))
        if n in notes and n not in used:   # 每条注只插一次（引用点唯一）
            used.add(n)
            return "`" + notes[n] + "`"
        return m.group(0)

    text = REF.sub(sub, text)

    # 兜底：引号后隔空格的孤立注号（如 `อาบัติทุกกฏ”  ๑`）
    for n, t in notes.items():
        if n in used:
            continue
        alt = re.compile(r"(?<=[”\"])\s+" + TH_DIGITS[n] if n < 10 else None)
        if alt is None:
            continue
        m = alt.search(text)
        if m:
            used.add(n)
            text = text[: m.start()] + "`" + t + "`" + text[m.end():]
    return text, used


def build(db, volume, out):
    con = sqlite3.connect(db)
    rows = con.execute(
        "select page, items, header, footer, content from thai_mcu "
        "where volume=? order by page", (volume,)).fetchall()

    report = []

    # 1. 逐页：剥页眉、切出脚注续文、并把续文接到上一页的最后一条注
    pages = []
    for page, items, header, footer, content in rows:
        body, spill = split_spill(strip_header(content, header))
        body = mark_headings(body)
        notes = parse_notes(footer)
        if spill:
            prev = pages[-1]["notes"] if pages else []
            if prev:
                prev[-1] = (prev[-1][0], norm_ws(prev[-1][1] + " " + spill))
            else:
                # 上页无待续注 → 判为误切，还回正文
                body = body + "\n" + spill
        pages.append({"page": page, "items": items, "body": body, "notes": notes})

    # 2. 注文插回正文
    for pg in pages:
        nmap = dict(pg["notes"])
        pg["body"], used = inline_notes(pg["body"], nmap)
        miss = sorted(set(nmap) - used)
        if miss:
            # 找不到引用点的注文追加到页尾，避免丢失
            pg["body"] += "\n" + " ".join("`" + nmap[n] + "`" for n in miss)
            report.append({"page": pg["page"], "issue": "note_ref_not_found", "notes": miss})

    # 3. 按 [ข้อ] 标记切 item，跨页拼接
    items, cur = [], None
    for pg in pages:
        body = pg["body"]
        pos = 0
        for m in MARK.finditer(body):
            chunk = body[pos:m.start()]
            if cur is not None:
                cur["text"] += "\n" + chunk
                cur["pages"].append(pg["page"])
            elif chunk.strip():
                report.append({"page": pg["page"], "issue": "text_before_first_item",
                               "text": norm_ws(chunk)[:200]})
            cur = {"volume": volume, "mcu_item": th2int(m.group(2)),
                   "siam_item": th2int(m.group(1)) if m.group(1) else None,
                   "pages": [pg["page"]], "text": ""}
            items.append(cur)
            pos = m.end()
        if cur is not None:
            cur["text"] += "\n" + body[pos:]
            if cur["pages"][-1] != pg["page"]:
                cur["pages"].append(pg["page"])

    # 4. 校验：切出的 mcu_item 应与 items 列一致
    declared = set()
    for pg in pages:
        declared |= {th2int(x) for x in pg["items"].split() if x and x[0] in TH_DIGITS}
    declared |= {int(x) for pg in pages for x in pg["items"].split() if x.isdigit()}
    got = {it["mcu_item"] for it in items}
    if declared - got:
        report.append({"issue": "item_missing", "items": sorted(declared - got)})
    if got - declared:
        report.append({"issue": "item_undeclared", "items": sorted(got - declared)})

    with open(out.replace(".jsonl", "-report.json"), "w") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(f"报告 {len(report)} 条 → {out.replace('.jsonl', '-report.json')}")

    with open(out, "w") as f:
        for it in items:
            it["text"], it["headings"] = pull_headings(join_lines(it["text"]))
            # 去掉句首孤立的脚注号残留（如 `๑ต่อมา`）
            it["text"] = re.sub(r"^[" + TH_DIGITS + r"]+(?=" + TH_LETTER + r")", "",
                                join_lines(it["text"]))
            it["pages"] = sorted(set(it["pages"]))
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    return items


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="db/dtipitaka.db")
    ap.add_argument("--volume", type=int, default=1)
    ap.add_argument("--out", default="data/mcu/vol01/items.jsonl")
    a = ap.parse_args()
    import os; os.makedirs(os.path.dirname(a.out), exist_ok=True)
    its = build(a.db, a.volume, a.out)
    print(f"{len(its)} items → {a.out}")

#!/usr/bin/env python3
"""泰文字母巴利 → IAST 转写，以及用于跨版本模糊匹配的「折叠」形式。

泰文巴利正字法：辅音自带固有元音 a；พินทุ(ฺ) 表合音（去元音）；
เ/โ 是前置元音符号（写在辅音前，读在后）；ํ 是 niggahīta ṃ。
"""
import re, sys

CONS = {
    "ก": "k", "ข": "kh", "ค": "g", "ฆ": "gh", "ง": "ṅ",
    "จ": "c", "ฉ": "ch", "ช": "j", "ฌ": "jh", "ญ": "ñ",
    "ฏ": "ṭ", "ฐ": "ṭh", "ฑ": "ḍ", "ฒ": "ḍh", "ณ": "ṇ",
    "ต": "t", "ถ": "th", "ท": "d", "ธ": "dh", "น": "n",
    "ป": "p", "ผ": "ph", "พ": "b", "ภ": "bh", "ม": "m",
    "ย": "y", "ร": "r", "ล": "l", "ว": "v", "ส": "s",
    "ห": "h", "ฬ": "ḷ", "อ": "",
}
# 附加元音符号（跟在辅音后）
# ึ 在泰文巴利中写 -iṃ（如 สทฺธึ = saddhiṃ）
POST = {"า": "ā", "ิ": "i", "ี": "ī", "ุ": "u", "ู": "ū", "ํ": "ṃ", "ึ": "iṃ"}
PRE = {"เ": "e", "โ": "o"}         # 前置元音
VIRAMA = "ฺ"                        # พินทุ
INDEP = {"อ": "a"}                  # 独立元音载体


def to_iast(s):
    out, i, n = [], 0, len(s)
    while i < n:
        ch = s[i]
        if ch in PRE:
            # 前置元音：找到其后的辅音（可能带 ฺ 合音串）
            j = i + 1
            cluster = ""
            while j < n and s[j] in CONS:
                cluster += CONS[s[j]]
                j += 1
                if j < n and s[j] == VIRAMA:      # 合音，继续吃下一个辅音
                    j += 1
                    continue
                break
            vowel = PRE[ch]
            j2 = j
            tail = ""
            while j2 < n and s[j2] in POST:        # เ...า = o 之类
                if s[j2] == "า":
                    vowel = "o" if vowel == "e" else vowel
                elif s[j2] == "ึ":
                    vowel, tail = "i", tail + "ṃ"
                else:
                    tail += POST[s[j2]]
                j2 += 1
            out.append(cluster + vowel + tail)
            i = j2
            continue
        if ch in CONS:
            cons = CONS[ch]
            i += 1
            if i < n and s[i] == VIRAMA:           # 去元音
                out.append(cons)
                i += 1
                continue
            vowel = "a" if ch != "อ" else ""
            tail = ""
            while i < n and s[i] in POST:
                if s[i] == "ํ":
                    tail += "ṃ"
                elif s[i] == "ึ":
                    vowel, tail = "i", tail + "ṃ"
                else:
                    vowel = POST[s[i]]
                i += 1
            if ch == "อ" and not vowel:
                vowel = "a"
            out.append(cons + vowel + tail)
            continue
        if ch == "ั":                              # ไม้หันอากาศ：a + 后随辅音重复/闭音节
            i += 1
            continue
        if ch in "ฯ๚ๆ":
            out.append(" ")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


# ── 折叠：跨版本模糊匹配用的粗化形式 ────────────────────────────────────
FOLD = str.maketrans({
    "ā": "a", "ī": "i", "ū": "u", "ṃ": "n", "ṅ": "n", "ñ": "n",
    "ṇ": "n", "ṭ": "t", "ḍ": "d", "ḷ": "l", "e": "i", "o": "u",
})


def fold(s):
    """折掉长短元音、鼻音种类、卷舌音、e/i 与 o/u，再压掉叠辅音。

    暹罗版与缅甸第六结集版在这些层面上差异最多，折叠后基本一致。
    """
    s = s.lower().translate(FOLD)
    s = re.sub(r"[^a-z ]+", "", s)
    s = re.sub(r"h", "", s)                 # 送气/不送气差异
    s = re.sub(r"(.)\1+", r"\1", s)         # 叠辅音
    return re.sub(r"\s+", " ", s).strip()


def tokens(s):
    return [t for t in fold(s).split() if t]


if __name__ == "__main__":
    for line in sys.stdin:
        print(to_iast(line.rstrip("\n")))

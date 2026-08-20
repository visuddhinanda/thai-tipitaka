# 泰文三藏 → WikiPali 逐句对齐上传方案

> 状态：阶段 0、1 已完成；**阶段 2 已在 Verañjakaṇḍa（213:5–32）跑通**，196 条逐句记录通过硬校验。
> 下一步：把阶段 2 铺开到第 1 册其余部分（458 个 ข้อ / 2475 段）。
> 目标：先做**第 1 册**（thai_mcu volume 1 → wikipali book 213）。

## 0. 已确认的事实（恢复时不必重查）

### 数据库
`db/dtipitaka.db`（555 MB，`PRAGMA integrity_check` = ok），由 `../D-tipitaka/1.2/*.sql.bz2` 按 README v1.0 方式生成：

```bash
cat ../D-tipitaka/1.2/*.sql.bz2 | bunzip2 | sqlite3 db/dtipitaka.db
```

另有 `db/dtipitaka-fts4.db`（705 MB，FTS4）。系统 sqlite3 **无 ICU tokenizer**，FTS 用
`unicode61` 代替 `icu th_TH`——对 `pali_siam`（有词间空格）可用，对泰译（无词间空格）
`MATCH` 不可靠，泰译请用 `LIKE`。

| 表 | 行数 | 字段 | 内容 |
|---|---|---|---|
| `pali_siam` | 21,915 | volume, page, items, content | สยามรัฐ 巴利（**泰文字母**），45 册 |
| `thai_royal` | 19,697 | volume, page, items, content | ฉบับหลวง 泰译，45 册 |
| `thai_mcu` | 25,155 | volume, page, items, header, footer, display, content | มหาจุฬาฯ 泰译，45 册，**纯本文 mūla**，3,939 万字符 |
| `thai_mbu` | 62,380 | volume, **volumn_orig**, page, items, content | มหามกุฏฯ 泰译，91 册（`volumn_orig` 映回 45 册），**本文 + 义注**（8,781 页含 อรรถกถา），7,792 万字符 |

⚠ `thai_mbu` 的列名是 `volumn_orig`（上游拼写），不是 README 写的 `volume_orig`。
⚠ `thai_mcu.header` 首字符是 BOM（U+FEFF），要 strip。

### 到巴利文的锚点（数据自带，无需 LLM）
- `items` 列 = 该页出现的 **ข้อ 号**。
- **MCU** 正文标记形如 `{๓}[๑๑]`：`[ ]` 是 MCU 自己的 ข้อ（= `items` 列），
  `{ }` 是 **สยามรัฐ/ฉบับหลวง 的 ข้อ**。已验证：MCU 1 册 `{๓}` 的小鸡喻 ↔
  `pali_siam` 1 册 item 3（`เชฏฺโฐ…อวิชฺชณฺฑโกสํ ปทาเลตฺวา`）。
- **MBU** 的 `items` **直接就是 สยามรัฐ 的 ข้อ**（1 册 p1–12 = 1,2,2,2,3,3,3,3,4,5,6,7，与
  pali_siam 一致），正文标记形如 `[๕]`。

### 脚注
`thai_mcu.footer` 存该页脚注，按**行首泰数字**（๑ ๒ …）分条，条内可跨多行（续行缩进）。
正文里的引用是**紧贴词尾的泰数字**，如 `กระเปาะ๑`、`ผุดขึ้น๒`。
⚠ 正常数词（`ไข่ ๘ ฟอง`）两侧有空格，据此与脚注引用区分；注意脚注可能 ≥ ๑๐（多位）。

### WikiPali
- CLI：`wikipali`（插件 0.8.7，已在 PATH）。凭据已登录，API = `https://next.wikipali.org/api`。
- 坐标 = `book:paragraph` + `word_start-word_end` + `channel_uid`。
- 句子切分**由 wikipali 给定**：`wikipali get 213:12` 直接输出 `[2-14] [15-29] …`。
- 第 1 册目标书：**`213:3 (VN)Pārājikapāḷi`**（2,475 段 / 650,938 字符，`wikipali paras 213:3`）。
  义注对应的是另一部书 `138:3 (SP)Pārājikakaṇḍa-aṭṭhakathā`——**混了就全错**。
- 库中**尚无 th channel**；`th` 是受支持的 lang。
- 写入要点见 `../wikipali-plugins/plugins/wikipali/references/api-write.md`：
  - `firstOrNew` **存在即覆盖**；
  - 逐句鉴权失败**静默跳过**（HTTP 200 但 `count < N`）→ 每批必须比对返回 rows；
  - `grant` 的 `book` 必须是**整数**。

## 1. 缺口

```
thai_mcu / thai_mbu 页文本
   └─(items / {} 标记，确定性)→ pali_siam  volume:item   [泰文字母巴利]
        └─(★ 缺这一环 ★)→ wikipali book:paragraph        [罗马字巴利]
             └─(wikipali 已给)→ 句子 word_start-word_end
```

★ 用**确定性方法**做，不用 LLM：泰文字母↔罗马字的巴利转写是一一对应（`ฺ` 下点 = 合音）。
把 `pali_siam` 转写成 IAST，与 wikipali 拉下的 CST 段落做 token/n-gram 重合度的
**单调对齐**（Needleman-Wunsch 类），产出 `(siam_vol, siam_item) → (book, para[])` 对照表，
落盘 + 人工抽检。LLM 只用于低置信残差的兜底复核。

## 2. 执行阶段

### 阶段 0 · 文本清洗（无 LLM）— ✅ 已完成，`tools/clean_mcu.py`
- 页文本按 ข้อ 标记切成 item 单元，**跨页拼接**（页内首段常是上一 item 的续尾）。
- 剥页眉页脚；**居中小标题**（缩进 ≥9、无 4 空格分词、短行）抽出到 `headings`
  字段（带字符偏移），共 1096 条，可与 CST 的标题段对应，不进逐句流。
- 换行处**不得插入空格**：泰文不用空格分词，`พระ\nสมณโคดม` 要粘成 `พระสมณโคดม`；
  同理去掉句首孤立的脚注号残留。
- **脚注按用户要求处理**：从 `footer` 取注文 → **折成单行**（注内不得有换行）→ 用
  反引号包裹 → **插回正文**引用位置，形如 `` 词`脚注内容` ``。
- MBU 另需按 อรรถกถา 标题把本文段与义注段分流（第 1 册暂不涉及）。

**实现结果（vol 1）**：458 个 item，与 `items` 列声明的集合**完全一致**（无缺无多）；
353 个带 `siam_item`（`{}` 标记，其余 item 无 `{}`，需靠顺序继承）。字符数守恒核对通过。
踩到的坑（已在代码里处理，勿重犯）：
- 脚注会**溢出到下一页 `content` 尾部**，而该页 `footer` 列为空 → 按“缩进 2–9 且无 4 空格分词”
  的尾块判定切出，接到上一页最后一条注；上页无待续注则判为误切、还回正文。
- 脚注引用正则若只要求“前一字符非空格”，会把 `{๑}` `[๑]` 里的数字当引用吞掉 → 必须排除
  前置 `[ { (` 与后置 `] } )`。
- 每条注**只插第一个引用点**，否则同页重复数字会把注文复制多份（字符数会暴涨 ~5%）。
- 兜底：`อาบัติทุกกฏ”  ๑` 这类引号后隔空格的注号；仍找不到引用点的注文追加到页尾并进报告。

### 阶段 1 · 建对照表（无 LLM，一次性）— ✅ 已完成
**★ 关键发现，改变了方案**：CST（wikipali `_System_Pali_VRI_`）段落文本内嵌版本页码标记
`<code>T1.1</code>`（T=สยามรัฐ, P=PTS, M=缅甸, V=VRI），格式 `T册.页`。
`T` 直接给出 **สยามรัฐ 册:页 → book:para** 的确定性锚点——不必做全局 NW 对齐。
book 213 共 592 个 T 锚点（Siam 册 1–2）。

工具链：
- `tools/fetch_book.py`：抓 wikipali 整书巴利句（含 `marks` 页码标记）→ `data/wikipali/213.jsonl`
  （2475 段 / 8825 句；断点续抓）。
- `tools/pali_th.py`：泰文巴利 → IAST；外加 **fold()** 折叠形式用于跨版本匹配
  （折长短元音、鼻音种类 ṃ/ṅ/ñ/ṇ→n、卷舌 ṭ/ḍ/ḷ、送气 h、e↔i、o↔u、叠辅音）。
  ⚠ 用户提醒：pali_siam 是暹罗版，wikipali 是缅甸第六结集版，**字符级有差异**——
  所以一切匹配都在 fold() 之后做，不做字符级比对。
- `tools/align_siam_cst.py`：以 T 锚点为窗心（±400 词元），用 ข้อ 开头 8 个折叠词元
  做指纹匹配 → `siam_item → (para, ws)`。
- `tools/build_map.py`：ข้อ 起点 → 区间；再经 MCU 的 `{}` 标记（缺失则顺序继承）
  得 `mcu_item → 段区间`。

结果（vol 1 / book 213）：
- siam ข้อ 657 条，对上 640；**段号序列完全单调**（0 处倒错）。
- 独立校验：由匹配位置反推 Siam 页码，与 ข้อ 实际页 **完全相同 540/640，±1 内 623/640**。
- 最终 458 个 MCU ข้อ **全部**有段坐标；conf≥0.875 的 396 条；13 条插值；
  105 条靠 `{}` 顺序继承（多个 MCU ข้อ 共享一个 siam ข้อ 区间，阶段 2 内部再细分）。
- 对不上的 17 条 ข้อ 都是 `ทุมูลกมฺปิ ติมูลกมฺปิ…` 这类 **cakka 省略式罗列**——两版省略
  方式不同，属阶段 2 的 LLM 兜底范围。

坑：CST 正文夹带异读注 `[ ... ( syā .), dī . ni .1.157 ]`，必须先剥掉再做指纹，
否则段首指纹被污染。

### 阶段 2 · 逐句对齐（LLM）— ✅ 试点完成（Verañjakaṇḍa）

**★ 原设计「N 巴利句 ↔ N 泰语句」是错的**：MCU 泰译对定式重复做压缩，
例如 213:8 巴利 6 句、泰译只有 2 句。而写入端 `word_start/word_end` 是自由整数，
一条译文可覆盖**同段内连续多句** → 对齐单位改为「巴利句组 ↔ 泰译片段」。

流程：
- `tools/make_tasks.py`：按对照表把段与泰译归并成任务包（`data/tasks/*.jsonl`）。
  排除**标题段**（`paras --json` 的 `level<100`）与 `…niṭṭhito .` 结尾语段——
  泰译的小标题已在阶段 0 单独抽出，不进逐句流。
- LLM 只输出**切点锚串**（片段开头的几个泰文字）+ 该片段覆盖几个巴利句，
  不复述译文——省 token，且从构造上保证不会改动译文。
- `tools/apply_splits.py` 硬校验：句数守恒、句组不跨段、锚串顺序命中、
  **各片段拼接（空白归一后）一字不差等于原泰译**、无空片段。

试点结果（213:5–32，9 个任务 / 244 巴利句）：**9/9 通过，产出 196 条**
（`data/aligned/213-veranja.jsonl`，切分记录留档 `data/tasks/213-veranja-splits.jsonl`）。
质检：坐标无重复、段内词范围无断裂；长度比异常项全部可解释
（比值低=泰译压缩，比值高=内联脚注）。

⚠ **上游数据缺文**（非清洗所致，已核对原库）：
`thai_mcu` 卷 1 页 6→7 之间掉了一段（`เรานั้นได้น้อม` 后直接接 `และไม่งาม`），
页 279 附近（โมคคัลลานะ 请示）同样缺一句。铺开时应加长度比检查来发现同类缺口。
- **输出到 JSONL，不用本地 sqlite**（用户要求：sqlite 文件大、git 不便）。
  分文件方案：`data/mcu/vol01/213-<起始段号>.jsonl`，**按 wikipali 的章节切分**
  （`wikipali paras 213:3` 给出的二级章节，如 `213:4 Verañjakaṇḍaṃ`、
  `213:35 1. Paṭhamapārājikaṃ` …），每章一个文件，单文件控制在几百 KB 量级。
  每行一条句子记录：
  ```json
  {"book":213,"para":12,"word_start":2,"word_end":14,"pali":"…","text":"泰译…","src":{"table":"thai_mcu","volume":1,"page":5,"item":11},"conf":0.97}
  ```

### 阶段 3 · 上传（本轮暂不做）
- 新建 channel（lang `th`）；`wikipali grant` 签 access token；`wikipali write` 批量提交。
- 每批比对返回 rows 与提交条数，差集报出。写完抽样 `wikipali get` 回读核对。

## 3. 两个待决事项（上传前必须解决）

1. **署名**：泰译是 มจร / มมร 的**人工**译本。插件的写入路径以 **AI 模型身份**写
   （`editor_uid` 落成模型），会把人工译本标成模型署名。建议改用人类账号或专设账号上传。
2. **版权**：D-Tipitaka README 声明作者放弃**该数据库**的版权，但这不当然覆盖
   มจร / มมร **译文本身**的著作权。公开上传前请确认授权。

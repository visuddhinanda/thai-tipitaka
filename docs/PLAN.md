# 泰文三藏 → WikiPali 逐句对齐上传方案

> 状态：**阶段 0 已完成**（第 1 册 thai_mcu）。产物 `data/mcu/vol01/items.jsonl`（458 items）+ `items-report.json`。
> 下一步：阶段 1（泰→IAST 转写 + 单调对齐，建 `siam_item ↔ 213:para` 对照表）。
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
- 剥页眉页脚、居中小标题。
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

### 阶段 1 · 建对照表（无 LLM，一次性）
- 泰→IAST 转写器 + 单调锚定 → `siam_item ↔ book:para`，带置信度。
- 先只做 1 册（365 个 item ↔ book 213），人工核 20 条。

### 阶段 2 · 逐句对齐（LLM）
- 每次一段：`wikipali get <book:para>` 取 N 个巴利句 + 该段泰译 → 切成 N 段 → 配对。
- **硬校验**：切分结果拼接后必须等于原泰译（允许仅空白差异），不满足则重试或标记降级。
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

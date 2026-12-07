# DEBUG_LOG（第一轮）

系统"今天"= 2026-09-01。口径以 KB-001 为准。评测命令：

```bash
python3 eval/run_eval.py --base-url http://localhost:8000 --questions eval/public_questions.jsonl
```

**初始得分：7.00 / 22.00（31.8%）**——指标接口 2/6、检索质量 5/15、健康检查 0/1。
**修复后：22.00 / 22.00（100%）**。

问题不止一处，且互相遮挡：只修清洗不修指标，数字仍然对不上；只修缓存不修分词，
文档进得了索引也排不到前面。下面按"数据线 → 健康检查 → 检索线"的修复顺序逐条记录。
所有回归测试先于修复编写，在基线代码上的运行结果为
**17 failed, 12 passed**（commit `2cb535f`），修复后全部转绿（46 passed）。

---

## 问题 1：清洗误杀多行订单（去重口径错误）

| 项 | 记录 |
|---|---|
| 现象 | 初始评测 M01：`orders` 期望 4286、实际 4279；`valid_sales_rows` 期望 18168、实际 17839（N01）。重建日志显示"重复行剔除 429 条"，明显偏高 |
| 假设 | 猜过两个：① 脏外键剔除过多——被数据否决（`4_store_not_in_stores` 只有 10 条）；② 去重把共用订单号的多行订单误杀。评测报告给出 `valid_sales_rows` 期望 18168 后反推：429 − 100 = 329，正好是差值，确认假设② |
| 验证 | 单独调 `clean_rows` 喂两行同 `order_id` 不同 `product_id` 的数据：只留下 1 行，`removed["6_duplicate_row"] == 1`。而 KB-001 §3.6 明文规定七字段**完全一致**才算重复，同单不同商品必须保留 |
| 根因 | `starter/kbqa/cleaning.py:142-146`：判重只看 `order_id in seen`，`seen.add(order_id)`，把共用订单号的合法多行订单当重复行删掉 |
| 修复 | commit `7645bff`：判重键改为七字段元组 `(order_id, date, store_id, product_id, qty, cents, payment)` 全等 |
| 回归测试 | `tests/test_cleaning.py::test_multiline_order_kept`、`test_same_order_different_fields_not_duplicate`、`test_build_clean_db_counts`。修复前红：`AssertionError: 多行订单被误删`（见 17 failed 名单）；修复后重复行剔除从 429 降到 100，`kept_rows` 17839 → 18168，与评测期望完全一致 |

## 问题 2：指标口径违反 KB-001 §4

| 项 | 记录 |
|---|---|
| 现象 | 初始评测 M01/M02/M03/M06 全挂。M01：`refund_amount` 期望 711、实际恒为 0；`net_revenue` 少 1635；`aov` 期望 36.80、实际 36.48（分母错误）；`orders` 差 7；`qty` 差 72 |
| 假设 | 交接文档说"月底对不上是四舍五入的事"——不可信，差 711 元的退款不可能是舍入。看代码即知三个缺陷：退款被整体排除、订单数用行数、销量不减退款 |
| 验证 | 对照 KB-001 §4 逐条核对 SQL：`is_refund = 0` 过滤把退款行从净营业额里剔掉；`COUNT(*)` 把多行订单算成多单；退款金额硬编码 `0`。写 `test_metrics_match_kb001` 用已知数据（150 元销售 + 42 元退款）断言，基线返回 net=150 而不是 108 |
| 根因 | `starter/kbqa/tools.py:87-114`：`query_metrics` 的 SQL 与 KB-001 §4 冲突（退款计入净额、`COUNT(DISTINCT order_id)`、客单价分母、销量 = 销售 qty − 退款 qty） |
| 修复 | commit `0f09420`：SQL 改为 `SUM(amount_cents)` 全行求和（退款是负数自然相减）、退款金额取退款行绝对值、订单数 `COUNT(DISTINCT CASE WHEN is_refund=0 THEN order_id END)`、销量 `SUM(CASE WHEN is_refund=0 THEN qty ELSE -qty END)` |
| 回归测试 | `tests/test_metrics.py::test_metrics_match_kb001`（修复前红：`assert 150.0 == 108.0`）、`test_metrics_empty_range`、`test_metrics_store_filter_normalises_id`、`test_daily_metrics_refund_attribution`（退款按自身日期归属、空区间返回 0/`aov: null`） |

## 问题 3：`/api/health` 的 `kb_docs` 数错

| 项 | 记录 |
|---|---|
| 现象 | 初始评测 N01：`kb_docs` 期望 35、实际 36。知识库目录里 36 个文件，其中 `README.md` 没有 KB 编号，不是文档 |
| 假设 | 代码在数目录文件数而不是进索引的文档数。契约 §1 原文："实际进入索引的文档数，不是目录里的文件数" |
| 验证 | 手工数目录：36 个文件 = 35 个 `KB-xxx` + 1 个 `README.md`，与期望 35 吻合 |
| 根因 | `starter/kbqa/service.py:70`：`kb_docs = sum(1 for path in kb_dir.rglob("*") if path.is_file())` |
| 修复 | commit `eab24bc`：改为 `len(self.index.docs_meta)` |
| 回归测试 | `tests/test_health_stats.py::test_health_kb_docs_counts_indexed_documents`（用 `load_knowledge_base` 动态算期望值，换知识库也不会过期）。红证据：评测 N01 的"期望 35 / 实际 36"；该测试在检索线修复完成前也一直红（`assert 25 == 35`，被旧缓存遮挡），全链路修好后转绿——正好体现问题互相遮挡 |

## 问题 4：中文查询在 BM25 上完全失配（分词器失效）

| 项 | 记录 |
|---|---|
| 现象 | 检索挂题里，**已经进了索引**的文档（KB-014、KB-040、KB-053）也排不到 top-5，几乎每个中文问题都返回同一批文档（KB-001/003/020/021/023）。改完加载与缓存问题后仍不放心，检查分词器 |
| 假设 | 中文没有空格，若分词只按空白切，整句话会变成一个巨型 token，BM25 必然匹配不到措辞不同的问句。旁证：`starter/kbqa/retriever.py:16-17` 的注释写着"单字在**二元组**的世界里基本是噪声"、`SINGLE_CHAR_WEIGHT`、`YEAR_PENALTY` 等设计都假设存在二元组分词，但 `tokenize` 实现里根本没有二元组 |
| 验证 | 直接验证：`tokenize("外卖订单") == ["外卖订单"]`（整词一个 token）；问句"外卖订单多久内可以申请退款"与文档"外卖订单在订单送达后24小时内可以申请退款"**没有一个公共 token**。这正是"该搜到的搜不到" |
| 根因 | `starter/kbqa/tokenizer.py:20-22`：`tokenize` 退化成 `normalise(text).split()`，中文检索能力整体失效 |
| 修复 | commit `dc95099`：恢复中文二元组分词——CJK 连续段切 bigram（单字自成一词），拉丁/数字连续段保持整词；`TOKENIZER_VERSION` 升到 `tokenizer-3` 让旧缓存自动失效 |
| 回归测试 | `tests/test_tokenizer.py` 全部 7 条。修复前红：`test_chinese_bigrams`（`assert ['外卖订单'] == ['外卖','卖订','订单']` 失败）、`test_query_and_document_overlap`（"问句与文档没有一个公共词，检索必然失配"）；修复后 7 passed |

## 问题 5：`.txt` / `.html` 文档根本进不了索引

| 项 | 记录 |
|---|---|
| 现象 | 检索挂题 R03/R04/R05 的金标文档 KB-062、KB-022、KB-061 恰好是知识库里仅有的三个非 md 文件（`.txt`×2、`.html`×1）。而交接文档声称"md、txt、html 三种格式都支持，当时专门试过" |
| 假设 | 格式白名单没包含 txt/html。知识库共 36 文件 = 32 个可加载 md（35 KB 文档 − 3 个非 md）+ 3 个非 md + README；服务索引只有 25 篇，说明除格式问题外还有其他丢失（见问题 6、7） |
| 验证 | 调 `load_knowledge_base` 返回 32 篇（全是 md），`.txt`/`.html` 被跳过且无告警；手工确认这三个文件确实带着 KB 编号且内容是标准文档 |
| 根因 | `starter/kbqa/loader.py:13`：`SUPPORTED_SUFFIXES = {".md", ".markdown"}`，`load_knowledge_base` 里按后缀直接 `continue` |
| 修复 | commit `5a5c609` / `fb7069f`：白名单加入 `.txt`、`.html`、`.htm`。解码（UTF-8→GB18030 回退，KB-062 是 GBK 导出）与 HTML 可见文本提取（`_VisibleText`）原实现就是好的，只是被后缀过滤挡在门外 |
| 回归测试 | `tests/test_loader_index.py::test_txt_and_html_documents_loaded`（修复前红：ids 缺 KB-901/KB-902）、`test_html_visible_text_extracted`。修复后重建，索引从 25 篇涨到 35 篇 |

## 问题 6：索引缓存不感知知识库变化，`rebuild` 名不副实

| 项 | 记录 |
|---|---|
| 现象 | 第一次跑 `python -m kbqa.rebuild` 输出"索引完成：**25 篇文档**"，但直接调 `build_index` 却得到 **32 篇**；且 HANDOVER 自述"`.cache/index.json` 我提交进仓库了，clone 下来不用等建索引"。契约 §5 要求"索引必须能感知知识库变化" |
| 假设 | 一开始我怀疑自己的重建流程有误（以为重建是全新生成的，那 25 从哪来？），反复对照后确认：`rebuild` 命中了作业包自带的旧缓存。交接文档这句自述反而坐实了机制 |
| 验证 | ① `content_key()` 只哈希 `INDEX_VERSION|CHUNKER_VERSION|TOKENIZER_VERSION` 三个版本号，不含任何知识库内容；② `rebuild.py` 调 `load_index(...)` 没传 `rebuild=True`；③ 实验：新建临时知识库 → `load_index` → 向目录**新增**一个 KB 文档 → 再 `load_index`，返回的还是旧索引，新文档不在里面 |
| 根因 | `starter/kbqa/index.py:23-27`（缓存键不含内容）+ `starter/kbqa/rebuild.py:22`（显式重建命令不强制重建）。两者叠加：换任何知识库，前人留下的旧缓存永远命中 |
| 修复 | commit `a362587`：① `content_key` 把知识库全部文件的（相对路径 + 内容 SHA256）纳入哈希；② `rebuild.py` 传 `rebuild=True`；③ `.gitignore` 排除 `.cache/`，缓存不再进仓库 |
| 回归测试 | `tests/test_loader_index.py::test_content_key_changes_with_kb_content`（修复前红：改文件前后 key 相同）、`test_load_index_notices_kb_change`（修复前红："知识库新增文档后，缓存命中的旧索引仍然在用"）、`test_saved_index_payload_matches_version` |

## 问题 7：一篇文档只保留最后一个 chunk（切块被 doc_id 去重压扁）

| 项 | 记录 |
|---|---|
| 现象 | 修复前索引"25 篇文档、**25 个片段**"——每篇文档恰好一个片段。契约示例是 35 篇文档 412 个片段的量级；退款政策、过敏原对照表这类长文档不可能只有一个片段。检索挂题里 KB-040（过敏原表格）、KB-014（员工折扣）虽在索引中，答案所在的中部片段永远不可见 |
| 假设 | 有人用 `{chunk.doc_id: chunk for chunk in ...}` 这种字典推导去重 chunk 列表 |
| 验证 | `build_index` 里正是这句：字典以 `doc_id` 为键，同一文档的多个 chunk 只剩**最后一个**。写长文档（40 段）进 `build_index`，`per_doc["KB-903"] == 1`，其余 39 个片段全部丢失 |
| 根因 | `starter/kbqa/index.py:161`：`chunks = list({chunk.doc_id: chunk for chunk in chunk_documents(documents)}.values())` |
| 修复 | commit `a362587`：改为 `chunks = chunk_documents(documents)`，全部片段保留 |
| 回归测试 | `tests/test_loader_index.py::test_build_index_keeps_every_chunk`（修复前红："索引必须保留一篇文档的全部片段"）、`tests/test_health_stats.py::test_health_reports_index_numbers`（修复前红：`assert 25 > 36`；修复后 186 > 35 成立） |

---

## 修复前后对照

| 指标 | 修复前 | 修复后 |
|---|---|---|
| 评测总分 | 7.00 / 22.00（31.8%） | **22.00 / 22.00（100%）** |
| 指标接口 | 2 / 6 | 6 / 6 |
| 检索质量 | 5 / 15 | 15 / 15 |
| 健康检查 | 0 / 1 | 1 / 1 |
| 索引 | 25 篇 / 25 片段（旧缓存） | 35 篇 / 186 片段 |
| 清洗保留行 | 17839（重复剔除 429） | 18168（重复剔除 100） |
| 测试 | 29 passed（检索被 mock，全是冒烟） | 46 passed（含 17 条针对性回归） |

## 顺手修的测试基建

原有 `tests/conftest.py` 把 `Retriever.search` 整个 mock 成固定返回——"测试全绿"与真实检索质量完全脱钩，是这些缺陷长期不被发现的原因。本轮新增的回归测试全部走真实实现（清洗函数、真实切块、真实索引、真库构造），不依赖也不修改 `eval/`、`data/`、`knowledge_base/`。

## 环境备注（与本任务代码无关）

- 作业包 Makefile 是 Unix 风格（`.venv/bin/python`），Windows 下我用 `python -m venv` + `python -m kbqa.rebuild` / `python -m uvicorn` 等价命令跑通，README 已写明两套命令。
- 本机 Python 是 3.14（非 README 建议的 3.12），依赖与代码在 3.14 下无兼容问题。
- 本机（VSCode 插件沙箱）曾把 `var/clean.db` 锁住导致 rebuild 删文件失败，用 `VAR_DIR` 环境变量指向新目录绕开；干净环境按 README 步骤不会遇到。

## AI 用法

工具：CodeBuddy（GLM）。用途：预读代码列疑点、写回归测试、改代码、跑评测与环境命令、整理本日志。

AI 给过错误或走弯路的诊断，以及我是怎么发现的：

1. **缓存之谜绕了一圈**。AI 起初看到"第一次 rebuild 新写了缓存文件，但内容是 25 篇而直接调 `build_index` 是 32 篇"，一度怀疑自己的重建流程自相矛盾，在"到底有没有预置缓存"上反复。最后靠两条硬证据定案：`rebuild` 命中缓存就不会重写文件（能查到内容与 mtime 的矛盾说明缓存来自作业包自带文件），以及"新增文档后 `load_index` 仍返回旧索引"的最小实验。教训：先做最小实验，别跟现象对峙。
2. **AI 写的回归测试自己错了两次**：`load_knowledge_base` 返回 `(documents, warnings)` 二元组，AI 两次直接 `len()` 得到 2，导致 `test_health`、`test_loader_index` 误报失败，看起来像"修复没生效"。我用一个脱离 pytest 的最小复现脚本对照后确认是测试自身的 bug，不是产品代码回归。
3. **AI 初判"429 行重复剔除偏高"时给不出正确值**，只能靠评测报告的 `valid_sales_rows: 18168` 反推出真实重复行应为 100 行、误杀 329 行。AI 的直觉只能当线索，数字必须由评测或手工核对兜底。

总体：AI 负责"提出候选与写初稿"，每一条根因都由**可复现实验或评测报告**确认后才动手修；修复顺序由我根据"数据线 → 健康检查 → 检索线"拍板。

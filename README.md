# Moneki 连锁餐饮经营问答服务（实习实操作业）

一个给运营用的问答服务：一条线查销售数据库（`data/pos.db`，按 KB-001 口径清洗），
一条线检索公司知识库（`knowledge_base/`，支持 md / txt / html）。
本次作业范围是四个接口：`/api/health`、`/api/metrics/summary`、
`/api/metrics/daily`、`/api/retrieve`，契约见 `docs/API_CONTRACT.md`。

- 系统的"今天"固定为 **2026-09-01**。
- 不需要大模型、不需要任何 Key（不配 `LLM_*` 环境变量即可，走本地模板）。
- 数据清洗口径以知识库 `KB-001` 为准。

**结果：公开题库 22.00 / 22.00（100%）。** 初始为 7.00 / 22.00（31.8%），
7 个缺陷的定位与修复过程见根目录 `DEBUG_LOG.md`。

## 环境

- Python 3.12+（本机用 3.12 建议路径，实测 3.14 也可跑）
- 依赖：`fastapi`、`uvicorn`、`httpx`、`pytest`（见 `starter/requirements.txt`）

## 跑起来（Linux / macOS）

```bash
cd starter
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt   # 有 uv 的可用 make setup
make rebuild                                 # ★ 重建命令：清洗表 + 检索索引
make run                                     # 服务起在 http://localhost:8000
```

## 跑起来（Windows，无 make）

```powershell
cd starter
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m kbqa.rebuild        # ★ 重建命令
.venv\Scripts\python -m uvicorn kbqa.server:app --host 127.0.0.1 --port 8000
```

## 重建命令（评测方替换数据后必须执行）

```bash
cd starter && make rebuild          # 等价于 python -m kbqa.rebuild
```

它从 `../data` 与 `../knowledge_base` 重新生成两样产物：

- `var/clean.db`：按 KB-001 §2-§3 清洗后的销售明细表；
- `.cache/index.json`：检索索引（缓存键含知识库全部文件的内容哈希，
  知识库一变即自动失效，不需要手动清缓存）。

数据或知识库放在别的位置时：

```bash
make rebuild DATA_DIR=/path/to/data KB_DIR=/path/to/knowledge_base
```

## 测试

```bash
cd starter && make test             # Windows: .venv\Scripts\python -m pytest tests -q
```

46 条测试全绿，含针对本轮 7 个缺陷的 17 条回归测试（清洗口径、指标口径、
分词、txt/html 加载、缓存失效、chunk 保留、health 统计）。

## 评测

```bash
python3 eval/run_eval.py --base-url http://localhost:8000 --questions eval/public_questions.jsonl
```

输出 `report.md` / `report.json`。

## 接口速览

| 接口 | 说明 |
|---|---|
| `GET /api/health` | `kb_docs`（实际进索引的文档数）、`kb_chunks`、`valid_sales_rows`（按 KB-001 清洗后的明细行数） |
| `GET /api/metrics/summary?start=&end=` | 净营业额、退款金额、有效订单数、客单价、销量；区间空数据时数值为 0、`aov` 为 `null`；可加 `store_id` / `product_id` |
| `GET /api/metrics/daily?start=&end=` | 区间内每天都有记录，无营业额的日期也出现 |
| `POST /api/retrieve` | `{"query": "...", "top_k": 5}`，纯 BM25 检索（中文二元组分词），恰好 `top_k` 条按分排序 |

另有 `/api/chat`、`/api/data_quality`、`/api/trace/{id}` 等接口不在本次评测范围。

## 目录

| 目录 | 内容 |
|---|---|
| `data/` | POS 导出的 SQLite 与 CSV（不允许修改） |
| `knowledge_base/` | 公司文档，md/txt/html，有过期版本与矛盾说法（不允许修改） |
| `docs/` | API 契约（不允许修改） |
| `eval/` | 公开题库与评测脚本（不允许修改） |
| `starter/` | 服务本体（本轮修改全部在这里） |
| `DEBUG_LOG.md` | 7 个缺陷的现象→假设→验证→根因→修复→回归测试 |

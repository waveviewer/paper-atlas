# PaperAtlas

面向 AI 顶会（ICLR、ICCV 等）的论文数据采集、清洗、入库与交互式浏览工具。

> **直接使用**：仓库内已包含生成好的 Web 应用，无需任何安装，克隆后用浏览器打开即可：
> - ICLR 2026：[webapp/iclr2026/keyword_analysis.html](webapp/iclr2026/keyword_analysis.html)
> - ICCV 2025：[webapp/ICCV2025/keyword_analysis.html](webapp/ICCV2025/keyword_analysis.html)

项目通过多阶段流水线，将原始论文列表转化为带有中文摘要翻译、GitHub 仓库标注、主题分类的结构化数据集，并最终生成可在浏览器中直接打开的静态 Web 应用。

---

## 目录结构

```
.
├── src/                    # 核心处理模块（流水线各阶段）
├── apiconfig/              # SJTU LLM API 封装（翻译 Agent）
├── data/                   # 最终入库数据集（papers.json + stats.json）
│   ├── ICCV2025/
│   └── ICLR2026/
├── tmp/                    # 各阶段中间产物与缓存文件
│   ├── ICCV2025/
│   └── iclr2026/
├── webapp/                 # 生成的静态 Web 应用
│   ├── ICCV2025/
│   └── iclr2026/
└── tests/                  # 单元测试与集成测试
```

---

## 数据流水线

### ICCV 2025 流水线（本地 HTML 导入）

```
本地 HTML 文件
    │
    ▼
ingest_map_iccv.py          →  tmp/ICCV2025/01_basic.json
    │  在线抓取 CVF 摘要、关键词、PDF 链接
    ▼
enrich_basic.py             →  tmp/ICCV2025/02_basic_enriched.json
    │  去重 · 归一化关键词 · LLM 补全缺失关键词
    ▼
enrich_translate.py         →  tmp/ICCV2025/03_translated.json
    │  英文摘要 → 中文翻译（LLM 或 Google Translate）
    ▼
enrich_github_search.py     →  tmp/ICCV2025/04_github_candidates.json
    │  按标题搜索 GitHub，发现候选仓库
    ▼
enrich_github_label.py      →  tmp/ICCV2025/05_github_labeled.json
    │  检查仓库根目录，标注类型（full_code / readme-only 等）
    ▼
persist_dataset.py          →  data/ICCV2025/papers.json  +  stats.json
    │  最终去重 · 校验 · 写入数据集
    ▼
build_webapp.py             →  webapp/ICCV2025/keyword_analysis.html
       生成主题分类交互式 Web 应用
```

### ICLR 2026 流水线（OpenReview API 直接抓取）

```
OpenReview API（oral + poster）
    │
    ▼
fetch_iclr2026_openreview.py  →  tmp/iclr2026/all_accepted_papers.json
    │  拉取所有入选论文 · GitHub 搜索 · Google Translate 翻译
    │  （含断点续传，每 checkpoint 保存进度）
    ▼
persist_dataset.py            →  data/ICLR2026/papers.json  +  stats.json
    ▼
build_webapp.py               →  webapp/iclr2026/keyword_analysis.html
```

---

## 数据 Schema

每条论文记录的统一字段（`src/schema.py` 定义）：

| 字段 | 类型 | 说明 |
|------|------|------|
| `conference` | `str` | 会议名称，如 `"ICCV2025"` |
| `year` | `int` | 年份 |
| `source` | `str` | 数据来源，如 `"cvf"` / `"openreview"` |
| `source_specific` | `dict` | 来源特有字段（note_id、venue 等） |
| `category` | `str` | 录用类型（oral / poster 等） |
| `title` | `str` | 论文标题 |
| `authors` | `list[str]` | 作者列表 |
| `keywords` | `list[str]` | 关键词 |
| `abstract_en` | `str` | 英文摘要 |
| `abstract_zh` | `str` | 中文摘要（翻译后填充） |
| `github_repo_candidates` | `list[dict]` | GitHub 候选仓库列表 |
| `repo_found_by_title_search` | `bool` | 是否通过标题搜索找到仓库 |
| `full_code` | `bool` | 仓库包含完整源码 |
| `only_readme` | `bool` | 仓库仅含 README |
| `only_project` | `bool` | 仓库为项目主页型 |
| `only_checkpoint` | `bool` | 仓库仅含模型权重 |
| `bibtex` | `str` | BibTeX 引用字符串 |

---

## 模块说明

### `src/schema.py` — 数据 Schema 与归一化

定义统一字段规范，提供 `normalize_record()` 与 `validate_record()` 工具函数，供所有阶段引用。

### `src/ingest_map_iccv.py` — ICCV 数据导入

从本地保存的 ICCV 接受列表 HTML 解析论文基本信息，在线抓取 CVF 摘要、关键词、作者、BibTeX。

```bash
python -m src.ingest_map_iccv \
    --input-html "ICCV 2025 Open Access Repository.html" \
    --output-json tmp/ICCV2025/01_basic.json \
    --cache-json  tmp/ICCV2025/ingest_map_iccv_cache.json \
    --http-interval 1.0 \
    --checkpoint-every 50
```

| 参数 | 说明 |
|------|------|
| `--input-html` | 本地 HTML 文件路径 |
| `--enable-online` / `--disable-online` | 是否在线抓取摘要 |
| `--enable-openalex` / `--enable-semantic-scholar` | 启用备用摘要来源 |
| `--http-timeout` / `--http-retries` / `--http-interval` | HTTP 行为配置 |
| `--max-papers N` | 调试用：只处理前 N 篇 |
| `--refresh-cvf-index` | 强制重建 CVF 标题索引 |

### `src/fetch_iclr2026_openreview.py` — ICLR 数据抓取

直接从 OpenReview API 拉取所有 oral + poster 论文，一次性完成 GitHub 搜索与摘要翻译。

```bash
python -m src.fetch_iclr2026_openreview \
    --output-dir tmp/iclr2026 \
    --topk-repo 3
```

| 参数 | 说明 |
|------|------|
| `--output-dir` | 输出目录（默认带时间戳） |
| `--max-papers N` | 调试模式：只处理前 N 篇 |
| `--no-translate` | 跳过翻译步骤 |
| `--skip-github` | 跳过 GitHub 搜索 |
| `--topk-repo` | 每篇保留 top-k 候选仓库（默认 3） |

### `src/enrich_basic.py` — 基础清洗与关键词补全

去重、归一化关键词，通过 DeepSeek-chat LLM 补全缺失关键词（可关闭）。

```bash
python -m src.enrich_basic \
    --input-json  tmp/ICCV2025/01_basic.json \
    --output-json tmp/ICCV2025/02_basic_enriched.json \
    --cache-json  tmp/ICCV2025/keyword_extract_cache.json \
    --agent-base-url "$SJTU_MODEL_API_BASE_URL" \
    --agent-api-key "$SJTU_LLM_API_KEY" \
    --agent-model   deepseek-chat \
    --checkpoint-every 20
```

| 参数 | 说明 |
|------|------|
| `--disable-llm-keywords` | 不调用 LLM，仅从标题生成关键词 |
| `--force-regenerate-keywords` | 即使有缓存也重新生成 |
| `--require-all-keywords` | LLM 无输出时使用标题词兜底 |

### `src/enrich_translate.py` — 摘要翻译（英 → 中）

支持 SJTU LLM Agent 或 Google Translate 两种后端，带分批处理与缓存。

```bash
python -m src.enrich_translate \
    --input-json  tmp/ICCV2025/02_basic_enriched.json \
    --output-json tmp/ICCV2025/03_translated.json \
    --cache-json  tmp/ICCV2025/translate_cache.json \
    --translator-backend agent \
    --agent-base-url "$SJTU_MODEL_API_BASE_URL" \
    --agent-model   deepseek-chat \
    --batch-size 20 \
    --interval 0.4
```

| 参数 | 说明 |
|------|------|
| `--translator-backend` | `agent`（SJTU LLM）或 `google` |
| `--batch-size` | 每批翻译数量（默认 20） |
| `--max-new N` | 本次最多新增 N 条翻译 |

### `src/enrich_github_search.py` — GitHub 仓库搜索

按论文标题查询 GitHub API，返回 top-k 候选仓库（按 star 数排序）。

```bash
python -m src.enrich_github_search \
    --input-json  tmp/ICCV2025/03_translated.json \
    --output-json tmp/ICCV2025/04_github_candidates.json \
    --cache-json  tmp/ICCV2025/github_title_cache.json \
    --token "$GITHUB_TOKEN" \
    --topk 3 \
    --interval 2.0
```

| 参数 | 说明 |
|------|------|
| `--token` | GitHub Personal Access Token（也可通过 `GITHUB_TOKEN` 环境变量） |
| `--topk` | 返回前 k 个候选仓库（默认 3） |
| `--overwrite-existing` | 已有缓存时仍重新搜索 |

### `src/enrich_github_label.py` — GitHub 仓库类型标注

通过 GitHub Contents API 检查仓库根目录，推断仓库类型。

```bash
python -m src.enrich_github_label \
    --input-json  tmp/ICCV2025/04_github_candidates.json \
    --output-json tmp/ICCV2025/05_github_labeled.json \
    --cache-json  tmp/ICCV2025/github_repo_label_cache.json \
    --token "$GITHUB_TOKEN" \
    --top-repos 1 \
    --interval 1.0
```

标注结果（四个互斥布尔字段）：

| 字段 | 含义 |
|------|------|
| `full_code` | 含有源码文件（`.py` / `.cpp` / `.ipynb` 等） |
| `only_project` | 仅有项目主页型文件（`index.html` 等） |
| `only_readme` | 仅有 README |
| `only_checkpoint` | 仅有模型权重文件 |

### `src/persist_dataset.py` — 数据入库

最终归一化、校验、去重，写入 `data/<conference>/` 并输出统计信息。

```bash
python -m src.persist_dataset \
    --input-json  tmp/ICCV2025/05_github_labeled.json \
    --output-dir  data/ICCV2025 \
    --strict
```

| 参数 | 说明 |
|------|------|
| `--strict` | 存在 schema 错误时直接退出 |
| `--drop-invalid` | 排除校验失败的记录 |
| `--max-errors N` | 最多显示 N 条错误（默认 200） |

### `src/build_webapp.py` — 生成 Web 应用

从入库数据集生成可离线使用的交互式 HTML 应用。

```bash
python -m src.build_webapp \
    --input-json  data/ICLR2026/papers.json \
    --output-dir  webapp/iclr2026 \
    --conference-name "ICLR 2026"
```

生成产物：

| 文件 | 说明 |
|------|------|
| `keyword_analysis.html` | 主页面，可直接在浏览器打开 |
| `keyword_app_data.js` | 嵌入论文数据的 JS 文件 |
| `keyword_app_data.json` | 论文数据 JSON |
| `keyword_stats.json` | 主题 / 关键词统计 |

### `src/validate_schema.py` — Schema 校验工具

独立校验任意 `papers.json` 的字段完整性与类型正确性。

```bash
python -m src.validate_schema \
    --input-json data/ICLR2026/papers.json \
    --max-errors 50
```

### `src/topic_analysis.py` — 主题分析库

基于关键词规则对论文进行领域（Domain）与子方向（Topic）分类，供 `build_webapp.py` 调用。无独立 CLI。

---

## 翻译后端配置

翻译步骤（`enrich_translate.py`）和关键词补全步骤（`enrich_basic.py`）支持两种后端，通过 `--translator-backend` 参数切换。

### 方案一：任意 OpenAI 兼容 API（推荐，质量更高）

`apiconfig/translate_agent.py` 封装了一个兼容 OpenAI Chat Completions 协议的翻译 Agent，可接入任何支持该接口的服务，包括但不限于：

- [DeepSeek API](https://platform.deepseek.com/)（`https://api.deepseek.com/v1`）
- [OpenAI API](https://platform.openai.com/)
- [阿里云百炼 / 通义千问](https://bailian.console.aliyun.com/)
- 任何自部署的 OpenAI 兼容推理服务

```bash
# 必填：API Key
export LLM_API_KEY="sk-..."
# 必填：API Base URL（替换为你的服务地址）
export LLM_API_BASE_URL="https://api.deepseek.com/v1"
# 可选：模型名称（默认 deepseek-chat）
export LLM_MODEL_NAME="deepseek-chat"
```

然后在调用时传入对应参数：

```bash
python -m src.enrich_translate \
    --translator-backend agent \
    --agent-base-url "$LLM_API_BASE_URL" \
    --agent-api-key  "$LLM_API_KEY" \
    --agent-model    "$LLM_MODEL_NAME" \
    ...
```

**`TranslateAgent` 错误处理策略：**

- **可重试**：429 / 500 / 502 / 503 / 504 及网络传输错误
- **致命错误**：400 / 401 / 403 / 404（立即终止，避免无效重试）
- JSON 批处理模式每成功一条即持久化，中断后可继续

### 方案二：Google Translate（免费，无需 API Key）

适合快速验证或无 LLM 账号的场景，翻译质量略低于大模型。

```bash
pip install deep-translator

python -m src.enrich_translate \
    --translator-backend google \
    ...
```

> **注意**：Google Translate 免费接口有请求频率限制，建议配合 `--interval 1.0` 控制速率。

---

## 依赖安装

```bash
pip install requests deep-translator
```

运行测试（需设置 `SJTU_LLM_API_KEY` 才会执行在线测试）：

```bash
python -m pytest tests/
```

---

## 快速上手示例（ICLR 2026）

```bash
# 1. 从 OpenReview 抓取论文（含 GitHub 搜索 + 翻译）
python -m src.fetch_iclr2026_openreview \
    --output-dir tmp/iclr2026

# 2. 入库
python -m src.persist_dataset \
    --input-json tmp/iclr2026/all_accepted_papers.json \
    --output-dir data/ICLR2026

# 3. 生成 Web 应用
python -m src.build_webapp \
    --input-json data/ICLR2026/papers.json \
    --output-dir webapp/iclr2026 \
    --conference-name "ICLR 2026"

# 4. 在浏览器中打开
open webapp/iclr2026/keyword_analysis.html
```

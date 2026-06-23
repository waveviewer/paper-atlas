# PaperAtlas

面向 AI 顶会（CVPR、ICLR、ICCV 等）的论文数据采集、清洗、入库与交互式浏览工具。

> **直接使用**：仓库内已包含生成好的 Web 应用，无需任何安装，克隆后用浏览器打开即可：
> - CVPR 2026：[webapp/CVPR2026/keyword_analysis.html](webapp/CVPR2026/keyword_analysis.html)
> - ICLR 2026：[webapp/ICLR2026/keyword_analysis.html](webapp/ICLR2026/keyword_analysis.html)
> - ICCV 2025：[webapp/ICCV2025/keyword_analysis.html](webapp/ICCV2025/keyword_analysis.html)

项目通过多阶段流水线，将原始论文列表转化为带有中文摘要翻译、GitHub 仓库标注、分层领域分类（taxonomy）的结构化数据集，并最终生成可在浏览器中直接打开的静态 Web 应用。

---

## 目录结构

```
.
├── src/                    # 核心处理模块（流水线各阶段）
│   ├── utils.py            # 公共工具（IO、日志、文本处理）
│   ├── schema.py           # 统一数据 Schema 与归一化
│   ├── ingest_map_iccv.py  # Stage 1: 解析 HTML / 在线抓取
│   ├── enrich_basic.py     # Stage 2: 清洗、去重、LLM 关键词
│   ├── enrich_translate.py # Stage 3: 翻译
│   ├── enrich_github_search.py # Stage 4: GitHub 搜索
│   ├── enrich_github_label.py  # Stage 5: 仓库类型标注
│   ├── enrich_taxonomy.py  # LLM 分层领域分类
│   ├── persist_dataset.py  # Stage 6: 数据入库
│   ├── build_webapp.py     # Stage 7: 生成 Web 应用
│   ├── topic_analysis.py   # 主题统计聚合
│   └── webapp_template.py  # HTML 模板
├── apiconfig/              # SJTU LLM API 封装（翻译 Agent）
├── proceedings_html/       # 原始网页存档（数据来源，保证可复现）
│   ├── CVPR2026/
│   ├── ICCV2025/
│   ├── NeurIPS2025/
│   └── AAAI2026/
├── data/                   # 最终入库数据集（papers.json + stats.json）
│   ├── CVPR2026/
│   ├── ICCV2025/
│   └── ICLR2026/
├── tmp/                    # 各阶段中间产物与缓存（gitignore）
├── webapp/                 # 生成的静态 Web 应用
│   ├── CVPR2026/
│   ├── ICCV2025/
│   ├── ICLR2026/
│   └── taxonomy/
├── tests/                  # 单元测试
├── run_pipeline.sh         # 统一流水线入口
└── ReadMe.md
```

---

## 统一流水线

所有会议共用一个入口脚本 `run_pipeline.sh`：

```bash
# 完整 7 阶段 pipeline
./run_pipeline.sh CVPR2026

# 从 Stage 3 开始（续跑翻译）
./run_pipeline.sh CVPR2026 --from-stage 3

# 只跑 Stage 7（重建 webapp）
./run_pipeline.sh CVPR2026 --only-stage 7

# 快捷：重建 webapp
./run_pipeline.sh CVPR2026 --rebuild-webapp

# Taxonomy 分类（全量）
./run_pipeline.sh CVPR2026 --taxonomy

# Taxonomy 分类（50 条验证）
./run_pipeline.sh CVPR2026 --taxonomy-test50

# 指定输入 HTML
./run_pipeline.sh CVPR2026 --input-html proceedings_html/CVPR2026/xxx.html
```

### 环境要求

```bash
# conda 环境
conda activate paperatlas

# 环境变量
export SJTU_LLM_API_KEY="..."      # Stage 2/3/taxonomy 需要
export GITHUB_TOKEN="ghp_..."      # Stage 4/5 需要
```

---

## 数据流水线（7 阶段）

```
原始 HTML / OpenReview API
    │
    ▼ Stage 1
ingest_map_iccv.py          →  tmp/<VENUE>/01_basic.json
    │  在线抓取摘要、关键词、PDF 链接
    ▼ Stage 2
enrich_basic.py             →  tmp/<VENUE>/02_basic_enriched.json
    │  去重 · 归一化 · LLM 补全关键词
    ▼ Stage 3
enrich_translate.py         →  tmp/<VENUE>/03_translated.json
    │  英文摘要 → 中文翻译
    ▼ Stage 4
enrich_github_search.py     →  tmp/<VENUE>/04_github_candidates.json
    │  按标题搜索 GitHub
    ▼ Stage 5
enrich_github_label.py      →  tmp/<VENUE>/05_github_labeled.json
    │  检查仓库类型
    ▼ Stage 6
persist_dataset.py          →  data/<VENUE>/papers.json + stats.json
    │  去重 · 校验 · 入库
    ▼ Stage 7
build_webapp.py             →  webapp/<VENUE>/keyword_analysis.html
       生成交互式 Web 应用
```

---

## Taxonomy 分类系统

基于 `data/taxonomy.json` 的 4 层管理式分类树（L1 > L2 > L3 域 > L4 关键词），通过 LLM 将每篇论文分配到最精确的 L3 域并选取规范关键词。

```bash
# 50 条验证
./run_pipeline.sh CVPR2026 --taxonomy-test50

# 全量分类（耗时较长，10 req/min 限制）
./run_pipeline.sh CVPR2026 --taxonomy
```

---

## 数据 Schema

每条论文记录的统一字段（`src/schema.py` 定义）：

| 字段 | 类型 | 说明 |
|------|------|------|
| `conference` | `str` | 会议名称 |
| `year` | `int` | 年份 |
| `source` | `str` | 数据来源 (`cvf` / `openreview`) |
| `title` | `str` | 标题 |
| `authors` | `list[str]` | 作者 |
| `keywords` | `list[str]` | 关键词 |
| `abstract_en` | `str` | 英文摘要 |
| `abstract_zh` | `str` | 中文翻译 |
| `taxonomy_domain` | `str` | 分类域（L3） |
| `taxonomy_path` | `list[str]` | 分类路径 [L1, L2, L3] |
| `taxonomy_keywords` | `list[str]` | 规范关键词 |
| `github_repo_candidates` | `list[str]` | GitHub 候选仓库 |
| `full_code` | `bool` | 含完整源码 |
| `only_readme` | `bool` | 仅 README |
| `repo_is_fake_open_source` | `bool` | 假开源 |

---

## 翻译后端

支持两种后端（`--translator-backend`）：

1. **SJTU LLM Agent**（推荐）：任何 OpenAI 兼容 API
2. **Google Translate**：免费、无需 key，质量略低

```bash
export SJTU_LLM_API_KEY="..."
# 或
pip install deep-translator  # Google Translate 后端
```

---

## 依赖安装

```bash
conda activate paperatlas
pip install requests deep-translator
```

---

## 快速上手

```bash
# CVPR 2026 完整流水线
./run_pipeline.sh CVPR2026

# 仅重建 Web 应用
./run_pipeline.sh CVPR2026 --rebuild-webapp

# 浏览器打开
open webapp/CVPR2026/keyword_analysis.html
```

#!/usr/bin/env python3
"""Topic/domain analysis helpers for conference paper webapp generation."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

DOMAIN_RULES = [
    {
        "name": "3DGS",
        "keywords": [
            "3dgs",
            "gaussian splatting",
            "gaussian splat",
            "3d gaussian",
            "gaussian scene",
            "gaussian avatar",
            "splatting",
        ],
    },
    {
        "name": "LLM & 语言模型",
        "keywords": [
            "large language model",
            "large language models",
            "language model",
            "language models",
            "llm",
            "llms",
            "instruction tuning",
            "prompting",
            "prompt",
            "reasoning",
            "chain-of-thought",
            "agent",
            "rag",
            "retrieval augmented",
        ],
    },
    {
        "name": "强化学习",
        "keywords": [
            "reinforcement learning",
            "policy optimization",
            "policy gradient",
            "rlhf",
            "offline rl",
            "online rl",
            "bandit",
            "multi agent reinforcement learning",
            "marl",
            "control",
        ],
    },
    {
        "name": "扩散与生成模型",
        "keywords": [
            "diffusion",
            "denoising",
            "score matching",
            "image generation",
            "video generation",
            "text to image",
            "text to video",
            "generative model",
            "generation",
            "gan",
            "vae",
        ],
    },
    {
        "name": "多模态学习",
        "keywords": [
            "vision language",
            "multimodal",
            "multi modal",
            "text image",
            "text video",
            "audio visual",
            "cross modal",
            "vlm",
        ],
    },
    {
        "name": "3D视觉与重建",
        "keywords": [
            "3d reconstruction",
            "scene reconstruction",
            "novel view",
            "neural rendering",
            "nerf",
            "multiview",
            "multi view",
            "point cloud",
            "mesh",
            "slam",
            "visual localization",
            "mapping",
        ],
    },
    {
        "name": "计算机视觉",
        "keywords": [
            "computer vision",
            "image classification",
            "segmentation",
            "object detection",
            "tracking",
            "pose estimation",
            "video understanding",
            "vision",
            "image",
            "video",
        ],
    },
    {
        "name": "表示学习",
        "keywords": [
            "representation learning",
            "self supervised",
            "contrastive",
            "embedding",
            "metric learning",
            "feature learning",
        ],
    },
    {
        "name": "图学习",
        "keywords": [
            "graph neural network",
            "graph learning",
            "gnn",
            "gcn",
            "gat",
            "graph transformer",
            "knowledge graph",
        ],
    },
    {
        "name": "持续学习与迁移",
        "keywords": [
            "continual learning",
            "lifelong learning",
            "meta learning",
            "few shot",
            "zero shot",
            "transfer learning",
            "domain adaptation",
            "in context learning",
        ],
    },
    {
        "name": "学习理论与可解释性",
        "keywords": [
            "theory",
            "theoretical",
            "generalization",
            "convergence",
            "regret",
            "sample complexity",
            "interpretability",
            "mechanistic interpretability",
            "calibration",
            "provable",
        ],
    },
    {
        "name": "隐私与可信机器学习",
        "keywords": [
            "privacy",
            "differential privacy",
            "fairness",
            "trustworthy",
            "robustness",
            "adversarial",
            "watermark",
            "security",
            "audit",
        ],
    },
    {
        "name": "优化与训练系统",
        "keywords": [
            "optimization",
            "optimizer",
            "training",
            "efficient training",
            "distributed training",
            "quantization",
            "compression",
            "inference acceleration",
            "systems",
        ],
    },
    {
        "name": "时间序列与概率建模",
        "keywords": [
            "time series",
            "temporal",
            "forecasting",
            "probabilistic",
            "bayesian",
            "hawkes",
            "gaussian process",
            "causal",
        ],
    },
    {
        "name": "医疗与科学智能",
        "keywords": [
            "medical",
            "healthcare",
            "biology",
            "protein",
            "drug discovery",
            "molecule",
            "scientific",
            "genomics",
        ],
    },
]

TOPIC_RULES = {
    "3DGS": [
        {"name": "静态场景重建", "keywords": ["scene", "reconstruction", "novel view", "multiview", "multi view"]},
        {"name": "动态场景 / 4DGS", "keywords": ["dynamic", "4d", "motion", "temporal", "video"]},
        {"name": "人体 / Avatar", "keywords": ["human", "avatar", "face", "body", "head"]},
        {"name": "编辑与生成", "keywords": ["editing", "generation", "text to 3d", "controllable", "stylization"]},
        {"name": "压缩与实时渲染", "keywords": ["compression", "efficient", "real time", "streaming", "mobile"]},
        {"name": "SLAM / 机器人", "keywords": ["slam", "localization", "mapping", "robot", "embodied"]},
    ],
    "LLM & 语言模型": [
        {"name": "推理与规划", "keywords": ["reasoning", "planning", "chain of thought", "search", "verifier"]},
        {"name": "对齐与安全", "keywords": ["alignment", "safety", "rlhf", "preference", "constitutional"]},
        {"name": "Agent 与工具调用", "keywords": ["agent", "tool use", "function calling", "workflow", "web"]},
        {
            "name": "高效推理",
            "keywords": ["decoding", "speculative", "quantization", "distillation", "efficient inference"],
        },
        {"name": "知识增强与 RAG", "keywords": ["rag", "retrieval", "knowledge", "memory", "database"]},
        {"name": "多模态 LLM", "keywords": ["multimodal", "vision language", "audio", "video", "vlm"]},
    ],
    "强化学习": [
        {"name": "离线强化学习", "keywords": ["offline rl", "dataset", "batch rl"]},
        {"name": "多智能体", "keywords": ["multi agent", "marl", "game"]},
        {"name": "策略优化", "keywords": ["policy", "actor critic", "policy gradient", "ppo"]},
        {"name": "世界模型", "keywords": ["world model", "model based", "planning", "dynamics"]},
        {"name": "LLM 对齐", "keywords": ["rlhf", "preference", "language model"]},
    ],
    "扩散与生成模型": [
        {"name": "文生图", "keywords": ["text to image", "image generation", "text guided"]},
        {"name": "视频生成", "keywords": ["video generation", "text to video", "video editing"]},
        {"name": "3D 生成", "keywords": ["3d generation", "text to 3d", "mesh", "shape"]},
        {"name": "采样与加速", "keywords": ["sampling", "distillation", "fast", "accelerated", "consistency"]},
        {"name": "编辑与控制", "keywords": ["editing", "control", "guidance", "inversion"]},
    ],
    "多模态学习": [
        {"name": "视觉语言理解", "keywords": ["vision language", "vqa", "caption", "ocr", "document"]},
        {"name": "视频多模态", "keywords": ["video", "temporal", "event", "video language"]},
        {"name": "音频多模态", "keywords": ["audio", "speech", "audio visual", "music"]},
        {"name": "检索与对齐", "keywords": ["retrieval", "alignment", "contrastive", "matching"]},
    ],
    "3D视觉与重建": [
        {"name": "NeRF / 神经渲染", "keywords": ["nerf", "neural rendering", "radiance"]},
        {"name": "场景重建", "keywords": ["scene reconstruction", "multiview", "multi view", "geometry"]},
        {"name": "SLAM 与定位", "keywords": ["slam", "localization", "mapping", "odometry"]},
        {"name": "点云 / 网格", "keywords": ["point cloud", "mesh", "surface", "point based"]},
    ],
    "计算机视觉": [
        {"name": "检测与分割", "keywords": ["detection", "segmentation", "instance", "semantic"]},
        {"name": "视频理解", "keywords": ["video", "tracking", "action", "event"]},
        {"name": "姿态与人体分析", "keywords": ["pose", "human", "skeleton", "body"]},
        {"name": "鲁棒性与泛化", "keywords": ["robustness", "ood", "generalization", "adversarial"]},
    ],
    "表示学习": [
        {"name": "自监督学习", "keywords": ["self supervised", "ssl", "masking"]},
        {"name": "对比学习", "keywords": ["contrastive", "positive pair", "negative pair"]},
        {"name": "表征压缩", "keywords": ["bottleneck", "compression", "disentanglement"]},
    ],
    "图学习": [
        {"name": "图神经网络", "keywords": ["gnn", "gcn", "gat", "graph neural"]},
        {"name": "图 Transformer", "keywords": ["graph transformer", "attention"]},
        {"name": "知识图谱", "keywords": ["knowledge graph", "relation", "reasoning"]},
    ],
    "持续学习与迁移": [
        {"name": "持续学习", "keywords": ["continual learning", "lifelong learning", "incremental"]},
        {"name": "元学习", "keywords": ["meta learning", "few shot", "rapid adaptation"]},
        {"name": "迁移与域适应", "keywords": ["transfer learning", "domain adaptation", "domain shift"]},
        {"name": "上下文学习", "keywords": ["in context learning", "prompt", "demonstration"]},
    ],
    "学习理论与可解释性": [
        {"name": "泛化理论", "keywords": ["generalization", "sample complexity", "bound"]},
        {"name": "优化与收敛分析", "keywords": ["convergence", "regret", "provable", "theorem"]},
        {"name": "机制可解释性", "keywords": ["mechanistic interpretability", "interpretability", "circuits"]},
        {"name": "校准与不确定性", "keywords": ["calibration", "uncertainty", "confidence"]},
    ],
    "隐私与可信机器学习": [
        {"name": "差分隐私", "keywords": ["differential privacy", "privacy"]},
        {"name": "鲁棒性与攻击", "keywords": ["robustness", "adversarial", "attack", "defense"]},
        {"name": "公平性与审计", "keywords": ["fairness", "bias", "audit"]},
        {"name": "水印与安全", "keywords": ["watermark", "security", "trustworthy"]},
    ],
    "优化与训练系统": [
        {"name": "优化器设计", "keywords": ["optimizer", "sgd", "adam", "learning rate"]},
        {"name": "分布式训练", "keywords": ["distributed", "parallel", "pipeline", "sharding"]},
        {"name": "模型压缩", "keywords": ["compression", "pruning", "quantization", "distillation"]},
        {"name": "推理系统", "keywords": ["serving", "inference", "latency", "throughput"]},
    ],
    "时间序列与概率建模": [
        {"name": "时序预测", "keywords": ["forecasting", "time series", "temporal"]},
        {"name": "概率推断", "keywords": ["probabilistic", "bayesian", "posterior"]},
        {"name": "因果分析", "keywords": ["causal", "intervention", "counterfactual"]},
        {"name": "点过程", "keywords": ["hawkes", "event stream", "point process"]},
    ],
    "医疗与科学智能": [
        {"name": "蛋白质与分子", "keywords": ["protein", "molecule", "drug", "compound"]},
        {"name": "医学影像", "keywords": ["medical image", "radiology", "pathology", "ct", "mri"]},
        {"name": "生物序列", "keywords": ["genomics", "dna", "rna", "sequence"]},
        {"name": "科学发现", "keywords": ["scientific", "physics", "chemistry", "simulation"]},
    ],
}

def normalize_text(value: str) -> str:
    """Normalize text for keyword matching."""
    return " ".join(str(value).lower().replace("-", " ").replace("/", " ").split())


def score_rule(text: str, keywords: list[str]) -> int:
    """Return simple rule match score."""
    return sum(1 for keyword in keywords if normalize_text(keyword) in text)


def classify_domain(text: str) -> str:
    """Classify paper into one major domain."""
    best_domain = "其他"
    best_score = 0
    for rule in DOMAIN_RULES:
        score = score_rule(text, [str(k) for k in rule.get("keywords", [])])
        if score > best_score:
            best_score = score
            best_domain = str(rule.get("name", "其他"))
    return best_domain


def classify_topics(domain: str, text: str, keywords: list[str]) -> list[str]:
    """Classify paper into domain-specific topics."""
    rules = TOPIC_RULES.get(domain, []) if isinstance(TOPIC_RULES, dict) else []
    matched = [
        str(rule.get("name", "")).strip()
        for rule in rules
        if score_rule(text, [str(k) for k in rule.get("keywords", [])]) > 0 and str(rule.get("name", "")).strip()
    ]
    if matched:
        return matched

    fallback: list[str] = []
    for keyword in keywords[:3]:
        cleaned = str(keyword).strip()
        if cleaned and cleaned not in fallback:
            fallback.append(cleaned)
    return fallback or ["未细分"]


def analyze_papers(papers: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate stats for web app rendering.

    Uses taxonomy fields (taxonomy_domain, taxonomy_keywords, taxonomy_path) when present;
    falls back to legacy domain/topics/keywords fields otherwise.
    """
    keyword_counter = Counter()
    domain_counter = Counter()
    category_counter = Counter()
    topic_counter_by_domain: dict[str, Counter[str]] = defaultdict(Counter)
    keyword_counter_by_domain: dict[str, Counter[str]] = defaultdict(Counter)
    open_source_counter_by_domain: Counter[str] = Counter()
    l1_counter: Counter[str] = Counter()
    l2_counter: Counter[str] = Counter()

    taxonomy_mode = any(p.get("taxonomy_domain") for p in papers)

    for paper in papers:
        category_counter[paper.get("category", "")] += 1

        # Domain: prefer taxonomy_domain (L3, unique per paper), fallback to legacy "domain"
        domain = paper.get("taxonomy_domain") or paper.get("domain", "")
        domain_counter[domain] += 1

        # L1/L2 hierarchy from taxonomy_path
        tax_path = paper.get("taxonomy_path", [])
        if isinstance(tax_path, list) and tax_path:
            l1_counter[tax_path[0]] += 1
            if len(tax_path) >= 2:
                l2_counter[tax_path[1]] += 1

        if paper.get("has_open_source_repo"):
            open_source_counter_by_domain[domain] += 1

        # Keywords: prefer taxonomy_keywords (managed, normalized), fallback to keywords
        kw_source = paper.get("taxonomy_keywords") or paper.get("keywords", [])
        for keyword in kw_source:
            lowered = str(keyword).lower().strip()
            if lowered:
                keyword_counter[lowered] += 1
                keyword_counter_by_domain[domain][lowered] += 1

        # Topics: use taxonomy_path levels for hierarchy drilldown, fallback to legacy topics
        topics = tax_path if (isinstance(tax_path, list) and tax_path) else paper.get("topics", [])
        for topic in topics:
            topic_str = str(topic).strip()
            if topic_str:
                topic_counter_by_domain[domain][topic_str] += 1

    domain_stats = []
    for domain, paper_count in domain_counter.most_common():
        topic_ranking = topic_counter_by_domain[domain].most_common(8)
        sample_keywords = [keyword for keyword, _ in keyword_counter_by_domain[domain].most_common(5)]
        domain_stats.append(
            {
                "name": domain,
                "paper_count": paper_count,
                "open_source_paper_count": open_source_counter_by_domain[domain],
                "topic_count": len(topic_counter_by_domain[domain]),
                "topics": [{"name": topic, "count": count} for topic, count in topic_ranking],
                "top_topics": [{"name": topic, "count": count} for topic, count in topic_ranking[:4]],
                "sample_keywords": sample_keywords,
                "description": f"这个领域共 {paper_count} 篇正式录用论文，重点 topic 包括 {', '.join(topic for topic, _ in topic_ranking[:4]) or '未细分'}。",
            }
        )

    top_keywords = [{"keyword": keyword, "count": count} for keyword, count in keyword_counter.most_common(30)]
    l1_categories = [{"name": name, "count": count} for name, count in l1_counter.most_common()]
    l2_categories = [{"name": name, "count": count} for name, count in l2_counter.most_common()]

    summary = {
        "generated_at": "",
        "total_papers": len(papers),
        "open_source_papers": sum(1 for paper in papers if paper.get("has_open_source_repo")),
        "unique_keywords": len(keyword_counter),
        "domain_count": len(domain_stats),
        "total_topics": sum(len(counter) for counter in topic_counter_by_domain.values()),
        "translated_papers": sum(1 for p in papers if str(p.get("abstract_zh", "") or "").strip()),
        "top_domain_name": domain_stats[0]["name"] if domain_stats else "无",
        "top_domain_papers": domain_stats[0]["paper_count"] if domain_stats else 0,
        "taxonomy_mode": taxonomy_mode,
        "l1_categories": l1_categories,
        "l2_categories": l2_categories,
    }
    return {
        "summary": summary,
        "domain_stats": domain_stats,
        "top_keywords": top_keywords,
        "category_distribution": dict(category_counter),
        "coverage": {
            "abstract_en": sum(1 for p in papers if str(p.get("abstract_en", "") or "").strip()),
            "abstract_zh": sum(1 for p in papers if str(p.get("abstract_zh", "") or "").strip()),
            "translated_now": 0,
            "translation_limit_per_run": 0,
            "translator_enabled": False,
        },
    }

#!/bin/bash
# Full taxonomy pipeline: classify → persist → webapp
set -o pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"
source /opt/miniconda3/etc/profile.d/conda.sh && conda activate paperatlas
source ~/.zshrc 2>/dev/null
export no_proxy="*" NO_PROXY="*"

MODE="${1:-full}"  # full | test50 | rebuild-webapp-only

if [ "$MODE" = "test50" ]; then
    echo "=== 50-paper validation mode ==="
    python -m src.enrich_taxonomy \
        --input-json data/CVPR2026/papers.json \
        --output-json tmp/CVPR2026/papers_taxonomy_50.json \
        --taxonomy-json data/taxonomy.json \
        --cache-json tmp/CVPR2026/taxonomy_cache_50.json \
        --max-items 50 \
        --interval 6.5

    echo ""
    echo "Validation complete. Review:"
    echo "  - tmp/CVPR2026/papers_taxonomy_50.json"
    echo "  - data/taxonomy.json (pending_keywords section)"
    echo ""
    echo "If satisfied, run: $0 full"
    exit 0
fi

if [ "$MODE" = "full" ]; then
    echo "=== Full 4068-paper taxonomy classification ==="
    echo "This will take ~7 hours at 10 req/min. Running in background..."

    python -m src.enrich_taxonomy \
        --input-json data/CVPR2026/papers.json \
        --output-json tmp/CVPR2026/papers_taxonomy_full.json \
        --taxonomy-json data/taxonomy.json \
        --cache-json tmp/CVPR2026/taxonomy_cache.json \
        --interval 6.5 \
        2>&1 | tee tmp/CVPR2026/taxonomy_full.log

    echo ""
    echo "=== Taxonomy classification complete ==="

    # Persist to data/CVPR2026
    echo "=== Persisting dataset ==="
    python -m src.persist_dataset \
        --input-json tmp/CVPR2026/papers_taxonomy_full.json \
        --output-dir data/CVPR2026 \
        --conference CVPR2026 --year 2026 --source cvf \
        --strict

    echo ""
    echo "=== Building webapp ==="
    python -m src.build_webapp \
        --input-json data/CVPR2026/papers.json \
        --stats-json data/CVPR2026/stats.json \
        --output-dir webapp/CVPR2026 \
        --conference-name "CVPR 2026"

    echo ""
    echo "=== DONE ==="
    echo "webapp/CVPR2026/keyword_analysis.html"
    exit 0
fi

if [ "$MODE" = "rebuild-webapp-only" ]; then
    echo "=== Rebuilding webapp from existing data/CVPR2026/papers.json ==="
    python -m src.build_webapp \
        --input-json data/CVPR2026/papers.json \
        --stats-json data/CVPR2026/stats.json \
        --output-dir webapp/CVPR2026 \
        --conference-name "CVPR 2026"
    echo "Done: webapp/CVPR2026/keyword_analysis.html"
    exit 0
fi

echo "Usage: $0 [test50|full|rebuild-webapp-only]"
exit 1

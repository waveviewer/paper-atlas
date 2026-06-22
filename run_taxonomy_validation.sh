#!/bin/bash
# Taxonomy 50-paper validation run
set -o pipefail
cd "$(dirname "$0")"
source /opt/miniconda3/etc/profile.d/conda.sh && conda activate paperatlas
source ~/.zshrc 2>/dev/null
export no_proxy="*" NO_PROXY="*"

rm -f /tmp/taxonomy_test_*.json

python -m src.enrich_taxonomy \
    --input-json data/CVPR2026/papers.json \
    --output-json tmp/CVPR2026/papers_taxonomy_50.json \
    --taxonomy-json data/taxonomy.json \
    --cache-json tmp/CVPR2026/taxonomy_cache_50.json \
    --max-items 50 \
    --interval 6.5 \
    2>&1 | tee tmp/CVPR2026/taxonomy_50_validation.log

echo ""
echo "=== Validation complete. Check results: ==="
echo "Output: tmp/CVPR2026/papers_taxonomy_50.json"
echo "Log: tmp/CVPR2026/taxonomy_50_validation.log"
echo "Pending keywords in data/taxonomy.json"

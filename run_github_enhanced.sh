#!/bin/bash
# CVPR2026 GitHub Enhanced Pipeline — Stages 4-7 with all new features
# - Abstract URL extraction + colon-title split + README verification (Stage 4)
# - Fake-open-source detection (Stage 5, --detect-fake)
set -o pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"
LOG_FILE="tmp/CVPR2026/pipeline_github_enhanced.log"
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG_FILE"; }

log "=== GitHub Enhanced Pipeline START ==="
source /opt/miniconda3/etc/profile.d/conda.sh && conda activate paperatlas
source ~/.zshrc 2>/dev/null
export no_proxy="*" NO_PROXY="*" PYTHONPATH="src:$PYTHONPATH"
GH_TOKEN="${GITHUB_TOKEN:-}"
log "GITHUB_TOKEN: $([ -n "$GH_TOKEN" ] && echo "SET (${GH_TOKEN:0:8}...)" || echo MISSING)"

# Clear stale caches (old formats incompatible with new classify_repo fields)
rm -f tmp/CVPR2026/github_title_cache.json \
      tmp/CVPR2026/github_repo_label_cache.json \
      tmp/CVPR2026/github_title_cache_readme.json

# Stage 4: GitHub search + abstract URL extraction + README verify
log ""
log "=== STAGE 4: enrich_github_search (enhanced) ==="
python -m src.enrich_github_search \
    --input-json tmp/CVPR2026/03_translated.json \
    --output-json tmp/CVPR2026/04_github_candidates.json \
    --cache-json tmp/CVPR2026/github_title_cache.json \
    --verify-readme \
    --readme-cache-json tmp/CVPR2026/github_title_cache_readme.json \
    --token "$GH_TOKEN" \
    --topk 3 \
    --interval 2.5 \
    2>&1 | tee -a "$LOG_FILE"
log "Stage 4 exit: $?"

# Stage 5: GitHub label + fake detection
log ""
log "=== STAGE 5: enrich_github_label (enhanced with detect-fake) ==="
python -m src.enrich_github_label \
    --input-json tmp/CVPR2026/04_github_candidates.json \
    --output-json tmp/CVPR2026/05_github_labeled.json \
    --cache-json tmp/CVPR2026/github_repo_label_cache.json \
    --detect-fake \
    --token "$GH_TOKEN" \
    --top-repos 1 \
    --interval 1.0 \
    2>&1 | tee -a "$LOG_FILE"
log "Stage 5 exit: $?"

# Stage 6: Persist
log ""
log "=== STAGE 6: persist_dataset ==="
python -m src.persist_dataset \
    --input-json tmp/CVPR2026/05_github_labeled.json \
    --output-dir data/CVPR2026 \
    --conference CVPR2026 --year 2026 --source cvf \
    --strict \
    2>&1 | tee -a "$LOG_FILE"
log "Stage 6 exit: $?"

# Stage 7: Webapp
log ""
log "=== STAGE 7: build_webapp ==="
python -m src.build_webapp \
    --input-json data/CVPR2026/papers.json \
    --stats-json data/CVPR2026/stats.json \
    --output-dir webapp/CVPR2026 \
    --conference-name "CVPR 2026" \
    2>&1 | tee -a "$LOG_FILE"
log "Stage 7 exit: $?"

log ""
log "=== GitHub Enhanced Pipeline FINISHED ==="
cp "$LOG_FILE" tmp/CVPR2026/pipeline_github_enhanced_completed.log
echo "DONE. webapp/CVPR2026/keyword_analysis.html"

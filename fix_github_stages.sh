#!/bin/bash
# Clear stale GitHub caches (all 4068 empty from 401 token) and re-run Stages 4-7
set -o pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"
LOG_FILE="tmp/CVPR2026/pipeline_github_fix.log"
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG_FILE"; }

log "=== GitHub Fix START ==="
source /opt/miniconda3/etc/profile.d/conda.sh && conda activate paperatlas
source ~/.zshrc 2>/dev/null
export no_proxy="*" NO_PROXY="*" PYTHONPATH="src:$PYTHONPATH"
GH_TOKEN="${GITHUB_TOKEN:-}"
log "GITHUB_TOKEN: $([ -n "$GH_TOKEN" ] && echo "SET (${GH_TOKEN:0:8}...)" || echo MISSING)"

# Clear the 401-era caches so re-search happens
rm -f tmp/CVPR2026/github_title_cache.json tmp/CVPR2026/github_repo_label_cache.json
log "Cleared stale GitHub caches"

# Stage 4: GitHub search
log ""
log "=== STAGE 4: enrich_github_search ==="
python -m src.enrich_github_search \
    --input-json tmp/CVPR2026/03_translated.json \
    --output-json tmp/CVPR2026/04_github_candidates.json \
    --cache-json tmp/CVPR2026/github_title_cache.json \
    --token "$GH_TOKEN" \
    --topk 3 \
    --interval 2.5 \
    2>&1 | tee -a "$LOG_FILE"
log "Stage 4 exit: $?"

# Stage 5: GitHub label
log ""
log "=== STAGE 5: enrich_github_label ==="
python -m src.enrich_github_label \
    --input-json tmp/CVPR2026/04_github_candidates.json \
    --output-json tmp/CVPR2026/05_github_labeled.json \
    --cache-json tmp/CVPR2026/github_repo_label_cache.json \
    --token "$GH_TOKEN" \
    --top-repos 1 \
    --interval 1.0 \
    2>&1 | tee -a "$LOG_FILE"
log "Stage 5 exit: $?"

# Stage 6: persist
log ""
log "=== STAGE 6: persist_dataset ==="
python -m src.persist_dataset \
    --input-json tmp/CVPR2026/05_github_labeled.json \
    --output-dir data/CVPR2026 \
    --conference CVPR2026 --year 2026 --source cvf \
    --strict \
    2>&1 | tee -a "$LOG_FILE"
log "Stage 6 exit: $?"

# Stage 7: webapp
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
log "=== GitHub Fix FINISHED ==="
cp "$LOG_FILE" tmp/CVPR2026/pipeline_github_fix_completed.log

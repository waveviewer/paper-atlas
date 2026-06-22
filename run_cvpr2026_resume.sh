#!/bin/bash
# CVPR 2026 Pipeline RESUME — continues from Stage 3 (translation)
# Stages 1 (abstracts) and 2 (keywords) already completed successfully.
# GitHub stages (4,5) are SKIPPED because GITHUB_TOKEN returned 401 (invalid).
# Run stage 4/5 separately after refreshing the token (see notes at bottom).

set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

LOG_FILE="tmp/CVPR2026/pipeline_resume.log"
mkdir -p tmp/CVPR2026

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG_FILE"; }

log "============================================================"
log "CVPR 2026 Pipeline RESUME START (from Stage 3)"
log "============================================================"

source /opt/miniconda3/etc/profile.d/conda.sh
conda activate paperatlas
export no_proxy="*"
export NO_PROXY="*"
export PYTHONPATH="src:$PYTHONPATH"

log "conda env: paperatlas ($(python --version 2>&1))"
log "SJTU_LLM_API_KEY: $([ -n "$SJTU_LLM_API_KEY" ] && echo SET || echo MISSING)"

# ============================================================
# STAGE 3: Translate abstracts En -> Zh  (the long one, ~3-4h)
# ============================================================
log ""
log "=== STAGE 3/7: enrich_translate ==="
python -m src.enrich_translate \
    --input-json tmp/CVPR2026/02_basic_enriched.json \
    --output-json tmp/CVPR2026/03_translated.json \
    --cache-json tmp/CVPR2026/translate_cache.json \
    --translator-backend agent \
    --agent-base-url "https://models.sjtu.edu.cn/api/v1/chat/completions" \
    --agent-model deepseek-chat \
    --batch-size 20 \
    --interval 0.3 \
    --max-new 5000 \
    --request-timeout 60 \
    --verbose \
    2>&1 | tee -a "$LOG_FILE"
STAGE3_EXIT=${PIPESTATUS[0]}
log "Stage 3 exit code: $STAGE3_EXIT"

# ============================================================
# STAGE 4 & 5: GitHub — SKIPPED (invalid token). Pass through.
# ============================================================
log ""
log "=== STAGE 4&5/7: GitHub — SKIPPED (GITHUB_TOKEN invalid / 401) ==="
cp tmp/CVPR2026/03_translated.json tmp/CVPR2026/05_github_labeled.json
log "Copied 03_translated.json -> 05_github_labeled.json (repo fields default)"

# ============================================================
# STAGE 6: Persist dataset
# ============================================================
log ""
log "=== STAGE 6/7: persist_dataset ==="
python -m src.persist_dataset \
    --input-json tmp/CVPR2026/05_github_labeled.json \
    --output-dir data/CVPR2026 \
    --conference CVPR2026 --year 2026 --source cvf \
    --strict \
    2>&1 | tee -a "$LOG_FILE"
STAGE6_EXIT=${PIPESTATUS[0]}
log "Stage 6 exit code: $STAGE6_EXIT"
if [ "$STAGE6_EXIT" -ne 0 ]; then
    log "FATAL: Stage 6 failed, aborting"
    exit 1
fi

# ============================================================
# STAGE 7: Build web app
# ============================================================
log ""
log "=== STAGE 7/7: build_webapp ==="
python -m src.build_webapp \
    --input-json data/CVPR2026/papers.json \
    --stats-json data/CVPR2026/stats.json \
    --output-dir webapp/CVPR2026 \
    --conference-name "CVPR 2026" \
    2>&1 | tee -a "$LOG_FILE"
STAGE7_EXIT=${PIPESTATUS[0]}
log "Stage 7 exit code: $STAGE7_EXIT"

log ""
log "============================================================"
log "CVPR 2026 Pipeline RESUME FINISHED"
log "Exit codes: S3=$STAGE3_EXIT S6=$STAGE6_EXIT S7=$STAGE7_EXIT"
log "Output:  data/CVPR2026/papers.json"
log "WebApp:  webapp/CVPR2026/keyword_analysis.html"
log "============================================================"
cp "$LOG_FILE" tmp/CVPR2026/pipeline_resume_completed.log
echo "RESUME DONE. Open: webapp/CVPR2026/keyword_analysis.html"

# ------------------------------------------------------------
# To add GitHub repo info later (after refreshing GITHUB_TOKEN):
#   export GITHUB_TOKEN=<new_valid_token>
#   python -m src.enrich_github_search  --input-json tmp/CVPR2026/03_translated.json \
#       --output-json tmp/CVPR2026/04_github_candidates.json \
#       --cache-json tmp/CVPR2026/github_title_cache.json --token "$GITHUB_TOKEN" --topk 3 --interval 2.0
#   python -m src.enrich_github_label   --input-json tmp/CVPR2026/04_github_candidates.json \
#       --output-json tmp/CVPR2026/05_github_labeled.json \
#       --cache-json tmp/CVPR2026/github_repo_label_cache.json --token "$GITHUB_TOKEN" --top-repos 1 --interval 1.0
#   python -m src.persist_dataset --input-json tmp/CVPR2026/05_github_labeled.json --output-dir data/CVPR2026 \
#       --conference CVPR2026 --year 2026 --source cvf --strict
#   python -m src.build_webapp --input-json data/CVPR2026/papers.json --output-dir webapp/CVPR2026 --conference-name "CVPR 2026"
# ------------------------------------------------------------

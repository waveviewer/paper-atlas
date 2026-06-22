#!/bin/bash
# CVPR 2026 Pipeline FINAL — translation (rate-limited) + GitHub + persist + webapp
# Stages 1 (abstracts) & 2 (keywords) already complete; reuse their outputs.
# Translation reuses translate_cache.json (82+ already done).
# SJTU API limit is 10 req/min -> interval 6.5s avoids 429.

set -o pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

LOG_FILE="tmp/CVPR2026/pipeline_final.log"
mkdir -p tmp/CVPR2026
log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG_FILE"; }

log "============================================================"
log "CVPR 2026 Pipeline FINAL START"
log "============================================================"

source /opt/miniconda3/etc/profile.d/conda.sh
conda activate paperatlas
source ~/.zshrc 2>/dev/null   # pick up refreshed GITHUB_TOKEN
export no_proxy="*"
export NO_PROXY="*"
export PYTHONPATH="src:$PYTHONPATH"

GH_TOKEN="${GITHUB_TOKEN:-}"
log "conda env: paperatlas ($(python --version 2>&1))"
log "SJTU_LLM_API_KEY: $([ -n "$SJTU_LLM_API_KEY" ] && echo SET || echo MISSING)"
log "GITHUB_TOKEN: $([ -n "$GH_TOKEN" ] && echo "SET (${GH_TOKEN:0:8}...)" || echo MISSING)"

# ============================================================
# STAGE 3: Translate abstracts En -> Zh  (rate-limited, ~7h for 4068)
# ============================================================
log ""
log "=== STAGE 3/7: enrich_translate (interval 6.5s, SJTU 10/min cap) ==="
python -m src.enrich_translate \
    --input-json tmp/CVPR2026/02_basic_enriched.json \
    --output-json tmp/CVPR2026/03_translated.json \
    --cache-json tmp/CVPR2026/translate_cache.json \
    --translator-backend agent \
    --agent-base-url "https://models.sjtu.edu.cn/api/v1/chat/completions" \
    --agent-model deepseek-chat \
    --batch-size 1 \
    --interval 6.5 \
    --max-new 5000 \
    --request-timeout 60 \
    --agent-max-retries 4 \
    --agent-retry-sleep 7.0 \
    --verbose \
    2>&1 | tee -a "$LOG_FILE"
STAGE3_EXIT=${PIPESTATUS[0]}
log "Stage 3 exit code: $STAGE3_EXIT"

# ============================================================
# STAGE 4: GitHub search by title (input = translated 03)
# ============================================================
log ""
log "=== STAGE 4/7: enrich_github_search ==="
if [ -n "$GH_TOKEN" ]; then
    python -m src.enrich_github_search \
        --input-json tmp/CVPR2026/03_translated.json \
        --output-json tmp/CVPR2026/04_github_candidates.json \
        --cache-json tmp/CVPR2026/github_title_cache.json \
        --token "$GH_TOKEN" \
        --topk 3 \
        --interval 2.5 \
        2>&1 | tee -a "$LOG_FILE"
    STAGE4_EXIT=${PIPESTATUS[0]}
else
    log "WARN: no GITHUB_TOKEN, passing through"
    cp tmp/CVPR2026/03_translated.json tmp/CVPR2026/04_github_candidates.json
    STAGE4_EXIT=0
fi
log "Stage 4 exit code: $STAGE4_EXIT"

# ============================================================
# STAGE 5: GitHub repo labeling
# ============================================================
log ""
log "=== STAGE 5/7: enrich_github_label ==="
if [ -n "$GH_TOKEN" ]; then
    python -m src.enrich_github_label \
        --input-json tmp/CVPR2026/04_github_candidates.json \
        --output-json tmp/CVPR2026/05_github_labeled.json \
        --cache-json tmp/CVPR2026/github_repo_label_cache.json \
        --token "$GH_TOKEN" \
        --top-repos 1 \
        --interval 1.0 \
        2>&1 | tee -a "$LOG_FILE"
    STAGE5_EXIT=${PIPESTATUS[0]}
else
    cp tmp/CVPR2026/04_github_candidates.json tmp/CVPR2026/05_github_labeled.json
    STAGE5_EXIT=0
fi
log "Stage 5 exit code: $STAGE5_EXIT"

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
log "CVPR 2026 Pipeline FINAL FINISHED"
log "Exit codes: S3=$STAGE3_EXIT S4=$STAGE4_EXIT S5=$STAGE5_EXIT S6=$STAGE6_EXIT S7=$STAGE7_EXIT"
log "Output:  data/CVPR2026/papers.json"
log "WebApp:  webapp/CVPR2026/keyword_analysis.html"
log "============================================================"
cp "$LOG_FILE" tmp/CVPR2026/pipeline_final_completed.log
echo "FINAL DONE. Open: webapp/CVPR2026/keyword_analysis.html"

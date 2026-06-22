#!/bin/bash
# CVPR 2026 Full Pipeline — runs all 7 stages sequentially
# Logs to tmp/CVPR2026/pipeline.log

set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

LOG_FILE="tmp/CVPR2026/pipeline.log"
mkdir -p tmp/CVPR2026

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG_FILE"
}

log "============================================================"
log "CVPR 2026 Pipeline START"
log "============================================================"

# Conda setup
source /opt/miniconda3/etc/profile.d/conda.sh
conda activate paperatlas
log "conda env: paperatlas (python $(python --version 2>&1))"

# Proxy bypass for CVF direct access
export no_proxy="*"
export NO_PROXY="*"

# Credentials from environment
GITHUB_TOKEN="${GITHUB_TOKEN:-}"
SJTU_LLM_API_KEY="${SJTU_LLM_API_KEY:-}"

log "GITHUB_TOKEN: $([ -n "$GITHUB_TOKEN" ] && echo 'SET' || echo 'MISSING')"
log "SJTU_LLM_API_KEY: $([ -n "$SJTU_LLM_API_KEY" ] && echo 'SET' || echo 'MISSING')"

# ============================================================
# STAGE 1: Ingest & map — parse HTML, fetch abstracts from CVF
# ============================================================
log ""
log "=== STAGE 1/7: ingest_map_iccv ==="
python -m src.ingest_map_iccv \
    --input-html "CVPR 2026 Open Access Repository.html" \
    --conference CVPR2026 --year 2026 --source cvf \
    --accepted-url "https://openaccess.thecvf.com/CVPR2026?day=all" \
    --proceedings-url "https://openaccess.thecvf.com/CVPR2026" \
    --proceedings-day-all-url "https://openaccess.thecvf.com/CVPR2026?day=all" \
    --output-json tmp/CVPR2026/01_basic.json \
    --cache-json tmp/CVPR2026/ingest_map_iccv_cache.json \
    --http-interval 0.2 \
    --checkpoint-every 50 \
    --verbose \
    --disable-openalex \
    2>&1 | tee -a "$LOG_FILE"
STAGE1_EXIT=${PIPESTATUS[0]}
log "Stage 1 exit code: $STAGE1_EXIT"
if [ "$STAGE1_EXIT" -ne 0 ]; then
    log "FATAL: Stage 1 failed, aborting pipeline"
    exit 1
fi

# ============================================================
# STAGE 2: Enrich basic — clean keywords, LLM extraction
# ============================================================
log ""
log "=== STAGE 2/7: enrich_basic ==="
python -m src.enrich_basic \
    --input-json tmp/CVPR2026/01_basic.json \
    --output-json tmp/CVPR2026/02_basic_enriched.json \
    --cache-json tmp/CVPR2026/keyword_extract_cache.json \
    --agent-base-url "https://models.sjtu.edu.cn/api/v1/chat/completions" \
    --agent-model deepseek-chat \
    --require-all-keywords \
    --max-new-keywords 5000 \
    --checkpoint-every 50 \
    --verbose \
    2>&1 | tee -a "$LOG_FILE"
STAGE2_EXIT=${PIPESTATUS[0]}
log "Stage 2 exit code: $STAGE2_EXIT"

# ============================================================
# STAGE 3: Translate abstracts En → Zh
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
    --interval 0.4 \
    --max-new 5000 \
    --verbose \
    2>&1 | tee -a "$LOG_FILE"
STAGE3_EXIT=${PIPESTATUS[0]}
log "Stage 3 exit code: $STAGE3_EXIT"

# ============================================================
# STAGE 4: GitHub search by paper title
# ============================================================
log ""
log "=== STAGE 4/7: enrich_github_search ==="
if [ -n "$GITHUB_TOKEN" ]; then
    python -m src.enrich_github_search \
        --input-json tmp/CVPR2026/03_translated.json \
        --output-json tmp/CVPR2026/04_github_candidates.json \
        --cache-json tmp/CVPR2026/github_title_cache.json \
        --token "$GITHUB_TOKEN" \
        --topk 3 \
        --interval 2.0 \
        2>&1 | tee -a "$LOG_FILE"
    STAGE4_EXIT=${PIPESTATUS[0]}
else
    log "WARN: skipping GitHub search (no GITHUB_TOKEN)"
    cp tmp/CVPR2026/03_translated.json tmp/CVPR2026/04_github_candidates.json
    STAGE4_EXIT=0
fi
log "Stage 4 exit code: $STAGE4_EXIT"

# ============================================================
# STAGE 5: GitHub repo labeling
# ============================================================
log ""
log "=== STAGE 5/7: enrich_github_label ==="
if [ -n "$GITHUB_TOKEN" ]; then
    python -m src.enrich_github_label \
        --input-json tmp/CVPR2026/04_github_candidates.json \
        --output-json tmp/CVPR2026/05_github_labeled.json \
        --cache-json tmp/CVPR2026/github_repo_label_cache.json \
        --token "$GITHUB_TOKEN" \
        --top-repos 1 \
        --interval 1.0 \
        2>&1 | tee -a "$LOG_FILE"
    STAGE5_EXIT=${PIPESTATUS[0]}
else
    log "WARN: skipping GitHub labeling (no GITHUB_TOKEN)"
    cp tmp/CVPR2026/04_github_candidates.json tmp/CVPR2026/05_github_labeled.json
    STAGE5_EXIT=0
fi
log "Stage 5 exit code: $STAGE5_EXIT"

# ============================================================
# STAGE 6: Persist dataset — validate, deduplicate, write
# ============================================================
log ""
log "=== STAGE 6/7: persist_dataset ==="
python -m src.persist_dataset \
    --input-json tmp/CVPR2026/05_github_labeled.json \
    --output-dir data/CVPR2026 \
    --strict \
    2>&1 | tee -a "$LOG_FILE"
STAGE6_EXIT=${PIPESTATUS[0]}
log "Stage 6 exit code: $STAGE6_EXIT"
if [ "$STAGE6_EXIT" -ne 0 ]; then
    log "FATAL: Stage 6 failed (strict validation), aborting"
    exit 1
fi

# ============================================================
# STAGE 7: Build web app
# ============================================================
log ""
log "=== STAGE 7/7: build_webapp ==="
python -m src.build_webapp \
    --input-json data/CVPR2026/papers.json \
    --output-dir webapp/CVPR2026 \
    --conference-name "CVPR 2026" \
    2>&1 | tee -a "$LOG_FILE"
STAGE7_EXIT=${PIPESTATUS[0]}
log "Stage 7 exit code: $STAGE7_EXIT"

# ============================================================
# SUMMARY
# ============================================================
log ""
log "============================================================"
log "CVPR 2026 Pipeline FINISHED"
log "Exit codes: S1=$STAGE1_EXIT S2=$STAGE2_EXIT S3=$STAGE3_EXIT S4=$STAGE4_EXIT S5=$STAGE5_EXIT S6=$STAGE6_EXIT S7=$STAGE7_EXIT"
log "Output: data/CVPR2026/papers.json"
log "WebApp: webapp/CVPR2026/keyword_analysis.html"
log "Log:    $LOG_FILE"
log "============================================================"

# Copy log to a prominent location for easy discovery
cp "$LOG_FILE" tmp/CVPR2026/pipeline_completed.log

echo ""
echo "Pipeline complete. Open: webapp/CVPR2026/keyword_analysis.html"

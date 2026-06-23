#!/bin/bash
# PaperAtlas Unified Pipeline Runner
# Usage:
#   ./run_pipeline.sh <VENUE> [options]
#
# Examples:
#   ./run_pipeline.sh CVPR2026
#   ./run_pipeline.sh CVPR2026 --from-stage 3
#   ./run_pipeline.sh CVPR2026 --only-stage 7
#   ./run_pipeline.sh CVPR2026 --taxonomy
#   ./run_pipeline.sh CVPR2026 --taxonomy-test50
#
# Stages:
#   1  ingest_map_iccv    (parse HTML, fetch abstracts)
#   2  enrich_basic       (clean, deduplicate, LLM keywords)
#   3  enrich_translate   (En → Zh translation)
#   4  enrich_github_search (find repo candidates)
#   5  enrich_github_label  (classify repo type)
#   6  persist_dataset    (validate, deduplicate, write final)
#   7  build_webapp       (generate static HTML app)

set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# --- Defaults ---
VENUE=""
FROM_STAGE=1
ONLY_STAGE=0
MODE="pipeline"  # pipeline | taxonomy | taxonomy-test50 | rebuild-webapp
INPUT_HTML=""
INTERVAL_LLM=6.5
INTERVAL_GITHUB=2.5

# --- Parse arguments ---
while [[ $# -gt 0 ]]; do
    case "$1" in
        --from-stage)   FROM_STAGE="$2"; shift 2 ;;
        --only-stage)   ONLY_STAGE="$2"; shift 2 ;;
        --taxonomy)     MODE="taxonomy"; shift ;;
        --taxonomy-test50) MODE="taxonomy-test50"; shift ;;
        --rebuild-webapp)  MODE="rebuild-webapp"; shift ;;
        --input-html)   INPUT_HTML="$2"; shift 2 ;;
        --interval-llm) INTERVAL_LLM="$2"; shift 2 ;;
        --interval-github) INTERVAL_GITHUB="$2"; shift 2 ;;
        --help|-h)
            sed -n '2,/^$/p' "$0" | grep '^#' | sed 's/^# \?//'
            exit 0 ;;
        *)
            if [ -z "$VENUE" ]; then
                VENUE="$1"; shift
            else
                echo "ERROR: Unknown argument: $1"; exit 1
            fi ;;
    esac
done

if [ -z "$VENUE" ]; then
    echo "ERROR: Venue required. Usage: $0 <VENUE> [options]"
    echo "  e.g.: $0 CVPR2026"
    exit 1
fi

# --- Environment setup ---
source /opt/miniconda3/etc/profile.d/conda.sh
conda activate paperatlas
[ -f ~/.zshrc ] && source ~/.zshrc 2>/dev/null
export no_proxy="*" NO_PROXY="*"

LOG_FILE="tmp/${VENUE}/pipeline.log"
mkdir -p "tmp/${VENUE}"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG_FILE"; }

# --- Credentials ---
GITHUB_TOKEN="${GITHUB_TOKEN:-}"
SJTU_LLM_API_KEY="${SJTU_LLM_API_KEY:-}"

log "============================================================"
log "PaperAtlas Pipeline: ${VENUE} (mode=${MODE})"
log "============================================================"
log "conda env: paperatlas ($(python --version 2>&1))"
log "SJTU_LLM_API_KEY: $([ -n "$SJTU_LLM_API_KEY" ] && echo SET || echo MISSING)"
log "GITHUB_TOKEN: $([ -n "$GITHUB_TOKEN" ] && echo SET || echo MISSING)"

should_run() {
    local stage=$1
    if [ "$ONLY_STAGE" -gt 0 ]; then
        [ "$stage" -eq "$ONLY_STAGE" ]
    else
        [ "$stage" -ge "$FROM_STAGE" ]
    fi
}

# ============================================================
# MODE: rebuild-webapp (quick rebuild from existing data)
# ============================================================
if [ "$MODE" = "rebuild-webapp" ]; then
    log "=== Rebuilding webapp from data/${VENUE}/papers.json ==="
    python -m src.build_webapp \
        --input-json "data/${VENUE}/papers.json" \
        --stats-json "data/${VENUE}/stats.json" \
        --output-dir "webapp/${VENUE}" \
        --conference-name "${VENUE}" \
        2>&1 | tee -a "$LOG_FILE"
    log "Done: webapp/${VENUE}/keyword_analysis.html"
    exit 0
fi

# ============================================================
# MODE: taxonomy / taxonomy-test50
# ============================================================
if [ "$MODE" = "taxonomy-test50" ]; then
    log "=== Taxonomy 50-paper validation ==="
    python -m src.enrich_taxonomy \
        --input-json "data/${VENUE}/papers.json" \
        --output-json "tmp/${VENUE}/papers_taxonomy_50.json" \
        --taxonomy-json data/taxonomy.json \
        --cache-json "tmp/${VENUE}/taxonomy_cache_50.json" \
        --max-items 50 \
        --interval "$INTERVAL_LLM" \
        2>&1 | tee -a "$LOG_FILE"
    log "Review: tmp/${VENUE}/papers_taxonomy_50.json"
    exit 0
fi

if [ "$MODE" = "taxonomy" ]; then
    log "=== Full taxonomy classification ==="
    python -m src.enrich_taxonomy \
        --input-json "data/${VENUE}/papers.json" \
        --output-json "tmp/${VENUE}/papers_taxonomy_full.json" \
        --taxonomy-json data/taxonomy.json \
        --cache-json "tmp/${VENUE}/taxonomy_cache.json" \
        --interval "$INTERVAL_LLM" \
        2>&1 | tee -a "$LOG_FILE"

    log "=== Persisting ==="
    python -m src.persist_dataset \
        --input-json "tmp/${VENUE}/papers_taxonomy_full.json" \
        --output-dir "data/${VENUE}" \
        --strict \
        2>&1 | tee -a "$LOG_FILE"

    log "=== Building webapp ==="
    python -m src.build_webapp \
        --input-json "data/${VENUE}/papers.json" \
        --stats-json "data/${VENUE}/stats.json" \
        --output-dir "webapp/${VENUE}" \
        --conference-name "${VENUE}" \
        2>&1 | tee -a "$LOG_FILE"
    log "Done: webapp/${VENUE}/keyword_analysis.html"
    exit 0
fi

# ============================================================
# MODE: pipeline (full 7-stage)
# ============================================================

# --- STAGE 1: Ingest ---
if should_run 1; then
    log ""
    log "=== STAGE 1/7: ingest_map_iccv ==="
    if [ -z "$INPUT_HTML" ]; then
        # Try to find HTML in proceedings_html/
        INPUT_HTML=$(find "proceedings_html/${VENUE}" -name "*.html" 2>/dev/null | head -1)
        if [ -z "$INPUT_HTML" ]; then
            log "ERROR: No --input-html and no HTML found in proceedings_html/${VENUE}/"
            exit 1
        fi
    fi
    python -m src.ingest_map_iccv \
        --input-html "$INPUT_HTML" \
        --conference "${VENUE}" \
        --output-json "tmp/${VENUE}/01_basic.json" \
        --cache-json "tmp/${VENUE}/ingest_map_iccv_cache.json" \
        --http-interval 0.2 \
        --checkpoint-every 50 \
        --verbose \
        --disable-openalex \
        2>&1 | tee -a "$LOG_FILE"
    S1=${PIPESTATUS[0]}
    log "Stage 1 exit: $S1"
    [ "$S1" -ne 0 ] && { log "FATAL: Stage 1 failed"; exit 1; }
fi

# --- STAGE 2: Enrich basic ---
if should_run 2; then
    log ""
    log "=== STAGE 2/7: enrich_basic ==="
    python -m src.enrich_basic \
        --input-json "tmp/${VENUE}/01_basic.json" \
        --output-json "tmp/${VENUE}/02_basic_enriched.json" \
        --cache-json "tmp/${VENUE}/keyword_extract_cache.json" \
        --require-all-keywords \
        --max-new-keywords 5000 \
        --checkpoint-every 50 \
        --verbose \
        2>&1 | tee -a "$LOG_FILE"
    log "Stage 2 exit: ${PIPESTATUS[0]}"
fi

# --- STAGE 3: Translate ---
if should_run 3; then
    log ""
    log "=== STAGE 3/7: enrich_translate ==="
    python -m src.enrich_translate \
        --input-json "tmp/${VENUE}/02_basic_enriched.json" \
        --output-json "tmp/${VENUE}/03_translated.json" \
        --cache-json "tmp/${VENUE}/translate_cache.json" \
        --translator-backend agent \
        --batch-size 1 \
        --interval "$INTERVAL_LLM" \
        --max-new 5000 \
        --request-timeout 60 \
        --verbose \
        2>&1 | tee -a "$LOG_FILE"
    log "Stage 3 exit: ${PIPESTATUS[0]}"
fi

# --- STAGE 4: GitHub search ---
if should_run 4; then
    log ""
    log "=== STAGE 4/7: enrich_github_search ==="
    if [ -n "$GITHUB_TOKEN" ]; then
        python -m src.enrich_github_search \
            --input-json "tmp/${VENUE}/03_translated.json" \
            --output-json "tmp/${VENUE}/04_github_candidates.json" \
            --cache-json "tmp/${VENUE}/github_title_cache.json" \
            --verify-readme \
            --readme-cache-json "tmp/${VENUE}/github_title_cache_readme.json" \
            --token "$GITHUB_TOKEN" \
            --topk 3 \
            --interval "$INTERVAL_GITHUB" \
            2>&1 | tee -a "$LOG_FILE"
    else
        log "WARN: no GITHUB_TOKEN, passing through"
        cp "tmp/${VENUE}/03_translated.json" "tmp/${VENUE}/04_github_candidates.json"
    fi
    log "Stage 4 exit: ${PIPESTATUS[0]:-0}"
fi

# --- STAGE 5: GitHub label ---
if should_run 5; then
    log ""
    log "=== STAGE 5/7: enrich_github_label ==="
    if [ -n "$GITHUB_TOKEN" ]; then
        python -m src.enrich_github_label \
            --input-json "tmp/${VENUE}/04_github_candidates.json" \
            --output-json "tmp/${VENUE}/05_github_labeled.json" \
            --cache-json "tmp/${VENUE}/github_repo_label_cache.json" \
            --detect-fake \
            --token "$GITHUB_TOKEN" \
            --top-repos 1 \
            --interval 1.0 \
            2>&1 | tee -a "$LOG_FILE"
    else
        log "WARN: no GITHUB_TOKEN, passing through"
        cp "tmp/${VENUE}/04_github_candidates.json" "tmp/${VENUE}/05_github_labeled.json"
    fi
    log "Stage 5 exit: ${PIPESTATUS[0]:-0}"
fi

# --- STAGE 6: Persist dataset ---
if should_run 6; then
    log ""
    log "=== STAGE 6/7: persist_dataset ==="
    python -m src.persist_dataset \
        --input-json "tmp/${VENUE}/05_github_labeled.json" \
        --output-dir "data/${VENUE}" \
        --strict \
        2>&1 | tee -a "$LOG_FILE"
    S6=${PIPESTATUS[0]}
    log "Stage 6 exit: $S6"
    [ "$S6" -ne 0 ] && { log "FATAL: Stage 6 failed"; exit 1; }
fi

# --- STAGE 7: Build webapp ---
if should_run 7; then
    log ""
    log "=== STAGE 7/7: build_webapp ==="
    python -m src.build_webapp \
        --input-json "data/${VENUE}/papers.json" \
        --stats-json "data/${VENUE}/stats.json" \
        --output-dir "webapp/${VENUE}" \
        --conference-name "${VENUE}" \
        2>&1 | tee -a "$LOG_FILE"
    log "Stage 7 exit: ${PIPESTATUS[0]}"
fi

log ""
log "============================================================"
log "Pipeline FINISHED: ${VENUE}"
log "Output:  data/${VENUE}/papers.json"
log "WebApp:  webapp/${VENUE}/keyword_analysis.html"
log "============================================================"

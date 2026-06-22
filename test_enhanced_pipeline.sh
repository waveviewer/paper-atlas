#!/bin/bash
# Quick end-to-end test of enhanced GitHub pipeline (5 papers)
set -o pipefail
cd "$(dirname "$0")"
source /opt/miniconda3/etc/profile.d/conda.sh && conda activate paperatlas
source ~/.zshrc 2>/dev/null
export no_proxy="*" NO_PROXY="*" PYTHONPATH="src:$PYTHONPATH"

# Prep 5-paper test set
python3 -c "
import json
r = json.load(open('tmp/CVPR2026/03_translated.json'))
json.dump(r[:5], open('/tmp/test_5_input.json', 'w'), ensure_ascii=False, indent=2)
print('wrote', len(r[:5]))
for x in r[:5]:
    print(f'  {x[\"title\"][:60]}... gh={bool(\"github.com\" in x.get(\"abstract_en\",\"\"))}')
"

# Clear stale caches
rm -f /tmp/test_gh_cache.json /tmp/test_gh_label.json /tmp/test_gh_readme.json /tmp/test_5_output0.json /tmp/test_5_output.json

echo ""
echo "=== STAGE 4: GitHub search (with verify-readme) ==="
python -m src.enrich_github_search \
    --input-json /tmp/test_5_input.json \
    --output-json /tmp/test_5_output0.json \
    --cache-json /tmp/test_gh_cache.json \
    --verify-readme \
    --readme-cache-json /tmp/test_gh_readme.json \
    --topk 3 --interval 2.5 \
    2>&1 | tail -20

echo ""
echo "=== STAGE 5: GitHub label (with detect-fake) ==="
python -m src.enrich_github_label \
    --input-json /tmp/test_5_output0.json \
    --output-json /tmp/test_5_output.json \
    --cache-json /tmp/test_gh_label.json \
    --detect-fake \
    --top-repos 1 --interval 1.0 \
    2>&1 | tail -20

echo ""
echo "=== Final records ==="
python3 -c "
import json
d = json.load(open('/tmp/test_5_output.json'))
for r in d:
    print(f'  title: {r[\"title\"][:50]}...')
    print(f'    candidates: {r.get(\"github_repo_candidates\",[])}')
    print(f'    abstract_urls: {r.get(\"abstract_github_urls\",[])}')
    print(f'    full_code: {r.get(\"full_code\")} readme_only: {r.get(\"only_readme\")} project_only: {r.get(\"only_project\")}')
    print(f'    verified_readme: {r.get(\"repo_is_verified_by_readme\")}')
    print(f'    fake: {r.get(\"repo_is_fake_open_source\")} ({r.get(\"repo_fake_reason\",\"\")})')
    print()
"

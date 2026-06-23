#!/usr/bin/env python3
"""Build a standalone taxonomy visualization HTML.

Top section: L1>L2>L3>L4 hierarchy tree (collapsible).
Bottom section: consolidated pending keywords grouped by domain, tiered by frequency.

Reads data/taxonomy.json and data/pending_consolidated.json.
Outputs webapp/taxonomy/taxonomy_explorer.html (self-contained, data embedded).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from utils import load_json


def build_tree_data(taxonomy: dict) -> list[dict]:
    """Flatten taxonomy tree into nested structure for JS rendering."""
    tree = taxonomy.get("tree", {})
    result = []
    for l1_name, l1_node in tree.items():
        if not isinstance(l1_node, dict):
            continue
        l1_entry = {"name": l1_name, "children": []}
        for l2_name, l2_node in l1_node.items():
            if l2_name in ("keywords", "aliases") or not isinstance(l2_node, dict):
                continue
            l2_entry = {"name": l2_name, "children": []}
            for l3_name, l3_node in l2_node.items():
                if l3_name in ("keywords", "aliases") or not isinstance(l3_node, dict):
                    continue
                keywords = l3_node.get("keywords", [])
                aliases = l3_node.get("aliases", {})
                l2_entry["children"].append({
                    "name": l3_name,
                    "keywords": keywords,
                    "aliases": aliases,
                })
            l1_entry["children"].append(l2_entry)
        result.append(l1_entry)
    return result


HTML_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Taxonomy Explorer</title>
<style>
:root {
  --bg: #f4efe6; --panel: #fffdf8; --ink: #1f2933; --muted: #5f6b76;
  --accent: #b85a2f; --teal: #0b6e75; --line: rgba(31,41,51,0.1);
  --shadow: 0 16px 42px rgba(31,41,51,0.12); --ok: #2d7f5e; --bad: #c75146;
  --l1: #0b6e75; --l2: #b85a2f; --l3: #6b4ea8; --l4: #5f6b76;
}
* { box-sizing: border-box; }
body {
  margin: 0; font-family: Georgia, "Times New Roman", "PingFang SC", serif;
  color: var(--ink);
  background: radial-gradient(circle at 0% 0%, rgba(11,110,117,0.16), transparent 28%),
    radial-gradient(circle at 100% 0%, rgba(184,90,47,0.18), transparent 26%),
    linear-gradient(180deg, #f7f1e8 0%, #efe7da 100%);
  min-height: 100vh;
}
.wrap { width: min(1400px, calc(100vw - 24px)); margin: 16px auto 32px; display: grid; gap: 14px; }
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 24px; box-shadow: var(--shadow); padding: 20px; }
h1 { margin: 0; font-size: clamp(28px, 4vw, 44px); letter-spacing: -0.03em; }
h2 { margin: 0 0 14px; font-size: 24px; letter-spacing: -0.02em; }
.muted { color: var(--muted); font-size: 14px; line-height: 1.6; }
.stats { display: grid; grid-template-columns: repeat(6, minmax(0,1fr)); gap: 10px; margin-top: 14px; }
.stat { border: 1px solid var(--line); border-radius: 16px; padding: 12px; background: linear-gradient(180deg,#fff,#fbf7f0); }
.stat .v { font-size: 28px; letter-spacing: -0.03em; }
.stat .k { color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; }

/* Tree */
.tree { display: grid; gap: 6px; }
.l1-node { border: 1px solid var(--line); border-radius: 16px; overflow: hidden; background: #fff; }
.l1-head { padding: 12px 16px; cursor: pointer; display: flex; align-items: center; gap: 10px; background: linear-gradient(180deg, rgba(11,110,117,0.08), transparent); font-size: 20px; font-weight: 700; }
.l1-head:hover { background: rgba(11,110,117,0.12); }
.badge-l1 { background: var(--l1); color: #fff; border-radius: 8px; padding: 2px 8px; font-size: 11px; font-weight: 700; }
.l1-body { padding: 0 16px 12px; display: none; }
.l1-body.open { display: block; }
.l2-node { margin: 8px 0 8px 8px; border-left: 2px solid rgba(184,90,47,0.3); padding-left: 12px; }
.l2-head { font-size: 17px; font-weight: 700; color: var(--l2); cursor: pointer; padding: 6px 0; display: flex; align-items: center; gap: 8px; }
.badge-l2 { background: rgba(184,90,47,0.15); color: var(--l2); border-radius: 6px; padding: 1px 7px; font-size: 10px; }
.l2-body { display: none; margin-left: 6px; }
.l2-body.open { display: block; }
.l3-node { margin: 6px 0 6px 8px; padding: 8px 10px; border-radius: 12px; background: rgba(107,78,168,0.05); border-left: 2px solid rgba(107,78,168,0.3); }
.l3-name { font-size: 15px; font-weight: 700; color: var(--l3); }
.kw-row { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 6px; }
.kw { border-radius: 999px; padding: 3px 9px; font-size: 12px; background: rgba(95,107,118,0.12); color: var(--ink); }
.kw.alias { background: rgba(95,107,118,0.06); color: var(--muted); font-style: italic; }
.caret { transition: transform 0.15s; display: inline-block; }
.caret.open { transform: rotate(90deg); }

/* Pending */
.toolbar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-bottom: 12px; }
.btn { border: 0; border-radius: 999px; padding: 8px 14px; font-weight: 700; cursor: pointer; background: rgba(11,110,117,0.11); color: var(--teal); font-family: inherit; }
.btn.active { background: var(--teal); color: #fff; }
.search { border: 1px solid var(--line); border-radius: 999px; padding: 8px 14px; font-family: inherit; font-size: 14px; min-width: 220px; }
.pending-domain { border: 1px solid var(--line); border-radius: 16px; margin-bottom: 8px; background: #fff; overflow: hidden; }
.pd-head { padding: 10px 14px; cursor: pointer; display: flex; justify-content: space-between; align-items: center; font-weight: 700; }
.pd-head:hover { background: rgba(11,110,117,0.06); }
.pd-body { display: none; padding: 8px 14px 14px; }
.pd-body.open { display: block; }
.pd-meta { font-size: 12px; color: var(--muted); font-weight: 400; }
.pkw { display: inline-flex; align-items: center; gap: 6px; border-radius: 999px; padding: 4px 10px; font-size: 13px; margin: 3px; }
.tier-high { background: rgba(45,127,94,0.16); color: var(--ok); }
.tier-medium { background: rgba(184,90,47,0.14); color: var(--accent); }
.tier-low { background: rgba(95,107,118,0.1); color: var(--muted); }
.pkw .cnt { font-weight: 700; opacity: 0.7; font-size: 11px; }
.hidden { display: none !important; }
</style>
</head>
<body>
<div class="wrap">
  <section class="panel">
    <h1>Taxonomy Explorer</h1>
    <p class="muted">CVPR 2026 受管分类体系 · 4 层结构（L1 大类 › L2 › L3 领域 › L4 关键词）+ 待审核补充关键词</p>
    <div class="stats" id="statsBar"></div>
  </section>

  <section class="panel">
    <h2>分类层级 <span class="muted" style="font-size:13px">点击展开/折叠</span></h2>
    <div class="toolbar">
      <button class="btn" id="expandAll">全部展开</button>
      <button class="btn" id="collapseAll">全部折叠</button>
    </div>
    <div class="tree" id="tree"></div>
  </section>

  <section class="panel">
    <h2>待审核补充关键词 <span class="muted" style="font-size:13px">LLM 建议，按领域分组、频次分级</span></h2>
    <div class="toolbar">
      <input class="search" id="search" placeholder="搜索关键词...">
      <button class="btn tier-filter active" data-tier="high">高频 (≥5)</button>
      <button class="btn tier-filter" data-tier="medium">中频 (3-4)</button>
      <button class="btn tier-filter" data-tier="low">长尾 (1-2)</button>
      <button class="btn" id="expandPending">展开领域</button>
    </div>
    <div id="pending"></div>
  </section>
</div>

<script>
const TREE = __TREE_DATA__;
const PENDING = __PENDING_DATA__;
const TAXONOMY_SUMMARY = __SUMMARY_DATA__;

function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }

// Stats bar
function renderStats() {
  const s = TAXONOMY_SUMMARY;
  const items = [
    ['L1 大类', s.l1_count], ['L2 中类', s.l2_count], ['L3 领域', s.l3_count],
    ['L4 关键词', s.l4_count], ['待审唯一词', s.pending_unique], ['高频待审', s.pending_high],
  ];
  document.getElementById('statsBar').innerHTML = items.map(([k,v]) =>
    `<div class="stat"><div class="v">${v}</div><div class="k">${k}</div></div>`).join('');
}

// Tree rendering
function renderTree() {
  const html = TREE.map((l1, i) => {
    const l3count = l1.children.reduce((a,l2) => a + l2.children.length, 0);
    const l2html = l1.children.map(l2 => {
      const l3html = l2.children.map(l3 => {
        const kws = (l3.keywords||[]).map(k => `<span class="kw">${esc(k)}</span>`).join('');
        const aliases = Object.keys(l3.aliases||{}).map(a => `<span class="kw alias">${esc(a)} → ${esc(l3.aliases[a])}</span>`).join('');
        return `<div class="l3-node"><div class="l3-name">${esc(l3.name)}</div><div class="kw-row">${kws}${aliases}</div></div>`;
      }).join('');
      return `<div class="l2-node">
        <div class="l2-head" onclick="this.nextElementSibling.classList.toggle('open');this.querySelector('.caret').classList.toggle('open')">
          <span class="caret">▶</span><span class="badge-l2">L2</span>${esc(l2.name)} <span class="pd-meta">(${l2.children.length} 领域)</span></div>
        <div class="l2-body">${l3html}</div>
      </div>`;
    }).join('');
    return `<div class="l1-node">
      <div class="l1-head" onclick="this.nextElementSibling.classList.toggle('open');this.querySelector('.caret').classList.toggle('open')">
        <span class="caret">▶</span><span class="badge-l1">L1</span>${esc(l1.name)}
        <span class="pd-meta">(${l1.children.length} 中类 · ${l3count} 领域)</span></div>
      <div class="l1-body">${l2html}</div>
    </div>`;
  }).join('');
  document.getElementById('tree').innerHTML = html;
}

document.getElementById('expandAll').onclick = () => {
  document.querySelectorAll('.l1-body,.l2-body').forEach(e => e.classList.add('open'));
  document.querySelectorAll('.caret').forEach(c => c.classList.add('open'));
};
document.getElementById('collapseAll').onclick = () => {
  document.querySelectorAll('.l1-body,.l2-body').forEach(e => e.classList.remove('open'));
  document.querySelectorAll('.caret').forEach(c => c.classList.remove('open'));
};

// Pending rendering
let activeTiers = new Set(['high']);
let searchTerm = '';

function renderPending() {
  const groups = PENDING.by_domain;
  const html = groups.map((g, gi) => {
    const visible = g.keywords.filter(k =>
      activeTiers.has(k.tier) && (!searchTerm || k.keyword.includes(searchTerm)));
    if (!visible.length) return '';
    const kwhtml = visible.map(k =>
      `<span class="pkw tier-${k.tier}" title="${esc((k.sample_papers||[]).join(' | '))}">${esc(k.keyword)} <span class="cnt">${k.count}</span></span>`
    ).join('');
    return `<div class="pending-domain">
      <div class="pd-head" onclick="this.nextElementSibling.classList.toggle('open')">
        <span>${esc(g.domain)}</span>
        <span class="pd-meta">${visible.length} 词 (显示) · ${g.total_keywords} 总 · 高频 ${g.high_tier}</span>
      </div>
      <div class="pd-body ${gi < 3 ? 'open' : ''}">${kwhtml}</div>
    </div>`;
  }).join('');
  document.getElementById('pending').innerHTML = html || '<p class="muted">无匹配关键词</p>';
}

document.querySelectorAll('.tier-filter').forEach(btn => {
  btn.onclick = () => {
    const tier = btn.dataset.tier;
    if (activeTiers.has(tier)) { activeTiers.delete(tier); btn.classList.remove('active'); }
    else { activeTiers.add(tier); btn.classList.add('active'); }
    renderPending();
  };
});
document.getElementById('search').oninput = (e) => { searchTerm = e.target.value.toLowerCase().trim(); renderPending(); };
document.getElementById('expandPending').onclick = () => {
  document.querySelectorAll('.pd-body').forEach(e => e.classList.toggle('open'));
};

renderStats();
renderTree();
renderPending();
</script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--taxonomy-json", default="data/taxonomy.json")
    parser.add_argument("--pending-json", default="data/pending_consolidated.json")
    parser.add_argument("--output", default="webapp/taxonomy/taxonomy_explorer.html")
    args = parser.parse_args()

    taxonomy = load_json(Path(args.taxonomy_json).expanduser().resolve())
    pending = load_json(Path(args.pending_json).expanduser().resolve())

    tree_data = build_tree_data(taxonomy)

    # Count tree levels
    l1_count = len(tree_data)
    l2_count = sum(len(l1["children"]) for l1 in tree_data)
    l3_count = sum(len(l2["children"]) for l1 in tree_data for l2 in l1["children"])
    l4_count = sum(len(l3.get("keywords", [])) for l1 in tree_data for l2 in l1["children"] for l3 in l2["children"])

    summary = {
        "l1_count": l1_count,
        "l2_count": l2_count,
        "l3_count": l3_count,
        "l4_count": l4_count,
        "pending_unique": pending["summary"]["unique_keywords"],
        "pending_high": pending["summary"]["high_tier"],
    }

    html = HTML_TEMPLATE
    html = html.replace("__TREE_DATA__", json.dumps(tree_data, ensure_ascii=False))
    html = html.replace("__PENDING_DATA__", json.dumps({"by_domain": pending["by_domain"]}, ensure_ascii=False).replace("</", "<\\/"))
    html = html.replace("__SUMMARY_DATA__", json.dumps(summary, ensure_ascii=False))

    output_path = Path(args.output).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")

    print("=" * 60)
    print("Taxonomy visualization built")
    print(f"  L1={l1_count} L2={l2_count} L3={l3_count} L4 keywords={l4_count}")
    print(f"  Pending: {summary['pending_unique']} unique ({summary['pending_high']} high-tier)")
    print(f"  Output: {output_path}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

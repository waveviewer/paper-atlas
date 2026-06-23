#!/usr/bin/env python3
"""HTML template source for generated keyword analysis web app."""

from __future__ import annotations

HTML_TEMPLATE = """<!doctype html>
<html lang=\"zh-CN\">
<head>
	<meta charset=\"utf-8\">
	<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">
	<title>Research Topic Explorer</title>
	<script src=\"https://cdn.jsdelivr.net/npm/chart.js\"></script>
	<style>
		:root {
			--bg: #f4efe6;
			--panel: #fffdf8;
			--ink: #1f2933;
			--muted: #5f6b76;
			--accent: #b85a2f;
			--teal: #0b6e75;
			--line: rgba(31, 41, 51, 0.1);
			--shadow: 0 16px 42px rgba(31, 41, 51, 0.12);
			--ok: #2d7f5e;
			--bad: #c75146;
		}
		* { box-sizing: border-box; }
		body {
			margin: 0;
			font-family: Georgia, \"Times New Roman\", \"PingFang SC\", serif;
			color: var(--ink);
			background:
				radial-gradient(circle at 0% 0%, rgba(11, 110, 117, 0.16), transparent 28%),
				radial-gradient(circle at 100% 0%, rgba(184, 90, 47, 0.18), transparent 26%),
				linear-gradient(180deg, #f7f1e8 0%, #efe7da 100%);
			min-height: 100vh;
		}
		.wrap {
			width: min(1400px, calc(100vw - 24px));
			margin: 16px auto 32px;
			display: grid;
			gap: 14px;
		}
		.panel {
			background: var(--panel);
			border: 1px solid var(--line);
			border-radius: 24px;
			box-shadow: var(--shadow);
			padding: 20px;
		}
		.hero h1 { margin: 0; font-size: clamp(30px, 4.5vw, 56px); line-height: 0.95; letter-spacing: -0.03em; }
		.hero p { margin: 12px 0 0; color: var(--muted); line-height: 1.7; }
		.muted { color: var(--muted); font-size: 14px; line-height: 1.6; }
		.stats { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; }
		.stat { border: 1px solid var(--line); border-radius: 16px; padding: 12px; background: linear-gradient(180deg, #fff, #fbf7f0); }
		.stat .v { font-size: 30px; letter-spacing: -0.03em; }
		.stat .k { color: var(--muted); font-size: 14px; text-transform: uppercase; letter-spacing: 0.08em; }
		.grid { display: grid; grid-template-columns: 1.1fr 0.9fr; gap: 12px; }
		.chart-shell { height: 340px; }
		.toolbar { display: flex; justify-content: space-between; gap: 8px; align-items: center; flex-wrap: wrap; }
		.domain-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; }
		.domain-card { border: 1px solid var(--line); border-radius: 18px; padding: 14px; background: linear-gradient(180deg, #fff, #f8f3ea); cursor: pointer; }
		.domain-card:hover { border-color: rgba(11, 110, 117, 0.4); }
		.domain-card h3 { margin: 0 0 6px; font-size: 22px; letter-spacing: -0.02em; }
		.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
		.chip { border-radius: 999px; padding: 6px 10px; font-size: 14px; background: rgba(11, 110, 117, 0.1); color: var(--teal); border: 0; cursor: pointer; }
		.chip.active { background: var(--teal); color: #fff; }
		.btn { border: 0; border-radius: 999px; padding: 9px 14px; font-weight: 700; cursor: pointer; background: rgba(11, 110, 117, 0.11); color: var(--teal); }
		.btn.primary { background: linear-gradient(135deg, #b85a2f, #d27a4a); color: #fff; }
		.review-layout { display: grid; grid-template-columns: 320px minmax(0, 1fr); gap: 14px; }
		.sidebar { display: grid; gap: 12px; max-height: calc(100vh - 50px); overflow: hidden; }
		.reading-list { display: grid; gap: 8px; overflow-y: auto; padding-right: 4px; }
		.reading-item { border: 1px solid var(--line); border-radius: 14px; padding: 10px; background: #fff; }
		.paper-card { border: 1px solid var(--line); border-radius: 20px; padding: 16px; background: #fff; display: grid; gap: 12px; }
		.paper-card h3 { margin: 0; font-size: clamp(24px, 2.6vw, 36px); line-height: 1.1; }
		.paper-meta { color: var(--muted); font-size: 14px; line-height: 1.5; }
		.abstract { border: 1px solid rgba(184, 90, 47, 0.2); border-radius: 14px; padding: 12px; background: linear-gradient(180deg, #fdf7ef, #fff); white-space: pre-wrap; line-height: 1.75; }
		.actions { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
		.btn.reject { background: rgba(199, 81, 70, 0.14); color: var(--bad); }
		.btn.accept { background: rgba(45, 127, 94, 0.16); color: var(--ok); }
			.repo-badge { display: inline-block; padding: 1px 7px; border-radius: 6px; font-size: 11px; font-weight: 700; vertical-align: middle; margin-left: 3px; letter-spacing: 0.04em; }
			.badge-full-code { background: rgba(45, 127, 94, 0.12); color: var(--ok); }
			.badge-readme-only { background: rgba(245, 158, 11, 0.12); color: #b45309; }
			.badge-project-only { background: rgba(100, 116, 139, 0.1); color: #475569; }
			.badge-fake { background: rgba(199, 81, 70, 0.1); color: var(--bad); cursor: help; }
			.badge-verified { background: rgba(45, 127, 94, 0.1); color: var(--ok); }
			.badge-checkpoint { background: rgba(139, 92, 246, 0.1); color: #7c3aed; }
		.empty { border: 1px dashed var(--line); border-radius: 14px; padding: 14px; color: var(--muted); text-align: center; }
		.paper-links a { color: var(--accent); text-decoration: none; margin-right: 10px; }
		@media (max-width: 1080px) {
			.stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
			.grid, .review-layout { grid-template-columns: 1fr; }
			.actions { grid-template-columns: 1fr; }
			.sidebar { max-height: unset; }
		}
	</style>
</head>
<body>
	<div class=\"wrap\" id=\"app\"></div>
	<script src=\"./keyword_app_data.js\"></script>
	<script>
		const DATA = window.__PAPERATLAS_DATA__ || null;
		const app = document.getElementById('app');
		const COLORS = ['#b85a2f','#0b6e75','#d3834f','#5f7f8f','#9d3d2c','#2e7d5e','#8a6f43','#507f70','#9a5f44','#5e6e82'];

		function esc(v) {
			return String(v ?? '')
				.replace(/&/g, '&amp;')
				.replace(/</g, '&lt;')
				.replace(/>/g, '&gt;')
				.replace(/\"/g, '&quot;')
				.replace(/'/g, '&#39;');
		}

		function saveJson(key, value) {
			localStorage.setItem(key, JSON.stringify(value));
		}

		function loadJson(key, fallback) {
			try {
				const raw = localStorage.getItem(key);
				return raw ? JSON.parse(raw) : fallback;
			} catch (_) {
				return fallback;
			}
		}

		function getDomainPapers(domain) {
			return (DATA.papers || []).filter((p) => p.domain === domain);
		}

		function buildMarkdown(domain, papers) {
			const lines = [
				`# ${(DATA.summary || {}).conference_name || 'Conference'} 精读列表 - ${domain}`,
				'',
				`导出时间: ${new Date().toLocaleString('zh-CN')}`,
				`论文数量: ${papers.length}`,
				'',
			];
			papers.forEach((p, i) => {
				lines.push(`## ${i + 1}. ${p.title}`);
				lines.push('');
				lines.push(`- Authors: ${(p.authors || []).join(', ')}`);
				lines.push(`- Domain: ${p.domain}`);
				lines.push(`- Topics: ${(p.topics || []).join(' / ')}`);
				lines.push(`- Forum: ${p.forum_url || ''}`);
				lines.push(`- Paper: ${p.paper_url || ''}`);
				lines.push(`- PDF: ${p.pdf_url || ''}`);
				if ((p.github_repo_candidates || []).length) {
					lines.push(`- Code: ${p.github_repo_candidates.join(', ')}`);
				}
				lines.push('');
				lines.push('### 中文摘要');
				lines.push('');
				lines.push(p.abstract_zh || p.abstract_en || '暂无摘要');
				lines.push('');
			});
			return lines.join('\\n');
		}

		function triggerDownload(filename, content) {
			const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' });
			const url = URL.createObjectURL(blob);
			const a = document.createElement('a');
			a.href = url;
			a.download = filename;
			document.body.appendChild(a);
			a.click();
			a.remove();
			URL.revokeObjectURL(url);
		}

		if (!DATA) {
			app.innerHTML = '<section class=\"panel\"><h2>页面数据未加载</h2><p class=\"muted\">请确认 keyword_app_data.js 与当前 HTML 位于同一目录。</p></section>';
			throw new Error('window.__PAPERATLAS_DATA__ missing');
		}

		const summary = DATA.summary || {};
		const conf = summary.conference_name || 'Research Topic Explorer';
		document.title = conf + ' Research Topic Explorer';

		function renderHomePage() {
			const domains = DATA.domain_stats || [];
			const cards = domains.map((d) => {
				const topics = (d.top_topics || []).slice(0, 4)
					.map((t) => `<span class=\"chip\">${esc(t.name)} · ${t.count}</span>`)
					.join('');
				return `<article class=\"domain-card open-domain\" data-domain=\"${esc(d.name)}\">\n          <h3>${esc(d.name)}</h3>\n          <div class=\"muted\">${d.paper_count || 0} papers · open-source ${d.open_source_paper_count || 0}</div>\n          <div class=\"chips\">${topics}</div>\n        </article>`;
			}).join('');

			app.innerHTML = `
				<section class=\"panel hero\">
					<h1>${esc(conf)} Topic Explorer</h1>
					<p>领域热点总览。点击任一领域进入审读模式，可逐篇标记并导出 Markdown 精读列表。</p>
				</section>

				<section class=\"panel stats\">
					<div class=\"stat\"><div class=\"v\">${summary.total_papers || 0}</div><div class=\"k\">Papers</div></div>
					<div class=\"stat\"><div class=\"v\">${summary.open_source_papers || 0}</div><div class=\"k\">Open Source</div></div>
					<div class=\"stat\"><div class=\"v\">${summary.unique_keywords || 0}</div><div class=\"k\">Keywords</div></div>
					<div class=\"stat\"><div class=\"v\">${summary.domain_count || 0}</div><div class=\"k\">Domains</div></div>
					<div class=\"stat\"><div class=\"v\">${summary.translated_papers || 0}</div><div class=\"k\">Translated</div></div>
				</section>

				<section class=\"grid\">
					<section class=\"panel\"><div class=\"toolbar\"><h3 style=\"margin:0\">Top Keywords <span style=\"font-size:11px;font-weight:400;color:var(--muted);margin-left:8px\">(标签频次·每篇可有多个)</span></h3></div><div class=\"chart-shell\"><canvas id=\"kwChart\"></canvas></div></section>
					<section class=\"panel\"><div class=\"toolbar\"><h3 style=\"margin:0\">Domain Distribution <span style=\"font-size:11px;font-weight:400;color:var(--muted);margin-left:8px\">(唯一归属·每篇一个)</span></h3></div><div class=\"chart-shell\"><canvas id=\"domainChart\"></canvas></div></section>
				</section>

				<section class=\"panel\">
					<div class=\"toolbar\"><h3 style=\"margin:0\">Domains</h3><span class=\"muted\">点击进入审读页面（新标签）</span></div>
					<div class=\"domain-list\">${cards}</div>
				</section>
			`;

			if (typeof Chart === 'function') {
				const kw = DATA.top_keywords || [];
				const kwCtx = document.getElementById('kwChart').getContext('2d');
				new Chart(kwCtx, {
					type: 'bar',
					data: {
						labels: kw.map((x) => x.keyword),
						datasets: [{
							data: kw.map((x) => x.count),
							borderRadius: 8,
							backgroundColor: kw.map((_, i) => COLORS[i % COLORS.length] + 'cc'),
						}],
					},
					options: { indexAxis: 'y', maintainAspectRatio: false, plugins: { legend: { display: false } } },
				});

				const ds = DATA.domain_stats || [];
				const dCtx = document.getElementById('domainChart').getContext('2d');
				new Chart(dCtx, {
					type: 'doughnut',
					data: {
						labels: ds.map((x) => x.name),
						datasets: [{ data: ds.map((x) => x.paper_count), backgroundColor: ds.map((_, i) => COLORS[i % COLORS.length]), borderWidth: 0 }],
					},
					options: { maintainAspectRatio: false, cutout: '62%', plugins: { legend: { position: 'bottom' } } },
				});
			}

			document.querySelectorAll('.open-domain').forEach((el) => {
				el.addEventListener('click', () => {
					const domain = el.getAttribute('data-domain');
					if (domain) {
						window.open(`${window.location.pathname}?domain=${encodeURIComponent(domain)}`, '_blank');
					}
				});
			});
		}

		function renderReviewPage(domain) {
			const allPapers = getDomainPapers(domain).sort((a, b) => String(a.title || '').localeCompare(String(b.title || '')));
			if (!allPapers.length) {
				app.innerHTML = `<section class=\"panel\"><h2>未找到领域</h2><p class=\"muted\">${esc(domain)} 没有对应论文。</p><button class=\"btn primary\" id=\"backHome\">返回首页</button></section>`;
				document.getElementById('backHome').addEventListener('click', () => { window.location.href = window.location.pathname; });
				return;
			}

			const domainInfo = (DATA.domain_stats || []).find((item) => item.name === domain) || { topics: [] };
			const confSlug = String((DATA.summary || {}).conference_name || 'conference').toLowerCase().replace(/[^a-z0-9]+/g, '-');
			const prefix = `${confSlug}-review-${domain}`;

			let activeTopics = loadJson(`${prefix}-topics`, []);
			let readingListIds = loadJson(`${prefix}-reading-list`, []);
			let rejectedIds = loadJson(`${prefix}-rejected`, []);
			let cursorIndex = loadJson(`${prefix}-cursor`, 0);
			let repoFilterMode = loadJson(`${prefix}-repo-filter`, 0); // 0=all 1=with-code 2=verified-only

			function persist() {
				saveJson(`${prefix}-topics`, activeTopics);
				saveJson(`${prefix}-reading-list`, readingListIds);
				saveJson(`${prefix}-rejected`, rejectedIds);
				saveJson(`${prefix}-cursor`, cursorIndex);
				saveJson(`${prefix}-repo-filter`, repoFilterMode);
			}

			function filteredPapers() {
				let papers = allPapers;
				if (repoFilterMode >= 1) {
					papers = papers.filter((p) => p.has_open_source_repo);
				}
				if (repoFilterMode >= 2) {
					papers = papers.filter((p) => p.full_code && !p.repo_is_fake_open_source);
				}
				if (!activeTopics.length) {
					return papers;
				}
				return papers.filter((p) => (p.topics || []).some((t) => activeTopics.includes(t)));
			}

			function advance(step) {
				const papers = filteredPapers();
				if (!papers.length) {
					cursorIndex = 0;
				} else {
					cursorIndex = (cursorIndex + step + papers.length) % papers.length;
				}
				persist();
				render();
			}

			function toggleTopic(topic) {
				if (activeTopics.includes(topic)) {
					activeTopics = activeTopics.filter((x) => x !== topic);
				} else {
					activeTopics = [...activeTopics, topic];
				}
				cursorIndex = 0;
				persist();
				render();
			}

			function clearTopics() {
				activeTopics = [];
				cursorIndex = 0;
				persist();
				render();
			}

			function toggleRepoFilter() {
				repoFilterMode = (repoFilterMode + 1) % 3;
				cursorIndex = 0;
				persist();
				render();
			}

			function repoFilterLabel() {
				return ['仅看有代码', '仅看已验证', '显示全部'][repoFilterMode];
			}

			function acceptCurrent(paper) {
				if (!readingListIds.includes(paper.forum_id)) {
					readingListIds = [...readingListIds, paper.forum_id];
				}
				rejectedIds = rejectedIds.filter((x) => x !== paper.forum_id);
				persist();
				advance(1);
			}

			function rejectCurrent(paper) {
				if (!rejectedIds.includes(paper.forum_id)) {
					rejectedIds = [...rejectedIds, paper.forum_id];
				}
				persist();
				advance(1);
			}

			function removeFromReadingList(forumId) {
				readingListIds = readingListIds.filter((x) => x !== forumId);
				persist();
				render();
			}

			function exportReadingList() {
				const selected = readingListIds.map((id) => allPapers.find((p) => p.forum_id === id)).filter(Boolean);
				if (!selected.length) {
					alert('当前精读列表为空，无法导出。');
					return;
				}
				const safeDomain = domain.replace(/[^\\w\\u4e00-\\u9fa5-]+/g, '_');
				triggerDownload(`${safeDomain}_reading_list.md`, buildMarkdown(domain, selected));
			}

			function clearState() {
				activeTopics = [];
				readingListIds = [];
				rejectedIds = [];
				cursorIndex = 0;
				repoFilterMode = 0;
				persist();
				render();
			}

			function render() {
				const papers = filteredPapers();
				const current = papers[cursorIndex] || null;
				const reading = readingListIds.map((id) => allPapers.find((p) => p.forum_id === id)).filter(Boolean);

				const readingHtml = reading.length
					? reading.map((p) => `
							<div class=\"reading-item\">
								<div style=\"font-weight:700;line-height:1.4\">${esc(p.title)}</div>
								<div class=\"muted\">${esc((p.topics || []).join(' / '))}</div>
								<button class=\"btn\" data-remove=\"${esc(p.forum_id)}\">移除</button>
							</div>
						`).join('')
					: '<div class=\"empty\">还没有勾选的论文。</div>';

				const topicHtml = (domainInfo.topics || []).map((t) =>
					`<button class=\"chip ${activeTopics.includes(t.name) ? 'active' : ''}\" data-topic=\"${esc(t.name)}\">${esc(t.name)} · ${t.count}</button>`
				).join('');

				const centerHtml = current
					? `
							<article class=\"paper-card\">
								<div class=\"paper-meta\">${esc(current.category || '')} · ${esc(current.venue || '')} · ${esc((current.topics || []).join(' / '))}</div>
								<h3>${esc(current.title)}</h3>
								<div class=\"paper-meta\">${esc((current.authors || []).join(', '))}</div>
								<div class=\"paper-links\">
									${current.forum_url ? `<a href=\"${esc(current.forum_url)}\" target=\"_blank\" rel=\"noreferrer\">Forum</a>` : ''}
									${current.paper_url ? `<a href=\"${esc(current.paper_url)}\" target=\"_blank\" rel=\"noreferrer\">Paper</a>` : ''}
									${current.pdf_url ? `<a href=\"${esc(current.pdf_url)}\" target=\"_blank\" rel=\"noreferrer\">PDF</a>` : ''}
									${(current.github_repo_candidates || []).slice(0, 2).map((u,i) => { let b=''; if(i===0&&current.repo_is_fake_open_source){b=`<span class=\"repo-badge badge-fake\" title=\"${esc(current.repo_fake_reason||'placeholder')}\">placeholder</span>`;} else if(i===0&&current.repo_is_verified_by_readme){b='<span class=\"repo-badge badge-verified\">verified</span>';} else if(i===0&&current.full_code){b='<span class=\"repo-badge badge-full-code\">code</span>';} else if(i===0&&current.only_checkpoint){b='<span class=\"repo-badge badge-checkpoint\">weights</span>';} else if(i===0&&current.only_readme){b='<span class=\"repo-badge badge-readme-only\">readme</span>';} else if(i===0&&current.only_project){b='<span class=\"repo-badge badge-project-only\">project</span>';} return `<a href=\"${esc(u)}\" target=\"_blank\" rel=\"noreferrer\">Code</a>${b}`; }).join(' ')}
								</div>
								<div class=\"abstract\">${esc(current.abstract_zh || current.abstract_en || '暂无摘要')}</div>
								<div class=\"chips\">${(current.keywords || []).map((k) => `<span class=\"chip\">${esc(k)}</span>`).join('')}</div>
								<div class=\"actions\">
									<button class=\"btn reject\" id=\"rejectBtn\">✕ 跳过，下一篇</button>
									<button class=\"btn accept\" id=\"acceptBtn\">✓ 加入精读列表</button>
								</div>
							</article>
						`
					: '<div class=\"empty\">当前筛选条件下没有论文。</div>';

				app.innerHTML = `
					<div class=\"review-layout\">
						<aside class=\"panel sidebar\">
							<div>
								<h2 style=\"margin:0\">${esc(domain)}</h2>
								<div class=\"muted\">共 ${allPapers.length} 篇，当前筛选 ${papers.length} 篇。已加入精读 ${reading.length} 篇。</div>
							</div>
							<div class=\"chips\">${topicHtml || '<span class=\"muted\">无 topic 数据</span>'}</div>
							<div class=\"toolbar\">
								<button class=\"btn\" id=\"repoFilterBtn\">${repoFilterLabel()}</button>
								<button class=\"btn\" id=\"clearTopicBtn\">清空 Topic</button>
							</div>
							<div class=\"reading-list\">${readingHtml}</div>
							<div class=\"toolbar\">
								<button class=\"btn primary\" id=\"exportBtn\">导出 Markdown</button>
								<button class=\"btn\" id=\"clearStateBtn\">清空状态</button>
								<button class=\"btn\" id=\"backHomeBtn\">返回首页</button>
							</div>
						</aside>
						<section class=\"panel\">
							<div class=\"toolbar\">
								<button class=\"btn\" id=\"prevBtn\">← 上一篇</button>
								<div class=\"muted\">${current ? (cursorIndex + 1) : 0} / ${papers.length}</div>
								<button class=\"btn\" id=\"nextBtn\">下一篇 →</button>
							</div>
							${centerHtml}
						</section>
					</div>
				`;

				document.querySelectorAll('[data-topic]').forEach((el) => {
					el.addEventListener('click', () => {
						const topic = el.getAttribute('data-topic');
						if (topic) {
							toggleTopic(topic);
						}
					});
				});
				document.querySelectorAll('[data-remove]').forEach((el) => {
					el.addEventListener('click', () => {
						const id = el.getAttribute('data-remove');
						if (id) {
							removeFromReadingList(id);
						}
					});
				});

				document.getElementById('prevBtn').addEventListener('click', () => advance(-1));
				document.getElementById('nextBtn').addEventListener('click', () => advance(1));
				document.getElementById('repoFilterBtn').addEventListener('click', toggleRepoFilter);
				document.getElementById('clearTopicBtn').addEventListener('click', clearTopics);
				document.getElementById('exportBtn').addEventListener('click', exportReadingList);
				document.getElementById('clearStateBtn').addEventListener('click', clearState);
				document.getElementById('backHomeBtn').addEventListener('click', () => { window.location.href = window.location.pathname; });
				if (current) {
					document.getElementById('acceptBtn').addEventListener('click', () => acceptCurrent(current));
					document.getElementById('rejectBtn').addEventListener('click', () => rejectCurrent(current));
				}
			}

			window.onkeydown = (event) => {
				if (event.key === 'ArrowLeft') {
					advance(-1);
				} else if (event.key === 'ArrowRight') {
					advance(1);
				}
			};

			persist();
			render();
		}

		const requestedDomain = new URLSearchParams(window.location.search).get('domain');
		if (requestedDomain) {
			renderReviewPage(requestedDomain);
		} else {
			renderHomePage();
		}
	</script>
</body>
</html>
"""

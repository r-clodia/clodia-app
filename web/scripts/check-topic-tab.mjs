#!/usr/bin/env node
/**
 * Every link to a topic's chat goes through `src/lib/topicTab.js`
 * (clodia-platform#777): topic chats open in their own tab, without the navbar.
 *
 * A chat URL built by hand (`/topics/${tier}/${name}`, a two-segment template
 * with nothing after it) would open the chat inside Home, with the navbar,
 * and the person would have two ways to reach a topic that behave differently.
 * API paths of a topic (`…/file`, `…/download`, `…/messages`, …) are not chat
 * links and are allowed; so is `src/lib/api/` (the HTTP client) and the
 * single-workspace href of `stores/instance.ts` (an instance that IS one topic
 * has no Home to come back to).
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { isTopicTab, topicTabHref, topicTabTarget } from '../src/lib/topicTab.js';

const SRC = fileURLToPath(new URL('../src', import.meta.url));
const ALLOWED = new Set(['lib/topicTab.js', 'lib/stores/instance.ts']);
const colpe = [];

function files(dir) {
	const out = [];
	for (const e of readdirSync(dir)) {
		const p = join(dir, e);
		if (statSync(p).isDirectory()) out.push(...files(p));
		else if (/\.(svelte|ts|js)$/.test(e)) out.push(p);
	}
	return out;
}

for (const p of files(SRC)) {
	const rel = relative(SRC, p).split('\\').join('/');
	if (ALLOWED.has(rel) || rel.startsWith('lib/api/')) continue;
	const text = readFileSync(p, 'utf8');
	// A template literal starting with `/topics/${…}/${…}` and ending there.
	const re = /`\/topics\/\$\{[^}`]+\}\/\$\{[^}`]+\}([^`]*)`/g;
	let m;
	while ((m = re.exec(text))) {
		const rest = m[1];
		if (rest && rest !== '/') continue;          // …/file, …/messages, ?q: an API path
		const line = text.slice(0, m.index).split('\n').length;
		colpe.push(`${rel}:${line}: topic chat link built by hand; use topicTabHref/openTopicTab (src/lib/topicTab.js)`);
	}
}

// The helper itself.
const eq = (a, b, what) => { if (a !== b) colpe.push(`topicTab.js: ${what}: got ${JSON.stringify(a)}, expected ${JSON.stringify(b)}`); };
eq(topicTabHref('SEAL-1', 'a b'), '/topics/SEAL-1/a%20b?tab=1', 'topicTabHref');
eq(topicTabHref('SEAL-2', 'x', 'm 1'), '/topics/SEAL-2/x?tab=1#m-m%201', 'topicTabHref with a message');
eq(topicTabTarget('SEAL-1', 'a b'), 'topic:SEAL-1/a b', 'topicTabTarget');
eq(isTopicTab(new URL('http://h/topics/SEAL-1/x?tab=1')), true, 'isTopicTab on a tab');
eq(isTopicTab(new URL('http://h/topics/SEAL-1/x')), false, 'isTopicTab without tab=1');
eq(isTopicTab(new URL('http://h/topics?tab=1')), false, 'isTopicTab on the topics list');

// #778: topic tabs keep the help tab, and the preferences follow the other tabs.
const layout = readFileSync(join(SRC, 'routes/+layout.svelte'), 'utf8');
if (!/\{:else if isTopicTab\(\$page\.url\)\}/.test(layout)) colpe.push('+layout.svelte: no topic-tab branch found');
const shown = layout.match(/\$: helpTabShown =([\s\S]*?);/);
if (!shown || /isTopicTab/.test(shown[1]) || !/\{#if helpTabShown\}\{#if \$isAdmin\}<ChatWidget \/>/.test(layout)) {
	colpe.push('+layout.svelte: the help tab must show in topic tabs too (helpTabShown, ChatWidget, #778)');
}
const prefs = readFileSync(join(SRC, 'lib/stores/prefs.ts'), 'utf8');
if (!/addEventListener\('storage'/.test(prefs)) colpe.push('prefs.ts: font scale and theme no longer follow the other tabs (storage event, #778)');

if (colpe.length) {
	console.error('topic tabs (#777):\n  ' + colpe.join('\n  '));
	process.exit(1);
}
console.log('topic chats open in their own tab, through topicTab.js ✓');

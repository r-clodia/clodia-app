#!/usr/bin/env node
// Owner, 3 Dec 2026 (clodia-platform#795): the topic's sidebar keeps only the
// artifacts. «In ascolto» and «Strumenti» go (chips, 🔌, /listen, /tools);
// Trigger becomes a right-edge tab; Meta opens as a widget from 👇 next to 📭
// and carries the room's rules with their editor. Checked on the page's TEXT.
import { readFileSync } from 'node:fs';

const fail = (m) => { console.error('check-topic-widgets: ' + m); process.exit(1); };
const page = readFileSync('src/routes/topics/[tier]/[name]/+page.svelte', 'utf8');
const at = page.indexOf('<aside class="side" style=');
const side = page.slice(at, page.indexOf('</aside>', at));
if (at < 0) fail('no sidebar');
if (/<details class="side-section/.test(side)) fail('the sidebar has sections again');
for (const s of ['corpo_meta()', 'corpo_trigger()', 'corpo_listen(', 'corpo_tools(']) {
	if (side.includes(s)) fail(`the sidebar renders ${s}`);
}
if (!side.includes('<ArtifactCanvas')) fail('the sidebar keeps the artifacts');
const inbox = page.indexOf('class="room-inbox"');
const meta = page.indexOf('class="room-meta"');
if (inbox < 0 || meta < inbox || meta - inbox > 700) fail('👇 sits next to 📭 in the header');
if (!/class="room-meta"[\s\S]{0,300}on:click=\{\(\) => \(metaWidgetOpen = true\)\}>👇<\/button>/.test(page)) fail('👇 opens the Meta widget');
const widget = page.slice(page.indexOf('<Modal open={metaWidgetOpen}'), page.indexOf('</Modal>', page.indexOf('<Modal open={metaWidgetOpen}')));
if (!widget.includes('{@render corpo_meta()}') || !/<RulesPanel \{tier\} \{name\} canEdit=\{isOwner \|\| \$isAdmin\} \/>/.test(widget))
	fail('the Meta widget shows the meta and the room rules with their editor');
if (!/<EdgeTabPanel label="Trigger" icon="⏰"[^>]*>\s*\{@render corpo_trigger\(\)\}/.test(page)) fail('Trigger is a right-edge tab');
const tools = page.slice(page.indexOf('{#snippet corpo_tools('), page.indexOf('{/snippet}', page.indexOf('{#snippet corpo_tools(')));
if (tools.includes('<RulesPanel')) fail('the rules moved to the Meta widget, not Strumenti');
if (!/getTopicEgressScope\(tier, name\)\s*\.then\(\(s\) => \{ if \(room === fontiPer\) fontiStanza = s\.ingress/.test(page))
	fail('the page loads the room Fonti itself (no sidebar panel feeds them)');
console.log('topic widgets: sidebar = artifacts, ⏰ Trigger tab, 👇 Meta widget with the room rules ✓');

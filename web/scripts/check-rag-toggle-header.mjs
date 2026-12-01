#!/usr/bin/env node
// Owner, 1 Dec 2026 (clodia-platform#780): the sidebar's «Dati» section is
// gone — imports live in 🔌 Connetti and the chips, a DM's tier in the header
// — and «Indicizza nel RAG» sits in the room header, next to 📭. Checked on
// the TEXT of the files.
import { readFileSync } from 'node:fs';

const fail = (m) => { console.error('check-rag-toggle-header: ' + m); process.exit(1); };
const page = readFileSync('src/routes/topics/[tier]/[name]/+page.svelte', 'utf8');
const toggle = readFileSync('src/lib/components/TopicIndexToggle.svelte', 'utf8');
const panel = readFileSync('src/lib/components/TopicDataPanel.svelte', 'utf8');

const sideAt = page.indexOf('<aside class="side" style=');
const side = page.slice(sideAt, page.indexOf('</aside>', sideAt));
if (side.length < 10) fail('no sidebar <aside> found');
if (/<span>Dati<\/span>/.test(page) || /\{@render corpo_data\(\)\}/.test(side))
	fail('the «Dati» section is back in the sidebar');
const inbox = page.indexOf('class="room-inbox"');
const tog = page.indexOf('<TopicIndexToggle');
if (inbox < 0 || tog < 0 || tog < inbox || tog - inbox > 900) fail('the RAG toggle must follow 📭 in the header');
if (!/<TopicIndexToggle \{tier\} \{name\} topicIndex=\{info\?\.meta\?\.index\}\s+canEdit=\{isOwner \|\| \$isAdmin\} on:changed=\{refreshInfo\} \/>/.test(page))
	fail('the toggle: the room, its meta fallback, owner or admin edits, meta reloaded on change');
for (const [re, what] of [
	[/getTopicIndexStatus\(tier, name\)/, 'the state comes from the gateway'],
	[/setTopicIndex\(tier, name, enabled\)/, 'a click switches it'],
	[/else if \(on\) confirmOff = true;/, 'switching off asks first'],
	[/if \(!canEdit \|\| busy \|\| jobRunning\) return;/, 'a non-owner cannot switch it'],
	[/setTimeout\(\(\) => void loadStatus\(\), 2000\)/, 'a running job is polled'],
	[/dispatch\('changed'\)/, 'the meta reloads when a job ends']
]) if (!re.test(toggle)) fail(`TopicIndexToggle: ${what}`);
if (/setTopicIndex|getTopicIndexStatus/.test(panel)) fail('TopicDataPanel must not keep a second toggle');
console.log('RAG toggle in the header next to 📭, no «Dati» sidebar section ✓');

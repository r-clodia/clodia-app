#!/usr/bin/env node
/**
 * The room header shows 📭 right after the trifecta badge; a click copies the
 * channel's inbox address (clodia-platform#745).
 *
 * What must stay true:
 * - the button follows `<TrifectaBadge … />` directly, so it sits next to it;
 * - it is disabled with the explanatory tooltip when the inbox is not active;
 * - copying goes through the shared helper (`$lib/clipboard`), the same one
 *   the «In ascolto» panel uses: no second copy of the clipboard code;
 * - the address comes from one `getTopicListen` per room, kept current by the
 *   panel's `sources` event, never from a request inside the page's polling.
 */
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = (p) => fileURLToPath(new URL(`../${p}`, import.meta.url));
const page = readFileSync(root('src/routes/topics/[tier]/[name]/+page.svelte'), 'utf8');
const panel = readFileSync(root('src/lib/components/ListenPanel.svelte'), 'utf8');
const colpe = [];

const badge = page.match(/<TrifectaBadge[\s\S]*?\/>\s*([\s\S]{0,400})/);
if (!badge) colpe.push('page: no TrifectaBadge in the header');
else if (!/^\{#if roomInbox\}[\s\S]*?class="room-inbox"/.test(badge[1].trimStart().replace(/^<!--[\s\S]*?-->\s*/, ''))) {
	colpe.push('page: the 📭 button must come right after <TrifectaBadge />');
}
if (!/class="room-inbox"[\s\S]{0,200}disabled=\{inactive\}/.test(page)) colpe.push('page: 📭 is not disabled for an inactive inbox');
if (!/Casella del canale non attiva: manca la casella della colonia/.test(page)) colpe.push('page: the inactive-inbox tooltip is missing');
if (!/copyAddress\(roomInbox\.address\)/.test(page)) colpe.push('page: 📭 does not copy through $lib/clipboard');
const calls = [...page.matchAll(/getTopicListen\(/g)].length;
if (calls !== 1 || !/async function loadRoomInbox[\s\S]{0,120}getTopicListen\(/.test(page)) {
	colpe.push(`page: getTopicListen must be called once, in loadRoomInbox (found ${calls})`);
}
if (!/on:sources=\{\(e\) => onListenSources\(e\.detail\)\}/.test(page)) colpe.push('page: 📭 does not follow the panel (on:sources)');
if (/navigator\.clipboard/.test(panel)) colpe.push('ListenPanel: clipboard code duplicated; use copyAddress from $lib/clipboard');
if (!/dispatch\('sources', sources\)/.test(panel)) colpe.push('ListenPanel: the sources event is gone');

if (colpe.length) {
	console.error('room inbox 📭 (#745):\n  ' + colpe.join('\n  '));
	process.exit(1);
}
console.log('📭 next to the trifecta badge copies the channel inbox address ✓');

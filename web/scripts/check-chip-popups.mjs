#!/usr/bin/env node
// Owner, 30 Nov 2026 (clodia-platform#779): a connection chip in the composer
// opens the popup of its type — the mailbox its lists, the web its sources and
// destinations, Google its linked Drive folders, a transitive MCP its
// resources, an intransitive one its methods with allow / ask / disable. The
// helpers are EXECUTED; the page and the components are checked by text.
import { readFileSync } from 'node:fs';
import { chipPopup, connectedChips } from '../src/lib/connectedChips.js';
import { ROOM_LISTS, listEntries, driveFolderId } from '../src/lib/roomLists.js';
import { collectionStats } from '../src/lib/collectionStats.js';

const fail = (m) => { console.error('check-chip-popups: ' + m); process.exit(1); };

const cases = [
	[['mail', 'mailbox:a@b.it', undefined], 'mail'],
	[['rag', 'x', undefined], 'connect'],
	[['mcp', 'web', { transitive: true }], 'web'],
	[['mcp', 'google', { transitive: true }], 'drive'],
	[['mcp', 'github', { transitive: true }], 'resources'],
	[['mcp', 'calc', { transitive: false }], 'methods'],
	[['mcp', 'calc', undefined], 'methods'],
	[['mcp', 'shell', { agent_verbs: false }], 'connect'],
	// #790: the room-wide Email capability opens the room's mail lists too
	[['mcp', 'email', { agent_verbs: false }], 'mail']
];
for (const [args, want] of cases) {
	const got = chipPopup(...args);
	if (got !== want) fail(`chipPopup(${JSON.stringify(args)}) = ${got}, expected ${want}`);
}
const chips = connectedChips({ mcp: { github: {}, calc: {} },
	mcp_catalogue: { github: { label: 'GitHub', transitive: true }, calc: { label: 'Calc', transitive: false } } },
	[{ kind: 'rag', name: 'eu' }]);
if (chips.map((c) => `${c.id}:${c.popup}`).join() !== 'calc:methods,github:resources,eu:collection')
	fail('the chips carry their popup: ' + JSON.stringify(chips));

// #786: a RAG collection opens its analytics; the room's own index its status;
// a datastore still opens «Connetti».
const data = connectedChips(null, [{ kind: 'rag', name: 'eu' }, { kind: 'rag', name: 'topic-abc' },
	{ kind: 'datastore', name: 'p/clienti' }], [], 'topic-abc', 'stanza');
if (data.map((c) => `${c.id}:${c.popup}`).join() !== 'p/clienti:connect,eu:collection,topic-abc:index')
	fail('data chips: collection → analytics, own index → index, datastore → connect: ' + JSON.stringify(data.map((c) => [c.id, c.popup])));
const st = collectionStats([
	{ name: 'a.pdf', version: '1', status: 'ready', chunks: 10, ingested_at: '2026-11-01T10:00:00Z', provenance: 'trusted' },
	{ name: 'a.pdf', version: '2', status: 'ready', chunks: 30, ingested_at: '2026-11-20T10:00:00Z', provenance: 'trusted' },
	{ name: 'b.md', version: '1', status: 'error', chunks: 0, provenance: null }]);
if (st.documenti !== 3 || st.file !== 2 || st.chunks !== 40 || st.mediaChunks !== 13) fail('collectionStats: documents, files, chunks, mean: ' + JSON.stringify(st));
if (st.ultimo !== '2026-11-20T10:00:00Z' || st.top[0].version !== '2') fail('collectionStats: last ingestion, biggest first');
if (st.perStato.map(([k, v]) => `${k}=${v}`).join() !== 'ready=2,error=1') fail('collectionStats: by state');
if (st.perProvenienza.map(([k, v]) => `${k}=${v}`).join() !== 'trusted=2,non registrata=1') fail('collectionStats: by provenance');
if (collectionStats([]).mediaChunks !== 0) fail('collectionStats: an empty collection');
const an = readFileSync('src/lib/components/CollectionAnalytics.svelte', 'utf8');
if (!/getCollectionDocuments\(col, sc\)/.test(an) || !/\$: scope = `\$\{tier\}\/\$\{name\}`;/.test(an))
	fail('CollectionAnalytics: the documents are read through the room as scope');
if (!/getTopicIndexStatus\(tier, name\)/.test(an)) fail('CollectionAnalytics: the own index shows its indexing status');
if (!/<CollectionAnalytics \{tier\} \{name\} collection=\{chip\.id\} ownIndex=\{chip\.popup === 'index'\} \/>/.test(readFileSync('src/lib/components/ChipPopup.svelte', 'utf8')))
	fail('ChipPopup: a collection chip mounts the analytics');
const web = ROOM_LISTS.web;
const scope = { ingress: ['https://a.it/', 'mailfrom:x@y.it'], egress: ['https://b.it/', 'mailto:z@y.it'] };
if (listEntries(scope, web[0]).join() !== 'https://a.it/') fail('web sources are the https ingress entries');
// #782: the web has only its sources, no sites to authorise for writing.
if (web.length !== 1 || web.some((l) => l.dirs.includes('egress'))) fail('the web lists only its sources (no Destinazioni)');
if (web[0].all?.uri !== 'https:*' || web[0].all?.label !== 'Autorizza tutti') fail('«Autorizza tutti» on the web sources adds https:*');
const rl = readFileSync('src/lib/components/RoomList.svelte', 'utf8');
if (!/\{#if canEdit && all && !entries\.includes\(all\.uri\)\}/.test(rl) || !/dispatch\('add', all\.uri\)/.test(rl))
	fail('RoomList: the shortcut adds its entry, for an editor, until it is there');
const id = '1AbCdEfGhIjKlMnOp';
for (const raw of [`https://drive.google.com/drive/folders/${id}?usp=x`, `gdrive:folder/${id}`, ` ${id} `])
	if (driveFolderId(raw) !== id) fail('a Drive folder from ' + raw);
if (driveFolderId('ciao') !== null) fail('not a folder');

const page = readFileSync('src/routes/topics/[tier]/[name]/+page.svelte', 'utf8');
if (!/on:click=\{\(\) => apriChip\(c\)\}/.test(page)) fail('the chips open apriChip');
if (!/<ChipPopup \{tier\} \{name\} chip=\{chipAperto\} box=\{roomBox\} canEdit=\{isOwner \|\| \$isAdmin\}/.test(page))
	fail('the popup is mounted, editable by the owner or an admin');
const pop = readFileSync('src/lib/components/ChipPopup.svelte', 'utf8');
for (const [re, what] of [
	[/editTopicEgressScope\(/, 'the web lists are the room lists'],
	[/editDriveFolder\(tier, name, \{ action: 'add'/, 'a Drive folder is added'],
	[/editDriveFolder\(tier, name, \{ action: 'remove'/, 'a Drive folder is removed'],
	[/action: 'set_resource'/, 'a resource is added'],
	[/action: 'unset_resource'/, 'a resource is removed'],
	[/action: 'set_verb'/, 'a method is set'],
	[/<McpMethods /, 'the methods are listed']
]) if (!re.test(pop)) fail(what);
const meth = readFileSync('src/lib/components/McpMethods.svelte', 'utf8');
if (!/Consenti/.test(meth) || !/Chiedi/.test(meth) || !/Disabilita/.test(meth)) fail('allow / ask / disable per method');
const api = readFileSync('../orchestrator/server/api/topic_data.py', 'utf8');
if (!/"set_verb"/.test(api)) fail('the orchestrator lets set_verb through');

console.log('chip popups: mail, web, Drive, resources, methods, collection analytics by connection type ✓');

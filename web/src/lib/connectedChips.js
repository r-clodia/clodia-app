/**
 * What a room has connected through 🔌 — its authorised MCPs and the data
 * imported into the topic — as the chips of the chat input's button row
 * (owner, 24 Nov 2026). Pure, in `.js` so the guard script can execute it.
 */

/** @typedef {'mail' | 'web' | 'drive' | 'resources' | 'methods' | 'collection' | 'index' | 'connect'} ChipPopup */
/** @typedef {{ kind: 'mcp' | 'mail' | 'rag' | 'datastore', id: string, label: string, title: string, icon: string, popup: ChipPopup }} Chip */

/**
 * Which popup a chip opens (owner, 30 Nov 2026, clodia-platform#779): the
 * mailbox's lists, the web's lists, Google's linked folders, an MCP's
 * resources when its verbs act on one (transitive), or its methods with
 * allow / ask / disable (intransitive). A capability with no agent verb and
 * the imported data open «Connetti», as before.
 * @param {string} kind
 * @param {string} id
 * @param {{ transitive?: boolean, agent_verbs?: boolean } | undefined} entry
 * @returns {ChipPopup}
 */
export function chipPopup(kind, id, entry) {
	if (kind === 'mail') return 'mail';
	// The room-wide Email capability (no mailbox connected): its chip opens the
	// room's senders and recipients too, not «Connetti» (owner, 3 Dec 2026,
	// clodia-platform#790).
	if (kind === 'mcp' && id === 'email') return 'mail';
	if (kind !== 'mcp') return 'connect';
	if (id === 'web') return 'web';
	if (id === 'google') return 'drive';
	if (entry && entry.agent_verbs === false) return 'connect';
	return entry && entry.transitive ? 'resources' : 'methods';
}

const ICON = { mcp: '🧩', mail: '✉️', rag: '📚', datastore: '🗄' };
const KIND = { mcp: 'MCP', mail: 'Casella', rag: 'RAG', datastore: 'DB' };

/** A mailbox the room connects (clodia-platform#734): `mailbox:<account>`.
 * @param {string} id */
export const isMailboxKey = (id) => String(id).startsWith('mailbox:');

/** `assetti-contabili/contabilita:studio-davidecarboni` → `studio-davidecarboni`;
 *  `tomato-pack/clienti` → `clienti`: the part a person recognises.
 * @param {string} name */
export function shortDataName(name) {
	const n = String(name || '');
	const afterColon = n.includes(':') ? n.slice(n.lastIndexOf(':') + 1) : n;
	return afterColon.includes('/') ? afterColon.slice(afterColon.lastIndexOf('/') + 1) : afterColon;
}

/** `SEAL-2/moneyviz-2026` → `moneyviz-2026`.
 * @param {string} topic */
function codeName(topic) {
	const i = topic.indexOf('/');
	return i >= 0 ? topic.slice(i + 1) : topic;
}

/**
 * The name a person reads for an imported resource. A topic's RAG index
 * (`topic-fee7cb30`) reads as that topic's CODE NAME: this topic's own when it
 * is its index, the catalog's `topic` for another topic's index (admins get
 * it). Anything else: the short data name.
 * @param {{ kind: string, name: string }} imp
 * @param {Record<string, { topic?: string }>} byName  catalog entries by name
 * @param {string} ownIndex   this topic's own index collection
 * @param {string} ownName    this topic's code name
 */
export function importLabel(imp, byName, ownIndex, ownName) {
	if (imp.kind === 'rag' && ownIndex && imp.name === ownIndex && ownName) return ownName;
	const e = byName[imp.name];
	if (imp.kind === 'rag' && e && e.topic) return codeName(e.topic);
	return shortDataName(imp.name);
}

/**
 * @param {{ mcp?: Record<string, unknown>, mcp_catalogue?: Record<string, { label?: string, transitive?: boolean, agent_verbs?: boolean }> } | null} box
 * @param {ReadonlyArray<{ kind: string, name: string }> | null | undefined} imports
 * @param {ReadonlyArray<{ name: string, topic?: string }>} [catalog]  the data catalog entries
 * @param {string} [ownIndex]  this topic's own index collection
 * @param {string} [ownName]   this topic's code name
 * @returns {Chip[]}
 */
export function connectedChips(box, imports, catalog, ownIndex = '', ownName = '') {
	/** @type {Record<string, { topic?: string }>} */
	const byName = {};
	for (const e of catalog || []) byName[e.name] = e;
	/** @type {Chip[]} */
	const out = [];
	const cat = (box && box.mcp_catalogue) || {};
	const ids = Object.keys((box && box.mcp) || {}).sort();
	// With mailboxes connected (#734) the old room-wide Email capability says
	// nothing more: its chip would read as a second, vaguer mailbox.
	const withMailboxes = ids.some(isMailboxKey);
	for (const id of ids) {
		if (withMailboxes && id === 'email') continue;
		const label = (cat[id] && cat[id].label) || (isMailboxKey(id) ? id.slice('mailbox:'.length) : id);
		const kind = isMailboxKey(id) ? 'mail' : 'mcp';
		out.push({ kind, id, label, title: `${KIND[kind]} · ${label}`,
			icon: id === 'email' ? ICON.mail : ICON[kind],
			popup: chipPopup(kind, id, cat[id]) });
	}
	/** @type {Chip[]} */
	const data = [];
	for (const i of imports || []) {
		const kind = i.kind === 'rag' ? 'rag' : 'datastore';
		const label = importLabel(i, byName, ownIndex, ownName);
		const title = label === shortDataName(i.name) ? `${KIND[kind]} · ${i.name}`
			: `${KIND[kind]} · indice del topic ${label} (${i.name})`;
		// A RAG collection opens its analytics (#786): the room's own index its
		// indexing status, an imported one its documents and chunks.
		/** @type {ChipPopup} */
		const popup = kind !== 'rag' ? 'connect' : i.name === ownIndex ? 'index' : 'collection';
		data.push({ kind, id: i.name, label, title, icon: ICON[kind], popup });
	}
	// By the name a person reads, not by the technical id.
	data.sort((a, b) => a.label.localeCompare(b.label));
	return [...out, ...data];
}

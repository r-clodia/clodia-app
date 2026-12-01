/**
 * The room's lists, by tool (clodia-platform#662): which entries of the room's
 * egress (out) and ingress (in) lists belong to which connection. Shared by
 * the sidebar's Strumenti panel and the composer chip popups (#779), so the two
 * never describe the lists differently. Plain JS: the guards import it.
 */

/** @typedef {'egress' | 'ingress'} Dir */
/** @typedef {{ title: string, hint?: string, dirs: Dir[], schemes: string[], scheme: string, placeholder: string, all?: { label: string, uri: string } }} ListDef */

/** @type {Record<string, ListDef[]>} */
export const ROOM_LISTS = {
	web: [
		// Only the sources (owner, 1 Dec 2026, clodia-platform#782): the web MCP
		// reads, so there are no sites to authorise for writing.
		{ title: 'Fonti', dirs: ['ingress'], schemes: ['https', 'http'], scheme: '',
			hint: 'Siti letti senza conferma. https:* = tutto il web, solo in lettura.',
			placeholder: 'https://sito.it/ oppure https:*',
			// One click for the whole web (owner, 1 Dec 2026, #782).
			all: { label: 'Autorizza tutti', uri: 'https:*' } }
	],
	email: [
		{ title: 'Mittenti', dirs: ['ingress'], schemes: ['mailfrom'], scheme: 'mailfrom',
			hint: 'La loro posta arriva in questo canale.', placeholder: 'nome@dominio.it oppure *@dominio.it' },
		{ title: 'Destinatari', dirs: ['egress'], schemes: ['mailto'], scheme: 'mailto',
			hint: 'Indirizzi a cui si scrive senza conferma.', placeholder: 'nome@dominio.it oppure *@dominio.it' }
	],
	whatsapp: [
		{ title: 'Gruppi e contatti', dirs: ['ingress', 'egress'], schemes: ['wa'], scheme: 'wa',
			placeholder: 'numero (+39…) o id del gruppo' }
	]
};

/** `https://x` → `https`.
 * @param {string} u */
export const schemeOf = (u) => String(u).split(':')[0].toLowerCase();

/** The entries of `scope` that belong to `def`, both directions merged.
 * @param {{ egress?: string[], ingress?: string[] } | null} scope
 * @param {ListDef} def
 * @returns {string[]} */
export function listEntries(scope, def) {
	const seen = new Set();
	for (const d of def.dirs)
		for (const u of (scope && scope[d]) || []) if (def.schemes.includes(schemeOf(u))) seen.add(u);
	return [...seen];
}

/** A Drive folder from what a person pastes: a folder URL, a `gdrive:folder/`
 * URI or a bare id. Null when it is none of these.
 * @param {string} raw @returns {string | null} */
export function driveFolderId(raw) {
	const s = String(raw || '').trim();
	const url = s.match(/\/folders\/([A-Za-z0-9_-]{10,})/);
	if (url) return url[1];
	const uri = s.match(/^gdrive:folder\/([A-Za-z0-9_-]{10,})$/);
	if (uri) return uri[1];
	return /^[A-Za-z0-9_-]{10,}$/.test(s) ? s : null;
}

/**
 * The room's mail lists for the ✉️ chip's popup (owner, 29 Nov 2026): the
 * senders the courier delivers from (`mailfrom:` in the room's ingress list)
 * and the recipients the room may write to (`mailto:` in its egress list).
 * Pure, in `.js` so the guard script can execute it.
 */

/** @param {string[] | null | undefined} uris @param {string} scheme */
function entries(uris, scheme) {
	const p = `${scheme}:`;
	return [...new Set((uris || []).filter((u) => String(u).toLowerCase().startsWith(p))
		.map((u) => String(u).slice(p.length).trim().toLowerCase()))].sort();
}

/**
 * @param {{ ingress?: string[], egress?: string[] } | null | undefined} scope
 * @returns {{ senders: string[], recipients: string[] }}
 */
export function mailLists(scope) {
	return { senders: entries(scope?.ingress, 'mailfrom'), recipients: entries(scope?.egress, 'mailto') };
}

/**
 * The room's subscribed contacts (clodia-platform#791): ONE list in both
 * directions — the `mailfrom:` and `mailto:` entries together, by address.
 * The courier delivers their mail from the connected mailboxes, and a room
 * whose mailbox may send writes to them without asking (a domain contact,
 * `*@acme.it`, only receives).
 * @param {{ ingress?: string[], egress?: string[] } | null | undefined} scope
 * @returns {string[]}
 */
export function contacts(scope) {
	const { senders, recipients } = mailLists(scope);
	return [...new Set([...senders, ...recipients])].sort();
}

/** The list entries that make `value` a contact: removing a contact removes
 * both, wherever it is written.
 * @param {string} value @returns {{ direction: 'ingress' | 'egress', uri: string }[]} */
export function contactEntries(value) {
	const v = String(value || '').trim().toLowerCase();
	/** @type {{ direction: 'ingress' | 'egress', uri: string }[]} */
	const out = [{ direction: 'ingress', uri: `mailfrom:${v}` }];
	if (!v.startsWith('*@')) out.push({ direction: 'egress', uri: `mailto:${v}` });
	return out;
}

/** The global recipients (`mailto:` in the global egress list), read-only here.
 * @param {string[] | null | undefined} egressAllow */
export function globalRecipients(egressAllow) {
	return entries(egressAllow, 'mailto');
}

const ADDR = /^[^@\s,;<>*]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;
const DOMAIN = /^\*@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

/**
 * A typed entry as a list URI, or an error. A sender may be a whole domain
 * (`*@acme.it`); a recipient is one address.
 * @param {'sender' | 'recipient'} kind
 * @param {string} raw
 * @returns {{ uri: string } | { error: string }}
 */
export function entryUri(kind, raw) {
	const v = String(raw || '').trim().toLowerCase().replace(/^mail(from|to):/, '');
	if (kind === 'sender') {
		if (ADDR.test(v) || DOMAIN.test(v)) return { uri: `mailfrom:${v}` };
		return { error: 'un indirizzo (nome@dominio.it) o un dominio intero (*@dominio.it)' };
	}
	if (ADDR.test(v)) return { uri: `mailto:${v}` };
	return { error: 'un solo indirizzo email (nome@dominio.it)' };
}

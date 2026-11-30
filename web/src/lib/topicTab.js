/**
 * Topic chats open in a dedicated tab, without the app's navbar
 * (clodia-platform#777). The main window or tab is "Home": it keeps the full
 * shell, and it is the way back to the navbar.
 *
 * Every place that opens a topic's chat goes through this module; a guard
 * (`scripts/check-topic-tab.mjs`) fails on a chat link built anywhere else.
 * A topic tab is `/topics/<tier>/<name>?tab=1`: the layout renders it without
 * the sidebar. Its window name is `topic:<tier>/<name>`, so a browser brings
 * an already open tab forward instead of opening a second one; the desktop app
 * does the same in its new-window handler.
 *
 * Plain JS with JSDoc types, like `databases.js`: the guards import it with
 * Node, which cannot load TypeScript.
 */

/** The topic's chat route, as the router knows it.
 * @param {string} tier @param {string} name @returns {string} */
export function topicPath(tier, name) {
	return `/topics/${encodeURIComponent(tier)}/${encodeURIComponent(name)}`;
}

/** The URL of the topic's dedicated tab, optionally at a message.
 * @param {string} tier @param {string} name @param {string} [messageId] @returns {string} */
export function topicTabHref(tier, name, messageId) {
	const href = `${topicPath(tier, name)}?tab=1`;
	return messageId ? `${href}#m-${encodeURIComponent(messageId)}` : href;
}

/** The window name of the topic's tab: one tab per topic.
 * @param {string} tier @param {string} name @returns {string} */
export function topicTabTarget(tier, name) {
	return `topic:${tier}/${name}`;
}

/** This page is a topic tab: a topic chat opened with `tab=1`.
 * @param {URL} url @returns {boolean} */
export function isTopicTab(url) {
	return url.searchParams.get('tab') === '1' && /^\/topics\/[^/]+\/[^/]+\/?$/.test(url.pathname);
}

/** Open (or bring forward) the topic's tab. Call it from a click handler.
 * @param {string} tier @param {string} name @param {string} [messageId] */
export function openTopicTab(tier, name, messageId) {
	const opened = window.open(topicTabHref(tier, name, messageId), topicTabTarget(tier, name));
	// Blocked (no user gesture): open the chat here, in the full shell, so the
	// navbar is never lost.
	if (!opened) window.location.assign(topicPath(tier, name));
}

/**
 * For chats known only after a request (a new channel, a DM): the tab is
 * opened at once, inside the click, and pointed at the topic when `resolve`
 * returns. Browsers and WebKit block a `window.open` that happens after an
 * `await`. If the tab could not be opened, the chat opens here in the full
 * shell; if `resolve` fails, the empty tab is closed and the error rethrown.
 * @param {() => Promise<{ tier: string, name: string }>} resolve
 * @returns {Promise<void>}
 */
export async function openTopicTabAfter(resolve) {
	const tab = window.open('about:blank', '_blank');
	/** @type {{ tier: string, name: string }} */
	let topic;
	try {
		topic = await resolve();
	} catch (e) {
		tab?.close();
		throw e;
	}
	if (tab) tab.location.href = topicTabHref(topic.tier, topic.name);
	else window.location.assign(topicPath(topic.tier, topic.name));
}

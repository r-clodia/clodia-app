/**
 * The numbers of a RAG collection, for the analytics popup of its composer
 * chip (owner, 1 Dec 2026, clodia-platform#786). Pure, in `.js`: the guard
 * `check-chip-popups.mjs` executes it.
 *
 * A document is one (name, version) the collection holds; a file is a name,
 * whatever its versions. Chunks are what retrieval searches.
 */

/** @typedef {{ name: string, version: string, status: string, chunks: number,
 *   ingested_at?: string | null, provenance?: string | null, source?: string | null,
 *   source_url?: string | null }} Doc */

/**
 * @param {Doc[]} docs
 * @returns {{ documenti: number, file: number, chunks: number, mediaChunks: number,
 *   perStato: [string, number][], perProvenienza: [string, number][],
 *   ultimo: string | null, top: Doc[] }}
 */
export function collectionStats(docs) {
	const list = docs || [];
	/** @type {Record<string, number>} */
	const stato = {};
	/** @type {Record<string, number>} */
	const prov = {};
	let chunks = 0;
	let ultimo = null;
	const nomi = new Set();
	for (const d of list) {
		nomi.add(d.name);
		chunks += Number(d.chunks) || 0;
		const s = d.status || 'sconosciuto';
		stato[s] = (stato[s] || 0) + 1;
		const p = d.provenance || 'non registrata';
		prov[p] = (prov[p] || 0) + 1;
		if (d.ingested_at && (!ultimo || d.ingested_at > ultimo)) ultimo = d.ingested_at;
	}
	const ord = (/** @type {Record<string, number>} */ o) =>
		Object.entries(o).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
	return {
		documenti: list.length,
		file: nomi.size,
		chunks,
		mediaChunks: list.length ? Math.round(chunks / list.length) : 0,
		perStato: ord(stato),
		perProvenienza: ord(prov),
		ultimo,
		top: [...list].sort((a, b) => (Number(b.chunks) || 0) - (Number(a.chunks) || 0)
			|| a.name.localeCompare(b.name))
	};
}

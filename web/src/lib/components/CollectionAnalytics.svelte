<script lang="ts">
	/**
	 * Analytics of a RAG collection active in the room, from its composer chip
	 * (owner, 1 Dec 2026, clodia-platform#786): documents, files, chunks, their
	 * state and provenance, the last ingestion, the biggest documents.
	 *
	 * - An imported collection: its documents, read through the room as scope
	 *   (`?scope=<tier>/<name>`), so a participant who is not an admin sees what
	 *   the room imports and nothing else.
	 * - The room's own index: the gateway never lists it as a collection
	 *   («si consulta dal topic»), so its numbers are the indexing status:
	 *   files indexed of those expected, the last pass, messages since when.
	 */
	import { getCollectionDocuments, getTopicIndexStatus, apiErrorDetail,
		type RagDocument, type TopicIndexStatus } from '$lib/api/client';
	import { collectionStats } from '$lib/collectionStats.js';

	export let tier: string;
	export let name: string;
	export let collection: string;
	/** The room's own index (`meta.index.collection`). */
	export let ownIndex = false;

	let docs: RagDocument[] | null = null;
	let index: TopicIndexStatus | null = null;
	let err = '';

	$: scope = `${tier}/${name}`;
	$: void load(collection, ownIndex, scope);

	async function load(col: string, own: boolean, sc: string) {
		err = '';
		docs = null;
		index = null;
		try {
			if (own) index = await getTopicIndexStatus(tier, name);
			else docs = (await getCollectionDocuments(col, sc)).documents ?? [];
		} catch (e) {
			err = apiErrorDetail(e);
		}
	}

	$: st = docs ? collectionStats(docs) : null;
	const n = (x: number) => x.toLocaleString('it-IT');
	const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString('it-IT') : '—');
	$: href = `/databases/collection/${encodeURIComponent(collection)}?scope=${encodeURIComponent(scope)}`;
</script>

<div class="analytics">
	{#if err}
		<p class="err" role="alert">{err}</p>
	{:else if ownIndex}
		{#if !index}
			<p class="muted">Carico…</p>
		{:else}
			<div class="kpis">
				<div class="kpi"><span class="v">{index.on ? 'attivo' : 'spento'}</span><span class="l">indicizzazione</span></div>
				<div class="kpi"><span class="v">{index.progress ? n(index.progress.indexed) : '—'}</span><span class="l">file indicizzati</span></div>
				<div class="kpi"><span class="v">{index.progress ? n(index.progress.expected) : '—'}</span><span class="l">file attesi</span></div>
			</div>
			<dl>
				<dt>Ultimo passaggio</dt><dd>{when(index.progress?.at)}</dd>
				<dt>Messaggi indicizzati dal</dt><dd>{when(index.since)}</dd>
				<dt>Lavoro</dt><dd>{index.job?.state ?? '—'}{index.job?.total ? ` · ${index.job.done ?? 0}/${index.job.total}` : ''}{index.job?.error ? ` · ${index.job.error}` : ''}</dd>
				<dt>Collection</dt><dd><code>{collection}</code></dd>
			</dl>
			<p class="muted">L'indice del topic raccoglie i file del canale (Drive collegato compreso) e i messaggi; si consulta da qui, non dalla pagina Database.</p>
		{/if}
	{:else if !st}
		<p class="muted">Carico…</p>
	{:else}
		<div class="kpis">
			<div class="kpi"><span class="v">{n(st.documenti)}</span><span class="l">documenti</span></div>
			<div class="kpi"><span class="v">{n(st.file)}</span><span class="l">file</span></div>
			<div class="kpi"><span class="v">{n(st.chunks)}</span><span class="l">chunk</span></div>
			<div class="kpi"><span class="v">{n(st.mediaChunks)}</span><span class="l">chunk per documento</span></div>
		</div>
		<dl>
			<dt>Ultima ingestione</dt><dd>{when(st.ultimo)}</dd>
			<dt>Stato</dt><dd>{st.perStato.map(([k, v]) => `${k} ${v}`).join(' · ') || '—'}</dd>
			<dt>Provenienza</dt><dd>{st.perProvenienza.map(([k, v]) => `${k} ${v}`).join(' · ') || '—'}</dd>
		</dl>
		{#if st.top.length}
			<div class="table-wrap"><table>
				<thead><tr><th>Documento</th><th>Versione</th><th class="num">Chunk</th><th>Stato</th><th>Ingerito</th></tr></thead>
				<tbody>
					{#each st.top as d (d.name + '@' + d.version)}
						<tr>
							<td class="doc" title={d.source_url || d.name}>{d.name}</td>
							<td>{d.version}</td>
							<td class="num">{n(d.chunks)}</td>
							<td>{d.status}</td>
							<td>{when(d.ingested_at)}</td>
						</tr>
					{/each}
				</tbody>
			</table></div>
		{:else}
			<p class="muted">La collection è vuota.</p>
		{/if}
		<a class="open" {href}>Apri la collection ↗</a>
	{/if}
</div>

<style>
	.analytics { display: flex; flex-direction: column; gap: 12px; }
	.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px; }
	.kpi { display: flex; flex-direction: column; gap: 2px; padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px; }
	.kpi .v { font-size: 18px; font-weight: 700; }
	.kpi .l { font-size: 11px; color: var(--fg-muted); }
	dl { display: grid; grid-template-columns: max-content 1fr; gap: 4px 12px; margin: 0; font-size: 12px; }
	dt { color: var(--fg-muted); }
	dd { margin: 0; overflow-wrap: anywhere; }
	.table-wrap { max-height: 320px; overflow: auto; }
	table { width: 100%; border-collapse: collapse; font-size: 12px; }
	thead th { text-align: left; font-weight: 600; color: var(--fg-muted); border-bottom: 1px solid var(--border); padding: 4px 6px; }
	tbody td { border-bottom: 1px solid var(--border); padding: 4px 6px; vertical-align: top; }
	td.doc { overflow-wrap: anywhere; }
	.num { text-align: right; white-space: nowrap; }
	.open { align-self: flex-start; font-size: 12px; }
	.muted { color: var(--fg-muted); font-size: 12px; margin: 0; }
	.err { color: #dc2626; font-size: 12px; margin: 0; }
</style>

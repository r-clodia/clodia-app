<script lang="ts">
	/**
	 * What a connection chip of the composer opens (owner, 30 Nov 2026,
	 * clodia-platform#779), by the chip's `popup`:
	 * - `web`: the room's Fonti (ingress) — no write list since #782;
	 * - `drive`: the Drive folders linked to the room;
	 * - `resources`: an MCP whose verbs act on resources: its resource rows,
	 *   plus «Metodi» for the verbs that act on none;
	 * - `methods`: an MCP whose verbs act on no resource: its methods with
	 *   allow / ask / disable.
	 * The editors are the sidebar's own (`RoomList`, `McpResources`, the lists of
	 * `$lib/roomLists.js`), not copies. Changes are the owner's (or an admin's):
	 * the routes check it, here the controls are only hidden.
	 */
	import { createEventDispatcher, onMount } from 'svelte';
	import {
		apiErrorDetail, editDriveFolder, editTopicEgressScope, getTopicEgressScope, setChannelMcp,
		type McpEffect, type McpToolAction, type Toolbox, type UriLabelInfo
	} from '$lib/api/client';
	import type { Chip } from '$lib/connectedChips';
	import CollectionAnalytics from '$lib/components/CollectionAnalytics.svelte';
	import McpMethods from '$lib/components/McpMethods.svelte';
	import McpResources from '$lib/components/McpResources.svelte';
	import RoomList from '$lib/components/RoomList.svelte';
	import UriLabel from '$lib/components/UriLabel.svelte';
	import { ROOM_LISTS, driveFolderId, listEntries } from '$lib/roomLists.js';
	import { toastError, toastSuccess } from '$lib/stores/toasts';

	export let tier: string;
	export let name: string;
	export let chip: Chip;
	export let box: Toolbox | null;
	export let canEdit = false;

	const dispatch = createEventDispatcher<{ changed: void }>();
	let scope: { egress: string[]; ingress: string[]; labels?: Record<string, UriLabelInfo> } | null = null;
	let busy = false;
	let nuovaCartella = '';

	$: mcp = box?.mcp_catalogue?.[chip.id];
	$: entry = box?.mcp?.[chip.id];
	$: mixed = !!mcp?.verbs_detail?.some((v) => v.transitive) && !!mcp?.verbs_detail?.some((v) => !v.transitive);

	async function loadScope() {
		try {
			scope = await getTopicEgressScope(tier, name);
		} catch {
			scope = null;          // labels and web lists only: the rest still works
		}
	}
	onMount(() => void loadScope());

	async function run(what: string, fn: () => Promise<unknown>) {
		if (busy) return;
		busy = true;
		try {
			await fn();
			dispatch('changed');
		} catch (e) {
			toastError(what, apiErrorDetail(e));
		} finally {
			busy = false;
		}
	}

	const listAct = (dirs: ('egress' | 'ingress')[], action: 'allow' | 'revoke', uri: string) =>
		run('Liste del canale', async () => {
			for (const d of dirs) {
				if (action === 'revoke' && !(scope?.[d] ?? []).includes(uri)) continue;
				await editTopicEgressScope(tier, name, d, action, uri);
			}
			await loadScope();
		});

	const mcpAct = (body: McpToolAction, what = chip.label) => run(what, () => setChannelMcp(tier, name, body));

	function addFolder() {
		const id = driveFolderId(nuovaCartella);
		if (!id) { toastError('Cartella non valida', 'Incolla il link della cartella Drive o il suo id'); return; }
		void run('Cartelle Drive', async () => {
			await editDriveFolder(tier, name, { action: 'add', folder: id });
			nuovaCartella = '';
			toastSuccess('Cartella collegata');
		});
	}
	const removeFolder = (mount: string) => run('Cartelle Drive', () => editDriveFolder(tier, name, { action: 'remove', mount }));
	const setVerb = (verb: string, effect: McpEffect) => mcpAct({ action: 'set_verb', mcp: chip.id, verb, effect }, 'Metodi');
</script>

<div class="chip-popup">
	{#if chip.popup === 'collection' || chip.popup === 'index'}
		<!-- A RAG collection: its analytics (#786); read-only for everyone. -->
		<CollectionAnalytics {tier} {name} collection={chip.id} ownIndex={chip.popup === 'index'} />
	{:else if chip.popup === 'web'}
		{#each ROOM_LISTS.web as l (l.title)}
			<RoomList title={l.title} hint={l.hint} entries={listEntries(scope, l)} labels={scope?.labels}
				scheme={l.scheme} placeholder={l.placeholder} all={l.all} {canEdit} {busy}
				on:add={(e) => void listAct(l.dirs, 'allow', e.detail)}
				on:remove={(e) => void listAct(l.dirs, 'revoke', e.detail)} />
		{/each}
	{:else if chip.popup === 'drive'}
		<p class="hint">Le cartelle Drive collegate a questo canale: gli agenti lavorano solo dentro di esse.</p>
		<ul class="folders">
			{#each box?.drive_folders ?? [] as f (f.mount)}
				<li><UriLabel uri={f.uri} labels={scope?.labels} />
					{#if canEdit}<button type="button" class="x" title="Scollega" disabled={busy}
						on:click={() => void removeFolder(f.mount)}>✕</button>{/if}</li>
			{:else}
				{#each box?.linked_folders ?? [] as u (u)}
					<li><UriLabel uri={u} labels={scope?.labels} /></li>
				{:else}
					<li class="muted">Nessuna cartella collegata.</li>
				{/each}
			{/each}
		</ul>
		{#if canEdit}
			<form class="add" on:submit|preventDefault={addFolder}>
				<input bind:value={nuovaCartella} placeholder="Link della cartella Drive o id" disabled={busy} />
				<button type="submit" disabled={busy || !nuovaCartella.trim()}>Collega</button>
			</form>
		{/if}
	{:else if mcp && entry}
		{#if chip.popup === 'resources'}
			<h3>Risorse</h3>
			<McpResources {mcp} rows={entry.resources ?? []} {canEdit} {busy}
				on:set={(e) => void mcpAct({ action: 'set_resource', mcp: chip.id, uri: e.detail.uri, effect: e.detail.effect })}
				on:unset={(e) => void mcpAct({ action: 'unset_resource', mcp: chip.id, uri: e.detail.uri })} />
			{#if mixed}
				<h3>Metodi</h3>
				<McpMethods {mcp} overrides={entry.verbs ?? {}} onlyIntransitive {canEdit} {busy}
					on:set={(e) => void setVerb(e.detail.verb, e.detail.effect)} />
			{/if}
		{:else}
			<McpMethods {mcp} overrides={entry.verbs ?? {}} {canEdit} {busy}
				on:set={(e) => void setVerb(e.detail.verb, e.detail.effect)} />
		{/if}
	{:else}
		<p class="muted">{chip.label} non risulta più collegato a questo canale.</p>
	{/if}
	{#if !canEdit}<p class="muted ro">Solo il proprietario del canale può modificare.</p>{/if}
</div>

<style>
	.chip-popup { display: flex; flex-direction: column; gap: 12px; }
	h3 { margin: 4px 0 0; font-size: .95rem; }
	.hint, .muted { color: var(--fg-muted); font-size: .9rem; margin: 0; }
	.folders { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
	.folders li { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
	.x { background: transparent; border: none; color: var(--fg-muted); cursor: pointer; }
	.add { display: flex; gap: 8px; }
	.add input { flex: 1; min-width: 0; }
	.ro { font-style: italic; }
</style>

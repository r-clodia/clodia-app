<script lang="ts">
	/*
	 * The RAG engine (clodia-platform#769): the built-in one (SQLite +
	 * sqlite-vec, the e5-small model downloaded on first enable) and remote
	 * rag-search servers, each serving the collections listed for it. A
	 * remote's token goes to the vault and is never shown again.
	 */
	import { onDestroy, onMount } from 'svelte';
	import {
		ApiError, getRagStatus, removeRagRemote, setRagBuiltin, setRagRemote, type RagStatus
	} from '$lib/api/client';
	import { toastError, toastSuccess } from '$lib/stores/toasts';

	let status: RagStatus | null = null;
	let loadError = '';
	let busy = false;
	let rid = '';
	let url = '';
	let collections = '';
	let token = '';
	let timer: ReturnType<typeof setTimeout> | null = null;

	const MODEL: Record<string, string> = {
		ready: 'pronto', downloading: 'download in corso…', error: 'errore', absent: 'non scaricato'
	};

	async function load() {
		try {
			status = await getRagStatus();
			loadError = '';
		} catch (e) {
			loadError = e instanceof ApiError ? e.message : String(e);
		}
		if (timer) clearTimeout(timer);
		if (status?.model === 'downloading') timer = setTimeout(load, 3000);
	}

	function message(e: unknown) {
		return e instanceof ApiError ? e.message : String(e);
	}

	async function toggle() {
		if (!status) return;
		busy = true;
		try {
			status = await setRagBuiltin(!status.builtin);
			toastSuccess('RAG integrato', status.builtin ? 'attivo: il modello si scarica in background' : 'disattivato');
			await load();
		} catch (e) { toastError('RAG integrato', message(e)); }
		finally { busy = false; }
	}

	async function addRemote() {
		busy = true;
		try {
			const body: { id: string; url: string; collections: string[]; token?: string } = {
				id: rid.trim(), url: url.trim(),
				collections: collections.split(',').map((c) => c.trim()).filter(Boolean)
			};
			if (token.trim()) body.token = token.trim();
			status = await setRagRemote(body);
			toastSuccess('Server RAG remoto', `${body.id} salvato`);
			rid = url = collections = token = '';
			await load();
		} catch (e) { toastError('Server RAG remoto', message(e)); }
		finally { busy = false; }
	}

	async function drop(id: string) {
		busy = true;
		try {
			status = await removeRagRemote(id);
			toastSuccess('Server RAG remoto', `${id} rimosso`);
		} catch (e) { toastError('Server RAG remoto', message(e)); }
		finally { busy = false; }
	}

	onMount(load);
	onDestroy(() => { if (timer) clearTimeout(timer); });
</script>

<section class="card rag" data-testid="rag-engine-panel">
	<header><h2>RAG</h2></header>
	{#if loadError}
		<p class="warn">Stato non disponibile: {loadError}</p>
	{:else if status}
		<ul class="facts">
			<li>
				RAG integrato: <strong class={status.builtin ? 'run-ok' : ''}>{status.builtin ? 'attivo' : 'spento'}</strong>
				· modello: <strong class={status.model === 'error' ? 'run-fail' : ''}>{MODEL[status.model] ?? status.model}</strong>
				{#if status.model_error}<span class="warn"> — {status.model_error}</span>{/if}
			</li>
		</ul>
		<button class="btn" on:click={toggle} disabled={busy}>{status.builtin ? 'Disattiva' : 'Attiva il RAG integrato'}</button>

		<h3>Server remoti</h3>
		{#if status.remotes.length}
			<ul class="remotes">
				{#each status.remotes as r (r.id)}
					<li>
						<strong>{r.id}</strong> · {r.url}
						{#if r.ok !== undefined}<span class={r.ok ? 'run-ok' : 'run-fail'}>{r.ok ? 'raggiungibile' : 'non risponde'}</span>{/if}
						· token {r.token === 'present' ? 'nel vault' : 'assente'}
						<br /><small>collection: {r.collections.join(', ') || '—'}</small>
						<button class="btn small" on:click={() => drop(r.id)} disabled={busy}>Rimuovi</button>
					</li>
				{/each}
			</ul>
		{:else}
			<p class="hint">Nessun server remoto: tutte le collection sono servite dal RAG integrato.</p>
		{/if}
		<form class="remote" on:submit|preventDefault={addRemote}>
			<label>Id <input type="text" bind:value={rid} placeholder="lab" required /></label>
			<label class="wide">URL <input type="url" bind:value={url} placeholder="https://rag.example" required /></label>
			<label class="wide">Collection (separate da virgola) <input type="text" bind:value={collections} placeholder="eu-normativa" /></label>
			<label>Token <input type="password" bind:value={token} autocomplete="off" placeholder="invariato se vuoto" /></label>
			<button class="btn" type="submit" disabled={busy}>Salva remoto</button>
		</form>
		<p class="hint">Una collection elencata per un remoto è servita solo da lui; il token resta nel vault del gateway.</p>
	{:else}
		<p>Caricamento…</p>
	{/if}
</section>

<style>
	.facts { margin: 0.5rem 0 0.8rem; padding-left: 1.1rem; }
	.remotes { padding-left: 1.1rem; }
	.remotes li { margin: 0.4rem 0; }
	.remote { display: flex; flex-wrap: wrap; gap: 0.6rem; align-items: flex-end; margin-top: 0.6rem; }
	.remote label { display: flex; flex-direction: column; font-size: 0.85rem; gap: 0.2rem; }
	.remote .wide { flex: 1 1 14rem; }
	.remote .wide input { width: 100%; }
	.small { font-size: 0.75rem; padding: 0.1rem 0.5rem; margin-left: 0.4rem; }
	.warn { color: var(--warn, #b45309); }
	.hint { font-size: 0.8rem; opacity: 0.8; margin-top: 0.6rem; }
	.run-ok { color: var(--ok, #15803d); }
	.run-fail { color: var(--danger, #b91c1c); }
	h3 { margin: 1rem 0 0.3rem; font-size: 0.95rem; }
</style>

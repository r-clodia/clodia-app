<script lang="ts">
	/**
	 * «Indicizza nel RAG» in the room header, next to 📭 (owner, 1 Dec 2026,
	 * clodia-platform#780). It was the last function of the sidebar's «Dati»
	 * section, which is gone: imports live in 🔌 Connetti and the composer
	 * chips, a DM's tier in the header's tier button.
	 *
	 * The room's toggle (clodia-platform#648) is OFF unless `on: true`. The
	 * status and its job come from the gateway; the meta is the fallback until
	 * the first answer. A running job is polled every 2 s, the periodic passes
	 * (#689) every 60 s; when a job ends the page reloads the meta (`changed`).
	 */
	import { createEventDispatcher, onDestroy } from 'svelte';
	import {
		apiErrorDetail,
		getTopicIndexStatus,
		setTopicIndex,
		type TopicIndexMeta,
		type TopicIndexStatus
	} from '$lib/api/client';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import { toastError, toastSuccess } from '$lib/stores/toasts';

	export let tier: string;
	export let name: string;
	/** `meta.index`: the fallback until the gateway answers. */
	export let topicIndex: TopicIndexMeta | undefined = undefined;
	/** Owner or admin: may switch it. */
	export let canEdit = false;

	const dispatch = createEventDispatcher<{ changed: void }>();

	let status: TopicIndexStatus | null = null;
	let busy = false;
	let confirmOff = false;
	let pollTimer: ReturnType<typeof setTimeout> | null = null;
	let destroyed = false;
	/** This toggle has seen a job running: when it ends, the meta reloads. */
	let wasRunning = false;

	$: on = status ? status.on : topicIndex?.on === true;
	$: job = status?.job;
	$: jobRunning = job?.state === 'indexing' || job?.state === 'deindexing';
	$: failed = !jobRunning && job?.state === 'error';
	$: progress = on ? (status?.progress ?? null) : null;
	$: passPending = !jobRunning && progress?.pending === true;
	$: working = jobRunning || passPending;
	$: count = jobRunning
		? (job?.total ? `${job?.done ?? 0}/${job.total}` : '')
		: passPending && progress ? `${progress.indexed}/${progress.expected}` : '';
	$: since = status?.since ? new Date(status.since).toLocaleString() : "momento dell'attivazione";
	$: detail = jobRunning
		? `${job?.state === 'indexing' ? 'Indicizzazione' : 'Deindicizzazione'} in corso${count ? ` · ${count}` : '…'}`
		: failed
			? `${on ? 'Indicizzazione' : 'Deindicizzazione'} non riuscita${job?.error ? `: ${job.error}` : ''}`
			: passPending && progress
				? `Indicizzazione in corso · ${progress.indexed}/${progress.expected} file; ultimo passaggio ${new Date(progress.at).toLocaleTimeString()}; messaggi dal ${since}`
				: on
					? progress
						? `Indicizzati ${progress.indexed}/${progress.expected} file del canale (Drive collegato compreso), ultimo controllo ${new Date(progress.at).toLocaleString()}; messaggi dal ${since}`
						: `File del canale in attesa del primo passaggio di indicizzazione; messaggi dal ${since}`
					: 'Spento: nulla di questo canale è nel RAG';
	$: action = !canEdit
		? ''
		: jobRunning
			? ' — attendi la fine del lavoro in corso'
			: failed
				? ' — clic per riprovare'
				: on ? ' — clic per togliere il canale dal RAG' : ' — clic per indicizzare il canale nel RAG';
	$: label = `Indicizza nel RAG: ${detail}${action}`;

	async function loadStatus() {
		if (pollTimer) clearTimeout(pollTimer);
		pollTimer = null;
		try {
			status = await getTopicIndexStatus(tier, name);
		} catch {
			// A transient error: keep the last state and try again below.
		}
		const running = status?.job?.state === 'indexing' || status?.job?.state === 'deindexing';
		if (running) {
			wasRunning = true;
			if (!destroyed) pollTimer = setTimeout(() => void loadStatus(), 2000);
		} else {
			if (wasRunning) {
				wasRunning = false;
				dispatch('changed');
			}
			if (status?.on && status?.progress?.pending && !destroyed)
				pollTimer = setTimeout(() => void loadStatus(), 60000);
		}
	}

	// One status per room: switching room reloads it, never a stale one.
	let loadedFor = '';
	$: if (`${tier}/${name}` !== loadedFor) {
		loadedFor = `${tier}/${name}`;
		status = null;
		wasRunning = false;
		void loadStatus();
	}

	onDestroy(() => {
		destroyed = true;
		if (pollTimer) clearTimeout(pollTimer);
	});

	async function switchIndex(enabled: boolean) {
		if (busy || jobRunning) return;
		busy = true;
		try {
			status = await setTopicIndex(tier, name, enabled);
			wasRunning = true;
			toastSuccess(enabled ? 'Indicizzazione avviata' : 'Deindicizzazione avviata');
		} catch (e) {
			toastError('Indice RAG del canale', apiErrorDetail(e));
		} finally {
			busy = false;
		}
		void loadStatus();
	}

	function click() {
		if (!canEdit || busy || jobRunning) return;
		if (failed) void switchIndex(on);
		else if (on) confirmOff = true;
		else void switchIndex(true);
	}

	async function confirmDisable() {
		await switchIndex(false);
		confirmOff = false;
	}
</script>

<button type="button" class="rag-toggle" class:on class:working class:failed
	class:readonly={!canEdit} disabled={busy || (canEdit && jobRunning)}
	aria-pressed={canEdit ? on : undefined} title={label} aria-label={label}
	on:click={click}>
	{#if working}<span class="spinner" aria-hidden="true"></span>{/if}
	RAG{#if failed} ⚠{/if}{#if count}<span class="count">{count}</span>{/if}
</button>

<ConfirmDialog
	open={confirmOff}
	title="Togliere il canale dal RAG?"
	message="Tutti i contenuti di questo canale (file, Drive collegato e messaggi) vengono tolti dal RAG e gli agenti non potranno più cercarvi. Riattivando, i file vengono reindicizzati ma i messaggi solo da quel momento in poi."
	confirmLabel="Togli dal RAG"
	destructive
	loading={busy}
	on:confirm={confirmDisable}
	on:cancel={() => (confirmOff = false)}
/>

<style>
	.rag-toggle {
		display: inline-flex; align-items: center; gap: 4px; flex-shrink: 0;
		font: inherit; font-size: 10px; font-weight: 700; line-height: 1;
		padding: 3px 7px; border-radius: 999px; cursor: pointer; white-space: nowrap;
		background: transparent; color: var(--fg-muted); border: 1px dashed var(--border);
	}
	.rag-toggle.on { color: #a855f7; border: 1px solid rgba(168, 85, 247, 0.6); background: rgba(168, 85, 247, 0.1); }
	.rag-toggle.failed { color: #dc2626; border-color: rgba(220, 38, 38, 0.6); }
	.rag-toggle.readonly { cursor: default; }
	.rag-toggle:hover:not(:disabled):not(.readonly) { border-color: var(--accent); }
	.rag-toggle:disabled { opacity: .6; cursor: default; }
	.count { font-weight: 400; }
	.spinner { width: 8px; height: 8px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin .8s linear infinite; }
	@keyframes spin { to { transform: rotate(360deg); } }
</style>

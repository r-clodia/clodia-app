<script lang="ts">
	/**
	 * The ✉️ chip's popup (owner, 29 Nov 2026): who the room listens to by mail
	 * and who it may write to, with add and remove. The lists are the room's
	 * own (`mailfrom:` in, `mailto:` out); the global recipients are shown
	 * read-only. Changing them is the room owner's (or an admin's): the route
	 * checks it, the page only hides the buttons.
	 */
	import { createEventDispatcher, onMount } from 'svelte';
	import { apiErrorDetail, editTopicEgressScope, getEgressWhitelist, getTopicEgressScope } from '$lib/api/client';
	import { entryUri, globalRecipients, mailLists } from '$lib/mailLists.js';
	import { toastError, toastSuccess } from '$lib/stores/toasts';

	export let tier: string;
	export let name: string;
	/** The mailboxes the room connects, by address (from the chips). */
	export let mailboxes: string[] = [];
	export let canEdit = false;

	const dispatch = createEventDispatcher<{ changed: void }>();
	let senders: string[] = [];
	let recipients: string[] = [];
	let globali: string[] = [];
	let err = '';
	let busy = '';
	let nuovoMittente = '';
	let nuovoDestinatario = '';

	async function load() {
		try {
			({ senders, recipients } = mailLists(await getTopicEgressScope(tier, name)));
			err = '';
		} catch (e) {
			err = apiErrorDetail(e);
		}
		try {
			globali = globalRecipients((await getEgressWhitelist()).egress_allow);
		} catch {
			globali = [];        // not readable for this person: the room's lists suffice
		}
	}
	onMount(() => void load());

	async function edit(kind: 'sender' | 'recipient', action: 'allow' | 'revoke', raw: string) {
		const e = entryUri(kind, raw);
		if ('error' in e) { toastError('Voce non valida', e.error); return; }
		busy = e.uri;
		try {
			await editTopicEgressScope(tier, name, kind === 'sender' ? 'ingress' : 'egress', action, e.uri);
			toastSuccess(action === 'allow' ? `Aggiunto: ${e.uri.split(':')[1]}` : `Tolto: ${e.uri.split(':')[1]}`);
			if (kind === 'sender') nuovoMittente = ''; else nuovoDestinatario = '';
			await load();
			dispatch('changed');
		} catch (x) {
			toastError('Modifica non riuscita', apiErrorDetail(x));
		} finally {
			busy = '';
		}
	}
</script>

<div class="mail-lists">
	{#if mailboxes.length}
		<p class="note">Caselle collegate: <b>{mailboxes.join(', ')}</b>. La casella del canale (indirizzo+CODICE) riceve da chiunque.</p>
	{/if}
	{#if err}<p class="note err">{err}</p>{/if}

	<section>
		<h3>Mittenti in ascolto</h3>
		<p class="note">Il corriere consegna nel canale la posta di questi mittenti, dalle caselle collegate.</p>
		<ul>
			{#each senders as s (s)}
				<li><span>{s}</span>
					{#if canEdit}<button type="button" class="x" disabled={busy !== ''} title="Togli" on:click={() => edit('sender', 'revoke', s)}>✕</button>{/if}</li>
			{:else}
				<li class="empty">nessuno</li>
			{/each}
		</ul>
		{#if canEdit}
			<form on:submit|preventDefault={() => edit('sender', 'allow', nuovoMittente)}>
				<input type="text" bind:value={nuovoMittente} placeholder="nome@dominio.it oppure *@dominio.it" aria-label="Nuovo mittente" />
				<button type="submit" disabled={busy !== '' || !nuovoMittente.trim()}>Aggiungi</button>
			</form>
		{/if}
	</section>

	<section>
		<h3>Destinatari autorizzati</h3>
		<p class="note">Il corriere spedisce a questi indirizzi senza chiedere; per gli altri si apre l'approvazione nel canale.</p>
		<ul>
			{#each recipients as r (r)}
				<li><span>{r}</span>
					{#if canEdit}<button type="button" class="x" disabled={busy !== ''} title="Togli" on:click={() => edit('recipient', 'revoke', r)}>✕</button>{/if}</li>
			{:else}
				<li class="empty">nessuno in questo canale</li>
			{/each}
		</ul>
		{#if canEdit}
			<form on:submit|preventDefault={() => edit('recipient', 'allow', nuovoDestinatario)}>
				<input type="text" bind:value={nuovoDestinatario} placeholder="nome@dominio.it" aria-label="Nuovo destinatario" />
				<button type="submit" disabled={busy !== '' || !nuovoDestinatario.trim()}>Aggiungi</button>
			</form>
		{/if}
		{#if globali.length}
			<p class="note">Autorizzati in tutti i canali (lista globale): {globali.join(', ')}</p>
		{/if}
	</section>
</div>

<style>
	.mail-lists { display: flex; flex-direction: column; gap: 14px; min-width: min(460px, 90vw); }
	h3 { margin: 0 0 4px; font-size: 13px; text-transform: uppercase; letter-spacing: 0.04em; }
	.note { margin: 0 0 6px; font-size: 12px; color: var(--fg-muted); }
	.err { color: var(--danger, #e5484d); }
	ul { list-style: none; margin: 0 0 6px; padding: 0; }
	li { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 4px 6px; border-bottom: 1px solid var(--border); font-size: 13px; }
	li.empty { color: var(--fg-muted); font-style: italic; }
	.x { background: transparent; border: 0; cursor: pointer; color: var(--fg-muted); }
	form { display: flex; gap: 6px; }
	input { flex: 1; font: inherit; font-size: 13px; padding: 4px 8px; }
</style>

<script lang="ts">
	/**
	 * The room's mail, as the mailbox service sees it (clodia-platform#791):
	 * - the connected mailboxes: each receives the contacts' mail, and sends
	 *   only with its «Invio» switched on (off by default);
	 * - the subscribed contacts: ONE list for both directions, kept as the
	 *   room's `mailfrom:` (and legacy `mailto:`) entries.
	 * The topic mailbox (the room's address) receives from anyone and needs no
	 * setting. Opened from a ✉️ chip, and shown in the mailbox cards of
	 * Strumenti (`contactsShown` false there: the list is shown once).
	 * Changing anything is the room owner's (or an admin's): the routes check
	 * it, the page only hides the controls.
	 */
	import { createEventDispatcher, onMount } from 'svelte';
	import { apiErrorDetail, editTopicEgressScope, getEgressWhitelist, getTopicEgressScope,
		setChannelMcp } from '$lib/api/client';
	import { contactEntries, contacts, entryUri, globalRecipients } from '$lib/mailLists.js';
	import { toastError, toastSuccess } from '$lib/stores/toasts';

	export let tier: string;
	export let name: string;
	/** The room's connected mailboxes: key, address, send opt-in. */
	export let mailboxes: { id: string; label: string; send: boolean }[] = [];
	/** Show the subscribed contacts (false in a Strumenti mailbox card). */
	export let contactsShown = true;
	export let canEdit = false;

	const dispatch = createEventDispatcher<{ changed: void }>();
	let lista: string[] = [];
	let globali: string[] = [];
	let err = '';
	let busy = '';
	let nuovo = '';

	async function load() {
		if (!contactsShown) return;
		try {
			lista = contacts(await getTopicEgressScope(tier, name));
			err = '';
		} catch (e) {
			err = apiErrorDetail(e);
		}
		try {
			globali = globalRecipients((await getEgressWhitelist()).egress_allow);
		} catch {
			globali = [];        // not readable for this person: the room's list suffices
		}
	}
	onMount(() => void load());

	async function add() {
		const e = entryUri('sender', nuovo);
		if ('error' in e) { toastError('Contatto non valido', e.error); return; }
		busy = e.uri;
		try {
			await editTopicEgressScope(tier, name, 'ingress', 'allow', e.uri);
			toastSuccess(`Contatto aggiunto: ${e.uri.slice('mailfrom:'.length)}`);
			nuovo = '';
			await load();
			dispatch('changed');
		} catch (x) {
			toastError('Contatto non aggiunto', apiErrorDetail(x));
		} finally {
			busy = '';
		}
	}

	async function remove(value: string) {
		busy = value;
		try {
			for (const e of contactEntries(value)) {
				try {
					await editTopicEgressScope(tier, name, e.direction, 'revoke', e.uri);
				} catch {
					// not written in that list: nothing to remove there
				}
			}
			toastSuccess(`Contatto tolto: ${value}`);
			await load();
			dispatch('changed');
		} finally {
			busy = '';
		}
	}

	async function setSend(id: string, on: boolean) {
		busy = id;
		try {
			await setChannelMcp(tier, name, { action: 'mailbox_send', mcp: id, on });
			mailboxes = mailboxes.map((m) => (m.id === id ? { ...m, send: on } : m));
			toastSuccess(on ? 'Invio attivato' : 'Invio disattivato: la casella riceve soltanto');
			dispatch('changed');
		} catch (x) {
			toastError('Invio non modificato', apiErrorDetail(x));
		} finally {
			busy = '';
		}
	}
</script>

<div class="mail-lists">
	{#if mailboxes.length}
		<section>
			{#if contactsShown}<h3>Caselle collegate</h3>{/if}
			<ul>
				{#each mailboxes as m (m.id)}
					<li>
						<span><b>{m.label}</b> <span class="note">· riceve dai contatti{m.send ? ' · invia' : ''}</span></span>
						{#if canEdit}
							<label class="switch-row" title="Spento: la casella riceve soltanto. Acceso: il canale può anche spedire con questa casella.">
								<input type="checkbox" checked={m.send} disabled={busy !== ''}
									on:change={(e) => void setSend(m.id, e.currentTarget.checked)} />
								Invio
							</label>
						{:else}
							<span class="note">{m.send ? 'invio attivo' : 'solo ricezione'}</span>
						{/if}
					</li>
				{/each}
			</ul>
		</section>
	{/if}
	{#if contactsShown}
		<p class="note">La casella del topic (indirizzo+CODICE, 📭) riceve sempre, da chiunque.</p>
		{#if err}<p class="note err">{err}</p>{/if}

		<section>
			<h3>Contatti sottoscritti</h3>
			<p class="note">
				Il corriere scarica nella cartella posta del topic le mail di questi contatti, dalle caselle
				collegate; una casella con l'invio attivo scrive loro senza chiedere (agli altri indirizzi
				si apre l'approvazione). Un dominio intero (*@dominio.it) vale solo in ricezione.
			</p>
			<ul>
				{#each lista as c (c)}
					<li><span>{c}</span>
						{#if canEdit}<button type="button" class="x" disabled={busy !== ''} title="Togli" on:click={() => remove(c)}>✕</button>{/if}</li>
				{:else}
					<li class="empty">nessuno</li>
				{/each}
			</ul>
			{#if canEdit}
				<form on:submit|preventDefault={add}>
					<input type="text" bind:value={nuovo} placeholder="nome@dominio.it oppure *@dominio.it" aria-label="Nuovo contatto" />
					<button type="submit" disabled={busy !== '' || !nuovo.trim()}>Aggiungi</button>
				</form>
			{/if}
			{#if globali.length}
				<p class="note">Destinatari autorizzati in tutti i canali (lista globale): {globali.join(', ')}</p>
			{/if}
		</section>
	{/if}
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
	.switch-row { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; white-space: nowrap; }
	form { display: flex; gap: 6px; }
	input[type='text'] { flex: 1; font: inherit; font-size: 13px; padding: 4px 8px; }
</style>

<script lang="ts">
	/**
	 * «Da dove viene?» — the provenance question, for files (clodia-platform#104
	 * §3) and for the links of a message (#785). Two symmetric choices and no
	 * «consenti/nega»: it is a classification. The caller says what each
	 * choice means for what it classifies.
	 */
	import { createEventDispatcher } from 'svelte';

	export let open = false;
	export let title: string;
	/** What is being classified: file names, link hosts. */
	export let items: string[] = [];
	export let why: string;
	export let untrusted = { label: 'Fonte esterna o non verificata', hint: '' };
	export let trusted = { label: 'Fonte che conosco', hint: '' };
	export let busy = false;

	const dispatch = createEventDispatcher<{ choose: 'trusted' | 'untrusted' | null }>();
	const choose = (c: 'trusted' | 'untrusted' | null) => { if (!busy) dispatch('choose', c); };
</script>

{#if open}
	<div class="prov-backdrop" role="button" tabindex="0"
		on:click={() => choose(null)}
		on:keydown={(e) => e.key === 'Escape' && choose(null)}>
		<div class="prov-modal" role="dialog" aria-modal="true" aria-label={title}
			tabindex="-1" on:click|stopPropagation on:keydown|stopPropagation>
			<h2>{title}</h2>
			<p class="prov-files">{items.join(' · ')}</p>
			<p class="prov-why">{why}</p>
			<div class="prov-actions">
				<button type="button" class="prov-untrusted" disabled={busy} on:click={() => choose('untrusted')}>
					{untrusted.label}
					{#if untrusted.hint}<small>{untrusted.hint}</small>{/if}
				</button>
				<button type="button" class="prov-trusted" disabled={busy} on:click={() => choose('trusted')}>
					{trusted.label}
					{#if trusted.hint}<small>{trusted.hint}</small>{/if}
				</button>
			</div>
			<button type="button" class="prov-cancel" disabled={busy} on:click={() => choose(null)}>Annulla</button>
		</div>
	</div>
{/if}

<style>
	.prov-backdrop { position: fixed; inset: 0; z-index: 75; display: flex; align-items: center; justify-content: center; padding: 20px; background: rgba(0,0,0,.55); }
	.prov-modal { width: min(520px, 100%); background: var(--card-bg); border: 1px solid var(--border); border-radius: 12px; padding: 18px; box-shadow: 0 18px 55px rgba(0,0,0,.45); }
	.prov-modal h2 { margin: 0 0 6px; font-size: 15px; }
	.prov-files { margin: 0 0 10px; font-size: 12px; color: var(--fg-muted); word-break: break-all; }
	.prov-why { margin: 0 0 14px; font-size: 12px; line-height: 1.5; color: var(--fg-muted); }
	.prov-actions { display: flex; flex-direction: column; gap: 8px; }
	/* Le due scelte hanno lo STESSO peso tipografico: enfatizzarne una la
	   trasformerebbe nel default da cliccare senza leggere, che è il modo di
	   rendere la classificazione inutile. */
	.prov-actions button { display: flex; flex-direction: column; gap: 2px; text-align: left; padding: 10px 12px; font: inherit; font-size: 13px; color: var(--fg); background: transparent; border: 1px solid var(--border); border-radius: 8px; cursor: pointer; }
	.prov-actions button:hover:not(:disabled) { border-color: var(--accent); }
	.prov-actions button:disabled { opacity: .6; cursor: default; }
	.prov-actions small { font-size: 11px; color: var(--fg-muted); }
	.prov-cancel { margin: 12px 0 0; padding: 0; font: inherit; font-size: 12px; color: var(--fg-muted); background: none; border: none; cursor: pointer; }
	.prov-cancel:hover { color: var(--fg); }
</style>

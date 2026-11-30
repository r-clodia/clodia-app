<script lang="ts">
	/**
	 * The methods of an MCP in this room (owner, 30 Nov 2026,
	 * clodia-platform#779): each with allow / ask / disable. «Disabilita» hides
	 * the method from every participant here; «Chiedi» makes every call a
	 * gate. Only the owner (or an admin) changes them; the route checks it.
	 */
	import { createEventDispatcher } from 'svelte';
	import type { McpEffect, McpInfo } from '$lib/api/client';

	export let mcp: McpInfo;
	/** The room's overrides: `{verb: 'ask' | 'deny'}`; absent = allowed. */
	export let overrides: Record<string, 'ask' | 'deny'> = {};
	/** Only the verbs that act on no resource (a mixed MCP's «Metodi»). */
	export let onlyIntransitive = false;
	export let canEdit = false;
	export let busy = false;

	const dispatch = createEventDispatcher<{ set: { verb: string; effect: McpEffect } }>();
	const WORD: Record<McpEffect, string> = { allow: 'Consenti', ask: 'Chiedi', deny: 'Disabilita' };

	$: rows = (mcp.verbs_detail ?? mcp.verbs.map((v) => ({ verb: v, description: '', transitive: false })))
		.filter((r) => !onlyIntransitive || !r.transitive);
	const short = (v: string) => (v.includes('.') ? v.slice(v.indexOf('.') + 1) : v);
</script>

{#if !mcp.enumerable && !rows.length}
	<p class="muted">Metodi non elencabili: li nomina il server MCP. Si può solo collegarlo o scollegarlo.</p>
{:else if !rows.length}
	<p class="muted">Nessun metodo.</p>
{:else}
	<ul class="methods">
		{#each rows as r (r.verb)}
			{@const eff = overrides[r.verb] ?? 'allow'}
			<li class:off={eff === 'deny'}>
				<span class="name"><code>{short(r.verb)}</code>
					{#if r.description}<span class="desc">{r.description}</span>{/if}</span>
				{#if canEdit}
					<select value={eff} disabled={busy} aria-label={`Effetto di ${r.verb}`}
						on:change={(e) => dispatch('set', { verb: r.verb, effect: e.currentTarget.value as McpEffect })}>
						{#each ['allow', 'ask', 'deny'] as const as x}<option value={x}>{WORD[x]}</option>{/each}
					</select>
				{:else}
					<span class="eff">{WORD[eff]}</span>
				{/if}
			</li>
		{/each}
	</ul>
{/if}

<style>
	.methods { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
	.methods li { display: flex; align-items: center; justify-content: space-between; gap: 12px;
		padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; }
	.methods li.off { opacity: .6; }
	.name { display: flex; flex-direction: column; min-width: 0; }
	.desc { font-size: .8rem; color: var(--fg-muted); overflow-wrap: anywhere; }
	.eff { font-size: .85rem; color: var(--fg-muted); white-space: nowrap; }
	.muted { color: var(--fg-muted); font-size: .9rem; }
</style>

<script lang="ts">
	import PageTitle from '$lib/components/PageTitle.svelte';
	import { topicTabHref, topicTabTarget } from '$lib/topicTab';
	import { onMount, onDestroy } from 'svelte';
	import {
		ApiError,
		getActivitySummary,
		getRuntimeSessions,
		getTopicUsage,
		type TopicUsage,
		type AgentActivitySummaryRow,
		type ProviderActivitySummaryRow,
		type RuntimeSession
	} from '$lib/api/client';
	import AgentAvatar from '$lib/components/AgentAvatar.svelte';
	import ProcessesPanel from '$lib/components/ProcessesPanel.svelte';
	import { usageRows, fmtDuration } from '$lib/topicUsage.js';

	let sessions: RuntimeSession[] = [];
	let leaderboard: AgentActivitySummaryRow[] = [];
	let providers: ProviderActivitySummaryRow[] = [];
	let err = '';
	let loading = true;
	let poll: ReturnType<typeof setInterval> | null = null;

	// «Consumo per topic» (clodia-platform#732): the server caches its scan for
	// 60 s, so the 4 s poll costs nothing; a failure leaves the rest of the page.
	let topicUsage: TopicUsage[] = [];
	let usageErr = '';
	let usageWin = '24h';
	let usageMeasure: 'tempo' | 'token' = 'tempo';
	const USAGE_WINDOWS = ['24h', '7d', '4w'];
	$: usage = usageRows(topicUsage, usageWin, usageMeasure);
	$: usageMax = usage.length ? usage[0].value : 0;

	async function loadUsage() {
		try {
			topicUsage = (await getTopicUsage()).topics;
			usageErr = '';
		} catch (e) {
			usageErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		}
	}

	async function load() {
		void loadUsage();
		try {
			const [sess, summary] = await Promise.all([
				getRuntimeSessions(),
				getActivitySummary()
			]);
			sessions = sess;
			leaderboard = summary.agents;
			providers = summary.providers;
			err = '';
		} catch (e) {
			err = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			loading = false;
		}
	}

	onMount(() => {
		void load();
		poll = setInterval(load, 4000);
	});
	onDestroy(() => {
		if (poll) clearInterval(poll);
	});

	const STATE_LABEL: Record<string, string> = {
		running: 'in esecuzione',
		idle: 'inattivo',
		blocked: 'bloccato',
		stopped: 'fermo'
	};

	function fmtTs(ts?: string | null): string {
		if (!ts) return '—';
		try {
			return new Date(ts).toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
		} catch {
			return ts;
		}
	}
	function fmtTok(n: number): string {
		if (n >= 1000) return (n / 1000).toFixed(1) + 'k';
		return String(n ?? 0);
	}
	function sortLeaderboard(rows: AgentActivitySummaryRow[]): AgentActivitySummaryRow[] {
		return [...rows].sort((a, b) =>
			(b.runs - a.runs) ||
			((b.tokens_in + b.tokens_out) - (a.tokens_in + a.tokens_out)) ||
			a.agent.localeCompare(b.agent)
		);
	}

	/** The session's topic, if it has one the person can open (#777). */
	function sessionTopic(s: RuntimeSession): { tier: string; name: string } | null {
		if (s.context_kind === 'dm' || !s.topic) return null;
		const match = String(s.topic).trim().match(/^(SEAL-[0-4])\/(.+)$/i);
		if (!match) return null;
		return { tier: match[1].toUpperCase(), name: match[2] };
	}
	function spawnLabel(s: RuntimeSession): string {
		return s.spawn_id || s.agent;
	}

	// Nomi leggibili dei provider (id tecnico → etichetta)
	const PROVIDER_LABEL: Record<string, string> = {
		'anthropic-api': 'Anthropic API',
		'claude-pro-max': 'Claude Pro/Max',
		'aws-region-eu': 'AWS Bedrock (EU)',
		'openai-api': 'OpenAI API',
		'codex': 'OpenAI Codex',
		'scaleway': 'Scaleway',
		sconosciuto: 'Sconosciuto'
	};
	function providerLabel(id: string): string {
		return PROVIDER_LABEL[id] ?? id;
	}

	$: running = sessions.filter((s) => s.state === 'running').length;
	$: blocked = sessions.filter((s) => s.state === 'blocked').length;
	$: totalRuns = leaderboard.reduce((sum, a) => sum + (a.runs || 0), 0);
	// Token in e out NON si sommano (grandezze e prezzi diversi): li teniamo distinti.
	$: totalProviderIn = providers.reduce((sum, p) => sum + (p.tokens_in || 0), 0);
	$: totalProviderOut = providers.reduce((sum, p) => sum + (p.tokens_out || 0), 0);
</script>

<PageTitle part="Agents Activity" />

<header class="head">
	<div>
		<h1>Agents Activity</h1>
		<p class="hint">Sessioni agente live — come <code>top</code> / Activity Monitor. Aggiornamento ogni 4s.</p>
	</div>
	<div class="stat">
		<span class="pill run">{running} in esecuzione</span>
		{#if blocked}<span class="pill blk">{blocked} bloccati</span>{/if}
		<span class="pill tot">{sessions.length} sessioni</span>
	</div>
</header>

{#if err}<div class="err">{err}</div>{/if}

<div class="activity-grid">
	<section class="panel live-panel">
		<div class="panel-head">
			<h2>Spawn live</h2>
			<span class="panel-count">{sessions.length} righe</span>
		</div>
		{#if loading}
			<p class="muted">Caricamento…</p>
		{:else if sessions.length === 0}
			<p class="muted">Nessuna sessione agente attiva in questo momento.</p>
		{:else}
			<div class="table-wrap">
				<table class="tbl">
					<thead>
						<tr>
							<th>Spawn</th><th>Contesto</th><th>Stato</th>
							<th class="num">Token in</th><th class="num">Token out</th><th class="num">Run</th>
							<th>Ultima attività</th><th>Runtime</th>
						</tr>
					</thead>
					<tbody>
						{#each sessions as s (s.chat_id)}
							<tr>
								<td class="ag"><AgentAvatar name={s.agent} size={22} /><span>{spawnLabel(s)}</span></td>
								<td>
									{#if s.topic}
										{@const tt = sessionTopic(s)}
										{#if tt}
											<a class="ctx ctx-link" href={topicTabHref(tt.tier, tt.name)} target={topicTabTarget(tt.tier, tt.name)}>{s.context_kind === 'dm' ? '✉︎' : '#'} {s.topic}</a>
										{:else}
											<span class="ctx">{s.context_kind === 'dm' ? '✉︎' : '#'} {s.topic}</span>
										{/if}
									{:else}
										<span class="muted">—</span>
									{/if}
								</td>
								<td><span class="state {s.state}">{STATE_LABEL[s.state] ?? s.state}</span></td>
								<td class="num">{fmtTok(s.tokens_in)}</td>
								<td class="num">{fmtTok(s.tokens_out)}</td>
								<td class="num">{s.runs}</td>
								<td>{fmtTs(s.last_activity)}</td>
								<td><span class="rt">{s.runtime ?? '—'}</span></td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</section>

	<!-- clodia-platform#738: the deterministic processes (courier, indexer, backup)
	     right after the spawns — the other kind of thing that runs. -->
	<ProcessesPanel variant="activity" />

	<!-- clodia-platform#732: time or tokens spent per topic, between Spawn live and
	     the agent seed leaderboard (owner, 24 Nov 2026). -->
	<section class="panel usage-panel">
		<div class="panel-head">
			<h2>Consumo per topic</h2>
			<div class="usage-ctrl">
				<div class="seg" role="group" aria-label="Periodo">
					{#each USAGE_WINDOWS as w}
						<button type="button" class:on={usageWin === w} aria-pressed={usageWin === w}
							on:click={() => (usageWin = w)}>{w}</button>
					{/each}
				</div>
				<div class="seg" role="group" aria-label="Misura">
					<button type="button" class:on={usageMeasure === 'tempo'} aria-pressed={usageMeasure === 'tempo'}
						on:click={() => (usageMeasure = 'tempo')}>Tempo</button>
					<button type="button" class:on={usageMeasure === 'token'} aria-pressed={usageMeasure === 'token'}
						on:click={() => (usageMeasure = 'token')}>Token</button>
				</div>
			</div>
		</div>
		{#if usageErr}
			<p class="muted">Consumo per topic non disponibile: {usageErr}</p>
		{:else if loading}
			<p class="muted">Caricamento…</p>
		{:else if usage.length === 0}
			<p class="muted">Nessun turno nei topic in questo periodo.</p>
		{:else}
			<div class="table-wrap">
				<table class="tbl">
					<thead>
						<tr>
							<th>#</th><th>Topic</th><th class="bar-col">{usageMeasure === 'tempo' ? 'Tempo' : 'Token'}</th>
							<th class="num">Tempo</th><th class="num">Token in</th><th class="num">Token out</th><th class="num">Turni</th>
						</tr>
					</thead>
					<tbody>
						{#each usage as u, i (u.tier + '/' + u.name)}
							<tr>
								<td class="rank">{i + 1}</td>
								<td><a class="ctx ctx-link" href={topicTabHref(u.tier, u.name)} target={topicTabTarget(u.tier, u.name)} title={u.title || u.name}># {u.name}</a>
									<span class="rt">{u.tier}</span></td>
								<td class="bar-col"><span class="bar" style="width: {usageMax ? Math.max(2, (u.value / usageMax) * 100) : 0}%"></span></td>
								<td class="num">{fmtDuration(u.b.seconds)}</td>
								<td class="num">{fmtTok(u.b.tokens_in)}</td>
								<td class="num">{fmtTok(u.b.tokens_out)}</td>
								<td class="num">{u.b.runs}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</section>

	<section class="panel leaderboard-panel">
		<div class="panel-head">
			<h2>Agent seed leaderboard</h2>
			<span class="panel-count">{totalRuns} run all-time</span>
		</div>
		{#if loading}
			<p class="muted">Caricamento…</p>
		{:else if leaderboard.length === 0}
			<p class="muted">Nessun agent seed disponibile.</p>
		{:else}
			<div class="table-wrap">
				<table class="tbl">
					<thead>
						<tr>
							<th>#</th><th>Agent seed</th>
							<th class="num">Token in</th><th class="num">Token out</th><th class="num">Run</th>
							<th>Ultimo evento</th>
						</tr>
					</thead>
					<tbody>
						{#each sortLeaderboard(leaderboard) as a, i (a.agent)}
							<tr>
								<td class="rank">{i + 1}</td>
								<td class="ag"><AgentAvatar name={a.agent} size={22} /><span>{a.agent}</span></td>
								<td class="num">{fmtTok(a.tokens_in)}</td>
								<td class="num">{fmtTok(a.tokens_out)}</td>
								<td class="num">{a.runs}</td>
								<td>
									<span class="rt">{a.last_event_type ?? '—'}</span>
									<span class="last-ts">{fmtTs(a.last_event_ts)}</span>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</section>

		<section class="panel provider-panel">
			<div class="panel-head">
				<h2>Provider leaderboard</h2>
				<span class="panel-count">{fmtTok(totalProviderIn)} in · {fmtTok(totalProviderOut)} out · {providers.length} provider</span>
			</div>
			{#if loading}
				<p class="muted">Caricamento…</p>
			{:else if providers.length === 0}
				<p class="muted">Nessun consumo registrato per provider.</p>
			{:else}
				<div class="table-wrap">
					<table class="tbl">
						<thead>
							<tr>
								<th>#</th><th>Provider di inferenza</th>
								<th class="num">Token in</th><th class="num">Token out</th>
								<th class="num">Run</th><th class="num">Agent</th>
							</tr>
						</thead>
						<tbody>
							{#each providers as p, i (p.provider)}
								<tr>
									<td class="rank">{i + 1}</td>
									<td class="ag"><span class="prov-dot" data-prov={p.provider}></span><span>{providerLabel(p.provider)}</span></td>
									<td class="num">{fmtTok(p.tokens_in)}</td>
									<td class="num">{fmtTok(p.tokens_out)}</td>
									<td class="num">{p.runs}</td>
									<td class="num">{p.agents_count}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{/if}
		</section>
</div>

<style>
	.head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; margin-bottom: 18px; }
	.hint { margin: 4px 0 0; color: var(--fg-muted); font-size: 12px; }
	.stat { display: flex; gap: 8px; }
	.pill { font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 999px; border: 1px solid var(--border); color: var(--fg-muted); }
	.pill.run { color: #4caf6a; border-color: rgba(76,175,106,.5); }
	.pill.blk { color: #e8a23a; border-color: rgba(232,162,58,.5); }
	.err { color: var(--danger, #e85d75); font-size: 12px; margin-bottom: 10px; }
	.muted { color: var(--fg-muted); font-size: 13px; }
	/* Rows size to their content: an empty «Spawn live» must not take a third of the viewport (clodia-platform#656). */
	.activity-grid { display: grid; grid-template-rows: auto; gap: 18px; }
	.usage-ctrl { display: flex; gap: 8px; flex-wrap: wrap; }
	.seg { display: inline-flex; border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }
	.seg button { background: transparent; border: none; color: var(--fg-muted); font: inherit; font-size: 12px; padding: 3px 10px; cursor: pointer; }
	.seg button + button { border-left: 1px solid var(--border); }
	.seg button.on { background: color-mix(in srgb, var(--accent) 14%, transparent); color: var(--accent); font-weight: 700; }
	.bar-col { width: 30%; min-width: 80px; }
	.bar { display: block; height: 8px; border-radius: 4px; background: var(--accent); opacity: .75; }
	.prov-dot { width: 10px; height: 10px; border-radius: 3px; background: var(--fg-muted); display: inline-block; flex: none; }
	.prov-dot[data-prov="anthropic-api"], .prov-dot[data-prov="claude-pro-max"] { background: #d97757; }
	.prov-dot[data-prov="aws-region-eu"] { background: #ff9900; }
	.prov-dot[data-prov="openai-api"], .prov-dot[data-prov="codex"] { background: #10a37f; }
	.prov-dot[data-prov="scaleway"] { background: #4f0599; }
	.panel { min-height: 0; display: flex; flex-direction: column; border-top: 1px solid var(--border); padding-top: 12px; }
	.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 14px; margin-bottom: 8px; }
	.panel h2 { margin: 0; font-size: 14px; line-height: 1.2; text-transform: uppercase; letter-spacing: 0.05em; }
	.panel-count { color: var(--fg-muted); font-size: 12px; }
	/* A long leaderboard scrolls inside its panel instead of stretching the page. */
	.table-wrap { min-height: 0; max-height: 60vh; overflow: auto; }
	.tbl { width: 100%; border-collapse: collapse; font-size: 13px; }
	.tbl th { text-align: left; font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--fg-muted); padding: 6px 10px; border-bottom: 1px solid var(--border); }
	.tbl th.num, .tbl td.num { text-align: right; font-variant-numeric: tabular-nums; }
	.tbl td { padding: 8px 10px; border-bottom: 1px solid rgba(255,255,255,0.04); }
	.ag { display: flex; align-items: center; gap: 8px; font-weight: 600; }
	.rank { color: var(--fg-muted); font-variant-numeric: tabular-nums; width: 36px; }
	.ctx { font-family: var(--mono); font-size: 12px; }
	.ctx-link { color: var(--accent); text-decoration: none; }
	.ctx-link:hover { text-decoration: underline; }
	.rt { font-size: 11px; color: var(--fg-muted); }
	.last-ts { margin-left: 8px; color: var(--fg-muted); font-size: 11px; }
	.state { font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 999px; }
	.state.running { background: rgba(76,175,106,.16); color: #4caf6a; }
	.state.idle { background: rgba(96,165,250,.14); color: #60a5fa; }
	.state.blocked { background: rgba(232,162,58,.18); color: #e8a23a; }
	.state.stopped { background: rgba(140,140,140,.16); color: var(--fg-muted); }
</style>

<script lang="ts">
	import DelegationsPanel from '$lib/components/DelegationsPanel.svelte';
	import EgressWhitelistPanel from '$lib/components/EgressWhitelistPanel.svelte';
	import DmToolsPanel from '$lib/components/DmToolsPanel.svelte';
	import AuditTrailPanel from '$lib/components/AuditTrailPanel.svelte';
	import RagEnginePanel from '$lib/components/RagEnginePanel.svelte';
	import { isAdmin } from '$lib/stores/capabilities';
	import { onMount } from 'svelte';
	import {
		getBackupStatus, configureBackup, runBackup, backupSnapshots, restoreTest,
		getChannelAliases, putChannelAliases, ApiError, type BackupStatus
	} from '$lib/api/client';
	import { toastSuccess, toastError } from '$lib/stores/toasts';
	import { setChannelAliases } from '$lib/stores/channelAliases';

	let status: BackupStatus | null = null;
	let loading = true;
	let err = '';

	// form
	let backend = 's3';
	let repository = '';
	let passphrase = '';
	let accessKey = '';
	let secretKey = '';
	let keepDaily = 7, keepWeekly = 4, keepMonthly = 6;
	let schedule = '0 3 * * *';
	let saving = false, running = false, testing = false;
	type AliasRow = { key: string; value: string };
	let aliasRows: AliasRow[] = [];
	let aliasesSaving = false;
	let aliasesLoadedFrom = '';

	// env per backend: S3-compatible (B2/S3/MinIO) → AWS_*; B2 nativo → B2_*
	$: repoPlaceholder =
		backend === 'b2' ? 'b2:bucket:path' :
		backend === 'sftp' ? 'sftp:user@host:/path' :
		's3:s3.eu-central-003.backblazeb2.com/bucket'; // S3-compatible EU

	async function load() {
		loading = true; err = '';
		try {
			const aliases = await getChannelAliases();
			aliasRows = Object.entries(aliases).map(([key, value]) => ({ key, value }));
			setChannelAliases(aliases);
			aliasesLoadedFrom = JSON.stringify(aliases);
			status = await getBackupStatus();
			if (status.schedule) schedule = status.schedule;
			if (status.retention) { keepDaily = status.retention.daily; keepWeekly = status.retention.weekly; keepMonthly = status.retention.monthly; }
		} catch (e) { err = e instanceof ApiError ? e.message : String(e); }
		finally { loading = false; }
	}

	function envForBackend(): Record<string, string> {
		if (backend === 'b2') return { B2_ACCOUNT_ID: accessKey, B2_ACCOUNT_KEY: secretKey };
		if (backend === 'sftp') return {};
		return { AWS_ACCESS_KEY_ID: accessKey, AWS_SECRET_ACCESS_KEY: secretKey };
	}

	async function save() {
		if (!repository.trim() || !passphrase.trim()) { toastError('Dati mancanti', 'repository e passphrase obbligatori'); return; }
		saving = true;
		try {
			await configureBackup({
				backend, repository: repository.trim(), env: envForBackend(),
				passphrase: passphrase.trim(),
				retention: { daily: keepDaily, weekly: keepWeekly, monthly: keepMonthly }, schedule
			});
			toastSuccess('Backup configurato', 'credenziali nel vault, repository inizializzato');
			passphrase = ''; secretKey = '';
			await load();
		} catch (e) { toastError('Configurazione fallita', e instanceof ApiError ? e.message : String(e)); }
		finally { saving = false; }
	}

	async function doRun() {
		running = true;
		try { const r = await runBackup(); r.ok ? toastSuccess('Backup eseguito', 'snapshot creato + verifica integrità OK') : toastError('Backup con errori', `check_rc=${r.check_rc}`); await load(); }
		catch (e) { toastError('Backup fallito', e instanceof ApiError ? e.message : String(e)); }
		finally { running = false; }
	}

	async function doTest() {
		testing = true;
		try { const r = await restoreTest(); r.ok ? toastSuccess('Restore-test OK', `${r.restored_topics} topic ripristinati e verificati`) : toastError('Restore-test fallito', 'nessun file ripristinato'); }
		catch (e) { toastError('Restore-test fallito', e instanceof ApiError ? e.message : String(e)); }
		finally { testing = false; }
	}

	function addAlias() {
		aliasRows = [...aliasRows, { key: '', value: '' }];
	}

	function removeAlias(index: number) {
		aliasRows = aliasRows.filter((_, i) => i !== index);
	}

	function aliasPayload(): Record<string, string> {
		const out: Record<string, string> = {};
		for (const row of aliasRows) {
			const key = row.key.trim().replace(/^\$/, '');
			const value = row.value.trim();
			if (!key && !value) continue;
			if (!/^[a-z_][a-z0-9_]{0,63}$/.test(key)) {
				throw new Error(`Alias non valido: ${row.key || '(vuoto)'}`);
			}
			if (!value) throw new Error(`Testo mancante per $${key}`);
			out[key] = value;
		}
		return out;
	}

	async function saveAliases() {
		aliasesSaving = true;
		try {
			const aliases = await putChannelAliases(aliasPayload());
			aliasesLoadedFrom = JSON.stringify(aliases);
			// #723: the alias pills in every chat input read this store.
			setChannelAliases(aliases);
			toastSuccess('Alias aggiornati', 'le macro dei canali sono attive');
		} catch (e) {
			toastError('Salvataggio alias fallito', e instanceof Error ? e.message : String(e));
		} finally {
			aliasesSaving = false;
		}
	}

	onMount(load);
</script>

<header class="head">
	<h1>Settings</h1>
	<p class="hint">Configurazione della piattaforma · credenziali custodite nella <strong>vault</strong></p>
</header>

<section class="card">
	<div class="card-h">
		<h2>Backup &amp; restore</h2>
		<span class="iso">ISO 27001 · A.8.13</span>
	</div>
	<p class="note">
		La datadir (vault, topic, DB, PKI) viene salvata su storage <strong>off-site</strong>,
		<strong>cifrata lato-client</strong> (il provider vede solo blob cifrati). Consigliato un
		bucket in <strong>regione UE</strong> per coerenza con la classificazione SEAL dei dati.
	</p>

	{#if loading}
		<p class="muted">Carico stato…</p>
	{:else if err}
		<div class="err">{err}</div>
	{:else}
		<div class="state {status?.configured ? 'ok' : 'off'}">
			{#if status?.configured}
				✓ Configurato · <strong>{status.backend}</strong> · {status.repository}
				{#if status.last_run}<br/>ultimo backup eseguito: {new Date(status.last_run.time).toLocaleString('it-IT')} · <strong class={status.last_run.ok ? 'run-ok' : 'run-fail'}>{status.last_run.ok ? 'success' : 'fail'}</strong>{#if !status.last_run.ok && status.last_run.error}<span class="run-err"> — {status.last_run.error}</span>{/if}{:else}<br/><em>nessun backup ancora eseguito</em>{/if}{#if status.last_snapshot}<br/>ultimo backup valido: {new Date(status.last_snapshot.time).toLocaleString('it-IT')} · <strong class="run-ok">success</strong> ({status.last_snapshot.id}){:else}<br/><em>nessuno snapshot valido ancora</em>{/if}
			{:else}
				Backup non ancora configurato.
			{/if}
		</div>

		<div class="grid">
			<label>Backend
				<select bind:value={backend}>
					<option value="s3">S3-compatible (Backblaze B2 / S3 / MinIO)</option>
					<option value="b2">Backblaze B2 (nativo)</option>
					<option value="sftp">SFTP</option>
				</select>
			</label>
			<label>Repository <input bind:value={repository} placeholder={repoPlaceholder} autocomplete="off" /></label>
			{#if backend !== 'sftp'}
				<label>{backend === 'b2' ? 'Account ID' : 'Access Key ID'} <input bind:value={accessKey} autocomplete="off" /></label>
				<label>{backend === 'b2' ? 'Application Key' : 'Secret Access Key'} <input type="password" bind:value={secretKey} autocomplete="off" /></label>
			{/if}
			<label>Passphrase (cifratura) <input type="password" bind:value={passphrase} placeholder="non recuperabile — custodiscila" autocomplete="off" /></label>
			<label>Schedule (cron) <input bind:value={schedule} placeholder="0 3 * * *" autocomplete="off" /></label>
		</div>
		<div class="retention">
			Retention (GFS):
			<label>giorn. <input type="number" min="0" bind:value={keepDaily} /></label>
			<label>settim. <input type="number" min="0" bind:value={keepWeekly} /></label>
			<label>mensili <input type="number" min="0" bind:value={keepMonthly} /></label>
		</div>

		<div class="actions">
			<button class="btn primary" on:click={save} disabled={saving}>{saving ? 'Salvo…' : 'Salva configurazione'}</button>
			<button class="btn" on:click={doRun} disabled={running || !status?.configured}>{running ? 'Backup in corso…' : 'Backup ora'}</button>
			<button class="btn" on:click={doTest} disabled={testing || !status?.configured}>{testing ? 'Test…' : 'Restore-test'}</button>
		</div>
	{/if}
</section>

<section class="card">
	<DelegationsPanel />
</section>

<section class="card">
	<EgressWhitelistPanel />
</section>

<section class="card">
	<DmToolsPanel />
</section>

{#if $isAdmin}
	<!-- Audit trail (clodia-platform#447): admin only, like the export it offers. -->
	<AuditTrailPanel />
{/if}

{#if $isAdmin}
	<!-- The RAG engine (clodia-platform#769): built-in on/off, remote servers. -->
	<RagEnginePanel />
{/if}

<section class="card aliases">
	<div class="card-h">
		<h2>Alias canali</h2>
		<span class="iso">prompt macro</span>
	</div>
	<div class="alias-list">
		{#each aliasRows as row, i}
			<div class="alias-row">
				<label>Alias
					<div class="alias-key">
						<span>$</span>
						<input bind:value={row.key} placeholder="save" autocomplete="off" />
					</div>
				</label>
				<label>Prompt
					<textarea bind:value={row.value} rows="2" placeholder="aggiorniamo summary e tldr del topic"></textarea>
				</label>
				<button type="button" class="icon-btn danger" title="Elimina alias" on:click={() => removeAlias(i)}>×</button>
			</div>
		{/each}
		{#if aliasRows.length === 0}
			<p class="muted">Nessun alias configurato.</p>
		{/if}
	</div>
	<div class="actions">
		<button class="btn" type="button" on:click={addAlias}>Aggiungi alias</button>
		<button class="btn primary" type="button" on:click={saveAliases} disabled={aliasesSaving}>
			{aliasesSaving ? 'Salvo…' : 'Salva alias'}
		</button>
	</div>
</section>

<style>
	.head { padding: 4px 0 14px; }
	h1 { margin: 0; font-size: 22px; }
	.hint { margin: 4px 0 0; color: var(--fg-muted); font-size: 13px; }
	.card { background: var(--card-bg); border: 1px solid var(--border); border-radius: 10px; padding: 18px; max-width: 720px; }
	.card + .card { margin-top: 14px; }
	.card-h { display: flex; align-items: baseline; justify-content: space-between; }
	.card-h h2 { margin: 0; font-size: 16px; }
	.iso { font-size: 11px; color: var(--fg-muted); border: 1px solid var(--border); border-radius: 999px; padding: 2px 8px; }
	.note { font-size: 12.5px; color: var(--fg-muted); line-height: 1.5; margin: 10px 0 14px; }
	.muted { color: var(--fg-muted); font-size: 13px; }
	.err { color: #e85d75; font-size: 12.5px; }
	.state { font-size: 12.5px; padding: 8px 10px; border-radius: 8px; margin-bottom: 14px; line-height: 1.5; }
	.state.ok { border: 1px solid rgba(70,211,154,.4); background: rgba(70,211,154,.08); }
	.state.off { border: 1px solid var(--border); color: var(--fg-muted); }
	.run-ok { color: #2fa974; }
	.run-fail { color: #e85d75; }
	.run-err { color: var(--fg-muted); font-style: italic; }
	.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
	@media (max-width: 560px) { .grid { grid-template-columns: 1fr; } }
	label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--fg-muted); }
	input, select, textarea { background: rgba(0,0,0,.2); border: 1px solid var(--border); color: var(--fg); border-radius: 8px; padding: 8px 10px; font: inherit; font-size: 13px; }
	textarea { resize: vertical; min-height: 42px; line-height: 1.35; }
	.retention { display: flex; align-items: center; gap: 12px; margin: 14px 0; font-size: 12px; color: var(--fg-muted); flex-wrap: wrap; }
	.retention label { flex-direction: row; align-items: center; gap: 6px; }
	.retention input { width: 64px; }
	.actions { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 6px; }
	.btn { background: rgba(0,0,0,.2); border: 1px solid var(--border); color: var(--fg); border-radius: 8px; padding: 9px 14px; font: inherit; font-size: 13px; cursor: pointer; }
	.btn.primary { background: var(--accent); color: #1a1208; font-weight: 700; border-color: transparent; }
	.btn:disabled { opacity: .5; }
	.alias-list { display: flex; flex-direction: column; gap: 10px; margin-top: 12px; }
	.alias-row { display: grid; grid-template-columns: minmax(120px, 180px) 1fr 32px; gap: 10px; align-items: end; }
	.alias-key { display: flex; align-items: center; border: 1px solid var(--border); border-radius: 8px; background: rgba(0,0,0,.2); overflow: hidden; }
	.alias-key span { color: var(--fg-muted); padding-left: 10px; font-size: 13px; }
	.alias-key input { border: 0; background: transparent; min-width: 0; width: 100%; padding-left: 2px; }
	.icon-btn { width: 32px; height: 32px; border-radius: 8px; border: 1px solid var(--border); background: rgba(0,0,0,.18); color: var(--fg-muted); cursor: pointer; font-size: 18px; line-height: 1; }
	.icon-btn:hover { color: var(--fg); border-color: color-mix(in srgb, var(--border) 60%, var(--accent)); }
	.icon-btn.danger:hover { color: #e85d75; }
	@media (max-width: 640px) {
		.alias-row { grid-template-columns: 1fr 32px; }
		.alias-row label:nth-child(2) { grid-column: 1 / -1; grid-row: 2; }
		.alias-row .icon-btn { grid-column: 2; grid-row: 1; }
	}
</style>

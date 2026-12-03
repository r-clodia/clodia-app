<script lang="ts">
	/**
	 * Root layout — auth gate + shell + global SSE lease.
	 *
	 * Responsibilities:
	 *  1. **Auth gate.** On first mount we resolve the session via the `auth`
	 *     store (`GET /auth/status`, or an instant pass in dev-bypass mode).
	 *     Until that resolves we show a splash; afterwards a reactive guard
	 *     redirects unauthenticated users to `/login` and keeps `/login` out
	 *     of reach once authenticated. The `/login` route renders WITHOUT the
	 *     sidebar shell.
	 *  2. **Shell.** Sidebar + main slot for every authenticated route.
	 *  3. **Global SSE lease.** `/clodia/events` stays connected for the SPA's
	 *     lifetime so pages can subscribe without each opening their own
	 *     EventSource. The lease is only taken once the user is authenticated.
	 *
	 * `<Toaster />` is mounted here so toasts can be pushed from anywhere.
	 * `<ChatWidget />` (helpdesk on the DM with sysadmin, #702) sits beside the
	 * shell, for admins only.
	 */
	import { onDestroy, onMount } from 'svelte';
	import { sendPresenceBeat } from '$lib/api/client';
	import { browser } from '$app/environment';
	import { page } from '$app/stores';
	import '../app.css';
	import Sidebar from '$lib/components/Sidebar.svelte';
	import { isTopicTab } from '$lib/topicTab';
	import Toaster from '$lib/components/Toaster.svelte';
	import ConfirmHost from '$lib/components/ConfirmHost.svelte';
	import LoginScreen from '$lib/components/LoginScreen.svelte';
	import SetupScreen from '$lib/components/SetupScreen.svelte';
	import GateApprovals from '$lib/components/GateApprovals.svelte';
	import ObserveFeed from '$lib/components/ObserveFeed.svelte';
	import ChatWidget from '$lib/components/ChatWidget.svelte';
	import { isAdmin } from '$lib/stores/capabilities';
	import {
		onEventStream,
		startEventStream
	} from '$lib/stores/events-stream';
	import { bumpJobs } from '$lib/stores/jobs';
	import { AUTH_DISABLED } from '$lib/stores/auth';
	import { session, validateSession, restoreSession, ensureFreshSession } from '$lib/auth/session';
	import { initPrefs } from '$lib/stores/prefs';
	import { getAdminState } from '$lib/api/client';
	import { refreshCapabilities } from '$lib/stores/capabilities';
	import { noteMessage } from '$lib/stores/unread';
	import { handleMentionEvent } from '$lib/stores/mentionNotifications';

	let releaseStream: (() => void) | null = null;
	let offHandler: (() => void) | null = null;
	// Keep-alive del session token: ri-firma proattiva prima della scadenza (12h)
	// così non scade mai a scheda aperta (niente più richieste anonime → viste vuote).
	let sessionTimer: ReturnType<typeof setInterval> | null = null;
	function onVisible() {
		if (!AUTH_DISABLED && document.visibilityState === 'visible') void ensureFreshSession();
	}

	// Bootstrap gate (Admin Auth F1): l'istanza è stata reclamata da un admin?
	// Sta SOPRA l'auth gate: su istanza non reclamata si mostra solo EnrollGate.
	let bootstrapChecked = false;
	let instanceInitialized = true;

	// Auth gate (F2a): si entra SOLO con una sessione valida (login PKI). Il
	// flag PUBLIC_AUTH_DISABLED resta come escape hatch di sviluppo.
	$: loggedIn = AUTH_DISABLED || !!$session;

	onMount(async () => {
		initPrefs();
		try {
			instanceInitialized = (await getAdminState()).initialized;
		} catch {
			// fail-open: backend senza F1 (endpoint assente) → non bloccare.
			instanceInitialized = true;
		}
		bootstrapChecked = true;
		// "Ricordami": se il token è scaduto/assente ma la masterkey è salvata,
		// ri-firma prima di validare → niente re-login a ogni apertura.
		if (!AUTH_DISABLED) {
			await restoreSession();
			await validateSession();
			// controllo periodico (ogni 5 min) + al ritorno in foreground: ri-firma
			// il token prima che scada, o logout pulito se non ri-firmabile.
			sessionTimer = setInterval(() => void ensureFreshSession(), 5 * 60 * 1000);
			if (browser) document.addEventListener('visibilitychange', onVisible);
		}
		avviaBattito();
	});

	// ── Battito di presenza ─────────────────────────────────────────────────
	//
	// Dice due cose che nessuna altra chiamata può dire: in quale stanza sono e
	// se la scheda è in PRIMO PIANO. La seconda la conosce solo il browser.
	//
	// Sta nel layout e non nella pagina del topic perché serve anche quando NON
	// si è in un topic: è così che si distingue «è nella webui, altrove» da «ha
	// la scheda dietro» da «non c'è». Metterlo nella pagina del canale avrebbe
	// dato due stati su quattro.
	let battito: ReturnType<typeof setInterval> | null = null;
	function stanzaCorrente(): string | null {
		const m = ($page?.url?.pathname || '').match(/^\/topics\/([^/]+)\/([^/]+)/);
		return m ? `${decodeURIComponent(m[1])}/${decodeURIComponent(m[2])}` : null;
	}
	function batti() {
		if (!browser || AUTH_DISABLED) return;
		void sendPresenceBeat(stanzaCorrente(), document.visibilityState === 'visible');
	}
	function avviaBattito() {
		if (!browser || battito) return;
		batti();
		// 30s: sotto il TTL di 150s con margine per tre battiti persi. Una
		// scheda in secondo piano viene strozzata a un timer al minuto — per
		// questo il TTL è largo e il cambio di stato NON aspetta il timer.
		battito = setInterval(batti, 30_000);
		// Il passaggio primo piano ↔ sfondo si manda SUBITO: è il momento in cui
		// il pallino deve cambiare, e affidarlo al prossimo tick vorrebbe dire
		// mostrare «ti sta leggendo» a chi ha appena cambiato finestra.
		document.addEventListener('visibilitychange', batti);
	}

	// --- SSE lease (only while authenticated) --------------------------------
	function startStream() {
		if (releaseStream) return;
		releaseStream = startEventStream();
		offHandler = onEventStream((ev) => {
			// The agent-server publishes `agent_activity` whenever an agent
			// records a new entry — use it to refresh the AGENTS grid + JOBS
			// list immediately rather than waiting for the next poll.
			if (ev.type === 'agent_activity') {
				bumpJobs();
			} else if (ev.type === 'channel_message') {
				// Nuovo messaggio in un topic: trigger di riordino RECENTS + refetch
				// dei segnali dal server (il conteggio non si fa più nel client).
				const p = (ev.payload || {}) as { tier?: string; name?: string };
				if (p.tier && p.name) noteMessage(p.tier, p.name);
				handleMentionEvent(p);
			}
		});
	}

	function fermaBattito() {
		if (battito) clearInterval(battito);
		battito = null;
		if (browser) document.removeEventListener('visibilitychange', batti);
	}

	function stopStream() {
		if (offHandler) offHandler();
		if (releaseStream) releaseStream();
		offHandler = null;
		releaseStream = null;
	}

	$: if (browser) {
		if (loggedIn) {
			startStream();
			void refreshCapabilities(); // carica isAdmin per il gating dei widget
		} else stopStream();
	}

	onDestroy(() => {
		stopStream();
		fermaBattito();
		if (sessionTimer) clearInterval(sessionTimer);
		if (browser) document.removeEventListener('visibilitychange', onVisible);
	});

	// Where the help tab shows: the app shell and the topic tabs; not the
	// splash, setup, login, gate or artifact preview pages (#778).
	$: helpTabShown =
		bootstrapChecked &&
		instanceInitialized &&
		loggedIn &&
		!$page.url.pathname.startsWith('/gate/') &&
		!$page.url.pathname.startsWith('/preview/');
</script>

{#if !bootstrapChecked}
	<div class="splash">
		<span class="dot">●</span>
		<p>Verifica istanza…</p>
	</div>
{:else if !instanceInitialized}
	<!-- Nessun superadmin: NON si rivela nulla dell'app. Solo il setup iniziale
	     per configurare il superadmin (unico human accanto a clodia/ophelia). -->
	<SetupScreen />
{:else if $page.url.pathname.startsWith('/gate/')}
	<!-- Decisione gate via link firmato one-time: NO login (il token autorizza).
	     Nessuna shell dell'app. -->
	<slot />
{:else if !loggedIn}
	<!-- Non loggato: si vede SOLO il modulo di login, nient'altro. -->
	<LoginScreen />
{:else if isTopicTab($page.url)}
	<!-- A topic's dedicated tab (clodia-platform#777): only the chat, no navbar.
	     The way back to the navbar is the Home tab. Font scale and theme are
	     global (prefs.ts follows the other tabs, #778). -->
	<main class="main solo">
		<slot />
	</main>
{:else if $page.url.pathname.startsWith('/preview/')}
	<!-- Anteprima artefatto: finestra "chromeless" (aperta in popup), nessuna shell
	     dell'app. L'artefatto vive in un iframe sandbox dentro la pagina di preview. -->
	<slot />
{:else}
	<div class="app">
		<Sidebar />
		<main class="main">
			<slot />
		</main>
	</div>
{/if}
<!-- Helpdesk: the person's DM with sysadmin, beside every page of the app
     shell and every topic tab (clodia-platform#702, #778). Admin-only by owner
     decision (19 Nov 2026). Mounted once, outside the branches above. -->
{#if helpTabShown}{#if $isAdmin}<ChatWidget />{/if}{/if}

<Toaster />
<ConfirmHost />
<!-- Feedback effimero della modalità di osservazione: silenzioso quando i gate
     bloccano davvero (in enforcement si vedono da sé, sono popup). -->
<ObserveFeed />
{#if loggedIn}<GateApprovals />{/if}

<style>
	.app {
		display: flex;
		/* Shell ad altezza fissa: la viewport non scrolla mai come pagina intera;
		   sidebar e header/input restano fissi, scrolla solo il contenuto interno.
		   Robusto al cambio di font-size. */
		/* --ui-zoom compensa lo `zoom` su <html> (Aa+): senza, 100dvh viene scalato
		   dallo zoom e la shell sfora la viewport tagliando il fondo. (issue #2) */
		height: calc(100vh / var(--ui-zoom, 1));
		height: calc(100dvh / var(--ui-zoom, 1));
		overflow: hidden;
	}

	.main {
		flex: 1 1 auto;
		padding: 28px 32px;
		min-width: 0;
		/* il contenuto scrolla qui dentro, non sul body */
		min-height: 0;
		overflow-y: auto;
	}

	/* A topic tab (#777): the chat alone, at the full height of the window,
	   like the shell (same --ui-zoom compensation). */
	.main.solo {
		display: block;
		height: calc(100vh / var(--ui-zoom, 1));
		height: calc(100dvh / var(--ui-zoom, 1));
		overflow: hidden;
	}


	.splash {
		min-height: 100vh;
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 10px;
		color: var(--fg-muted);
	}
	.splash .dot {
		color: var(--accent);
		font-size: 22px;
		animation: pulse 1.2s ease-in-out infinite;
	}
	@keyframes pulse {
		0%,
		100% {
			opacity: 0.35;
		}
		50% {
			opacity: 1;
		}
	}
</style>

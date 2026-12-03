<script lang="ts">
	import { askConfirm } from '$lib/stores/confirm';
	import PageTitle from '$lib/components/PageTitle.svelte';
	import { isTopicTab, topicPath, topicTabHref } from '$lib/topicTab';
	import { sinceLastReset } from '$lib/contextReset';
	import { FILE_ROOTS, citedDirs, linkifyFileRefs, parentDir } from '$lib/fileLinks';
	import { connectedChips, type Chip } from '$lib/connectedChips';
	import ChipPopup from '$lib/components/ChipPopup.svelte';
	import { onMount, onDestroy, tick } from 'svelte';
	import { activeTopic, markSeen, ackMentions, topicKey } from '$lib/stores/unread';
	import { page } from '$app/stores';
	import { session } from '$lib/auth/session';
	import { isAdmin } from '$lib/stores/capabilities';
	import { onEventStream, startEventStream } from '$lib/stores/events-stream';
	import { renderMarkdown } from '$lib/markdown';
	import { fontiDaProporre } from '$lib/fonti.js';
	import ProvenanceDialog from '$lib/components/ProvenanceDialog.svelte';
	import AgentAvatar from '$lib/components/AgentAvatar.svelte';
	import ArtifactCanvas from '$lib/components/ArtifactCanvas.svelte';
	import TopicTriggersPanel from '$lib/components/TopicTriggersPanel.svelte';
	import TopicDataPanel from '$lib/components/TopicDataPanel.svelte';
	import TopicIndexToggle from '$lib/components/TopicIndexToggle.svelte';
	import TopicToolsPanel from '$lib/components/TopicToolsPanel.svelte';
	import ConnectPopup from '$lib/components/ConnectPopup.svelte';
	import MailListsPopup from '$lib/components/MailListsPopup.svelte';
	import RulesPanel from '$lib/components/RulesPanel.svelte';
	import ListenPanel from '$lib/components/ListenPanel.svelte';
	import TrifectaBadge from '$lib/components/TrifectaBadge.svelte';
	import { pushToast } from '$lib/stores/toasts';
	import TopicMark from '$lib/components/TopicMark.svelte';
	import TopicMetaDialog from '$lib/components/TopicMetaDialog.svelte';
	import type { TopicTodo } from '$lib/api/types';
	import Modal from '$lib/components/Modal.svelte';
	import EdgeTabPanel from '$lib/components/EdgeTabPanel.svelte';
	import { topicLogoUrl as logoObjectUrl, dimenticaLogo } from '$lib/topicLogo';
	import SpawnTree from '$lib/components/SpawnTree.svelte';
	import AgentLiveBox from '$lib/components/AgentLiveBox.svelte';
	import MultiSpawnBadge from '$lib/components/MultiSpawnBadge.svelte';
	import { seedName, setKnownSeeds } from '$lib/agents';
	import {
		ApiError,
		getAgents,
		getChannel,
		resetChannelTrifecta,
		getChannelMessages,
		getChannelMessagesAndPresence,
		getChannelReasoning,
		getChannelReasoningIndex,
		type PresenceState,
		postChannelMessage,
		resetChannelContext,
		interruptChannel,
		setChannelParticipant,
		decideJobProposal,
		apiGet,
		apiPost,
		getChannelEligibility,
		resolveRoutingChoice,
		getChannelFiles,
		uploadChannelFile,
		downloadTopicZip,
		channelFileUrl,
		setTopicLogo,
		clearTopicLogo,
		editTopicEgressScope,
		getTopicEgressScope,
		setTopicOrchestrator,
		API_BASE_URL,
		setTopicStatus,
		setTopicGoal,
		addLocalFolder,
		removeLocalFolder,
		getTopicConnectors,
		getChannelTools,
		getDataCatalog,
		getConnectorAction,
		applyConnectorAction,
		TOPIC_STATUSES,
		type ChannelInfo,
		type ChannelMessage,
		type ChannelFile,
	} from '$lib/api/client';
	import { getTopicAgentsMd, saveTopicAgentsMd, type TopicAgentsMd } from '$lib/api/client';
	import { getTopicListen, type ListenSource } from '$lib/api/client';
	import { copyAddress } from '$lib/clipboard';
	import { openSignedFile } from '$lib/download';
	import { toastSuccess, toastError } from '$lib/stores/toasts';
	import { expandChannelAliases } from '$lib/channelAliases';
	import { channelAliases, loadChannelAliases } from '$lib/stores/channelAliases';
	import AliasPills from '$lib/components/AliasPills.svelte';
	import { consumePersistedAll, resolveLiveKey, idleLiveKeys } from '$lib/liveReply';
	import { liveBoxEntries } from '$lib/liveBox';
	import {
		bolleConRagionamento,
		indiceRagionamento,
		ragionamentoDaRichiedere,
		statoRagionamento, passiRagionamento } from '$lib/reasoning';
	import { etichettaTool, type PassoTool } from '$lib/toolLabel';
	import { turnContinuity, liveContinuesLast } from '$lib/turnGrouping';
	import { pollDelay, POLL_ATTIVO_MS } from '$lib/polling';
	import { fondiConEcho } from '$lib/echoLocale';
	import { decideBatch, gateBatch, gateBatchScelte, gateCardState, gateCardVisibile, gateGroups, recordDecision } from '$lib/gateCard';
	import { CHOICES_RE, leggiChoices, pillsAttive } from '$lib/pillPersistenti';
	import GateGroupCard from '$lib/components/GateGroupCard.svelte';
	import GateCard from '$lib/components/GateCard.svelte';
	import { pinnedGates } from '$lib/gatePinned.js';
	import { PAGE_CONTEXT_RE } from '$lib/pageContext';
	import { currentRoom } from '$lib/stores/helpdesk';
	import RetierDialog from '$lib/components/RetierDialog.svelte';
	import { chipStanza, titoloChip } from '$lib/modelloInStanza';
	import { puoDiventareObiettivo, eObiettivoFissato, statoObiettivo, attendeOwner } from '$lib/goal';
	import type { TierWarning } from '$lib/api/types';
	import type { ConnectorActionState, TopicConnectors, Toolbox, DataCatalogEntry } from '$lib/api/client';
	import { azioniDiTopic, esempiPerDirezione, tipoDiCampo, AVVISO_GRUPPO } from '$lib/connettori';
	import ConnectorIcon from '$lib/components/ConnectorIcon.svelte';
	import { righePerNome, badgeDi, ordinaPerRuolo } from '$lib/ruoliMostrati';

	$: params = $page.params as Record<string, string>;
	$: tier = params.tier ?? '';
	$: name = params.name ?? '';

	// Visita (issue#83): spegne SOLO il pallino attività. Le mention si spengono
	// con l'ack esplicito quando la coda dei messaggi è renderizzata (vedi
	// _ackTail); i gate mai per lettura. Alla chiusura libero il topic attivo.
	$: if (tier && name) {
		activeTopic.set(topicKey(tier, name));
		markSeen(tier, name);
	}

	// Ack di lettura delle mention: SOLO quando l'ultimo messaggio è stato
	// davvero renderizzato e la vista è in fondo (non alla mera apertura).
	// `_ackedTs` evita di rimandare lo stesso ack a ogni evento di scroll.
	let _ackedTs = '';
	function _ackTail() {
		const last = messages[messages.length - 1];
		if (!last?.ts || !isNearBottom || last.ts === _ackedTs) return;
		_ackedTs = last.ts;
		ackMentions(tier, name, last.ts);
	}
	onDestroy(() => activeTopic.set(null));

	let info: ChannelInfo | null = null;
	// The helpdesk widget names the page it is opened from (#702): for a room it
	// says whether it is a DM. Only `meta.kind` leaves this page — never content.
	$: currentRoom.set(info ? { tier, name, kind: info.meta?.kind } : null);
	onDestroy(() => currentRoom.set(null));

	// Transient warning when the channel's trifecta reaches 3/3 (untrusted input
	// in, private data reachable, a way out). Shown once when the page opens on a
	// 3/3 channel and again only on a real < 3 → 3 transition — never on every
	// poll. `_trifectaSeen` is the last score seen for the CURRENT topic in this
	// page session; the topic-switch block resets it, so it is per-topic (a
	// «reset trifecta» reload keeps it).
	const TRIFECTA_WARN_TTL_MS = 15000;
	let _trifectaSeen: number | null = null;
	function checkTrifecta(next: ChannelInfo | null) {
		const score = next?.trifecta?.score;
		if (typeof score !== 'number') return; // not readable: keep the last value
		const prev = _trifectaSeen;
		_trifectaSeen = score;
		if (score >= 3 && (prev === null || prev < 3)) {
			pushToast({
				kind: 'warning',
				message:
					'Trifecta 3/3 in questo canale: è entrato contenuto non fidato, ci sono dati raggiungibili e un\'uscita possibile. Controlla le azioni verso l\'esterno prima di confermarle.',
				ttlMs: TRIFECTA_WARN_TTL_MS
			});
		}
	}
	let messages: ChannelMessage[] = [];
	let files: ChannelFile[] = [];
	const BOTTOM_THRESHOLD_PX = 64;
	let isNearBottom = true;
	let showNewMessages = false;
	// Browser file navigabile: subpath corrente relativo a files/ ('' = radice).
	let filePath = '';
	let filesLoading = false;
	let zipping = false;
	async function downloadZip() {
		if (zipping) return;
		zipping = true;
		try {
			await downloadTopicZip(tier, name);
		} catch (e) {
			loadErr = e instanceof Error ? e.message : String(e);
		} finally {
			zipping = false;
		}
	}
	$: crumbs = filePath ? filePath.split('/') : [];

	// Timeline dei recap (TLDR storici): il recap sotto al titolo è cliccabile.
	let showRecap = false;

	// --- Regole dello scope (AGENTS.md) ------------------------------------
	// Il testo che entra nel contesto di OGNI agente della stanza a OGNI turno.
	// Fino al 6 ago 2026 stava in files/, dove qualunque partecipante poteva
	// caricarlo; ora vive nel control-plane e si scrive solo con un verbo gated.
	// `authoritative=false` significa che quel topic non è ancora migrato e il
	// testo è ancora quello vecchio: va detto, perché lo stesso testo vale due
	// cose diverse a seconda di chi poteva scriverlo.
	let showRules = false;
	let rules: TopicAgentsMd | null = null;
	let rulesDraft = '';
	let rulesBusy = false;
	let rulesErr = '';
	let rulesLoadedFor = '';
	/** Le regole di QUESTO topic sono state lette davvero.
	 *
	 *  Da tenere distinto da «la bozza è vuota»: una bozza vuota può voler dire
	 *  «non ci sono regole» oppure «non sono riuscito a leggerle», e nel secondo
	 *  caso salvare le rimuove. La differenza sta solo qui. */
	$: rulesLoaded = rulesLoadedFor === `${tier}/${name}`;

	async function loadRules() {
		const key = `${tier}/${name}`;
		try {
			rules = await getTopicAgentsMd(tier, name);
			rulesDraft = rules.text ?? '';
			rulesLoadedFor = key;
			rulesErr = '';
		} catch (e) {
			rulesErr = e instanceof Error ? e.message : String(e);
		}
	}

	async function openRules() {
		showRules = !showRules;
		if (showRules && rulesLoadedFor !== `${tier}/${name}`) await loadRules();
	}

	async function saveRules() {
		if (rulesBusy) return;
		rulesBusy = true;
		rulesErr = '';
		try {
			await saveTopicAgentsMd(tier, name, rulesDraft, rules?.version ?? null);
			await loadRules();
			toastSuccess('Regole dello scope aggiornate');
		} catch (e) {
			const msg = e instanceof Error ? e.message : String(e);
			// 409 = qualcun altro ha scritto: si rilegge e si rifonde, non si
			// ritenta uguale. Dirlo qui evita che l'utente prema di nuovo Salva
			// e sovrascriva senza saperlo.
			rulesErr = /409|conflitto/i.test(msg)
				? 'Qualcun altro ha modificato le regole nel frattempo. Ricarica, rileggi le sue modifiche e riapplica le tue.'
				: msg;
		} finally {
			rulesBusy = false;
		}
	}
	function fmtRecapDate(ts: string): string {
		try {
			return new Date(ts).toLocaleDateString('it-IT', { day: '2-digit', month: 'short', year: 'numeric' });
		} catch { return ts; }
	}
	function sameFiles(a: ChannelFile[], b: ChannelFile[]): boolean {
		if (a.length !== b.length) return false;
		for (let i = 0; i < a.length; i++) {
			if (a[i].kind !== b[i].kind || a[i].name !== b[i].name || a[i].path !== b[i].path) return false;
		}
		return true;
	}
	// silent=true (poll di background): niente spinner/dim e riassegna `files`
	// SOLO se la lista è davvero cambiata → la sidebar non flickera ad ogni giro.
	// Motivo per cui i file non sono elencabili (storage remoto giù, es. token
	// Drive scaduto). Prima di questo il catch ingoiava tutto e il pannello
	// mostrava una cartella vuota: indistinguibile da un topic senza file.
	let filesError = '';
	async function loadFiles(silent = false) {
		if (!silent) filesLoading = true;
		const requestedPath = filePath;
		try {
			const next = await getChannelFiles(tier, name, requestedPath);
			if (!sameFiles(next, files)) files = next;
			filesError = '';
		} catch (e) {
			// 424 = storage del topic non disponibile: il backend ha già formulato
			// un motivo azionabile, lo mostriamo così com'è. Gli altri errori non
			// devono cancellare la lista già caricata.
			const msg = e instanceof ApiError || e instanceof Error ? e.message : String(e);
			filesError = msg;
			if (e instanceof ApiError && e.status === 424) files = [];
			// Una cartella può essere stata rimossa mentre è aperta. #598 rende
			// questo errore distinto da una cartella vuota: torna alla radice, ma
			// solo se nel frattempo l'utente non ha già navigato altrove.
			if (requestedPath && filePath === requestedPath &&
				!(e instanceof ApiError && e.status === 424)) {
				filePath = '';
				try {
					const root = await getChannelFiles(tier, name);
					if (!sameFiles(root, files)) files = root;
					filesError = '';
				} catch {
					/* il refresh periodico riproverà */
				}
			}
		} finally {
			if (!silent) filesLoading = false;
		}
	}
	function openDir(entry: ChannelFile) {
		filePath = entry.path; // path già relativo alla root del topic
		void loadFiles();
	}
	function gotoCrumb(idx: number) {
		// idx = -1 → radice; altrimenti fino al segmento idx incluso
		filePath = idx < 0 ? '' : crumbs.slice(0, idx + 1).join('/');
		void loadFiles();
	}
	let loadErr = '';
	let initialLoading = true;
	// Idoneità degli AeI al tier del topic: name → {eligible, available, warn}.
	// Due bit, due domande (clodia-platform#190): `eligible` è l'APPARTENENZA
	// (durevole: lo stack dichiarato regge il tier) e filtra il solo dropdown
	// d'invito; `available` è «può rispondere adesso» e qui è un BADGE. Nessuno
	// dei due toglie un partecipante dalla lista: fino all'11 ago 2026 lo faceva
	// `eligible`, e un provider in pausa bastava a mostrare una stanza vuota.
	type Elig = { eligible: boolean; available: boolean; warn: boolean; context: import('$lib/api/client').AgentContext | null; provider: string | null; model: string | null };
	let eligibility: Record<string, Elig> = {};
	/** Il chip della stanza: `provider · modello`, una coppia sola (#315). */
	function chipDi(agent: string): { testo: string; titolo: string } {
		const e = eligibility[agent];
		return { testo: chipStanza(e?.provider, e?.model), titolo: titoloChip(e?.provider, e?.model) };
	}
	async function loadEligibility(t: string, n: string) {
		try {
			const r = await getChannelEligibility(t, n);
			const m: Record<string, Elig> = {};
			// `available` manca finché il backend non è aggiornato: il default è
			// `true`, cioè nessun badge. Un `?? false` marcherebbe tutta la stanza
			// come spenta nella finestra fra i due deploy.
			for (const a of r.agents) m[a.name] = { eligible: a.eligible, available: a.available ?? true, warn: a.warn, context: a.context, provider: a.provider ?? null, model: a.model ?? null };
			eligibility = m;
		} catch {
			/* ignore: senza dati non marchiamo e non nascondiamo nessuno */
		}
	}
	// Colore del "termometro" di contesto: verde <50%, arancione <80%, rosso oltre.
	function ctxColor(pct: number): string {
		return pct < 0.5 ? '#4ade80' : pct < 0.8 ? '#f59e0b' : '#ef4444';
	}
	let tierWarning: TierWarning | null = null;
	let draft = '';
	let sending = false;
	let stopping = false;
	/** Etichette dei box il cui ⏹ è già stato premuto e non ha ancora risposto:
	 *  il bottone si disabilita da solo, così due click non mandano due
	 *  interruzioni per lo stesso turno (clodia-platform#403). */
	let stoppingAgents: string[] = [];
	let resetting = false;
	let newParticipant = '';
	let stream: HTMLElement;
	// POLLING ADATTIVO (issue: 594 richieste in 3 minuti con tre topic aperti).
	// Era `setInterval(refreshLive, 5000)`: quattro chiamate ogni cinque secondi
	// per ogni scheda, anche in background e anche su una stanza ferma da ore.
	// Il costo non è del server (25 ms per chiamata) ma del BROWSER, che
	// riscaricava 368.546 caratteri dodici volte al minuto.
	//
	// Ora l'intervallo lo decide `pollDelay` in `$lib/polling` e si riprogramma
	// dopo OGNI giro con setTimeout: un intervallo fisso non può cambiare passo,
	// e cambiarlo con clearInterval/setInterval a ogni transizione era il modo
	// per dimenticarne una.
	let poll: ReturnType<typeof setTimeout> | null = null;
	/** Ultimo segno di vita del canale: un messaggio nuovo o un evento SSE. */
	let ultimoSegno = Date.now();
	/** La scheda è in primo piano? Su SSR non c'è `document`: si assume sì. */
	let schedaVisibile = true;
	/** Attesa del timer in volo, per sapere se vale la pena riprogrammarlo. */
	let attesaCorrente: number | null = null;
	function segnoDiVita() {
		ultimoSegno = Date.now();
		// Si riprogramma SOLO per accorciare, cioè quando la stanza si risveglia
		// mentre il timer è sul giro lungo. Riprogrammare a ogni segno sarebbe la
		// trappola: durante uno streaming arrivano centinaia di delta, ognuno
		// azzererebbe l'attesa, e il poll — la cintura — non scatterebbe MAI
		// proprio nel momento in cui serve.
		if (attesaCorrente !== null && attesaCorrente > POLL_ATTIVO_MS) programmaPoll();
	}
	function programmaPoll() {
		if (poll) clearTimeout(poll);
		poll = null;
		const attesa = pollDelay({
			visibile: schedaVisibile,
			// `activeWorking` è la verità sul turno: la stessa che alimenta
			// l'indicatore «sta scrivendo».
			turnoAttivo: activeWorking.length > 0,
			msDaUltimoSegno: Date.now() - ultimoSegno
		});
		attesaCorrente = attesa;
		if (attesa === null) return; // scheda nascosta: si riprende al ritorno
		poll = setTimeout(async () => {
			await refreshLive();
			programmaPoll();
		}, attesa);
	}
	function onVisibilityChange() {
		const prima = schedaVisibile;
		schedaVisibile = typeof document === 'undefined' || !document.hidden;
		// Tornando in primo piano si fa UN refresh subito: la scheda in
		// background ha smesso di chiedere, quindi ciò che mostra è vecchio, e
		// aspettare il prossimo giro sarebbe la stessa attesa di prima con
		// l'aggravante di sembrare rotta.
		if (schedaVisibile && !prima) void refreshLive();
		programmaPoll();
	}
	let loadedKey = '';
	let fileInput: HTMLInputElement;
	let composer: HTMLTextAreaElement;
	let expandedComposer: HTMLTextAreaElement;
	let composerExpanded = false;

	// "sta scrivendo…" — pilotato dagli eventi SSE channel_typing del backend.
	let typing: string[] = [];
	const typingTimers: Record<string, ReturnType<typeof setTimeout>> = {};
	function setTyping(agent: string, on: boolean) {
		if (typingTimers[agent]) {
			clearTimeout(typingTimers[agent]);
			delete typingTimers[agent];
		}
		if (on) {
			if (!typing.includes(agent)) typing = [...typing, agent];
			// safety: auto-pulizia se lo 'stop' si perde
			typingTimers[agent] = setTimeout(() => (typing = typing.filter((a) => a !== agent)), 90000);
		} else {
			typing = typing.filter((a) => a !== agent);
			// NON azzerare qui il live: "typing off" scatta anche quando il main
			// agent è idle / in ATTESA dei subagent (che stanno ancora lavorando) →
			// azzerare farebbe sparire la barra task/tools mentre i subagent girano.
			// Il reset avviene all'arrivo del messaggio finale (refreshMessages).
		}
	}
	// Responder con turno attivo secondo il BACKEND (pollato via getChannel): così
	// riaprendo il topic a metà turno l'indicatore c'è comunque, anche se gli eventi
	// SSE che costruiscono il box "ragionamento" sono già passati.
	let workingResponders: string[] = [];
	// Le due sorgenti parlano DUE VOCABOLARI: gli eventi `channel_typing` portano
	// il nome dello SPAWN (`fullstack-dev-71`, il turno parte con `_spawn_label`),
	// `active_responders` è per contratto dichiarato una lista di SEED
	// (`fullstack-dev`). Un `Set` deduplica per stringa, non per identità: le due
	// voci non collidevano e un unico scrittore veniva contato due volte, fino al
	// plurale — «fullstack-dev-71 e fullstack-dev stanno scrivendo…».
	//
	// Si vedeva solo sugli agenti multi_spawn con uno spawn materializzato: senza,
	// `_spawn_label` ripiega sul seed, le stringhe coincidono e il Set bastava.
	//
	// Il seed si chiede a `seedName`, che taglia `-N` SOLO se il prefisso è un seed
	// noto: tagliarlo alla cieca fonderebbe un seed `worker-2` dentro `worker`.
	$: activeWorking = (() => {
		const giàInTyping = new Set(typing.map(seedName));
		return Array.from(
			new Set([...typing, ...workingResponders.filter((s) => !giàInTyping.has(seedName(s)))])
		);
	})();
	$: typingLabel =
		activeWorking.length === 0
			? ''
			: `${activeWorking.join(' e ')} ${activeWorking.length === 1 ? 'sta scrivendo' : 'stanno scrivendo'}…`;

	// La barra 🧭 del routing non c'è più (clodia-platform#468): da quando
	// l'instradamento passa solo dall'orchestratore o da una menzione diretta,
	// non restava niente da correggere — il pannello mostrava un punteggio che
	// nessuno usava e occupava il posto sotto la chat. Al suo posto sta la
	// didascalia dell'obiettivo. Le rotte del backend restano (decisione
	// dell'owner) e il client le espone ancora: qui sparisce la superficie.
	// Cosa si perde davvero, ed è dichiarato: il chip «passa il turno adesso a
	// X». Fermare un turno in corso resta possibile col ⏹ nel box live, che
	// però interrompe soltanto — non consegna il turno a un altro agente.

	// --- Ragionamento / attività live del turno del risponditore -----------
	// Il backend emette thinking_chunk / message_chunk / tool_use sul bus, con
	// chat_id = `chan:{tier}:{name}:{agent}`. Li accumuliamo in un pannello
	// "Ragionamento" comprimibile (di default chiuso): sui task lunghi mostra
	// che l'agente sta effettivamente lavorando, invece di sembrare bloccato.
	// I passi sono COPPIE {breve, esteso} (#453): la riga mostra la forma
	// succinta, il tooltip quella integrale. Tenerle insieme dal punto in cui
	// nascono evita che il componente debba ri-analizzare una stringa già
	// formattata per ricavarne l'originale.
	type LiveAgentState = { think: string; reply: string; tools: PassoTool[] };
	let liveAgents: Record<string, LiveAgentState> = {};
	// Un box per agente (issue#105): ragionamento e tool stanno nello stesso
	// riquadro e l'apertura è per-box, dentro AgentLiveBox. Prima `thinkOpen`
	// era una variabile sola condivisa: espandere un agente li apriva tutti.
	const chatBelongs = (cid: unknown) =>
		typeof cid === 'string' && cid.startsWith(`chan:${tier}:${name}:`);
	// chat_id → nome dello SPAWN (`clodia-124`), dall'evento `spawn_label` che il
	// backend pubblica una volta per turno. Serve perché il `chat_id` porta
	// l'ordinale di CANALE (`chan:…:seed#2`) o il seed nudo, cioè un numero
	// relativo e riusabile o nessun numero: durante il turno si leggeva un nome e
	// a turno finito un altro, per la stessa istanza. Il progressivo di spawn è
	// l'identità vera (per seed, mai riusata) e va mostrato sempre.
	let spawnByChat: Record<string, string> = {};
	function agentFromChatId(cid: unknown): string | null {
		if (!chatBelongs(cid)) return null;
		const noto = spawnByChat[String(cid)];
		// Fallback sulla coda del chat_id finché lo `spawn_label` non è arrivato
		// (sessione nata prima che la pagina fosse aperta): un'etichetta meno
		// precisa è meglio di nessun box live.
		return noto || String(cid).split(':').at(-1) || null;
	}
	function liveFor(agent: string): LiveAgentState {
		return liveAgents[agent] ?? { think: '', reply: '', tools: [] };
	}
	function updateLive(agent: string, patch: Partial<LiveAgentState>) {
		const replyWillGrow = typeof patch.reply === 'string' && patch.reply !== liveFor(agent).reply;
		const shouldFollow = replyWillGrow && isNearBottom;
		liveAgents = { ...liveAgents, [agent]: { ...liveFor(agent), ...patch } };
		if (replyWillGrow) {
			void tick().then(() => {
				// La crescita della bubble segue solo chi era già in fondo. Se
				// l'utente sta rileggendo, non spostare la viewport sotto i suoi occhi.
				if (shouldFollow && isNearBottom) {
					scrollDown();
				} else if (!isNearBottom) {
					showNewMessages = true;
				}
			});
		}
	}
	// Sequenza dei tool del turno (issue#105): prima ogni chiamata SOSTITUIVA la
	// precedente, quindi il box mostrava solo l'ultimo step e il lavoro già fatto
	// spariva. Ora si accodano, con un tetto per non far crescere il DOM sui turni
	// lunghi; il duplicato consecutivo (stesso tool, stesso summary) non si ripete.
	const MAX_STEPS = 25;
	function pushStep(agent: string, step: PassoTool): PassoTool[] {
		const prev = liveFor(agent).tools;
		// Il duplicato si riconosce sulla forma ESTESA: due chiamate diverse
		// possono avere la stessa riga breve (i primi due argomenti coincidono e
		// il resto no), e collassarle nasconderebbe lavoro davvero fatto.
		if (prev[prev.length - 1]?.esteso === step.esteso) return prev;
		return [...prev, step].slice(-MAX_STEPS);
	}
	/** Autori-agente dei messaggi arrivati DOPO `sinceId` (compresi i non-ultimi).
	 *
	 *  `sinceId` assente (primo carico) → nessuno: al mount non c'è live da
	 *  chiudere, e trattare tutta la storia come "nuova" azzererebbe il live di un
	 *  turno in corso appena si riapre il topic — che è precisamente il caso per
	 *  cui `active_responders` esiste.
	 */
	function newAiAuthors(items: ChannelMessage[], sinceId?: string | null): string[] {
		return newAiTexts(items, sinceId).map(([autore]) => autore);
	}
	/** Come `newAiAuthors`, ma con i TESTI, per autore e in ordine di pubblicazione.
	 *
	 *  Servono a `resetLiveReply`: per togliere dalla bolla live ciò che è appena
	 *  diventato permanente bisogna sapere COSA è stato persistito, non solo da
	 *  chi. E servono in ordine, perché fra due poll un turno può chiudere più
	 *  blocchi e ognuno consuma il pezzo di buffer che gli corrisponde.
	 */
	function newAiTexts(items: ChannelMessage[], sinceId?: string | null): Array<[string, string[]]> {
		if (!sinceId) return [];
		const at = items.findIndex((m) => m.id === sinceId);
		const fresh = at >= 0 ? items.slice(at + 1) : items;
		const per = new Map<string, string[]>();
		for (const m of fresh) {
			if (m.kind !== 'ai') continue;
			per.set(m.author, [...(per.get(m.author) ?? []), m.text || '']);
		}
		return Array.from(per);
	}

	function resetLive(agent?: string) {
		if (!agent) {
			liveAgents = {};
			return;
		}
		const next = { ...liveAgents };
		delete next[agent];
		liveAgents = next;
	}
	/** Toglie dal testo in streaming SOLO ciò che è appena diventato permanente,
	 *  lasciando ragionamento, tool e la coda non ancora persistita.
	 *
	 *  È ciò che serve quando una bolla si è appena PERSISTITA (clodia-platform#243):
	 *  il blocco di testo è diventato un messaggio vero, quindi la copia
	 *  provvisoria va via — ma il turno continua, e cancellare anche `think`/
	 *  `tools` spegnerebbe il box del ragionamento di un agente ancora al lavoro.
	 *
	 *  E non va cancellato nemmeno tutto il testo (clodia-platform#250): il poll
	 *  che porta il messaggio persistito è asincrono, e quando la sua risposta
	 *  arriva il buffer contiene già l'inizio del blocco SUCCESSIVO, che nessuno
	 *  ristreamerà. Svuotarlo mandava la bolla nello stato vuoto — cioè fuori dal
	 *  filtro di `liveReplies`, cioè smontata e poi rimontata al delta dopo: un
	 *  lampeggio per blocco, e con più agenti in parallelo il lampeggio continuo.
	 *  La sottrazione sta in `$lib/liveReply` e ha il suo controllo eseguibile.
	 *
	 *  La fine del turno la dichiara `active_responders` (la cintura in
	 *  `refreshInfo`), che è la sola cosa che la sappia davvero: l'arrivo di un
	 *  messaggio NON è fine del turno, ed è esattamente l'equivoco che faceva
	 *  sparire le risposte parziali sotto gli occhi di chi leggeva.
	 */
	function resetLiveReply(agent: string, persistiti: string[]) {
		// L'autore del messaggio e la chiave del box live possono essere due nomi
		// della stessa istanza: SEED per i messaggi postati via tool gateway,
		// SPAWN per la mappa live (clodia-platform#294). Si traduce prima di
		// cercare, invece di confrontare stringhe di vocabolari diversi.
		const chiave = resolveLiveKey(liveAgents, agent, seedName, persistiti);
		const cur = chiave ? liveAgents[chiave] : null;
		if (!chiave || !cur || !cur.reply) return;
		const resto = consumePersistedAll(cur.reply, persistiti);
		if (resto === cur.reply) return;
		liveAgents = { ...liveAgents, [chiave]: { ...cur, reply: resto } };
	}
	/** Quali box stanno a schermo. Il calcolo sta in `$lib/liveBox` e ha i suoi
	 *  casi eseguibili: la regola è «finché il backend dichiara il turno, il box
	 *  resta» — non «finché ci sono byte nei buffer» (clodia-platform#417).
	 *
	 *  Qui c'era il filtro sui buffer, e faceva sparire il box di ragionamento a
	 *  metà turno: ogni volta che i tre buffer si trovavano vuoti insieme — il
	 *  blocco appena persistito e il successivo non ancora cominciato, o la
	 *  stanza riaperta dopo che gli eventi SSE erano già passati — l'agente
	 *  usciva dalla lista e il suo box veniva SMONTATO, per ricomparire al delta
	 *  dopo. A spegnerlo resta la sola cintura di `refreshInfo`, che è l'unica a
	 *  sapere che il turno è finito davvero. */
	$: liveEntries = liveBoxEntries(liveAgents, workingResponders, seedName);
	$: liveReplies = liveEntries.filter(([, l]) => l.reply);
	$: hasLive = liveEntries.length > 0;
	function visibleMessages(items: ChannelMessage[]): ChannelMessage[] {
		return sinceLastReset(items).messages;
	}
	$: shownMessages = visibleMessages(messages);
	/** Dove saldare le bolle: da `CLODIA_BUBBLE_PER_BLOCK` (clodia-platform#243)
	 *  un turno arriva in N messaggi, e renderli come N bolle distinte è ciò che
	 *  a schermo sembra una risposta che «collassa e ricomincia» a ogni blocco.
	 *  Le saldature li rimettono in una bolla sola che cresce. Il calcolo sta in
	 *  `$lib/turnGrouping` e ha il suo controllo eseguibile. */
	$: continuity = turnContinuity(shownMessages, seedName);
	/** ...e la coda in streaming si salda all'ultimo blocco già persistito, o il
	 *  salto resterebbe, solo spostato di un blocco. Per chiave e non con un
	 *  booleano: con più agenti che rispondono insieme si salda SOLO quello che
	 *  continua l'ultimo messaggio, mentre gli altri restano bolle a sé. */
	$: liveSaldate = new Set(
		liveReplies
			.map(([chiave]) => chiave)
			.filter((chiave) => liveContinuesLast(shownMessages, chiave, seedName))
	);

	// --- Ragionamento dei turni GIÀ CONCLUSI (clodia-platform#484) -----------
	// Il box live mostra il ragionamento mentre scorre, e finisce lì: chi
	// riapre il canale dopo non aveva nessun modo di rileggerlo. Ora il server
	// lo conserva e lo lega alla bolla che quel turno ha prodotto; qui si tiene
	// l'indice (quali bolle ne hanno uno) e si scarica il testo solo di quelle
	// che qualcuno apre davvero — il ragionamento di un turno sono decine di KB,
	// portarseli dietro tutti a ogni poll sarebbe pagarli per non guardarli.
	/** Id dei messaggi per cui lo store dichiara di avere un ragionamento. */
	let indiceRag: string[] = [];
	/** Text per id. Missing = never requested, `null` = request in flight,
	 *  `{ error }` = failed (shown with a retry), else loaded. See
	 *  `statoRagionamento` in $lib/reasoning. */
	let ragCaricato: Record<
		string,
		| {
				text: string;
				truncated: boolean;
				tools: Array<{ tool: string; input_summary: string }>;
				toolsOmitted: number;
		  }
		| { error: string }
		| null
	> = {};
	/** Quali bolle sono espanse. */
	let ragAperti: Record<string, boolean> = {};
	/** Chi mostra il 💭: lo decide `$lib/reasoning`, non una condizione qui. */
	$: bolleRag = bolleConRagionamento(shownMessages, indiceRag);

	async function aggiornaIndiceRagionamento() {
		try {
			indiceRag = indiceRagionamento(await getChannelReasoningIndex(tier, name));
		} catch {
			// Un canale senza storico, o una rotta non ancora deployata, non
			// deve rompere la chat: semplicemente nessun 💭.
		}
	}

	async function caricaRagionamento(id: string) {
		if (!ragionamentoDaRichiedere(ragCaricato[id])) return;
		ragCaricato = { ...ragCaricato, [id]: null };
		const canale = `${tier}/${name}`;
		try {
			const v = await getChannelReasoning(tier, name, id);
			if (`${tier}/${name}` !== canale) return; // the channel changed meanwhile
			ragCaricato = {
				...ragCaricato,
				[id]: {
					text: v.text ?? '',
					truncated: v.truncated,
					tools: passiRagionamento(v),
					toolsOmitted: v.tools_omitted ?? 0
				}
			};
		} catch (e) {
			if (`${tier}/${name}` !== canale) return;
			// A failure is a state of its own, with a retry: left as `null` it
			// would read "loading…" forever and never be asked again.
			const msg = e instanceof ApiError || e instanceof Error ? e.message : String(e);
			ragCaricato = { ...ragCaricato, [id]: { error: msg || 'errore sconosciuto' } };
		}
	}

	async function apriRagionamento(id: string) {
		ragAperti = { ...ragAperti, [id]: !ragAperti[id] };
		// Reopening after a failure asks again, like the retry button.
		if (ragAperti[id]) await caricaRagionamento(id);
	}

	/** Reply: cita il messaggio (anteprima in corsivo) e tagga l'autore. */
	let replyingTo: { author: string; snippet: string } | null = null;
	/** Anteprima-citazione di un messaggio, dal testo PULITO (senza marcatore
	 *  choices e senza eventuale quote già presente). */
	function replySnippet(m: ChannelMessage): { author: string; snippet: string } {
		const clean = stripChoices(splitQuote(m.text || '').body);
		const flat = clean.replace(/\s+/g, ' ').trim();
		const snippet = flat.length > 140 ? flat.slice(0, 140) + '…' : flat || '(allegato)';
		return { author: m.author, snippet };
	}
	function replyTo(m: ChannelMessage) {
		replyingTo = replySnippet(m);
		const base = draft.trim();
		draft = base ? `${base} @${m.author} ` : `@${m.author} `;
		void tick().then(() => {
			composer?.focus();
			composer?.setSelectionRange(draft.length, draft.length);
		});
	}
	function cancelReply() {
		replyingTo = null;
	}

	let copiedMessageId = '';
	let copyResetTimer: ReturnType<typeof setTimeout> | null = null;
	async function copyMessageMarkdown(m: ChannelMessage) {
		try {
			await navigator.clipboard.writeText(m.text);
		} catch {
			// Fallback per browser/contesti che non espongono Clipboard API.
			const area = document.createElement('textarea');
			area.value = m.text;
			area.style.position = 'fixed';
			area.style.opacity = '0';
			document.body.appendChild(area);
			area.select();
			document.execCommand('copy');
			area.remove();
		}
		copiedMessageId = m.id;
		if (copyResetTimer) clearTimeout(copyResetTimer);
		copyResetTimer = setTimeout(() => {
			if (copiedMessageId === m.id) copiedMessageId = '';
			copyResetTimer = null;
		}, 1600);
	}

	// Pills di scelta: un agente può includere nel testo un marcatore invisibile
	//   singola:  <!-- choices=a,b,c -->        → click su una pill → invia subito
	//   multipla: <!-- choices-multi=a,b,c -->  → pill toggle + pill "✓ Conferma" (=enter)
	// Lettura del marcatore e «quali pill sono ancora vive» stanno in
	// `$lib/pillPersistenti`: la seconda è la regola della issue#407 e ha il suo
	// controllo eseguibile.
	/** Scelte già risolte con un click IN QUESTA PAGINA. Dopo un ricarico la
	 *  memoria non c'è più, e a chiudere la domanda resta la risposta stessa,
	 *  che è nella conversazione (vedi `pillsAttive`). */
	let choiceRisolte = new Set<string>();
	$: pillsVive = pillsAttive(shownMessages, choiceRisolte);
	// Marker ROUTER: il backend ha trovato più agenti entro il margine e chiede
	// all'umano chi deve prendere il turno. Il click NON invia una chat normale:
	// risolve il routing e salva l'esempio supervisionato.
	const _ROUTE_RE = /<!--\s*routing-choices\s*=(.*?)-->/i;
	// Companion marker emitted next to the choices one: it binds the dialog to the
	// turn it is about (owner + source message id). The UI never reads it — the
	// backend does, when resolving the choice — but it MUST be stripped before
	// rendering, exactly like the others.
	const _ROUTEREQ_RE = /<!--\s*routing-request\s*=.*?-->/i;
	function msgRoutingChoices(text: string): string[] | null {
		const m = (text || '').match(_ROUTE_RE);
		if (!m) return null;
		const items = m[1].split(/[,;|]/).map((s) => s.trim()).filter(Boolean);
		return items.length ? Array.from(new Set(items)) : null;
	}
	let routingChoiceBusy = false;
	let routingChoiceDone: Record<string, string> = {};
	async function chooseRoute(agent: string, m: ChannelMessage) {
		if (routingChoiceBusy) return;
		routingChoiceBusy = true;
		try {
			const res = await resolveRoutingChoice(tier, name, agent);
			routingChoiceDone = { ...routingChoiceDone, [m.id]: res.responder ?? agent };
			await refreshMessages();
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			routingChoiceBusy = false;
		}
	}
	// Marker di INVITO SQUADRA: un coordinatore (Clodia) propone chi invitare —
	//   <!-- invite=aitiero,minerva,clodia -->
	// La UI lo rende come checkbox (deselezionabili) + bottone "Invita la squadra".
	// L'invito lo esegue l'OWNER (setChannelParticipant è owner-only): la proposta
	// dell'agente non aggiunge nessuno finché non clicchi.
	const _INV_RE = /<!--\s*invite\s*=(.*?)-->/i;
	function msgInvite(text: string): string[] | null {
		const m = (text || '').match(_INV_RE);
		if (!m) return null;
		const items = m[1].split(/[,;|]/).map((s) => s.trim().toLowerCase()).filter(Boolean);
		return items.length ? Array.from(new Set(items)) : null;
	}
	// Marker PROPOSTA DI JOB: un agente propone un job schedulato →
	//   <!-- job-proposal=12 -->
	// popup di conferma SINCRONO in chat (l'owner è presente): Approva/Annulla.
	// L'approvazione la esegue l'owner autenticato (endpoint admin), niente link.
	const _JOB_RE = /<!--\s*job-proposal\s*=\s*(\d+)\s*-->/i;
	function msgJobProposal(text: string): number | null {
		const m = (text || '').match(_JOB_RE);
		return m ? Number(m[1]) : null;
	}
	let jobDeciding = false;
	let jobDecided: Record<number, string> = {};
	async function decideJob(id: number, choice: string) {
		if (jobDeciding) return;
		jobDeciding = true;
		try {
			const r = await decideJobProposal(id, choice);
			jobDecided = { ...jobDecided, [id]: r.outcome };
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			jobDeciding = false;
		}
	}
	// Marker GATE (M-gate): un verbo gated innescato da un agente in questo canale →
	//   <!-- gate=agent|instance|verb -->
	// card Approva/Nega INLINE nella conversazione (come job-proposal), al posto
	// del popup staccato. L'id codifica agent|instance|verb per approve/deny.
	const _GATE_RE = /<!--\s*gate\s*=\s*([^>]+?)\s*-->/i;
	function msgGate(text: string): { id: string; agent: string; instance: string; verb: string } | null {
		const m = (text || '').match(_GATE_RE);
		if (!m) return null;
		const id = m[1].trim();
		const parts = id.split('|');
		if (parts.length < 3) return null;
		return { id, agent: parts[0], instance: parts[1], verb: parts.slice(2).join('|') };
	}
	// COSA attraversa il gate e CHI ha titolo a decidere: dal backend, dove la
	// regola vive una volta sola. Il marker nel messaggio porta solo
	// agent|instance|verb — non la classe — e senza questi campi la card inline
	// dovrebbe indovinare, cioè riscrivere la regola. Lo faceva già: dava per
	// scontato che decidesse l'owner, che è falso per i gate di SISTEMA sollevati
	// dentro una stanza, dove decide un admin. A un owner non-admin la card
	// offriva un bottone che il backend poi rifiuta.
	type GateInfo = { crosses?: string; decided_by?: string; decider_name?: string;
	                  scope?: string; asker_role?: string; asker_note?: string;
	                  /** Fields the approver may correct before approving (#448). */
	                  editable?: Record<string, unknown>;
	                  /** The cells of the approval matrix this gate has (#693). */
	                  remember?: Record<string, string>;
	                  /** `async` for a courier send (#736). */
	                  mode?: string; reason?: string };
	let gateInfo: Record<string, GateInfo> = {};
	/** The pending requests as read, for the pinned bar (#736). */
	let gatePending: Array<{ agent: string; instance?: string; verb: string; chat?: string | null;
	                         mode?: string; reason?: string; at?: number }> = [];
	$: gatePinned = pinnedGates(gatePending, tier, name);
	/** Gate ancora APERTI. Serve a distinguere «da decidere» da «già deciso»:
	 *  senza, dopo un ricarico un gate risolto tornava a mostrare i bottoni,
	 *  perché la memoria della decisione vive solo in questa pagina. Offrire di
	 *  decidere una cosa già decisa è peggio che non offrirlo: si preme, il
	 *  backend rifiuta, e sembra rotto ciò che ha funzionato. */
	let gateAperti = new Set<string>();
	/** Istante (ms) in cui la coda dei pendenti è stata letta con successo; **0 =
	 *  mai**, e vale anche come «caricata?» — un flag separato direbbe la stessa
	 *  cosa due volte, e due copie divergono. `gateCardState` lo confronta col
	 *  messaggio: una lista più vecchia della richiesta non è la prova che la
	 *  richiesta sia chiusa. */
	let gateInfoTs = 0;
	async function refreshGateInfo() {
		try {
			const r = await apiGet<{ requests: Array<GateInfo & { agent: string; instance: string; verb: string;
			                                                     chat?: string | null; at?: number }> }>(
				'/api/gate/pending');
			gatePending = r?.requests ?? [];
			const m: Record<string, GateInfo> = {};
			const aperti = new Set<string>();
			for (const q of r?.requests ?? []) {
				const k = `${q.agent}|${q.instance || '-'}|${q.verb}`;
				aperti.add(k);
				m[k] = { crosses: q.crosses, decided_by: q.decided_by,
				         decider_name: q.decider_name, scope: q.scope,
				         asker_role: q.asker_role, asker_note: q.asker_note,
				         editable: q.editable, remember: q.remember,
				         mode: q.mode, reason: q.reason };
			}
			gateInfo = m;
			gateAperti = aperti;
			// QUANDO la coda è stata letta. Serve a non dire «già deciso» a una
			// richiesta nata DOPO questa lettura: fra il messaggio e il poll
			// successivo passano alcuni secondi, e in quella finestra la coda non
			// poteva conoscerla. Vedi `$lib/gateCard`.
			gateInfoTs = Date.now();
		} catch {
			// La card resta senza spiegazione, non sparisce — e soprattutto NON
			// si conclude che i gate siano chiusi: una lista che non è arrivata
			// non è una lista vuota.
		}
	}
	/** Vero se l'utente può decidere QUESTO gate. In dubbio (nessuna
	 *  informazione dal backend) si ricade sull'owner: è la regola per la grande
	 *  maggioranza dei gate di canale, e mostrare il bottone a chi non ha titolo
	 *  costa un rifiuto leggibile — nasconderlo a chi ce l'ha costa un blocco
	 *  senza spiegazione. */
	function canDecideGate(id: string): boolean {
		const info = gateInfo[id];
		if (!info?.decided_by) return isOwner;
		return info.decided_by.startsWith('owner:') ? isOwner : $isAdmin;
	}
	let gateDeciding = false;
	/** Esiti presi in questa pagina, per id di **MESSAGGIO** e non per tripla
	 *  `agent|instance|verb`: la tripla ne copre N, e indicizzarci l'esito
	 *  faceva nascere «già decisa» ogni card successiva della stessa coppia
	 *  agente/verbo — sette round di gate a vuoto il 17 ago 2026
	 *  (clodia-platform#232). Una card, una richiesta. */
	let gateDecided: Record<string, string> = {};
	/** Approve with corrections (clodia-platform#448): the draft and the diff of
	 *  the CHANGED fields live in GateCard, one draft per card; here they arrive
	 *  as `corrections` and travel as `arguments`, only when approving. */
	async function decideGate(
		msgId: string,
		g: { id: string; agent: string; instance: string; verb: string },
		approve: boolean,
		cell: { who: 'spawn' | 'seed' | 'all'; where?: 'chat' | 'global' } = { who: 'spawn' },
		corrections?: Record<string, unknown>
	) {
		if (gateDeciding) return;
		gateDeciding = true;
		try {
			// The approval matrix (#693): WHO × WHERE; `spawn` is today's consent.
			const r = await apiPost<{ memory?: { remembered?: boolean; error?: string } }>(
				approve ? '/api/gate/approve' : '/api/gate/deny',
				{ agent: g.agent, instance: g.instance, verb: g.verb,
				  ...(approve ? { who: cell.who, ...(cell.where ? { where: cell.where } : {}) }
				      : { remember: 'once' }),
				  ...(approve && corrections ? { arguments: corrections } : {}) });
			// Se il ricordo non è riuscito, l'approvazione resta valida ma vale
			// solo per stavolta: dirlo, altrimenti la stessa domanda torna domani
			// e sembra che il gate sia rotto.
			const mem = r?.memory;
			gateDecided = recordDecision(
				gateDecided,
				{ id: msgId },
				!approve ? 'negato'
					: corrections ? 'approvato con modifiche'
					: cell.who === 'spawn' ? 'approvato'
					: mem && mem.remembered === false ? 'approvato (solo per stavolta)'
					: `approvato e ricordato per ${cell.who === 'seed' ? g.agent : 'tutti gli agenti'}`
						+ (cell.where === 'chat' ? ' in questa stanza' : ' in tutte le stanze')
			);
			if (mem && mem.remembered === false && mem.error) loadErr = mem.error;
			// The pinned bar follows the queue: a decided request leaves it.
			void refreshGateInfo();
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			gateDeciding = false;
		}
	}
	/** Gate cards of the stream, computed ONCE per shown message: the marker,
	 *  the state (`gateCardState`), whether the card would show on its own
	 *  (`gateCardVisibile`) and — clodia-platform#489 — whether it is grouped
	 *  with its consecutive gate neighbours into one card (`gateGroups`). The
	 *  `GateBatchBar` above the composer is gone: it duplicated the cards. */
	type GateRiga = { gate: { id: string; agent: string; instance: string; verb: string } | null;
	                 stato: 'decisa' | 'chiusa' | 'da-decidere'; card: boolean };
	$: gateRighe = shownMessages.map((m, i): GateRiga => {
		const gate = msgGate(m.text);
		const stato = gate
			? gateCardState({ decisi: gateDecided, aperti: gateAperti, listaTs: gateInfoTs }, m, gate)
			: 'chiusa';
		return { gate, stato, card: gate !== null && gateCardVisibile(stato, i === shownMessages.length - 1) };
	});
	$: gateGruppi = gateGroups(gateRighe.map((r) => ({ gate: r.gate !== null, card: r.card })));
	/** The rows of a grouped card: one per MESSAGE, with its own state. */
	function righeGruppo(idx: number[]) {
		return idx.map((k) => {
			const g = gateRighe[k].gate!;
			const id = shownMessages[k].id;
			return { key: id, g, stato: gateRighe[k].stato, decided: gateDecided[id],
			         canDecide: canDecideGate(g.id), info: gateInfo[g.id] };
		});
	}
	/** A decision on a grouped card (#489, ex #396): each request on the usual
	 *  endpoint, one after the other (`decideBatch`); «approve all» is one-time.
	 *  `gateBatch` over the group's rows dedups the triples and remembers every
	 *  message id each covers, so the outcome is written on all of them. */
	async function decideGateGroup(idx: number[], e: CustomEvent<{ approve: boolean; keys: string[] }>) {
		if (gateDeciding) return;
		gateDeciding = true;
		const { approve, keys } = e.detail;
		const blocco = gateBatch(
			{ decisi: gateDecided, aperti: gateAperti, listaTs: gateInfoTs },
			idx.map((k) => ({ msg: shownMessages[k], gate: gateRighe[k].gate! })),
			(g) => canDecideGate(g.id)
		);
		const voci = gateBatchScelte(blocco, keys);
		try {
			const esito = await decideBatch(voci, new Set(voci.map((v) => v.id)), async (v) => {
				await apiPost(approve ? '/api/gate/approve' : '/api/gate/deny',
					{ agent: v.agent, instance: v.instance, verb: v.verb, remember: 'once' });
				// L'esito si scrive su OGNI card della richiesta: la tripla le copre tutte.
				for (const id of v.msgIds) {
					gateDecided = recordDecision(gateDecided, { id }, approve ? 'approvato (in blocco)' : 'negato (in blocco)');
				}
			});
			if (esito.ok.length) toastSuccess(`${esito.ok.length} ${approve ? 'approvate' : 'negate'}`);
			if (esito.falliti.length) {
				loadErr = `${esito.falliti.length} non decise: ` +
					esito.falliti.map((f) => `${f.voce.agent} · ${f.voce.verb}: ${f.errore}`).join(' — ');
			}
			await refreshGateInfo();
		} finally {
			gateDeciding = false;
		}
	}
	// Every widget marker must be listed here. `renderMarkdown` ESCAPES `<`, `>`
	// and `&` before setting innerHTML, so an HTML comment left in the text is not
	// invisible the way it would be in a browser-parsed document: it is printed
	// verbatim. A marker that drives a widget but is missing from this list shows
	// up twice — once as the widget, once as raw markup underneath it, which is
	// how the two routing markers were found.
	function stripChoices(text: string): string {
		return (text || '')
			.replace(CHOICES_RE, '')
			.replace(_INV_RE, '')
			.replace(_JOB_RE, '')
			.replace(_GATE_RE, '')
			.replace(_ROUTE_RE, '')
			.replace(_ROUTEREQ_RE, '')
			.replace(PAGE_CONTEXT_RE, '')
			.trim();
	}
	// Agenti deselezionati nel widget di invito (default: tutti selezionati).
	let inviteSkip = new Set<string>();
	let inviting = false;
	function toggleInvite(a: string) {
		inviteSkip.has(a) ? inviteSkip.delete(a) : inviteSkip.add(a);
		inviteSkip = new Set(inviteSkip);
	}
	async function inviteTeam(items: string[]) {
		if (inviting) return;
		const chosen = items.filter((a) => !inviteSkip.has(a) && !participants.includes(a));
		if (!chosen.length) return;
		inviting = true;
		try {
			for (const a of chosen) {
				const r = await setChannelParticipant(tier, name, a, true);
				if (info) info = { ...info, meta: { ...info.meta, participants: r.participants } };
			}
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			inviting = false;
		}
	}
	// Trasforma i path di file del topic (files/… o dump/…) citati nel testo in
	// link markdown scaricabili, PRIMA del render → renderMarkdown li rende <a>.
	// Salta i CODE span (`…` / ```…```): un path lì dentro deve restare testo,
	// non diventare un link grezzo dentro <code> (gli LLM citano i path tra backtick).
	/** Delegazione: intercetta i link file renderizzati nel markdown dei
	 *  messaggi (linkifyFiles) e li apre con URL firmato. */
	function handleStreamClick(e: MouseEvent) {
		const a = (e.target as HTMLElement)?.closest?.('a') as HTMLAnchorElement | null;
		if (!a?.href) return;
		// La lente: finestra di anteprima, non navigazione. Lasciarla navigare
		// porterebbe fuori dalla conversazione che si stava leggendo, che è
		// esattamente il costo che questa affordance esiste per togliere.
		const pv = a.href.match(/\/preview\/[^/]+\/[^/]+\?path=([^&]+)/);
		if (pv) {
			e.preventDefault();
			openArtifact(decodeURIComponent(pv[1]));
			return;
		}
		const m = a.href.match(/\/topics\/[^/]+\/[^/]+\/download\?path=([^&]+)/);
		if (!m) return;
		e.preventDefault();
		void openSignedFile(tier, name, decodeURIComponent(m[1]));
	}
	// File references in agents' messages become links (clodia-platform#725),
	// only for files that EXIST for this reader: the listing of each cited
	// folder comes from the gateway, which applies participation and
	// clearance. A cited folder is re-read when new messages arrive, so a file
	// written and then mentioned by the same turn is found.
	let fileIndex: Map<string, Set<string>> = new Map();
	const dirsInFlight = new Set<string>();
	async function indexDirs(texts: string[], force: boolean) {
		const dirs = new Set<string>();
		for (const t of texts) for (const d of citedDirs(t || '', FILE_ROOTS)) dirs.add(d);
		const todo = [...dirs].filter((d) => !dirsInFlight.has(d) && (force || !fileIndex.has(d)));
		if (!todo.length) return;
		todo.forEach((d) => dirsInFlight.add(d));
		const found = await Promise.all(todo.map(async (d) => {
			try {
				const list = await getChannelFiles(tier, name, d);
				return [d, new Set(list.filter((f) => f.kind !== 'dir').map((f) => f.path))] as const;
			} catch {
				return [d, new Set<string>()] as const;   // missing or not readable: no link
			} finally {
				dirsInFlight.delete(d);
			}
		}));
		const next = new Map(fileIndex);
		for (const [d, set] of found) next.set(d, set);
		fileIndex = next;
	}
	let indexedMessages = -1;
	$: if (messages.length !== indexedMessages) {
		const force = indexedMessages >= 0;
		indexedMessages = messages.length;
		void indexDirs(messages.map((m) => m.text || ''), force);
	}
	function linkifyFiles(text: string, idx: Map<string, Set<string>> = fileIndex): string {
		const known = [...idx.values()].flatMap((set) => [...set]);
		return linkifyFileRefs(
			text,
			(p) => !!idx.get(parentDir(p))?.has(p),
			(p) => channelFileUrl(tier, name, p),
			(p) => `/preview/${encodeURIComponent(tier)}/${encodeURIComponent(name)}?path=${encodeURIComponent(p)}`,
			FILE_ROOTS, known);
	}
	// Click su una pill → la scelta viene inviata come REPLY al messaggio che ha
	// proposto le pill (quote in corsivo) e taggando il suo autore, così in una
	// chat multi-agente la risposta torna all'agente che ha chiesto e il flusso
	// della conversazione resta leggibile.
	async function pickChoice(c: string, m: ChannelMessage) {
		if (sending) return;
		choiceRisolte = new Set(choiceRisolte).add(m.id);
		replyingTo = replySnippet(m);
		draft = `@${m.author} ${c}`;
		await send();
	}
	// Selezione multipla, PER MESSAGGIO: più domande possono restare aperte
	// insieme (issue#407), e un insieme solo mescolerebbe le spunte di una con
	// quelle dell'altra — oltre a perderle tutte al primo messaggio in arrivo,
	// che è com'era fatto prima.
	let multiSel: Record<string, Set<string>> = {};
	function selDi(id: string): Set<string> {
		return multiSel[id] ?? new Set<string>();
	}
	function toggleMulti(c: string, m: ChannelMessage) {
		const s = new Set(selDi(m.id));
		s.has(c) ? s.delete(c) : s.add(c);
		multiSel = { ...multiSel, [m.id]: s }; // reattività
	}
	async function confirmMulti(m: ChannelMessage) {
		const s = selDi(m.id);
		if (!s.size || sending) return;
		choiceRisolte = new Set(choiceRisolte).add(m.id);
		replyingTo = replySnippet(m);
		draft = `@${m.author} ${Array.from(s).join(', ')}`;
		multiSel = { ...multiSel, [m.id]: new Set<string>() };
		await send();
	}

	/** Separa le righe-citazione iniziali (`> …`) dal corpo del messaggio,
	 *  così la UI può renderle in corsivo come quote. */
	function splitQuote(text: string): { quote: string; body: string } {
		const lines = (text || '').split('\n');
		const q: string[] = [];
		let i = 0;
		while (i < lines.length && lines[i].startsWith('> ')) {
			q.push(lines[i].slice(2));
			i++;
		}
		// salta una riga vuota di separazione
		if (i < lines.length && lines[i].trim() === '') i++;
		return { quote: q.join('\n'), body: lines.slice(i).join('\n') };
	}

	$: me = $session?.principal ?? null;
	$: isOwner = !!me && info?.meta?.owner === me;
	let retierOpen = false;
	const topicStatusOptions = TOPIC_STATUSES;
	let metaBusy = false;
	$: metaStatus = normalizeTopicStatus(info?.meta?.status);
	// The «Meta» popup (#658): formatted metadata + the to-do list, from a plain
	// read route. The deadline is derived from the list and has no editor.
	let metaDialogOpen = false;
	$: openTodos = (info?.meta?.todos ?? []).filter((t) => t.status === 'open').length;
	function onMetaChanged(e: CustomEvent<{ deadline: string | null; todos: ReadonlyArray<TopicTodo> }>) {
		if (info) info = { ...info, meta: { ...info.meta, deadline: e.detail.deadline, todos: [...e.detail.todos] } };
	}

	// ── Presenza degli umani in questa stanza ───────────────────────────────
	//
	// Quattro stati, perché le domande sono due e diverse: «mi sta leggendo
	// adesso?» e «è raggiungibile?». Un pallino solo le fonderebbe, e chi guarda
	// dedurrebbe la risposta sbagliata a una delle due — il caso peggiore è
	// scrivere a qualcuno credendolo davanti allo schermo perché è «online».
	//
	// Arriva col polling dei messaggi, non da una rotta propria: cambia con la
	// stessa cadenza, e una seconda chiamata ogni cinque secondi sarebbe il
	// doppio del traffico per un dato che viaggia già.
	let presenza: Record<string, PresenceState> = {};
	const PRESENZA_TITOLO: Record<PresenceState, string> = {
		here: 'sta guardando questa conversazione',
		elsewhere: 'è nella webui, in un altro canale',
		background: 'ha la webui aperta ma sta guardando altro',
		away: 'non è collegato'
	};
	// Un PROXY ha lo stesso pallino di una persona — è la richiesta, e la domanda
	// è la stessa: c'è qualcuno dall'altra parte che sta leggendo? Ma i testi qui
	// sopra parlano di BROWSER («è nella webui», «ha la webui aperta»), e un
	// sistema terzo non ne ha uno: riusarli direbbe una cosa falsa a chi passa il
	// mouse. Stesso simbolo, stessi colori, frase vera.
	const PRESENZA_TITOLO_PROXY: Record<PresenceState, string> = {
		here: 'sta leggendo questa conversazione',
		elsewhere: 'è collegato, su un altro canale',
		background: 'è collegato, non sta leggendo',
		away: 'non è collegato'
	};
	/** Tipo dichiarato di ogni participant, dal payload che la pagina già carica.
	 *  `undefined` è un esito legittimo: il campo è opzionale, e un participant
	 *  senza tipo dichiarato non è un proxy — quindi ricade sui testi umani. */
	let tipoDi: Record<string, string | undefined> = {};
	function titoloPresenza(nome: string, stato: PresenceState): string {
		return tipoDi[nome] === 'proxy'
			? PRESENZA_TITOLO_PROXY[stato]
			: PRESENZA_TITOLO[stato];
	}

	// ── Immagine del topic ──────────────────────────────────────────────────
	// La vede chi partecipa, la cambia solo l'owner. Non è una decorazione: in
	// una lista di venti stanze l'immagine è ciò che si guarda per primo, quindi
	// cambiarla è un modo di far sembrare una stanza un'altra.
	let logoBusy = false;
	let logoErr = '';
	/** Il dialogo si apre dal monogramma in testata. Non esiste una sezione in
	 *  sidebar: l'immagine si cambia dove la si vede, e una sezione sempre
	 *  aperta per un campo che si tocca una volta è spazio tolto al resto. */
	let logoDialogOpen = false;
	/** Cambia a ogni salvataggio per bucare la cache del browser: senza, dopo un
	 *  caricamento resterebbe visibile la vecchia immagine e sembrerebbe che il
	 *  salvataggio non abbia funzionato. */
	let logoRev = 0;
	/** Come per il segno: si SCARICA con l'autenticazione e si consegna un blob.
	 *  Un `<img src>` verso l'endpoint prenderebbe 401 e resterebbe rotto senza
	 *  dire niente — la sezione direbbe «impostata» mostrando il vuoto. */
	let topicLogoUrl = '';
	$: if (info?.meta?.logo) {
		const r = logoRev;
		logoObjectUrl(tier, name, r).then((u) => {
			if (r === logoRev) topicLogoUrl = u ?? '';
		});
	} else {
		topicLogoUrl = '';
	}

	async function caricaLogo(e: Event) {
		const f = (e.target as HTMLInputElement).files?.[0];
		if (!f) return;
		logoErr = '';
		logoBusy = true;
		try {
			const buf = new Uint8Array(await f.arrayBuffer());
			let bin = '';
			for (let i = 0; i < buf.length; i++) bin += String.fromCharCode(buf[i]);
			await setTopicLogo(tier, name, btoa(bin));
			// Prima si butta via la copia in cache, poi si cambia `rev`: senza,
			// resterebbe visibile l'immagine sostituita e sembrerebbe che il
			// salvataggio non abbia funzionato.
			dimenticaLogo(tier, name);
			logoRev++;
			await refreshInfo();
		} catch (err) {
			logoErr = err instanceof ApiError || err instanceof Error ? err.message : String(err);
		} finally {
			logoBusy = false;
			(e.target as HTMLInputElement).value = '';
		}
	}
	async function togliLogo() {
		logoBusy = true;
		logoErr = '';
		try {
			await clearTopicLogo(tier, name);
			dimenticaLogo(tier, name);
			logoRev++;
			await refreshInfo();
		} catch (err) {
			logoErr = err instanceof ApiError || err instanceof Error ? err.message : String(err);
		} finally {
			logoBusy = false;
		}
	}
	function apriDialogoLogo() {
		if (!isOwner) return;
		logoErr = '';
		logoDialogOpen = true;
	}

	// ─── I bottoni dei connettori, dal registry (clodia-platform#520) ───
	//
	// Qui c'erano tre blocchi quasi uguali — Drive, Telegram, Mailbox — ognuno
	// con il suo stato, il suo dialog e la sua funzione di conferma, e il
	// quarto connettore voleva il quarto blocco. Adesso i bottoni sono quelli
	// che i connettori INSTALLATI dichiarano (`topic_actions`), il dialog è uno
	// e i campi li dichiara l'azione: un connettore arrivato con un pack
	// compare qui senza una riga in più in questo file.
	//
	// Due cose NON sono cambiate, perché sono le due che possono degradare in
	// silenzio: un campo con un insieme di valori resta una TENDINA (un
	// indirizzo scritto a mano autorizzerebbe una casella dietro cui non c'è
	// nessuna credenziale), e la presa d'atto sul cap SEAL la chiede il server
	// con `seal.requires_ack` — la regola sta in un posto solo.
	// Owner-scoped listing (clodia-logic#521), not `/tools/connectors`: the
	// gateway serves that to admins only, and a non-admin owner of this topic
	// would lose its buttons with a silent 401 (review of #242).
	let registry: TopicConnectors | null = null;
	/** The Strumenti panel: the connector actions live in its MCP cards. */
	let toolsPanel: TopicToolsPanel | undefined;
	let listenPanel: ListenPanel | undefined;
	let listenCount: number | null = null;
	// The room's own inbox (#745): loaded once per room, then kept current by
	// the «In ascolto» panel's `sources` event. No request per poll cycle.
	let roomInbox: ListenSource | null = null;
	let roomInboxFor = '';
	$: if (tier && name && `${tier}/${name}` !== roomInboxFor) {
		roomInboxFor = `${tier}/${name}`;
		roomInbox = null;
		void loadRoomInbox(roomInboxFor);
	}
	async function loadRoomInbox(room: string) {
		try {
			const r = await getTopicListen(tier, name);
			if (room === roomInboxFor) roomInbox = (r.sources ?? []).find((s) => s.fixed) ?? null;
		} catch {
			if (room === roomInboxFor) roomInbox = null;
		}
	}
	function onListenSources(sources: ListenSource[]) {
		roomInbox = sources.find((s) => s.fixed) ?? null;
	}

	// ── A link I post → «＋ Fonte» (clodia-platform#663) ──────────────────
	// The room's Fonti come from the Strumenti panel (it loads the lists);
	// null until then, or when the viewer cannot read them: no button.
	let fontiStanza: string[] | null = null;
	let fonteBusy = '';
	$: puoAggiungereFonti = (isOwner || $isAdmin) && fontiStanza !== null;
	const ownHost = typeof location === 'undefined' ? '' : location.host;

	async function aggiungiFonte(sito: string) {
		if (fonteBusy) return;
		fonteBusy = sito;
		try {
			await editTopicEgressScope(tier, name, 'ingress', 'allow', sito);
			toastSuccess(`${sito} aggiunto alle Fonti della stanza`);
			await toolsPanel?.reload();
		} catch (e) {
			toastError('Fonte non aggiunta', e instanceof ApiError || e instanceof Error ? e.message : String(e));
		} finally {
			fonteBusy = '';
		}
	}
	$: azioniTopic = azioniDiTopic(registry, { isAdmin: $isAdmin });
	/** Lo stato delle azioni che agganciano un CANALE: è l'unico caso in cui
	 *  «collegato» è una proprietà dell'azione e non delle voci in lista, ed è
	 *  ciò che colora il bottone. Per le altre, le voci scritte si vedono nelle
	 *  due liste qui sopra. */
	let statiCanale: Record<string, ConnectorActionState> = {};

	let azioneAperta: { connettore: string; azione: string; nome: string; gruppi?: boolean } | null = null;
	let azioneStato: ConnectorActionState | null = null;
	let azioneValori: Record<string, string> = {};
	let azioneBusy = false;
	let azioneErr = '';
	let azioneAck = false;

	async function loadConnettori() {
		try {
			registry = await getTopicConnectors(tier, name);
		} catch {
			// Silenzioso, come le altre liste di questa colonna: senza registry
			// la riga dei bottoni non compare, il resto del pannello sì.
			registry = null;
			return;
		}
		for (const a of azioniDiTopic(registry, { isAdmin: $isAdmin })) {
			if (a.binding !== 'channel') continue;
			try {
				statiCanale[a.chiave] = await getConnectorAction(tier, name, a.connettore, a.azione);
			} catch {
				delete statiCanale[a.chiave];
			}
		}
		statiCanale = { ...statiCanale };
	}

	async function apriAzione(a: { connettore: string; azione: string; nome: string; gruppi?: boolean }) {
		azioneAperta = a;
		azioneStato = null;
		azioneValori = {};
		azioneErr = '';
		// La presa d'atto riparte da zero a ogni apertura: è il consenso a
		// QUESTO collegamento, non una preferenza dell'utente.
		azioneAck = false;
		azioneBusy = true;
		try {
			const st = await getConnectorAction(tier, name, a.connettore, a.azione);
			azioneStato = st;
			azioneValori = Object.fromEntries(
				st.fields.map((f) => [f.name, f.options?.length ? f.options[0].value : ''] as const)
			);
			// A chat the connector joined with this topic's link (#549): its id
			// comes from the connector, so it is offered ready, not typed by hand.
			if (st.suggestions?.length) azioneValori = { ...azioneValori, ...st.suggestions[0].values };
		} catch (e) {
			azioneErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			azioneBusy = false;
		}
	}

	function chiudiAzione() {
		azioneAperta = null;
		azioneStato = null;
	}

	/** Un campo obbligatorio vuoto: il bottone resta spento, come prima. */
	$: azioneIncompleta =
		!azioneStato ||
		azioneStato.fields.some((f) => f.required !== false && !(azioneValori[f.name] ?? '').trim()) ||
		(azioneStato.seal?.requires_ack === true && !azioneAck);

	async function confermaAzione() {
		const a = azioneAperta;
		if (!a || !azioneStato || azioneBusy || azioneIncompleta) return;
		azioneBusy = true;
		azioneErr = '';
		try {
			const st = await applyConnectorAction(tier, name, a.connettore, a.azione, 'connect', {
				...azioneValori,
				// Si manda SEMPRE, anche falsa: il server deve leggere ciò che
				// l'owner ha dichiarato, e l'assenza di un booleano non è una
				// dichiarazione.
				accept_seal_downgrade: azioneAck
			});
			if (st.binding === 'channel') statiCanale = { ...statiCanale, [`${a.connettore}/${a.azione}`]: st };
			chiudiAzione();
			// Linking implies authorising its MCP in the room (owner, 26 Oct 2026).
			await toolsPanel?.afterLink(a.connettore);
			void listenPanel?.reload();
		} catch (e) {
			azioneErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			azioneBusy = false;
		}
	}

	async function staccaAzione(a: { connettore: string; azione: string }, campi: Record<string, string> = {}) {
		if (azioneBusy) return;
		azioneBusy = true;
		azioneErr = '';
		try {
			const st = await applyConnectorAction(tier, name, a.connettore, a.azione, 'disconnect', campi);
			if (st.binding === 'channel') statiCanale = { ...statiCanale, [`${a.connettore}/${a.azione}`]: st };
			void toolsPanel?.reload();
			void listenPanel?.reload();
		} catch (e) {
			azioneErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
			// The button lives in the Strumenti card now: say it there too.
			toastError('Scollegamento non riuscito', azioneErr);
		} finally {
			azioneBusy = false;
		}
	}

	/** Il click sul bottone: un'azione con binding alterna collegato/scollegato
	 *  (un canale di un pack), le altre aprono sempre il dialog. */
	function onAzioneClick(a: { connettore: string; azione: string; nome: string; binding: string; chiave: string }) {
		const st = statiCanale[a.chiave];
		if (a.binding === 'channel' && st?.connected) {
			void staccaAzione(a);
			return;
		}
		void apriAzione(a);
	}

	// Cartella condivisa Mac↔container (20 set 2026, seguito della richiesta di
	// Davide): a differenza del quick-add sopra, qui non si
	// scrive una whitelist ma si dichiara un BIND filesystem reale — verbo
	// diverso lato server (topic.local_folder_add/remove), quindi stato e
	// dialog separati anche qui.
	let localFolderDialogOpen = false;
	let localFolderValue = '';
	let localFolderBusy = false;
	let localFolderErr = '';

	function openLocalFolderDialog() {
		localFolderDialogOpen = true;
		// Precompilato col codename del topic (20→23 set 2026): un nome scelto
		// a mano rendeva ambiguo su ClodiaShared/ quale topic fosse quella
		// cartella. Resta modificabile per chi vuole davvero un nome diverso.
		localFolderValue = name;
		localFolderErr = '';
	}

	async function confirmAddLocalFolder() {
		const mount = localFolderValue.trim();
		if (!mount || localFolderBusy) return;
		localFolderBusy = true;
		localFolderErr = '';
		try {
			const r = await addLocalFolder(tier, name, mount);
			localFolderDialogOpen = false;
			if (info) {
				const existing = info.meta.local_folders ?? [];
				info = { ...info, meta: { ...info.meta, local_folders: [...existing, r.local_folder] } };
			}
			// `shared/` is a new mount at the root of the file tree (#571).
			void loadFiles(true);
		} catch (e) {
			localFolderErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			localFolderBusy = false;
		}
	}

	async function confirmRemoveLocalFolder(mount: string) {
		if (localFolderBusy) return;
		localFolderBusy = true;
		try {
			await removeLocalFolder(tier, name, mount);
			if (info) {
				const existing = info.meta.local_folders ?? [];
				info = { ...info, meta: { ...info.meta, local_folders: existing.filter((f) => f.name !== mount) } };
			}
			void loadFiles(true);
		} catch (e) {
			localFolderErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			localFolderBusy = false;
		}
	}

	// The mailboxes linked to this room are shown and linked in the Email card
	// of the Strumenti panel (McpMailboxes) since 26 Oct 2026.

	function normalizeTopicStatus(status?: string | null): string {
		const raw = String(status ?? 'active').trim().toLowerCase().replace(/[\s-]+/g, '_');
		if (!raw || raw === 'attivo' || raw === 'idle' || raw === 'urgent') return 'active';
		if (raw === 'await' || raw === 'waiting' || raw === 'awaiting' || raw === 'pending' || raw === 'in_attesa') return 'on-hold';
		if (raw === 'done' || raw === 'completed' || raw === 'completato') return 'done';
		if (raw === 'archived' || raw === 'archiviato') return 'archived';
		return raw.replace(/_/g, '-');
	}

	async function saveTopicStatus(status: string) {
		if (!isOwner || metaBusy || status === metaStatus) return;
		metaBusy = true;
		try {
			const r = await setTopicStatus(tier, name, status);
			if (info) info = { ...info, meta: { ...info.meta, status: r.status } };
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			metaBusy = false;
		}
	}

	// ── Obiettivo del canale (clodia-platform#457) ────────────────────────────
	//
	// Il goal vive nel META, non fra i messaggi: resta leggibile quando la
	// conversazione è andata avanti, ed è lì che lo legge chi orchestra. La
	// pagina non lo ricalcola mai dal testo delle bolle — `$lib/goal` decide, la
	// pagina disegna.
	$: goal = info?.meta?.goal ?? null;
	$: goalStato = statoObiettivo(goal);
	$: goalAttendeOwner = attendeOwner(goal);
	let goalBusy = false;
	/** The goal's full text in a popup (clodia-platform#476): the caption is
	 *  one truncated line, and its `title` never opens on touch. */
	let goalAperto = false;

	async function fissaObiettivo(m: { id?: string; text?: string }) {
		if (!puoDiventareObiettivo(m, { isOwner }) || goalBusy) return;
		goalBusy = true;
		try {
			// `pinned_by` NON si manda: lo scrive il server col principal che ha
			// verificato essere l'owner.
			const r = await setTopicGoal(tier, name, {
				text: String(m.text ?? ''),
				message_id: String(m.id ?? '')
			});
			if (info) info = { ...info, meta: { ...info.meta, goal: r.goal } };
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			goalBusy = false;
		}
	}

	/** Il verdetto dell'owner su un obiettivo che l'orchestratore dichiara
	 *  raggiunto: `done` accetta, `in-progress` rimanda indietro il lavoro.
	 *  Nessuno dei due è un verbo nuovo — è lo stesso pin con un altro stato. */
	async function decidiObiettivo(state: 'done' | 'in-progress') {
		if (!isOwner || goalBusy || !goal) return;
		goalBusy = true;
		try {
			const r = await setTopicGoal(tier, name, {
				text: goal.text,
				message_id: goal.message_id ?? undefined,
				state,
				strategy_path: goal.strategy_path ?? undefined
			});
			if (info) info = { ...info, meta: { ...info.meta, goal: r.goal } };
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			goalBusy = false;
		}
	}

	async function togliObiettivo() {
		if (!isOwner || goalBusy || !goal) return;
		goalBusy = true;
		try {
			const r = await setTopicGoal(tier, name, null);
			if (info) info = { ...info, meta: { ...info.meta, goal: r.goal } };
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			goalBusy = false;
		}
	}

	// Seed multi-spawn (issue#94): la CHIAVE presente = il seed materializza N
	// istanze; `max` è il cap dichiarato (`max_spawns`) per il tooltip "fino a
	// quante" (issue#210). Voce-oggetto e non booleano perché il valore va letto
	// anche quando è 0/assente, e un `null` in un `{#if}` sparirebbe.
	let multiSpawn: Record<string, { max: number | null }> = {};
	// I partecipanti sono una MAPPA nome→ruolo dal 7 ago 2026, ma un topic che
	// nessuno ha ancora toccato conserva la lista: si converte alla prima
	// modifica, quindi la UI deve saper leggere entrambe le forme.
	$: participantsRaw = info?.meta?.participants ?? [];
	// Who is who (clodia-platform#497): the rows come from the server, which
	// also decides the order (owner, manager, staff, contributors). Sorting
	// keeps every participant — it is not a filter (#190).
	$: ruoli = righePerNome(info?.display_roles);
	$: participants = ordinaPerRuolo(
		Array.isArray(participantsRaw) ? participantsRaw : Object.keys(participantsRaw ?? {}),
		ruoli
	);

	// ── Who orchestrates the room (clodia-platform#667, #695) ───────────────
	// One per room, Segretario by default; the owner moves it to ANY AI agent
	// of the room with one click (#695: not only Clodia or Ophelia). People
	// and proxies do not orchestrate. The server answers with the effective
	// one (a choice that cannot serve, e.g. past its tier, falls back).
	$: orchestratore = info?.orchestrator ?? null;
	const TIPI_AI = ['bot', 'normal', 'super'];
	$: puoOrchestrare = (p: string) => TIPI_AI.includes(tipoDi[p] ?? '');
	let orchBusy = false;
	async function scegliOrchestratore(p: string) {
		if (orchBusy || p === orchestratore) return;
		orchBusy = true;
		try {
			await setTopicOrchestrator(tier, name, p === 'segretario' ? null : p);
			await refreshInfo();
		} catch (e) {
			toastError('Orchestratore non cambiato', e instanceof ApiError || e instanceof Error ? e.message : String(e));
		} finally {
			orchBusy = false;
		}
	}
	// I partecipanti si mostrano TUTTI: la lista è la composizione del canale, e
	// l'idoneità la governa il backend all'ingresso (409) e alla riconciliazione
	// (uscita annunciata nel canale). Qui non si nasconde nessuno — nascondere
	// era il difetto: la stanza sembrava vuota e non c'era niente da leggere
	// (clodia-platform#190).
	// «Reset trifecta»: l'owner dichiara di rispondere lui del punteggio di questo
	// canale. Si ricarica dal server invece di aggiustare `info` a mano — il
	// punteggio lo calcola lui, e una copia locale divergerebbe al primo dettaglio
	// (la firma, il decadimento per cambio composizione).
	async function doResetTrifecta() {
		if (!tier || !name) return;
		try {
			await resetChannelTrifecta(tier, name);
			await loadAll(tier, name);
		} catch (e) {
			loadErr = `Reset trifecta non riuscito: ${(e as Error).message}`;
		}
	}
	// Istanze vive per partecipante (A13): un seed multi-spawn è un super-nodo e
	// ogni istanza ha la sua riga. Mostriamo le righe SOLO quando c'è davvero da
	// distinguere — con una sola istanza senza ordinale il seed basta, e una riga
	// in più direbbe soltanto quello che il nome già dice.
	$: instancesOf = (p: string) => {
		const righe = info?.participant_instances?.[p] ?? [];
		return righe.length && righe.some((r) => r.ordinal !== null) ? righe : [];
	};

	// Niente indicatore trifecta accanto ai partecipanti — di proposito.
	//
	// Prima c'era un «2/3», poi le tre scimmiette delle capacità. Entrambi
	// mettevano il soggetto sbagliato accanto al nome: da quando il punteggio
	// conta i bit accesi, la misura è del CANALE. La contaminazione è un evento
	// della stanza, l'uscita arbitraria dipende da una whitelist globale — e
	// nessuna delle due diventa una proprietà di chi è in elenco. Un simbolo per
	// agente invitava a leggere «questo agente è pericoloso» dove il fatto è
	// «questa stanza, ora, combina queste cose».
	//
	// Chi porta cosa resta leggibile dove ha senso: la pagina dell'agente elenca
	// i suoi verbi, che sono la fonte di quella capacità.
	// --- /commands (owner, 12 Nov 2026) --------------------------------------
	// `/name` at the start of the message opens a popup with that sidebar
	// component; nothing is sent to the chat.
	const COMANDI = {
		meta: { titolo: 'Meta', desc: 'Stato, scadenza, to-do, summary' },
		participants: { titolo: 'Partecipanti', desc: 'Chi è nella stanza, orchestratore, inviti' },
		trigger: { titolo: 'Trigger', desc: 'Ogni N minuti o posta in arrivo → prompt → agente' },
		data: { titolo: 'Dati', desc: 'Datastore, collezioni RAG, indicizzazione' },
		listen: { titolo: 'Ascolta una fonte', desc: 'Metti il canale in ascolto di un mittente, una chat, un gruppo' },
		unlisten: { titolo: 'Smetti di ascoltare', desc: 'Togli una fonte dal canale' },
		tools: { titolo: 'Strumenti', desc: 'MCP autorizzati, fonti, destinatari, caselle' },
		// One place to connect and disconnect (owner, 21 Nov 2026, #709): the
		// room's MCPs and the data imported into the topic, the same components
		// as the sidebar — not a copy that could diverge.
		connect: { titolo: 'Connetti', desc: 'MCP autorizzati e dati importati (RAG, database)' },
		// The ✉️ chip opens this (owner, 29 Nov 2026): the room's senders and
		// recipients, not the list of what can be connected.
		mail: { titolo: 'Posta', desc: 'Mittenti in ascolto e destinatari autorizzati' },
		file: { titolo: 'File', desc: 'I file del topic' }
	} as const;
	type Comando = keyof typeof COMANDI;
	let comandoAperto: Comando | null = null;
	let commandQuery: string | null = null;
	let commandIdx = 0;
	$: commandMatches = commandQuery === null ? [] :
		(Object.keys(COMANDI) as Comando[]).filter((c) => c.startsWith(commandQuery!.toLowerCase()));
	function updateCommand() {
		const pos = composer?.selectionStart ?? draft.length;
		const m = draft.slice(0, pos).match(/^\/([a-z]*)$/i);
		commandQuery = m ? m[1] : null;
		commandIdx = 0;
	}
	/** The command the whole draft is, or null. */
	function comandoDi(testo: string): Comando | null {
		const m = testo.trim().match(/^\/([a-z]+)$/i);
		const c = m ? m[1].toLowerCase() : '';
		return c in COMANDI ? (c as Comando) : null;
	}
	function apriComando(c: Comando) {
		comandoAperto = c;
		draft = '';
		commandQuery = null;
	}
	/** Closing a popup that may have changed the room's tools or data: the
	 *  sidebar's own panels read them again (#709). */
	function chiudiComando() {
		const era = comandoAperto;
		comandoAperto = null;
		if (era === 'connect' || era === 'tools') void toolsPanel?.reload();
		if (era === 'connect' || era === 'data') void refreshInfo();
		if (era === 'connect' || era === 'tools') void loadConnectedMcp();
	}

	// What 🔌 connected, as chips in the input's button row (owner, 24 Nov
	// 2026): the room's authorised MCPs (its toolbox) and the topic's imports.
	let roomBox: Toolbox | null = null;
	// The data catalog names a topic's RAG index after its topic: the chip
	// shows that code name, not `topic-…`.
	let dataCatalog: DataCatalogEntry[] = [];
	async function loadConnectedMcp() {
		const t = tier, n = name;
		try {
			const b = await getChannelTools(t, n);
			if (t === tier && n === name) roomBox = b;
		} catch {
			/* no chips for MCPs: the button still opens the popup */
		}
		try {
			const c = await getDataCatalog();
			if (t === tier && n === name) dataCatalog = c.entries;
		} catch {
			/* without the catalog the chips keep the short names */
		}
	}
	let chipsKey = '';
	$: if (tier && name && `${tier}/${name}` !== chipsKey) {
		chipsKey = `${tier}/${name}`;
		roomBox = null;
		void loadConnectedMcp();
	}
	$: chips = connectedChips(roomBox, info?.meta?.data ?? [], dataCatalog,
		info?.meta?.index?.collection ?? '', name);

	// A chip opens the popup of its connection (owner, 30 Nov 2026, #779): the
	// mailbox's lists and «Connetti» are the commands they always were; the
	// web's lists, Drive folders, an MCP's resources or methods have their own.
	let chipAperto: Chip | null = null;
	function apriChip(c: Chip) {
		if (c.popup === 'mail') apriComando('mail');
		else if (c.popup === 'connect') apriComando('connect');
		else chipAperto = c;
	}
	const CHIP_TITLE: Record<string, (c: Chip) => string> = {
		web: () => 'Web: fonti',
		drive: () => 'Cartelle Drive collegate',
		resources: (c) => `${c.label}: risorse`,
		methods: (c) => `${c.label}: metodi`,
		collection: (c) => `📚 ${c.label}: analytics`,
		index: (c) => `📚 Indice del topic ${c.label}`
	};

	// --- @mention autocomplete -----------------------------------------------
	// Estraggo il token @parziale in coda al testo (fino al cursore) e propongo
	// i partecipanti che combaciano. Click/Invio inserisce "@nome " — e "nome"
	// è sempre il nome PIENO del partecipante (namespace.shortname compreso),
	// mai quello digitato: è qui, all'input, che lo shortname diventa il nome
	// lungo (Davide, 12 set 2026) — fra bot si scrive sempre e solo il nome
	// pieno, il router non fa nessuna risoluzione di shortname.
	let mentionQuery: string | null = null;
	$: mentionMatches =
		mentionQuery === null
			? []
			: participants.filter((p) => {
					if (p === me) return false;
					const q = mentionQuery!.toLowerCase();
					if (p.toLowerCase().startsWith(q)) return true;
					// Shortname = ciò che segue l'ultimo punto. Un partecipante
					// senza namespace (niente punto) ha già fatto il confronto
					// sopra, questo è solo per `tomato.fullstack-dev` → digitando
					// "fullstack-dev" deve comparire in lista.
					const dot = p.lastIndexOf('.');
					if (dot < 0) return false;
					return p.slice(dot + 1).toLowerCase().startsWith(q);
				});
	let mentionIdx = 0;

	function updateMention() {
		const pos = composer?.selectionStart ?? draft.length;
		const upto = draft.slice(0, pos);
		// `.` ammesso nel token digitato: un utente che scrive già il nome
		// lungo (`@tomato.full…`) deve continuare a vedere la lista filtrarsi,
		// non perdere il popup a metà parola.
		const m = upto.match(/(?:^|\s)@([a-z0-9_.-]*)$/i);
		mentionQuery = m ? m[1] : null;
		mentionIdx = 0;
	}

	function applyMention(p: string) {
		const pos = composer?.selectionStart ?? draft.length;
		const upto = draft.slice(0, pos);
		const rest = draft.slice(pos);
		const replaced = upto.replace(/@([a-z0-9_-]*)$/i, `@${p} `);
		draft = replaced + rest;
		mentionQuery = null;
		void tick().then(() => {
			composer?.focus();
			const c = replaced.length;
			composer?.setSelectionRange(c, c);
		});
	}

	async function submitFromExpanded() {
		await send();
		if (!draft.trim()) composerExpanded = false;
	}

	function openExpandedComposer() {
		composerExpanded = true;
		mentionQuery = null;
		void tick().then(() => {
			expandedComposer?.focus();
			expandedComposer?.setSelectionRange(draft.length, draft.length);
		});
	}

	function closeExpandedComposer() {
		composerExpanded = false;
		void tick().then(() => composer?.focus());
	}

	async function onCompactComposerKeydown(e: KeyboardEvent) {
		if (commandQuery !== null && commandMatches.length) {
			if (e.key === 'ArrowDown') { e.preventDefault(); commandIdx = (commandIdx + 1) % commandMatches.length; return; }
			if (e.key === 'ArrowUp') { e.preventDefault(); commandIdx = (commandIdx - 1 + commandMatches.length) % commandMatches.length; return; }
			if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) { e.preventDefault(); apriComando(commandMatches[commandIdx]); return; }
			if (e.key === 'Escape') { e.preventDefault(); commandQuery = null; return; }
		}
		if (mentionQuery !== null && mentionMatches.length) {
			if (e.key === 'ArrowDown') { e.preventDefault(); mentionIdx = (mentionIdx + 1) % mentionMatches.length; return; }
			if (e.key === 'ArrowUp') { e.preventDefault(); mentionIdx = (mentionIdx - 1 + mentionMatches.length) % mentionMatches.length; return; }
			if (e.key === 'Tab') { e.preventDefault(); applyMention(mentionMatches[mentionIdx]); return; }
			if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); applyMention(mentionMatches[mentionIdx]); return; }
			if (e.key === 'Escape') { e.preventDefault(); mentionQuery = null; return; }
		}
		if (e.key === 'Enter' && !e.shiftKey) {
			e.preventDefault();
			await send();
		}
	}

	async function onExpandedComposerKeydown(e: KeyboardEvent) {
		if (e.key === 'Escape') {
			e.preventDefault();
			closeExpandedComposer();
			return;
		}
		if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
			e.preventDefault();
			await submitFromExpanded();
		}
	}

	async function loadAll(t: string, n: string) {
		loadErr = '';
		initialLoading = true;
		info = null;
		messages = [];
		files = [];
		typing = []; // reset indicatore al cambio canale
		workingResponders = [];
		_idleLastPoll = []; // la cintura non deve ereditare le assenze di un altro canale
		resetLive(); // blocchi live (thinking/tools/reply) del canale precedente
		indiceRag = []; // lo storico del ragionamento è per canale
		ragCaricato = {};
		ragAperti = {};
		replyingTo = null; // niente reply-quote trascinata da un altro canale
		filePath = ''; // riparti dalla radice dei file
		_ackedTs = ''; // l'ack delle mention è per-topic
		try {
			let _mp: { messages: typeof messages; presence: typeof presenza };
			[info, _mp, files] = await Promise.all([
				getChannel(t, n),
				getChannelMessagesAndPresence(t, n),
				getChannelFiles(t, n)
			]);
			if (t === tier && n === name) checkTrifecta(info);
			messages = _mp.messages;
			presenza = _mp.presence;
			_lastMsgId = messages[messages.length - 1]?.id ?? '';
			// turno in corso al caricamento (re-mount a metà turno) → mostra l'indicatore
			workingResponders = info?.active_responders ?? [];
			// Prima si renderizza lo stream (initialLoading=false), POI si scrolla:
			// altrimenti scrollDown gira mentre lo stream è dietro {#if initialLoading}
			// (elemento inesistente) → la chat resta sul messaggio più vecchio.
			initialLoading = false;
			await tick();
			scrollDown();
			_ackTail();
			void loadEligibility(t, n);
			void aggiornaIndiceRagionamento();
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			initialLoading = false;
		}
	}

	// Refresh periodico di partecipanti + file (così add/remove di file o membri
	// fatti da altri attori o dagli agenti si riflettono senza ricaricare).
	// Agenti visti NON al lavoro nel giro di poll precedente: serve alla cintura
	// di sicurezza sotto, che pretende due assenze consecutive.
	let _idleLastPoll: string[] = [];

	async function refreshInfo() {
		try {
			const t = tier, n = name;
			const fresh = await getChannel(t, n);
			if (t !== tier || n !== name) return; // topic changed mid-poll
			info = fresh;
			checkTrifecta(info);
			// tiene vivo l'indicatore "sta lavorando" durante turni lunghi/silenziosi
			// (es. tool-call senza chunk SSE) e lo spegne quando il turno finisce.
			workingResponders = info?.active_responders ?? [];
			// CINTURA: una bolla live significa «turno in corso». Se un turno muore
			// senza postare nulla (errore, interruzione, watchdog), il messaggio
			// finale non arriva mai e la bolla — con il testo a metà — resterebbe
			// sullo schermo per sempre, indistinguibile da un agente appeso.
			//
			// `active_responders` è la verità sul turno (legge il task vivo lato
			// server). Si richiedono DUE assenze consecutive perché fra l'arrivo di un
			// chunk SSE e il poll successivo un turno appena nato può non essere
			// ancora in lista, e azzerare lì cancellerebbe una bolla legittima.
			//
			// Il confronto passa per il SEED (`idleLiveKeys`): le chiavi live sono
			// SPAWN e `active_responders` porta SEED, quindi confrontarle a stringa
			// dichiarava orfana ogni bolla di un turno vivo — vedi la funzione.
			const idleNow = idleLiveKeys(Object.keys(liveAgents), workingResponders, seedName);
			for (const a of idleNow) if (_idleLastPoll.includes(a)) resetLive(a);
			_idleLastPoll = idleNow;
			void loadEligibility(tier, name); // i provider possono cambiare stato
		} catch {
			/* ignore */
		}
	}
	async function refreshLive() {
		await Promise.all([
			refreshMessages(),
			loadFiles(true),
			refreshInfo(),
			refreshGateInfo()
		]);
	}

	let _lastMsgId = '';
	async function refreshMessages() {
		try {
			const wasNearBottom = isNearBottom;
			const previousLastId = _lastMsgId;
			// FUSIONE, non sovrascrittura: un giro di polling partito PRIMA di un
			// invio torna con una lista che non contiene il messaggio appena
			// scritto, e assegnarla cancellerebbe l'echo ottimistico — il
			// messaggio spariva da sotto le dita e ricompariva al giro dopo
			// (30-60 s col polling adattivo). Vedi `$lib/echoLocale`.
			const arrivati = await getChannelMessagesAndPresence(tier, name);
			messages = fondiConEcho(arrivati.messages, messages);
			presenza = arrivati.presence;
			// smetti di mostrare "scrivendo" ogni agente che ha appena postato — non
			// solo l'ultimo: con più agenti attivi, il penultimo restava "scrivendo"
			// fino allo scadere del timeout di 90s.
			const last = messages[messages.length - 1];
			for (const a of newAiAuthors(messages, previousLastId)) setTyping(a, false);
			if (last?.kind === 'ai') setTyping(last.author, false);
			// Qui c'era l'azzeramento della selezione multipla a ogni nuovo ultimo
			// messaggio: metà della issue#407 stava in questa riga. Le spunte
			// vivono ora per messaggio e le toglie solo chi le ha messe, o
			// l'invio.
			if (last && last.id !== _lastMsgId) _lastMsgId = last.id;
			// Una bolla si è persistita: la copia provvisoria va via, il turno NO.
			//
			// Qui c'era `resetLive(a)`, che cancellava tutto il live — testo,
			// ragionamento, barra dei tool — leggendo «è arrivato un messaggio di
			// quell'autore» come «il turno è finito». Con un turno che pubblica più
			// volte (bolle per blocco, o post via tool) quella lettura è FALSA, e
			// produceva il difetto segnalato da Davide il 18 ago: la risposta
			// parziale compariva, l'agente continuava a lavorare, e il testo
			// spariva da sotto gli occhi di chi stava leggendo.
			//
			// Ora si toglie da `reply` solo il testo che quel messaggio ha reso
			// permanente: la bolla provvisoria è sostituita in posto da quella
			// vera, con lo stesso testo, e il box del ragionamento resta acceso
			// finché l'agente lavora.
			//
			// Si passa il TESTO e non solo l'autore (clodia-platform#250): con le
			// bolle per blocco, quando questa risposta arriva il buffer contiene
			// già l'inizio del blocco dopo, e azzerarlo tutto lo cancellava — la
			// bolla si smontava e rinasceva, cioè il lampeggio.
			//
			// Si guardano TUTTI i nuovi messaggi, non solo l'ultimo: in un canale
			// con catene di delega, che dopo A posti B è il caso normale, e con la
			// sola condizione sull'ultimo il live di A non veniva mai ripulito.
			//
			// La fine del turno resta a `active_responders` (cintura in
			// `refreshInfo`), unica fonte che la conosca.
			for (const [a, testi] of newAiTexts(messages, previousLastId)) resetLiveReply(a, testi);
			if (last && previousLastId && last.id !== previousLastId) {
				// Il turno appena concluso è proprio quello che si vorrà
				// riaprire: senza questa riletta la sua bolla resterebbe senza
				// 💭 fino a un ricaricamento della pagina.
				void aggiornaIndiceRagionamento();
				segnoDiVita();
				await tick();
				if (wasNearBottom) {
					scrollDown();
					_ackTail();
				} else showNewMessages = true;
			}
		} catch {
			/* ignore poll errors */
		}
	}

	function updateScrollPosition() {
		if (!stream) return;
		isNearBottom =
			stream.scrollHeight - stream.scrollTop - stream.clientHeight <= BOTTOM_THRESHOLD_PX;
		if (isNearBottom) {
			showNewMessages = false;
			_ackTail();
		}
	}

	function scrollDown(smooth = false) {
		if (!stream) return;
		stream.scrollTo({ top: stream.scrollHeight, behavior: smooth ? 'smooth' : 'auto' });
		isNearBottom = true;
		showNewMessages = false;
	}

	// ── Provenienza dei link (owner, 1 Dec 2026, clodia-platform#785) ─────
	// «quando inserisco un link in chat mi si dovrebbe chiedere se quel link è
	// una fonte che conosco, come avviene per tutti gli allegati, e se autorizzo
	// allora entra in whitelist del canale». Asked at send, for the web links
	// the room's Fonti do not cover yet (`fontiDaProporre`, the same rule as the
	// «＋ Fonte» buttons of #663), to who may edit the lists. A site called
	// external is not asked again in this room until the page reloads.
	let linkPending: { body: string; siti: { sito: string; host: string }[] } | null = null;
	let linkBusy = false;
	let linkEsterni = new Set<string>();
	$: (tier, name), (linkEsterni = new Set());

	async function fontiPerInvio(): Promise<string[] | null> {
		if (fontiStanza !== null) return fontiStanza;
		try {
			fontiStanza = (await getTopicEgressScope(tier, name)).ingress ?? [];
		} catch {
			return null; // the lists cannot be read: nothing to ask
		}
		return fontiStanza;
	}

	async function resolveLinks(choice: 'trusted' | 'untrusted' | null) {
		const p = linkPending;
		if (!p || linkBusy) return;
		if (choice === null) { linkPending = null; return; } // the draft stays as written
		if (choice === 'untrusted') {
			for (const f of p.siti) linkEsterni.add(f.sito);
		} else {
			linkBusy = true;
			try {
				for (const f of p.siti) await editTopicEgressScope(tier, name, 'ingress', 'allow', f.sito);
				fontiStanza = [...(fontiStanza ?? []), ...p.siti.map((f) => f.sito)];
				toastSuccess(p.siti.length === 1 ? `${p.siti[0].host} aggiunto alle Fonti del canale`
					: `${p.siti.length} siti aggiunti alle Fonti del canale`);
				void toolsPanel?.reload();
			} catch (e) {
				toastError('Fonte non aggiunta', e instanceof ApiError || e instanceof Error ? e.message : String(e));
				return; // nothing sent: the dialog stays open to choose again
			} finally {
				linkBusy = false;
			}
		}
		linkPending = null;
		await send(true);
	}

	async function send(linksChecked = false) {
		const cmd = comandoDi(draft);
		if (cmd) { apriComando(cmd); return; }
		const body = expandChannelAliases(draft, $channelAliases).trim();
		if (!body || sending) return;
		if (!linksChecked && (isOwner || $isAdmin)) {
			const fonti = await fontiPerInvio();
			const siti = fonti === null ? [] :
				fontiDaProporre(body, fonti, ownHost).filter((f) => !linkEsterni.has(f.sito));
			if (siti.length) { linkPending = { body, siti }; return; }
		}
		sending = true;
		stopping = false;
		// Se sto rispondendo a un messaggio, antepongo la citazione (riga `> …`)
		// così resta nel messaggio inviato e viene mostrata in corsivo.
		const text = replyingTo
			? `> ${replyingTo.author}: ${replyingTo.snippet}\n\n${body}`
			: body;
		replyingTo = null;
		// Svuota subito l'input (e chiudi l'eventuale @mention): la POST attende
		// anche il turno dell'agente, che può durare secondi — non lasciare il
		// testo nel box. Echo ottimistico del messaggio umano nello stream.
		draft = '';
		mentionQuery = null;
		const echo: ChannelMessage = {
			id: `local-${text.length}-${messages.length}`,
			author: me ?? 'tu',
			kind: 'human',
			text,
			ts: new Date().toISOString()
		} as ChannelMessage;
		messages = [...messages, echo];
		// Un invio è il segno di vita più forte che esista: senza questo, su una
		// stanza quieta il polling resta sul giro da 60 s e la conferma del
		// server arriva un minuto dopo aver premuto invio.
		segnoDiVita();
		await tick();
		scrollDown();
		try {
			const res = await postChannelMessage(tier, name, text);
			tierWarning = res?.warning ?? null;
			await refreshMessages();
		} catch (e) {
			// Se l'utente ha premuto Stop, la POST fallisce (turno cancellato): non è
			// un errore da mostrare, e non ripristino il testo.
			if (!stopping) {
				loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
				draft = text; // ripristina il testo se l'invio fallisce
			}
		} finally {
			sending = false;
			stopping = false;
		}
	}

	/** Ferma il turno di UN agente: è il ⏹ che sta nel suo box di ragionamento
	 *  (clodia-platform#403).
	 *
	 *  Il bottone era uno solo, in fondo al composer, e chiedeva «ferma tutto»:
	 *  con quattro agenti al lavoro non c'era modo di zittirne uno, e premerlo
	 *  buttava via anche il lavoro degli altri tre. Qui il gesto nasce dentro un
	 *  box, quindi porta con sé l'etichetta di quel box — che è lo SPAWN quando
	 *  il backend ne ha dichiarato uno (`worker-221`, ferma quell'istanza) e il
	 *  SEED quando il box è nato da `active_responders` (`worker`, ferma tutte
	 *  le sue istanze). Le due forme le distingue il server, che è l'unico a
	 *  conoscere le sessioni vive.
	 *
	 *  `resetLive(label)` toglie SOLO questo box: `resetLive()` intero spegneva
	 *  anche i box di chi sta ancora lavorando, e al poll successivo sarebbero
	 *  rinati — un lampeggio su turni che nessuno ha chiesto di fermare. */
	async function stopAgent(label: string) {
		if (!label || stoppingAgents.includes(label)) return;
		stoppingAgents = [...stoppingAgents, label];
		// `stopping` resta: se l'utente ferma un agente mentre la POST del suo
		// messaggio è ancora in volo, quella fallisce ed è un esito voluto, non
		// un errore da mostrare (vedi `send`).
		stopping = true;
		try {
			await interruptChannel(tier, name, [label]);
		} catch {
			/* ignora: l'importante è riprendere il controllo dell'input */
		}
		sending = false;
		typing = typing.filter((a) => seedName(a) !== seedName(label));
		resetLive(label);
		stoppingAgents = stoppingAgents.filter((a) => a !== label);
		await refreshMessages();
	}

	async function resetContext() {
		if (resetting || sending) return;
		if (!(await askConfirm('Cancellare il contesto di questa chat e ripartire pristine?', { confirmLabel: 'Reset contesto' }))) return;
		resetting = true;
		loadErr = '';
		try {
			await resetChannelContext(tier, name);
			resetLive();
			replyingTo = null;
			draft = '';
			await refreshMessages();
			await tick();
			scrollDown();
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		} finally {
			resetting = false;
		}
	}

	// Autocomplete invito: solo agent/utenti registrati (no partecipanti inesistenti).
	let allAgents: string[] = [];
	let aiAgents: string[] = [];
	$: triggerAgents = participants.filter((participant) => aiAgents.includes(participant));
	/** Verbs enabled in this room (#609), once the Strumenti panel has loaded. */
	let toolsCount: number | null = null;
	$: (tier, name), (toolsCount = null);
	// Non proporre agent il cui tier è insufficiente per il topic (eligible=false).
	// Gli agent senza record di idoneità (es. umani) restano proponibili.
	$: inviteMatches = newParticipant.trim()
		? allAgents
				.filter(
					(a) =>
						a.toLowerCase().includes(newParticipant.trim().toLowerCase()) &&
						a !== info?.meta?.owner &&
						!participants.includes(a) &&
						(eligibility[a]?.eligible ?? true)
				)
				.slice(0, 8)
		: [];

	async function addParticipant(who?: string) {
		const a = (who ?? newParticipant).trim().toLowerCase();
		if (!a) return;
		try {
			const r = await setChannelParticipant(tier, name, a, true);
			if (info) info = { ...info, meta: { ...info.meta, participants: r.participants } };
			newParticipant = '';
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		}
	}
	async function removeParticipant(a: string) {
		try {
			const r = await setChannelParticipant(tier, name, a, false);
			if (info) info = { ...info, meta: { ...info.meta, participants: r.participants } };
		} catch (e) {
			loadErr = e instanceof ApiError || e instanceof Error ? e.message : String(e);
		}
	}

	async function uploadFile(f: File, provenance: 'trusted' | 'untrusted') {
		const buf = await f.arrayBuffer();
		let bin = '';
		const u = new Uint8Array(buf);
		for (let i = 0; i < u.length; i++) bin += String.fromCharCode(u[i]);
		try {
			await uploadChannelFile(tier, name, f.name, btoa(bin), provenance);
			await loadFiles();
		} catch (err) {
			loadErr = err instanceof ApiError || err instanceof Error ? err.message : String(err);
		}
	}

	// ── Provenienza all'upload (clodia-platform#104 §3) ────────────────────────
	// All'upload si chiede DA DOVE viene il file: è l'unico momento in cui
	// l'informazione esiste, e l'unico interlocutore che può risponderla è
	// l'utente. È una CLASSIFICAZIONE, non un'autorizzazione — non si chiede
	// «consenti/nega», perché un blocco insegnerebbe a rispondere «fidata» per
	// andare avanti, rendendo l'etichetta inutile.
	//
	// Si chiede UNA volta per lotto: cinque immagini incollate insieme vengono
	// dalla stessa fonte, e cinque dialog di fila sono la strada per farli
	// cliccare senza leggere.
	let pending: File[] = [];
	async function askProvenance(files: File[]) {
		if (!files.length) return;
		pending = files;
	}
	async function resolveProvenance(provenance: 'trusted' | 'untrusted' | null) {
		const files = pending;
		pending = [];
		if (!provenance) return; // annullato: non si carica niente
		for (const f of files) await uploadFile(f, provenance);
	}

	async function onUpload(e: Event) {
		const files = (e.target as HTMLInputElement).files;
		if (files) await askProvenance(Array.from(files));
		(e.target as HTMLInputElement).value = ''; // permette di ricaricare lo stesso file
	}

	// Paste di una o più immagini dalla clipboard → carica come file del topic.
	function pasteStamp(): string {
		const d = new Date();
		const p = (n: number) => String(n).padStart(2, '0');
		return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
	}
	async function onPasteFiles(e: ClipboardEvent) {
		const items = e.clipboardData?.items;
		if (!items) return;
		const imgs: File[] = [];
		for (const it of Array.from(items)) {
			if (it.kind === 'file' && it.type.startsWith('image/')) {
				const raw = it.getAsFile();
				if (!raw) continue;
				const ext = (it.type.split('/')[1] || 'png').replace('jpeg', 'jpg');
				// La clipboard dà nomi generici ("image.png") o nessuno → nome con timestamp.
				const named = raw.name && raw.name !== 'image.png'
					? raw
					: new File([raw], `incolla-${pasteStamp()}.${ext}`, { type: it.type });
				imgs.push(named);
			}
		}
		if (imgs.length) {
			e.preventDefault();
			await askProvenance(imgs);
		}
	}

	// Apre un artefatto HTML in una finestra "chromeless" (popup) con anteprima live.
	function openArtifact(path: string) {
		const url = `/preview/${encodeURIComponent(tier)}/${encodeURIComponent(name)}?path=${encodeURIComponent(path)}`;
		window.open(url, `artifact-${tier}-${name}-${path}`, 'popup,width=1024,height=720');
	}

	// Drag-and-drop di file direttamente sull'input della chat.
	let dragOver = false;
	function onDragOver(e: DragEvent) {
		if (e.dataTransfer?.types?.includes('Files')) {
			e.preventDefault();
			dragOver = true;
		}
	}
	function onDragLeave() {
		dragOver = false;
	}
	async function onDrop(e: DragEvent) {
		const fs = e.dataTransfer?.files;
		if (!fs?.length) return;
		e.preventDefault();
		dragOver = false;
		await askProvenance(Array.from(fs));
	}

	$: if (tier && name && `${tier}/${name}` !== loadedKey) {
		loadedKey = `${tier}/${name}`;
		_trifectaSeen = null; // the 3/3 warning is per-topic
		void loadAll(tier, name);
	}

	// --- Resize della colonna destra (.side) ---------------------------------
	// Larghezza persistita in localStorage; trascinabile con un divisore.
	const SIDE_WIDTH_KEY = 'clodia.topicSideWidth';
	const SIDE_MIN = 200;
	const SIDE_MAX = 620;
	let sideWidth = 220;
	let resizingSide = false;
	let resizeStartX = 0;
	let resizeStartW = 220;

	function clampSideWidth(w: number): number {
		return Math.max(SIDE_MIN, Math.min(SIDE_MAX, Math.round(w)));
	}
	function onSideResizeStart(e: PointerEvent) {
		resizingSide = true;
		resizeStartX = e.clientX;
		resizeStartW = sideWidth;
		(e.target as HTMLElement).setPointerCapture?.(e.pointerId);
		e.preventDefault();
	}
	function onSideResizeMove(e: PointerEvent) {
		if (!resizingSide) return;
		// La .side è a destra: trascinando il divisore verso SINISTRA si allarga.
		sideWidth = clampSideWidth(resizeStartW + (resizeStartX - e.clientX));
	}
	// The right column collapses like the left sidebar (owner, 12 Nov 2026):
	// a strip with the reopen button, remembered per browser.
	const SIDE_COLLAPSED_KEY = 'clodia.topicSideCollapsed';
	let sideCollapsed = false;
	function toggleSide() {
		sideCollapsed = !sideCollapsed;
		try { localStorage.setItem(SIDE_COLLAPSED_KEY, sideCollapsed ? '1' : '0'); } catch {}
	}
	function onSideResizeEnd() {
		if (!resizingSide) return;
		resizingSide = false;
		try { localStorage.setItem(SIDE_WIDTH_KEY, String(sideWidth)); } catch {}
	}

	let stopStream: (() => void) | null = null;
	let offEvt: (() => void) | null = null;
	onMount(() => {
		// `$name` expansion on send reads the shared store (#723).
		void loadChannelAliases();
		try {
			const raw = localStorage.getItem(SIDE_WIDTH_KEY);
			if (raw) sideWidth = clampSideWidth(Number(raw) || sideWidth);
			sideCollapsed = localStorage.getItem(SIDE_COLLAPSED_KEY) === '1';
		} catch {}
		schedaVisibile = typeof document === 'undefined' || !document.hidden;
		document.addEventListener('visibilitychange', onVisibilityChange);
		programmaPoll();
		void refreshGateInfo();
		void loadConnettori();
		getAgents()
			.then((as) => {
				allAgents = as.map((a) => a.name);
				// I seed noti servono a `seedName` per tagliare `clodia-124` nel punto
				// giusto: i nomi dei seed contengono trattini, quindi senza questa
				// lista `security-engineer-1` non è distinguibile da un agente che si
				// chiama davvero così (stessa regola di `_split_ord` lato backend).
				setKnownSeeds(allAgents);
				// Tipo per nome: serve al testo del pallino di presenza, che per un
				// proxy non può parlare di browser. Dallo stesso payload, nessuna
				// chiamata in più.
				tipoDi = Object.fromEntries(as.map((a) => [a.name, a.type]));
				aiAgents = as
					.filter((a) => a.type === 'bot' || a.type === 'normal' || a.type === 'super')
					.map((a) => a.name);
				multiSpawn = Object.fromEntries(
					as.filter((a) => a.multi_spawn)
						.map((a) => [a.name, { max: a.max_spawns ?? null }])
				);
			})
			.catch(() => {
				allAgents = [];
				aiAgents = [];
				multiSpawn = {};
			});
		stopStream = startEventStream();
		offEvt = onEventStream((ev) => {
			const p = (ev.payload ?? {}) as Record<string, unknown>;
			// Qualunque evento è un segno che la stanza è viva: se il polling era
			// sul giro lungo, torna reattivo. Non riprogramma a ogni delta —
			// `segnoDiVita` accorcia soltanto (vedi la nota là).
			segnoDiVita();
			if (ev.type === 'channel_typing') {
				if (p.tier !== tier || p.name !== name) return;
				setTyping(String(p.agent), p.state === 'start');
				return;
			}
			if (ev.type === 'channel_message') {
				if (p.tier !== tier || p.name !== name) return;
				void refreshMessages();
				return;
			}
			// Etichetta dello spawn per questo chat_id: arriva all'inizio del turno,
			// prima di qualunque chunk, così i box live nascono già col numero
			// giusto invece di essere rinominati a metà.
			if (ev.type === 'spawn_label') {
				if (!chatBelongs(p.chat_id)) return;
				const cid = String(p.chat_id);
				const spawn = String(p.spawn ?? '');
				const vecchio = spawnByChat[cid];
				if (!spawn || spawn === vecchio) return;
				spawnByChat = { ...spawnByChat, [cid]: spawn };
				// Se un box live era già nato col nome ricavato dal chat_id, va
				// spostato sotto il nome vero: lasciarlo dov'è produrrebbe DUE box
				// per la stessa istanza, uno che cresce e uno fermo.
				const provvisorio = vecchio || cid.split(':').at(-1) || '';
				if (provvisorio && provvisorio !== spawn && liveAgents[provvisorio]) {
					const next = { ...liveAgents, [spawn]: liveAgents[provvisorio] };
					delete next[provvisorio];
					liveAgents = next;
				}
				return;
			}
			// eventi del turno del risponditore di QUESTO canale
			const liveAgent = agentFromChatId(p.chat_id);
			if (!liveAgent) return;
			if (ev.type === 'thinking_chunk') {
				const current = liveFor(liveAgent);
				updateLive(liveAgent, { think: current.think + String(p.delta ?? '') });
			} else if (ev.type === 'message_chunk') {
				if (p.role === 'assistant') {
					const current = liveFor(liveAgent);
					updateLive(liveAgent, { reply: current.reply + String(p.delta ?? '') });
				}
			} else if (ev.type === 'tool_use') {
				// Riga succinta + payload intero all'hover (#453): il nome senza i
				// prefissi di trasporto e i primi due argomenti posizionali.
				const e = etichettaTool(String(p.tool ?? ''), String(p.input_summary ?? ''));
				updateLive(liveAgent, {
					tools: pushStep(liveAgent, { breve: `🔧 ${e.breve}`, esteso: `🔧 ${e.esteso}` })
				});
			} else if (ev.type === 'task_progress') {
				// progresso di un SUBAGENT (tool Task): senza questo la chat sembra
				// ferma mentre il subagent lavora (es. un download).
				const tool = p.last_tool_name ? ` · ${String(p.last_tool_name)}` : '';
				const desc = p.description ? `: ${String(p.description)}` : '';
				const riga = `🤖 subagent${tool}${desc}`;
				updateLive(liveAgent, {
					tools: pushStep(liveAgent, { breve: riga.slice(0, 120), esteso: riga })
				});
			}
		});
	});
	onDestroy(() => {
		if (poll) clearTimeout(poll);
		if (typeof document !== 'undefined')
			document.removeEventListener('visibilitychange', onVisibilityChange);
		offEvt?.();
		stopStream?.();
		for (const t of Object.values(typingTimers)) clearTimeout(t);
		if (copyResetTimer) clearTimeout(copyResetTimer);
	});

	function fmtTs(ts: string): string {
		try {
			return new Date(ts).toLocaleString('it-IT', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' });
		} catch {
			return ts;
		}
	}
</script>

<!-- The tab's title is this topic's (clodia-platform#510). -->
<PageTitle part={info?.meta?.title || name} />

<svelte:window on:pointermove={onSideResizeMove} on:pointerup={onSideResizeEnd} />

<!-- clodia-platform#724: the participants in a right-edge tab, the same shape as
     the «Aiuto» widget. Above it (28% against its 50%), so the two tabs never
     overlap; outside the sidebar, so it is there with the sidebar collapsed.
     Same content and actions as the former section (`corpo_participants`). -->
{#if info}
	<EdgeTabPanel label="Partecipanti" icon="👥" count={participants.length} top="28%">
		{@render corpo_participants()}
	</EdgeTabPanel>
	<!-- clodia-platform#729: the files the same way, below «Aiuto» (72% against
	     its 50%): file browser, the Mac shared folder and the zip export. -->
	<EdgeTabPanel label="File" icon="📁" count={files.length} top="72%">
		{@render corpo_file()}
		<div class="remote-actions">
			<button type="button" class="zip-all" disabled={zipping}
				title="Esporta: scarica uno ZIP con tutti i file del topic su questo dispositivo"
				on:click={downloadZip}>{zipping ? '⏳ zip…' : '⬇ zip'}</button>
		</div>
	</EdgeTabPanel>
{/if}

<div class="channel">
	<header class="head">
		<a class="back" href="/topics">← Topics</a>
		<div class="title-row">
			<!-- Piccolo di proposito: la testata è già affollata (tier, badge,
			     reset del contesto), e il segno qui serve a confermare in quale
			     stanza si è — non a fare da copertina. `rev` lo fa rileggere dopo
			     un caricamento, altrimenti resterebbe visibile la vecchia
			     immagine e sembrerebbe che il salvataggio non abbia funzionato. -->
			{#if isOwner}
				<!-- Cliccabile solo per l'owner: è l'unico che può cambiarla, e un
				     affordance che apre un dialogo dove non si può fare niente è
				     peggio della sua assenza. -->
				<button type="button" class="mark-btn" on:click={apriDialogoLogo}
					title="Cambia l'immagine del topic" aria-label="Cambia l'immagine del topic">
					<TopicMark {tier} {name} logo={info?.meta?.logo} title={info?.meta?.title}
						size={22} rev={logoRev} />
				</button>
			{:else}
				<TopicMark {tier} {name} logo={info?.meta?.logo} title={info?.meta?.title}
					size={22} rev={logoRev} />
			{/if}
			<!-- The code-name is the title; the long title only on hover (#709). -->
			<h1 title={info?.meta?.title || name} aria-label={info?.meta?.title ? `${name} — ${info.meta.title}` : name}>#{name}</h1>
			{#if isOwner || $isAdmin}
				<!-- Riclassificazione (clodia-platform#426): owner o admin. -->
				<button type="button" class="tier tier-btn" title="Riclassifica il livello SEAL del topic"
					on:click={() => (retierOpen = true)}>{info?.tier || tier} ✎</button>
			{:else}
				<span class="tier">{info?.tier || tier}</span>
			{/if}
			<TrifectaBadge profile={info?.trifecta} taint={info?.taint}
				canReset={isOwner}
				onReset={doResetTrifecta} />
			{#if roomInbox}
				<!-- The channel's inbox, one click from the header (#745). -->
				{@const inactive = roomInbox.active === false}
				<button type="button" class="room-inbox" disabled={inactive}
					title={inactive ? 'Casella del canale non attiva: manca la casella della colonia' : `Copia l'indirizzo della casella del canale: ${roomInbox.address}`}
					aria-label={inactive ? 'Casella del canale non attiva: manca la casella della colonia' : `Copia l'indirizzo della casella del canale: ${roomInbox.address}`}
					on:click={() => roomInbox && void copyAddress(roomInbox.address)}>📭</button>
			{/if}
			<!-- «Indicizza nel RAG», next to 📭 (#780): the owner or an admin
			     switches it, everyone sees its state. -->
			<TopicIndexToggle {tier} {name} topicIndex={info?.meta?.index}
				canEdit={isOwner || $isAdmin} on:changed={refreshInfo} />
			<button type="button" class="reset-context" on:click={resetContext} disabled={resetting || sending}>
				{resetting ? 'Reset…' : 'Reset contesto'}
			</button>
		</div>
		{#if info?.tldr}
			{@const history = info?.recap_history ?? []}
			<button type="button" class="tldr tldr-btn" on:click={() => (showRecap = !showRecap)}
				aria-expanded={showRecap} title="Mostra la storia dei recap">
				<span class="tldr-text">{info.tldr}</span>
				{#if history.length > 1}<span class="tldr-count">{history.length} ▾</span>{/if}
			</button>
			{#if showRecap}
				<ol class="recap-timeline">
					{#each history as r, i}
						<li class:current={i === 0}>
							<time datetime={r.ts}>{fmtRecapDate(r.ts)}</time>
							<span class="recap-text">{r.tldr}</span>
						</li>
					{:else}
						<li class="muted">Nessuno storico ancora.</li>
					{/each}
				</ol>
			{/if}
		{/if}

		<button type="button" class="rules-btn" on:click={openRules} aria-expanded={showRules}
			title="Istruzioni che ogni agente della stanza legge a ogni turno">
			📋 Regole dello scope{#if rules?.text}<span class="rules-dot" aria-label="presenti"></span>{/if}
			<span class="rules-caret">{showRules ? '▴' : '▾'}</span>
		</button>
		{#if showRules}
			<div class="rules-panel">
				<p class="rules-note">
					Questo testo entra nel contesto di <strong>ogni agente della stanza a ogni turno</strong>.
					Non può ampliare i permessi di chi lo legge.
				</p>
				{#if rules && rules.text && !rules.authoritative}
					<p class="rules-legacy">
						⚠️ Questo topic non è ancora migrato: il testo arriva dalla vecchia posizione
						<code>files/AGENTS.md</code>, dove <strong>qualunque partecipante</strong> poteva
						scriverlo. Finché resta lì viene passato agli agenti come materiale di contesto
						<em>non fidato</em>. Salvando da qui diventa autorevole.
					</p>
				{/if}
				<textarea class="rules-ta" bind:value={rulesDraft} rows="10" spellcheck="false"
					placeholder="Es. «In questo topic si scrive in italiano. I documenti finali vanno in files/consegne/.»"
				></textarea>
				{#if rulesErr}<div class="err">{rulesErr}</div>{/if}
				<div class="rules-actions">
					<!-- Salva è INATTIVO finché le regole non sono state lette.
					     Se `loadRules()` fallisce, `rulesDraft` resta '' e salvare
					     vuoto RIMUOVE le istruzioni: si apriva il pannello, si
					     vedeva l'errore, si salvava, e il testo era perso. Il
					     gateway ora lo rifiuta col lock, ma la UI non deve
					     nemmeno offrire il gesto. -->
					<button type="button" class="btn primary" on:click={saveRules}
						disabled={rulesBusy || !rulesLoaded}>
						{rulesBusy ? 'Salvo…' : 'Salva regole'}
					</button>
					<button type="button" class="btn" on:click={loadRules} disabled={rulesBusy}>Ricarica</button>
					<span class="rules-hint">
						{#if !rulesLoaded}Regole non lette: ricarica prima di salvare, altrimenti si
							rischia di rimuovere un testo che non hai visto.
						{:else if rulesDraft.trim() === ''}Salvando vuoto le regole vengono rimosse (il
							testo resta recuperabile nel cestino del topic).
						{:else}Riservato agli admin.{/if}
					</span>
				</div>
			</div>
		{/if}
	</header>

	{#if loadErr}<div class="err">{loadErr}</div>{/if}

	{#if retierOpen}
		<RetierDialog tier={info?.tier || tier} {name}
			on:close={() => (retierOpen = false)}
			on:done={(e) => { retierOpen = false; window.location.assign(isTopicTab($page.url) ? topicTabHref(e.detail.to, name) : topicPath(e.detail.to, name)); }} />
	{/if}

	{#if tierWarning}
		<div class="tier-warn-overlay" role="dialog" aria-modal="true">
			<div class="tier-warn">
				<div class="tw-head">
					<span class="tw-icon">⚠️</span>
					<strong>Provider sotto il tier del topic</strong>
				</div>
				<p class="tw-msg">{tierWarning.message}</p>
				<ul class="tw-sugg">
					{#each tierWarning.suggestions as s}<li>{s}</li>{/each}
				</ul>
				<div class="tw-meta">
					tier <code>{tierWarning.tier}</code> · provider
					<code>{tierWarning.provider ?? 'n/d'}</code>
					({tierWarning.provider_seal ?? 'SEAL n/d'})
				</div>
				<div class="tw-actions">
					<a class="tw-btn" href="/providers">Vai ai Provider</a>
					<button class="tw-btn ghost" on:click={() => (tierWarning = null)}>Ho capito</button>
				</div>
			</div>
		</div>
	{/if}

	{#if initialLoading}
		<div class="initial-loading" role="status" aria-live="polite" aria-busy="true">
			<span class="initial-spinner" aria-hidden="true"></span>
			<div>
				<strong>Caricamento topic…</strong>
				<span>Recupero messaggi della chat e lista file.</span>
			</div>
		</div>
	{:else}
	<div class="body">
		<main class="stream-wrap">
			<div class="timeline">
				{#if gatePinned.length}
					<!-- Undecided gates stay in view at the top of the chat (owner,
					     25 Nov 2026, #736): a request nobody answered must not scroll
					     away with the conversation. The card in the stream stays too. -->
					<div class="gate-pinned" aria-label="Approvazioni in attesa">
						{#each gatePinned as pg (pg.id)}
							<GateCard g={pg} stato="da-decidere" info={gateInfo[pg.id]}
								canDecide={canDecideGate(pg.id)} busy={gateDeciding} isAdmin={$isAdmin}
								on:decide={(e) => e.detail.approve
									? decideGate(`pin:${pg.id}`, pg, true, e.detail.cell, e.detail.corrections)
									: decideGate(`pin:${pg.id}`, pg, false)} />
						{/each}
					</div>
				{/if}
				<div class="stream" bind:this={stream} on:scroll={updateScrollPosition} on:click={handleStreamClick} role="presentation">
					{#each shownMessages as m, i (m.id)}
					<!-- `id="m-<id>"` è l'ancora che i link esterni citano — oggi la
					     notifica di menzione. Senza, il link porterebbe al
					     topic e lascerebbe a cercare il messaggio: la meta ma non il
					     punto, che su un telefono è quasi lo stesso che niente. -->
					{@const cont = continuity[i] ?? { prev: false, next: false }}
					<!-- Gate: stato e visibilità si calcolano qui, una volta per messaggio,
					     perché `{@const}` vuole un blocco per padre e la card vive in fondo
					     alla bolla. La regola sta in $lib/gateCard, non qui. -->
					{@const gate = gateRighe[i]?.gate ?? null}
					{@const gStato = gateRighe[i]?.stato ?? 'chiusa'}
					{@const gateVisibile = gateRighe[i]?.card ?? false}
					{@const gGruppo = gateGruppi[i] ?? { ruolo: null, righe: [] }}
					<!-- `cont-prev`/`cont-next`: le saldature che rimettono in UNA bolla i
					     blocchi di uno stesso turno, che il backend pubblica come messaggi
					     distinti da clodia-platform#243. Ogni blocco tiene le sue
					     affordance — copia, allegati, pill — e perde solo
					     l'intestazione ripetuta, che è ciò che spezzava il discorso. -->
					<div class="msg" id={`m-${m.id}`} class:ai={m.kind === 'ai'} class:system={m.kind === 'system'} class:mine={m.author === me}
						class:cont-prev={cont.prev} class:cont-next={cont.next || (i === shownMessages.length - 1 && liveSaldate.size > 0)}>
						<div class="msg-head" class:head-cont={cont.prev}>
							{#if m.kind === 'system'}
								<span class="system-icon" aria-hidden="true">ℹ</span>
								<span class="author">Sistema</span>
							{:else if !cont.prev}
								<AgentAvatar name={m.author} size={22} />
								<span class="author">{m.author}</span>
								<!-- Perché lo stesso participant parla con due label diverse
								     (`nome#1`, `nome#2`): il badge sull'autore risponde dove la
								     domanda nasce, cioè nel messaggio (issue#210). -->
								{#if multiSpawn[seedName(m.author)]}
									<MultiSpawnBadge name={m.author} maxSpawns={multiSpawn[seedName(m.author)].max} />
								{/if}
								{#if eligibility[seedName(m.author)]?.provider}
									{@const ch = chipDi(seedName(m.author))}
									<span class="author-provider" title={ch.titolo}>{ch.testo}</span>
								{/if}
							{/if}
							<time class="ts">{fmtTs(m.ts)}</time>
							{#if m.kind === 'ai'}
								<button type="button" class="copy-btn" class:copied={copiedMessageId === m.id}
									title={copiedMessageId === m.id ? 'Markdown copiato' : 'Copia markdown'}
									aria-label={copiedMessageId === m.id ? 'Markdown copiato' : 'Copia markdown'}
									on:click={() => copyMessageMarkdown(m)}>
									{copiedMessageId === m.id ? '✓' : '📋'}
								</button>
							{/if}
							<!-- Il ragionamento del turno che ha prodotto questa bolla
							     (clodia-platform#484). Il bottone compare SOLO dove lo store
							     ne ha uno: la regola sta in $lib/reasoning, e un 💭 che apre
							     il vuoto sarebbe peggio di nessun 💭. -->
							{#if bolleRag.has(m.id)}
								<button type="button" class="think-btn" class:on={ragAperti[m.id]}
									title={ragAperti[m.id] ? 'Nascondi il ragionamento' : 'Mostra il ragionamento di questo turno'}
									aria-expanded={Boolean(ragAperti[m.id])}
									on:click={() => apriRagionamento(m.id)}>💭</button>
							{/if}
							{#if m.kind !== 'system'}
								<button type="button" class="reply-btn" title={`Rispondi a ${m.author}`}
									on:click={() => replyTo(m)}>↩</button>
							{/if}
							<!-- Fissare una richiesta come OBIETTIVO del canale (#457): il
							     bottone sta sulla bolla perché è lì che la richiesta esiste,
							     e chi la promuove la sta guardando. Chi può, lo decide
							     $lib/goal — non una condizione riscritta qui. -->
							{#if puoDiventareObiettivo(m, { isOwner })}
								{@const fissato = eObiettivoFissato(m, goal)}
								<button type="button" class="goal-btn" class:on={fissato} disabled={goalBusy}
									title={fissato
										? "È l'obiettivo del canale — clicca per toglierlo e fermare l'esecuzione"
										: 'Fissa come obiettivo del canale'}
									aria-pressed={fissato}
									on:click={() => (fissato ? togliObiettivo() : fissaObiettivo(m))}>🎯</button>
							{/if}
						</div>
						{#if splitQuote(m.text).quote}
							<blockquote class="quote">{splitQuote(m.text).quote}</blockquote>
						{/if}
						<div class="text md">{@html renderMarkdown(linkifyFiles(stripChoices(splitQuote(m.text).body), fileIndex))}</div>
						{#if puoAggiungereFonti && m.author === me && m.kind !== 'ai' && m.kind !== 'system'}
							{#each fontiDaProporre(m.text, fontiStanza ?? [], ownHost) as f (f.sito)}
								<button type="button" class="fonte-btn" disabled={fonteBusy !== ''}
									title="Aggiunge {f.sito} alle Fonti di questa stanza: gli agenti lo leggono senza chiedere conferma e abilita lo strumento web"
									on:click={() => aggiungiFonte(f.sito)}>{fonteBusy === f.sito ? '…' : `＋ Fonte: ${f.host}`}</button>
							{/each}
						{/if}
						{#if ragAperti[m.id]}
							{@const rag = ragCaricato[m.id]}
							{@const ragStato = statoRagionamento(rag)}
							<div class="think-stored">
								{#if ragStato === 'error'}
									<span class="think-err" role="alert">
										Non riesco a recuperare il ragionamento{rag && 'error' in rag && rag.error ? ` (${rag.error})` : ''}.
									</span>
									<button type="button" class="think-retry"
										on:click={() => caricaRagionamento(m.id)}>Riprova</button>
								{:else if ragStato === 'ready' && rag && 'text' in rag}
									{#if rag.tools && rag.tools.length}
										<!-- Tool actions, labelled exactly as in the live box (#453, #484). -->
										<ul class="think-steps">
											{#each rag.tools as t}
												{@const e = etichettaTool(t.tool, t.input_summary)}
												<li title={`🔧 ${e.esteso}`}>🔧 {e.breve}</li>
											{/each}
										</ul>
										{#if rag.toolsOmitted}
											<span class="think-cap">… e altre {rag.toolsOmitted} azioni non conservate.</span>
										{/if}
									{/if}
									{#if rag.truncated}
										<span class="think-cap">Ragionamento lungo: ne sono conservati l'inizio e la fine.</span>
									{/if}
									{#if rag.text}
										<pre>{rag.text}</pre>
									{/if}
								{:else}
									<span class="think-wait">Recupero il ragionamento…</span>
								{/if}
							</div>
						{/if}
						<!-- Le pill restano su OGNI domanda ancora aperta, non solo
						     sull'ultimo messaggio: chi decide quando sparire è
						     `pillsAttive` ($lib/pillPersistenti, issue#407) — click,
						     risposta già data, o una nuova domanda dello stesso agente. -->
						{#if pillsVive.has(m.id)}
							{@const ch = leggiChoices(m.text)}
							{#if ch}
								<div class="pills">
									{#each ch.items as c}
										{#if ch.multi}
											<button type="button" class="pill" class:on={selDi(m.id).has(c)}
												on:click={() => toggleMulti(c, m)}>{c}</button>
										{:else}
											<button type="button" class="pill" on:click={() => pickChoice(c, m)}>{c}</button>
										{/if}
									{/each}
									{#if ch.multi}
										<button type="button" class="pill pill-confirm" disabled={selDi(m.id).size === 0}
											on:click={() => confirmMulti(m)}>✓ Conferma</button>
									{/if}
								</div>
							{/if}
						{/if}
						<!-- Instradamento, invito e proposta di job restano sull'ultimo
						     messaggio: risolvono una richiesta SINGOLA e pendente lato
						     backend (`resolveRoutingChoice` non porta l'id del messaggio),
						     quindi una card vecchia deciderebbe la richiesta di adesso. -->
						{#if i === shownMessages.length - 1}
							{@const routeChoices = msgRoutingChoices(m.text)}
							{#if routeChoices}
								<div class="pills route-pills">
									{#if routingChoiceDone[m.id]}
										<span class="route-done">Instradato a <b>{routingChoiceDone[m.id]}</b>.</span>
									{:else}
										{#each routeChoices as agent}
											<button type="button" class="pill" disabled={routingChoiceBusy}
												on:click={() => chooseRoute(agent, m)}>{agent}</button>
										{/each}
									{/if}
								</div>
							{/if}
							{@const inv = msgInvite(m.text)}
							{#if inv}
								{@const pending = inv.filter((a) => !participants.includes(a))}
								<div class="invite-team">
									<div class="invite-agents">
										{#each inv as a}
											{#if participants.includes(a)}
												<span class="invite-chip in">✓ {a}{#each badgeDi(ruoli.get(a)) as b} <span class="role-badge role-{b.tipo}" title={b.titolo}>{b.testo}</span>{/each}</span>
											{:else}
												<button type="button" class="invite-chip" class:off={inviteSkip.has(a)}
													title={inviteSkip.has(a) ? 'escluso — clic per includere' : 'incluso — clic per escludere'}
													on:click={() => toggleInvite(a)}>
													{inviteSkip.has(a) ? '☐' : '☑'} {a}
												</button>
											{/if}
										{/each}
									</div>
									{#if isOwner}
										<button type="button" class="invite-go" disabled={inviting || !pending.some((a) => !inviteSkip.has(a))}
											on:click={() => inviteTeam(inv)}>
											{inviting ? 'Invito…' : '＋ Invita la squadra'}
										</button>
									{:else}
										<span class="invite-note">solo l'owner può invitare</span>
									{/if}
								</div>
							{/if}
							{@const jp = msgJobProposal(m.text)}
							{#if jp !== null}
								<div class="jobprop">
									{#if jobDecided[jp]}
										<span class="jobprop-done">Job {jobDecided[jp]}.</span>
									{:else if isOwner}
										<span class="jobprop-q">⏰ Approvi questo job schedulato?</span>
										<button type="button" class="jobprop-ok" disabled={jobDeciding}
											on:click={() => decideJob(jp, 'Approva')}>{jobDeciding ? '…' : '✓ Approva'}</button>
										<button type="button" class="jobprop-no" disabled={jobDeciding}
											on:click={() => decideJob(jp, 'Annulla')}>Annulla</button>
									{:else}
										<span class="invite-note">solo l'owner può approvare un job</span>
									{/if}
								</div>
							{/if}
						{/if}
						<!-- La card di gate NON vive solo sull'ultimo messaggio: una richiesta
						     in attesa deve restare decidibile mentre la conversazione va avanti,
						     o resta sospesa finché scade — il caso reale della issue#408.
						     Quando sparire lo dice `gateCardVisibile`, non la posizione. -->
						<!-- Consecutive gate cards are ONE card (clodia-platform#489), on the
						     last message of the run; the other messages of the run keep their
						     text and lose only the card. -->
						{#if gGruppo.ruolo === 'gruppo'}
							<GateGroupCard righe={righeGruppo(gGruppo.righe)} busy={gateDeciding}
								on:decide={(e) => decideGateGroup(gGruppo.righe, e)}>
								<svelte:fragment slot="detail" let:riga>
									<GateCard g={riga.g} stato={riga.stato} decided={riga.decided} info={gateInfo[riga.g.id]}
										canDecide={riga.canDecide} busy={gateDeciding} isAdmin={$isAdmin}
										on:decide={(e) => e.detail.approve
											? decideGate(riga.key, riga.g, true, e.detail.cell, e.detail.corrections)
											: decideGate(riga.key, riga.g, false)} />
								</svelte:fragment>
							</GateGroupCard>
						{:else if gateVisibile && gate && gGruppo.ruolo !== 'membro'}
							{@const g = gate}
							<!-- The card itself lives in GateCard (shared with the helpdesk
							     widget, clodia-platform#702); the state, who may decide and the
							     call to the gateway stay here, per MESSAGE id. -->
							<GateCard {g} stato={gStato} decided={gateDecided[m.id]} info={gateInfo[g.id]}
								canDecide={canDecideGate(g.id)} busy={gateDeciding} isAdmin={$isAdmin}
								on:decide={(e) => e.detail.approve
									? decideGate(m.id, g, true, e.detail.cell, e.detail.corrections)
									: decideGate(m.id, g, false)} />
						{/if}
						{#if m.attachments?.length}
							<div class="atts">
								{#each m.attachments as a}
									<a class="att" href="#download" on:click|preventDefault={() => openSignedFile(tier, name, `files/${a}`)}>📎 {a}</a>
								{/each}
							</div>
						{/if}
						</div>
					{/each}
					{#each liveReplies as [agent, live] (agent)}
						{@const saldata = liveSaldate.has(agent)}
						<!-- La coda in streaming è l'ultimo pezzo dello stesso discorso: se
						     continua il blocco già persistito si salda a quello, altrimenti
						     resta una bolla a sé (primo blocco del turno, o un altro agente
						     che risponde in parallelo). -->
						<div class="msg ai live-message" class:cont-prev={saldata}
							aria-label={`Risposta in arrivo da ${agent}`} aria-busy="true">
							<div class="msg-head" class:head-cont={saldata} class:head-live={saldata}>
								{#if !saldata}
									<AgentAvatar name={agent} size={22} />
									<span class="author">{agent}</span>
									{#if eligibility[seedName(agent)]?.provider}
										{@const ch = chipDi(seedName(agent))}
										<span class="author-provider" title={ch.titolo}>{ch.testo}</span>
									{/if}
								{/if}
								<span class="live-badge">
									<span class="streaming-dot" aria-hidden="true"></span>
									sta rispondendo
								</span>
							</div>
							<div class="text md" aria-live="polite" aria-atomic="false">
								{@html renderMarkdown(linkifyFiles(stripChoices(live.reply), fileIndex))}
							</div>
						</div>
					{/each}
					{#if shownMessages.length === 0 && liveReplies.length === 0}
						<p class="empty">Nessun messaggio. Scrivi qualcosa per iniziare.</p>
					{/if}
				</div>
				{#if showNewMessages}
					<button type="button" class="new-messages" on:click={() => scrollDown(true)}
						aria-label="Vai al nuovo contenuto">
						↓ Nuovo contenuto
					</button>
				{/if}
			</div>
			{#if hasLive || typingLabel}
				{#if typingLabel}
					<div class="typing" aria-live="polite">
						<span class="typing-dots"><span></span><span></span><span></span></span>
						{typingLabel}
					</div>
				{/if}
				<!-- Un box per agente (issue#105): ragionamento e tool in sequenza nello
				     stesso riquadro, compatto di default, con expand/compact per i dettagli. -->
				<!-- Il ⏹ sta QUI, nel box dell'agente, e non più nel composer
				     (#403): l'interruzione riguarda un turno preciso, e un bottone
				     solo in fondo alla chat non sa dire quale. -->
				{#each liveEntries as [agent, live] (agent)}
					<AgentLiveBox {agent} think={live.think} tools={live.tools}
						stopping={stoppingAgents.includes(agent)}
						on:stop={(e) => stopAgent(e.detail)} />
				{/each}
			{/if}
			<!-- L'obiettivo, in una riga, SOTTO la chat e sopra il composer: è il
			     posto in cui stava la barra del routing (#468). La fascia di prima
			     apriva la conversazione e rubava lo spazio ai messaggi; qui resta
			     visibile mentre si scrive, che è il momento in cui serve ricordarsi
			     cosa si era chiesto. Il testo intero sta nel `title`, perché la
			     didascalia deve restare alta una riga anche su una richiesta lunga.
			     Quando la mossa è dell'owner si evidenzia: un obiettivo fermo su un
			     sì che nessuno sa di dover dare è il modo in cui questa funzione
			     fallisce in silenzio (#457). -->
			{#if goalStato && goal}
				<div class="goal-cap" class:attesa={goalAttendeOwner}>
					<span class="goal-cap-icon" aria-hidden="true">🎯</span>
					<span class="goal-cap-text" title={goal.text}>{goal.text}</span>
					<span class="goal-cap-stato" title={goalStato.nota}>{goalStato.testo}</span>
					<!-- #476: for every participant, not only the owner: reading the
					     goal is everyone's, approving it is the owner's. -->
					<button type="button" class="goal-act" title="Mostra il testo completo"
						aria-label="Mostra il testo completo dell'obiettivo"
						on:click={() => (goalAperto = true)}>↗</button>
					{#if goal.state === 'strategy-review' && goal.strategy_path}
						<!-- #476: approve knowing where the strategy is. -->
						<a class="goal-act goal-cap-path" href="#download" title={goal.strategy_path}
							on:click|preventDefault={() => goal?.strategy_path && openSignedFile(tier, name, goal.strategy_path)}>📄 Strategia</a>
					{/if}
					{#if isOwner}
						<!-- L'approvazione della strategia è il punto in cui il lavoro parte
						     davvero: finché manca, l'orchestratore ha l'ordine di NON eseguire.
						     Un sì che si può dare solo scrivendolo in chat resta lì per giorni. -->
						{#if goal.state === 'strategy-review'}
							<button type="button" class="goal-act primary" disabled={goalBusy}
								title="Dai il via libera: l'orchestratore esegue il piano"
								on:click={() => decidiObiettivo('in-progress')}>✓ Approva</button>
						{/if}
						{#if goal.state === 'claimed-done'}
							<button type="button" class="goal-act primary" disabled={goalBusy}
								on:click={() => decidiObiettivo('done')}>✓ Raggiunto</button>
							<button type="button" class="goal-act" disabled={goalBusy}
								title="Rimanda il lavoro agli agenti: l'esito non va bene"
								on:click={() => decidiObiettivo('in-progress')}>↺ Correggi</button>
						{/if}
						<button type="button" class="goal-act" disabled={goalBusy}
							title="Toglie il pin: l'esecuzione della strategia si ferma"
							on:click={togliObiettivo}>Togli</button>
					{/if}
				</div>
			{/if}
			<div class="composer" class:drag={dragOver}
				role="group"
				on:dragover={onDragOver} on:dragleave={onDragLeave} on:drop={onDrop}>
				{#if dragOver}<div class="drop-hint">Rilascia per allegare</div>{/if}
				{#if replyingTo}
					<div class="reply-bar">
						<span class="reply-to">↩ {replyingTo.author}</span>
						<span class="reply-snip"><em>{replyingTo.snippet}</em></span>
						<button type="button" class="reply-x" title="Annulla risposta" on:click={cancelReply}>×</button>
					</div>
				{/if}
				{#if commandQuery !== null && commandMatches.length}
					<ul class="mention-pop" role="listbox">
						{#each commandMatches as c, i}
							<li>
								<button type="button" class="mention-item cmd-item" class:sel={i === commandIdx}
									on:click={() => apriComando(c)}>
									<span class="cmd-name">/{c}</span>
									<span class="cmd-desc">{COMANDI[c].desc}</span>
								</button>
							</li>
						{/each}
					</ul>
				{/if}
				{#if mentionQuery !== null && mentionMatches.length}
					<ul class="mention-pop" role="listbox">
						{#each mentionMatches as p, i}
							<li>
								<button type="button" class="mention-item" class:sel={i === mentionIdx}
									on:click={() => applyMention(p)}>
									<AgentAvatar name={p} size={20} />
									<span>{p}</span>
								</button>
							</li>
						{/each}
					</ul>
				{/if}
				<input type="file" multiple bind:this={fileInput} on:change={onUpload} hidden />
				<!-- clodia-platform#714: attach and expand sit INSIDE the field, small,
				     bottom left. The field is this box (border and background), the
				     textarea and the buttons' row are stacked in it: the typed text
				     never runs under the buttons, at any height or width. -->
				<div class="input-box">
					<!-- clodia-platform#723: the person's aliases as pills, above the text;
					     a click inserts the alias text, never sends. -->
					<AliasPills target={composer} disabled={sending} onSend={() => send()} />
					<textarea bind:this={composer} bind:value={draft} rows="2"
						placeholder="Scrivi nel canale… (@nome per rivolgerti a un partecipante; ⌘/Ctrl+V per incollare immagini)"
						on:input={() => { updateMention(); updateCommand(); }}
						on:click={() => { updateMention(); updateCommand(); }}
						on:paste={onPasteFiles}
						on:keydown={onCompactComposerKeydown}></textarea>
					<div class="input-tools">
						<button type="button" class="clip" title="Allega file" aria-label="Allega file"
							on:click={() => fileInput?.click()}>📎</button>
						<button type="button" class="expand-input" title="Apri editor ampio" aria-label="Apri editor ampio"
							on:click={openExpandedComposer}>↗</button>
						<!-- 🔌 and what it connected, in the field's own button row (owner,
						     24 Nov 2026): the authorised MCPs and the imported data of the
						     room. A chip opens the same popup. -->
						<button type="button" class="connect-input" title="Connetti: MCP autorizzati e dati importati"
							aria-label="Connetti MCP e dati" on:click={() => apriComando('connect')}>🔌</button>
						{#each chips as c (c.kind + ':' + c.id)}
							<button type="button" class="conn-chip conn-{c.kind}" title={c.title}
								aria-label={`Collegato: ${c.title}`} on:click={() => apriChip(c)}>
								<span aria-hidden="true">{c.icon}</span>{c.label}</button>
						{/each}
					</div>
				</div>
				<!-- Qui c'era il bottone «■ Stop» del canale. È andato nel box di
				     ragionamento di ogni agente attivo (#403): fermare «le risposte
				     in corso» non diceva quale turno morisse, e con più agenti al
				     lavoro distruggeva quelli che nessuno aveva chiesto di fermare. -->
				<button type="button" on:click={() => send()} disabled={!draft.trim() || sending}>
					{sending ? 'Invio…' : 'Invia'}
				</button>
			</div>
		</main>

		{#if sideCollapsed}
			<aside class="side side-collapsed">
				<button class="side-toggle" type="button" on:click={toggleSide}
					title="Mostra il pannello laterale" aria-label="Mostra il pannello laterale">‹</button>
			</aside>
		{:else}
		<div
			class="side-resizer"
			class:active={resizingSide}
			role="separator"
			aria-orientation="vertical"
			aria-label="Ridimensiona pannello laterale"
			title="Trascina per ridimensionare"
			on:pointerdown={onSideResizeStart}
		></div>

			<aside class="side" style="flex: 0 0 {sideWidth}px; width: {sideWidth}px;">
				<div class="side-head">
					<button class="side-toggle" type="button" on:click={toggleSide}
						title="Nascondi il pannello laterale" aria-label="Nascondi il pannello laterale">›</button>
				</div>
				<ArtifactCanvas {tier} {name} />
				<details class="side-section topic-meta" open>
					<summary>
						<span>Meta</span>
						{#if info?.meta?.schema_version}<span class="section-status">v{info.meta.schema_version}</span>{/if}
					</summary>
					{@render corpo_meta()}
				</details>
				<TopicMetaDialog {tier} {name} open={metaDialogOpen}
					canEdit={isOwner || (!!me && participants.includes(me))}
					on:close={() => (metaDialogOpen = false)} on:changed={onMetaChanged} />
				<!-- Partecipanti: a tab on the right edge, like «Aiuto», not a
				     sidebar section (clodia-platform#724). See EdgeTabPanel below. -->
				<!-- Trigger (clodia-platform#646): one form — when (every N minutes |
				     inbox), prompt, agent. The owner edits; participants see the inbox
				     trigger (the cron read is owner-only). -->
				<details class="side-section trigger-section">
					<summary>Trigger</summary>
					{@render corpo_trigger()}
				</details>
				<!-- «Dati» (#595) is no longer a sidebar section (owner, 1 Dec 2026,
				     #780): imports live in 🔌 Connetti and the chips, a DM's tier in
				     the header, «Indicizza nel RAG» next to 📭. `/data` still opens it. -->
				<!-- «In ascolto» (clodia-platform#675/#680): the sources the room
				     listens to, one Add form; the technical lists stay in Strumenti. -->
				<details class="side-section" open>
					<summary>
						<span>In ascolto</span>
						<span class="section-count">{listenCount ?? '·'}</span>
					</summary>
					{@render corpo_listen(true, 'view')}
				</details>
				<!-- MCP/connector verbs this room enables for every participant, with
				     per-agent exceptions (clodia-platform#609, epic #604). -->
				<details class="side-section">
					<summary>
						<span>Strumenti</span>
						<span class="section-count">{toolsCount ?? '·'}</span>
					</summary>
					{@render corpo_tools(true)}
				</details>
				<!-- File: a tab on the right edge, like Partecipanti (clodia-platform#729).
				     See the EdgeTabPanels below. -->
			</aside>
		{/if}
	</div>
	{/if}
</div>

<!-- L'immagine del topic si cambia da qui, aperto dal monogramma in testata.
     `dismissable` cade durante il caricamento: chiudere a metà lascerebbe un
     salvataggio in volo senza nessuno che ne mostri l'esito. -->
<Modal open={logoDialogOpen} dismissable={!logoBusy} maxWidth={420}
	on:close={() => (logoDialogOpen = false)}>
	<h2 slot="title">Immagine del topic</h2>
	{#if topicLogoUrl}
		<img class="topic-logo-big" src={topicLogoUrl} alt="" />
	{:else}
		<p class="muted">Nessuna immagine: al suo posto resta il monogramma.</p>
	{/if}
	<p class="meta-note">
		Forma consigliata <b>1:1</b>: il segno viene ritagliato quadrato ovunque
		compaia, e un'immagine larga ci arriva tagliata ai lati.
	</p>
	<p class="meta-note">
		PNG, JPEG, GIF o WebP, fino a 512 KB. Niente SVG: può contenere
		script, e verrebbe eseguito nella pagina di chi apre il topic.
	</p>
	{#if logoErr}<p class="cred-hint" role="alert">{logoErr}</p>{/if}
	<!-- `remote-actions` è la barra di bottoni già usata nei pannelli di questa
	     pagina: stessi bordi, stesso `danger` al passaggio del mouse. -->
	<div class="remote-actions logo-actions" slot="actions">
		{#if topicLogoUrl}
			<button type="button" class="danger" on:click={togliLogo}
				disabled={logoBusy}>togli</button>
		{/if}
		<label class="link-btn" class:disabled={logoBusy}>
			{logoBusy ? 'carico…' : topicLogoUrl ? 'sostituisci' : 'scegli un file'}
			<input type="file" accept="image/png,image/jpeg,image/gif,image/webp"
				on:change={caricaLogo} disabled={logoBusy} hidden />
		</label>
	</div>
</Modal>

<!-- Icona rapida Drive (18 set 2026): un campo solo, per uno schema ricavabile
     dall'input senza dover ricordare la notazione URI. Scrive ENTRAMBE le
     direzioni (egress + ingress) — la guardia vera resta lato server. Solo
     whitelist: Drive non ha un binding da fare (a differenza di Telegram,
     dialog separato sotto). -->
<!-- Il dialog di UNA azione di connettore (clodia-platform#520).
     Uno solo: i campi li dichiara l'azione, i valori di un campo con un
     insieme li risolve il gateway. Prima ce n'erano tre — Drive, Telegram,
     Mailbox — e il quarto connettore voleva il quarto dialog. -->
<!-- clodia-platform#476: everything the one-line caption cannot hold. -->
<Modal open={goalAperto && !!goal} maxWidth={640} on:close={() => (goalAperto = false)}>
	<h2 slot="title">🎯 Obiettivo del canale</h2>
	{#if goal}
		<p class="goal-full">{goal.text}</p>
		{#if goal.text.endsWith('…') && goal.message_id}
			<!-- The gateway keeps at most 4000 characters (`_norm_goal`): the
			     original is the message the goal was pinned from. -->
			<p class="meta-note">Il testo è troncato:
				<a href={`#m-${goal.message_id}`} on:click={() => (goalAperto = false)}>vai al messaggio originale</a>.</p>
		{/if}
		{#if goalStato}
			<p class="meta-note"><b>{goalStato.testo}</b>{#if goalStato.nota} — {goalStato.nota}{/if}</p>
		{/if}
		{#if goal.strategy_path}
			<p class="meta-note">Strategia:
				<a href="#download" on:click|preventDefault={() => goal?.strategy_path && openSignedFile(tier, name, goal.strategy_path)}>{goal.strategy_path}</a></p>
		{/if}
		{#if goal.pinned_by || goal.pinned_at}
			<p class="meta-note">Fissato{#if goal.pinned_by} da {goal.pinned_by}{/if}{#if goal.pinned_at} il {new Date(goal.pinned_at).toLocaleString('it-IT')}{/if}</p>
		{/if}
	{/if}
	<div slot="actions">
		<button type="button" class="btn" on:click={() => (goalAperto = false)}>Chiudi</button>
	</div>
</Modal>

<Modal open={azioneAperta !== null} dismissable={!azioneBusy} maxWidth={420}
	on:close={chiudiAzione}>
	<h2 slot="title">{azioneStato?.label ?? azioneAperta?.nome ?? ''}</h2>
	{#if azioneStato}
		<p class="meta-note">
			Vale <b>solo in questa stanza</b> ({azioneStato.tier}): ciò che l'azione
			autorizza diventa fonte e destinazione di questo topic, non degli altri.
		</p>
		{#if azioneAperta?.gruppi}
			<!-- #638: a group chat is vetted as a whole, not member by member. -->
			<p class="meta-note"><b>⚠ {AVVISO_GRUPPO}.</b></p>
		{/if}
		{#if azioneStato.suggestions?.length}
			<!-- clodia-platform#549: chats the connector joined through this
			     topic's link. Approving is the same connect. -->
			<p class="meta-note">Il bot è stato aggiunto con il link di questo topic a:</p>
			<div class="egress-quick-row">
				{#each azioneStato.suggestions as s (JSON.stringify(s.values))}
					<button type="button" class="egress-quick-btn"
						class:egress-quick-btn-pending={Object.entries(s.values).every(([k, v]) => azioneValori[k] === v)}
						disabled={azioneBusy}
						title={s.added_by ? `aggiunto da ${s.added_by}` : ''}
						on:click={() => (azioneValori = { ...azioneValori, ...s.values })}>
						{s.label}
					</button>
				{/each}
			</div>
		{/if}
		{#each azioneStato.fields as f (f.name)}
			<label class="meta-note" for={`campo-${f.name}`}>{f.label || f.name}</label>
			{#if tipoDiCampo(f) === 'scelta'}
				<!-- Un campo con un insieme di valori è una TENDINA, mai un campo
				     libero: un valore scritto a mano finirebbe in whitelist identico
				     a uno vero, ma dietro non ci sarebbe nessuna credenziale —
				     l'autorizzazione esisterebbe, la casella no. -->
				<select id={`campo-${f.name}`} class="egress-quick-input"
					bind:value={azioneValori[f.name]} disabled={azioneBusy}>
					{#each f.options ?? [] as o (o.value)}
						<option value={o.value}>{o.label}</option>
					{/each}
				</select>
			{:else}
				<input id={`campo-${f.name}`} type="text" class="egress-quick-input"
					placeholder={f.placeholder} bind:value={azioneValori[f.name]}
					disabled={azioneBusy}
					on:keydown={(e) => e.key === 'Enter' && confermaAzione()} />
			{/if}
		{/each}
		{#if azioneStato.seal?.requires_ack}
			<!-- clodia-platform#405: il cap non è un muro, è una domanda — e la
			     domanda dev'essere quella vera, non un «sei sicuro?». Il «se
			     chiedere» lo decide il server (`seal.requires_ack`): due copie
			     della stessa policy sono due copie che un giorno diranno il
			     contrario, e quella che conta non sarà quella letta dall'owner. -->
			<label class="seal-ack">
				<input type="checkbox" bind:checked={azioneAck} disabled={azioneBusy} />
				<span>
					Questo canale è <b>{azioneStato.seal.tier}</b>, {azioneAperta?.nome} regge
					fino a <b>{azioneStato.seal.cap}</b>. Collegandolo, i messaggi di questa
					stanza passeranno di lì: prendo atto del downgrade. La scelta resta
					scritta nel topic.
				</span>
			</label>
		{:else if azioneStato.seal?.ack}
			<p class="meta-note">
				Downgrade del canale già accettato da <b>{azioneStato.seal.ack.by}</b>
				({azioneStato.seal.ack.tier} → {azioneStato.seal.ack.cap}). Si revoca
				scollegando.
			</p>
		{/if}
	{:else if azioneBusy}
		<p class="meta-note">caricamento…</p>
	{/if}
	{#if azioneErr}<p class="cred-hint" role="alert">{azioneErr}</p>{/if}
	<div class="remote-actions" slot="actions">
		<button type="button" class="link-btn" disabled={azioneBusy || azioneIncompleta}
			on:click={confermaAzione}>
			{azioneBusy ? '…' : '+ collega'}
		</button>
	</div>
</Modal>

<!-- Cartella condivisa Mac↔container (20 set 2026): a differenza del dialog
     sopra non scrive una whitelist, dichiara un BIND filesystem reale su una
     radice unica del gateway — il nome scelto qui è la sottocartella sul Mac;
     nel topic la cartella è sempre `shared/` (#571). -->
<Modal open={localFolderDialogOpen} dismissable={!localFolderBusy} maxWidth={380}
	on:close={() => (localFolderDialogOpen = false)}>
	<h2 slot="title">🗂️ Aggancia cartella condivisa</h2>
	<p class="meta-note">
		Precompilato col codename del topic — consigliato lasciarlo così: si
		riconosce a colpo d'occhio su <code>ClodiaShared/</code> di quale topic
		è quella cartella. Sul Mac diventa
		<code>ClodiaShared/{localFolderValue.trim() || '&lt;nome&gt;'}/</code>;
		nel topic compare come <code>shared/</code>, accanto a
		<code>local/</code>. Una sola per topic. Bind reale, non uno
		specchio: scrivere da un lato si vede immediatamente dall'altro.
	</p>
	<input type="text" class="egress-quick-input" placeholder="tomato-amministrazione"
		bind:value={localFolderValue} disabled={localFolderBusy}
		on:keydown={(e) => e.key === 'Enter' && confirmAddLocalFolder()} />
	{#if localFolderErr}<p class="cred-hint" role="alert">{localFolderErr}</p>{/if}
	<div class="remote-actions" slot="actions">
		<button type="button" class="link-btn" disabled={localFolderBusy || !localFolderValue.trim()}
			on:click={confirmAddLocalFolder}>
			{localFolderBusy ? '…' : '+ aggancia'}
		</button>
	</div>
</Modal>

<!-- Provenienza all'upload (#104 §3). `untrusted` è la scelta a costo basso:
     il file si legge comunque, contamina il canale, e l'uscita successiva chiede
     conferma. -->
<ProvenanceDialog open={pending.length > 0}
	title="Da dove viene {pending.length === 1 ? 'questo file' : `questi ${pending.length} file`}?"
	items={pending.map((f) => f.name)}
	why="Serve a sapere se il contenuto è di terzi. Il file si legge in ogni caso: se la fonte non è verificata il canale risulta contaminato, e la prima uscita successiva (email, messaggio, push) chiederà una conferma."
	untrusted={{ label: 'Fonte esterna o non verificata', hint: 'Ricevuto da terzi, scaricato, non so cosa contiene' }}
	trusted={{ label: 'Fonte che conosco', hint: "L'ho scritto io o viene da una fonte di cui rispondo" }}
	on:choose={(e) => resolveProvenance(e.detail)} />

<!-- Provenienza dei link di un messaggio (#785): «Fonte che conosco» mette il
     sito fra le Fonti del canale, poi il messaggio parte. -->
<ProvenanceDialog open={linkPending !== null} busy={linkBusy}
	title="Da dove {(linkPending?.siti.length ?? 0) === 1 ? 'viene questo link' : 'vengono questi link'}?"
	items={linkPending?.siti.map((f) => f.host) ?? []}
	why="Se è una fonte che conosci, il sito entra nelle Fonti del canale: gli agenti lo leggono senza chiedere conferma. Altrimenti il link resta nel messaggio come fonte esterna: leggerlo contamina il canale e la prima uscita successiva chiederà una conferma."
	untrusted={{ label: 'Fonte esterna o non verificata', hint: 'Il messaggio parte, il sito non entra nelle Fonti' }}
	trusted={{ label: 'Fonte che conosco', hint: 'Il sito entra nelle Fonti del canale, poi il messaggio parte' }}
	on:choose={(e) => resolveLinks(e.detail)} />

{#if composerExpanded}
	<div class="composer-modal-backdrop" role="button" tabindex="0"
		on:click={closeExpandedComposer}
		on:keydown={(e) => e.key === 'Escape' && closeExpandedComposer()}>
		<div class="composer-modal" role="dialog" aria-modal="true" aria-label="Editor messaggio ampio"
			tabindex="-1" on:click|stopPropagation on:keydown|stopPropagation>
			<header class="composer-modal-head">
				<h2>Messaggio</h2>
				<button type="button" class="modal-close" aria-label="Chiudi editor" on:click={closeExpandedComposer}>×</button>
			</header>
			<AliasPills target={expandedComposer} disabled={sending} onSend={() => submitFromExpanded()} />
			<textarea bind:this={expandedComposer} bind:value={draft}
				placeholder="Scrivi un messaggio lungo…"
				on:paste={onPasteFiles}
				on:keydown={onExpandedComposerKeydown}></textarea>
			<footer class="composer-modal-actions">
				<span>Enter va a capo · Ctrl/⌘+Enter invia</span>
				<button type="button" class="modal-send" on:click={submitFromExpanded} disabled={sending || !draft.trim()}>
					{sending ? 'Invio…' : 'Invia'}
				</button>
			</footer>
		</div>
	</div>
{/if}


<!-- The sidebar sections as snippets (12 Nov 2026): one source, rendered in the
     sidebar and in the /command popups. -->
{#snippet corpo_meta()}
					<label class="meta-field">
						<span>Stato</span>
						{#if isOwner}
							<select value={metaStatus} disabled={metaBusy}
								on:change={(e) => saveTopicStatus((e.currentTarget as HTMLSelectElement).value)}>
								{#each topicStatusOptions as s}
									<option value={s}>{s}</option>
								{/each}
							</select>
						{:else}
							<span class="meta-value">{metaStatus}</span>
						{/if}
					</label>
					<!-- The deadline is DERIVED from the to-do list (#658): the earliest
					     due among open items. The list, not a date picker, is the editor. -->
					<div class="meta-field">
						<span>Scadenza</span>
						<span class="meta-value">{info?.meta?.deadline ?? '—'}</span>
					</div>
					<div class="meta-field">
						<span>To-do</span>
						<span class="meta-value">{openTodos} aperte</span>
					</div>
					<button type="button" class="meta-open" on:click={() => (metaDialogOpen = true)}
						title="Metadati e lista to-do (lettura diretta, nessun agente)">Meta e to-do…</button>

					<!-- summary.md e meta.json sono usciti dalla vista file il 7 ago 2026
					     (la radice dell'albero mostra i due mount e basta). Non dovevano
					     sparire: sono il control-plane del topic e vanno letti, solo non
					     navigati come se fossero dati. Qui, in sola lettura. -->
					<details class="meta-doc">
						<summary>summary.md<span class="meta-doc-size"
							>{(info?.summary?.length ?? 0).toLocaleString('it-IT')} car.</span></summary>
						{#if info?.summary}
							<pre class="meta-doc-body">{info.summary}</pre>
						{:else}
							<p class="meta-doc-empty">Nessun summary.</p>
						{/if}
					</details>
					{#if $isAdmin}
						<details class="meta-doc">
							<summary>meta.json</summary>
							<pre class="meta-doc-body">{JSON.stringify(info?.meta ?? {}, null, 2)}</pre>
						</details>
					{/if}
{/snippet}
{#snippet corpo_participants()}
					<ul class="parts">
					{#each participants as p}
						{@const c = eligibility[p]?.context}
						{@const badges = badgeDi(ruoli.get(p))}
						<li>
							<span class="part-id">
								<AgentAvatar name={p} size={22} />
								<span class="part-col">
									<span class="part-name">{#if presenza[p]}<span
											class="presenza presenza-{presenza[p]}"
											title={titoloPresenza(p, presenza[p])}></span>{/if}{p}{#if multiSpawn[p]} <MultiSpawnBadge name={p} maxSpawns={multiSpawn[p].max} />{/if}{#if p === info?.meta?.owner} <em>(owner)</em>{/if}</span>
									{#if eligibility[p]?.provider}
										<!-- Provider EFFETTIVO in QUESTA stanza (clodia-platform#310, A14) e
										     modello ABBINATO a quello stack (#315): dipendono dal tier del topic
										     e possono differire da un topic all'altro. Un chip solo perché sono
										     una coppia, non due scelte indipendenti. -->
										{@const ch = chipDi(p)}
										<span class="part-provider" title={ch.titolo}>{ch.testo}</span>
									{/if}
									{#if c}
										<span class="ctx-bar" title={`Contesto ${Math.round(c.pct * 100)}% — ${c.used.toLocaleString()}/${c.window.toLocaleString()} token`}>
											<span class="ctx-fill" style="width:{Math.min(100, c.pct * 100)}%; background:{ctxColor(c.pct)}"></span>
										</span>
									{/if}
								</span>
								{#if eligibility[p]?.available === false}
									<!-- Lo stato TRANSITORIO, che prima faceva sparire la riga: il
									     partecipante c'è, in questo momento non può prendere un turno
									     (provider scollegato o in pausa). Dirlo è il punto di #190 —
									     un membro che tace per un provider giù e un membro che tace
									     e basta erano indistinguibili. -->
									<span class="part-unavailable" title="Non disponibile ora: il provider di questa stanza è scollegato o in pausa. Resta partecipante.">⏸</span>
								{/if}
								{#if eligibility[p]?.warn}
									<span class="part-warn" title="Provider sotto il tier del topic: attiva un provider con SEAL ≥ tier">⚠️</span>
								{/if}
							</span>
							{#if instancesOf(p).length}
								<ul class="spawn-rows">
									{#each instancesOf(p) as inst}
										<li class="spawn-row" title={inst.state === 'working' ? 'turno in corso' : 'in attesa'}>
											<span class="spawn-dot" class:working={inst.state === 'working'}></span>
											<span class="spawn-ord">#{inst.ordinal}</span>
											<span class="spawn-state">{inst.state === 'working' ? 'al lavoro' : 'in attesa'}</span>
										</li>
									{/each}
								</ul>
							{/if}
							{#if badges.length}
								<!-- Display role (#497): from the server rows, never from a
								     list of names in this page. Contributors get none. -->
								<span class="role-badges">{#each badges as b}<span class="role-badge role-{b.tipo}" title={b.titolo}>{b.testo}</span>{/each}</span>
							{/if}
							{#if p === info?.meta?.owner}
								<span class="role-fixed" title="La proprietà dello scope, non un grado di accesso">owner</span>
							{:else}
								<!-- Display roles (#497) are the badges above; `contributor`
								     stays unlabelled, as decided on 12 Nov 2026.
								     Nessuna etichetta di ruolo (owner, 12 Nov 2026): ogni
								     partecipante è uguale agli altri, l'unica distinzione è
								     l'owner. Prima c'era `contributor` accanto a tutti, che
								     non distingueva niente; la select che lo cambiava era già
								     stata tolta (clodia-platform#292). -->
								{#if puoOrchestrare(p)}
									{#if isOwner || $isAdmin}
										<label class="orch-check" class:on={p === orchestratore}
											title={p === orchestratore
												? 'Orchestra questa stanza: parla con te e assegna i compiti'
												: `Affida l'orchestrazione della stanza a ${p}`}>
											<input type="radio" name="orchestratore" checked={p === orchestratore}
												disabled={orchBusy} on:change={() => scegliOrchestratore(p)} />
											orchestratore
										</label>
									{:else if p === orchestratore && !ruoli.has(p)}
										<!-- Older backend without `display_roles`: the manager badge
										     above is missing, so the orchestrator is still named. -->
										<span class="orch-check on" title="Orchestra questa stanza">orchestratore</span>
									{/if}
								{/if}
								{#if isOwner}
									<button class="x" type="button" on:click={() => removeParticipant(p)} aria-label="Rimuovi">×</button>
								{/if}
							{/if}
						</li>
					{/each}
				</ul>
				<SpawnTree {tier} {name} />
				{#if isOwner}
					<div class="addp">
						<div class="addp-field">
							<input type="text" bind:value={newParticipant} placeholder="cerca agente/utente…"
								autocomplete="off"
								on:keydown={(e) => {
									if (e.key === 'Enter' && inviteMatches.length) { e.preventDefault(); addParticipant(inviteMatches[0]); }
								}} />
							{#if inviteMatches.length}
								<ul class="invite-pop" role="listbox">
									{#each inviteMatches as a}
										<li>
											<button type="button" class="invite-item" on:click={() => addParticipant(a)}>
												<AgentAvatar name={a} size={18} /> <span>{a}</span>
											</button>
										</li>
									{/each}
								</ul>
							{/if}
						</div>
						</div>
					{/if}
{/snippet}
{#snippet corpo_trigger()}
					{#key `${tier}/${name}`}
						<TopicTriggersPanel {tier} {name} agents={triggerAgents} canEdit={isOwner} />
					{/key}
{/snippet}
{#snippet corpo_data()}
					{#key `${tier}/${name}`}
						<TopicDataPanel {tier} {name}
							imports={info?.meta?.data ?? []} topicIndex={info?.meta?.index}
							agents={triggerAgents}
							canEdit={isOwner || $isAdmin} on:changed={refreshInfo}
							isDm={info?.meta?.kind === 'dm'} on:retier={() => (retierOpen = true)} />
					{/key}
{/snippet}
{#snippet corpo_listen(principale: boolean, modo: 'view' | 'add' | 'remove')}
	{#key `${tier}/${name}`}
		{#if principale}
			<ListenPanel {tier} {name} bind:this={listenPanel} canEdit={isOwner || $isAdmin}
				azioni={azioniTopic} {azioneBusy} mode={modo} on:count={(e) => (listenCount = e.detail)}
				on:sources={(e) => onListenSources(e.detail)}
				on:azione={(e) => onAzioneClick(e.detail)} />
		{:else}
			<ListenPanel {tier} {name} canEdit={isOwner || $isAdmin} mode={modo}
				azioni={azioniTopic} {azioneBusy} on:azione={(e) => onAzioneClick(e.detail)}
				on:sources={(e) => onListenSources(e.detail)} />
		{/if}
	{/key}
{/snippet}
{#snippet corpo_tools(principale: boolean)}
					{#key `${tier}/${name}`}
						{#if principale}
							<TopicToolsPanel {tier} {name} bind:this={toolsPanel}
							canEdit={isOwner || $isAdmin} on:count={(e) => (toolsCount = e.detail)}
							on:fonti={(e) => (fontiStanza = e.detail)}
							examples={{ ingress: esempiPerDirezione(registry, 'ingress'), egress: esempiPerDirezione(registry, 'egress') }}
							azioni={azioniTopic} {statiCanale} {azioneBusy}
							on:azione={(e) => onAzioneClick(e.detail)} />
						{:else}
							<TopicToolsPanel {tier} {name}
							canEdit={isOwner || $isAdmin} on:count={(e) => (toolsCount = e.detail)}
							on:fonti={(e) => (fontiStanza = e.detail)}
							examples={{ ingress: esempiPerDirezione(registry, 'ingress'), egress: esempiPerDirezione(registry, 'egress') }}
							azioni={azioniTopic} {statiCanale} {azioneBusy}
							on:azione={(e) => onAzioneClick(e.detail)} />
						{/if}
						<!-- The room's explicit rules, those the gates wrote included
						     (#693): seen and taken back where the tools are. -->
						<details class="room-rules">
							<summary>Regole della stanza</summary>
							<RulesPanel {tier} {name} canEdit={isOwner || $isAdmin} />
						</details>
					{/key}
{/snippet}
{#snippet corpo_file()}
					{#if isOwner}
						<!-- The Mac-shared folder (#571): part of the topic's files, not
						     a connector — moved here from the connectors row (26 Oct 2026).
						     One per topic: the topic sees it as `shared/`. -->
						<div class="shared-folder">
							{#each info?.meta.local_folders ?? [] as f (f.name)}
								<span class="muted"><code>shared/</code> ↔ Mac <code>ClodiaShared/{f.name}/</code></span>
								<button type="button" class="egress-remove" disabled={localFolderBusy}
									title="Sgancia (il contenuto reale resta sul Mac)"
									on:click={() => confirmRemoveLocalFolder(f.name)}>✕</button>
							{:else}
								<button type="button" class="egress-quick-btn" title="Aggancia una cartella condivisa Mac↔container"
									on:click={openLocalFolderDialog}>🗂️ Cartella Mac</button>
							{/each}
						</div>
					{/if}
					<nav class="crumbs" aria-label="Percorso file">
					<button type="button" class="crumb" on:click={() => gotoCrumb(-1)}>/</button>
					{#each crumbs as seg, i}
						<span class="crumb-sep">/</span>
						<button type="button" class="crumb" on:click={() => gotoCrumb(i)}>{seg}</button>
					{/each}
					{#if filesLoading}<span class="files-spinner" aria-label="Caricamento…" title="Caricamento…"></span>{/if}
				</nav>
			{#if filesError}
					<!-- Lo storage del topic è remoto e non risponde: dirlo, invece di
					     mostrare una cartella vuota che sembra un topic senza file. -->
					<p class="files-error" role="status">⚠ {filesError}</p>
				{/if}
				<ul class="files" class:loading={filesLoading} aria-busy={filesLoading}>
					{#each files as f}
						<li>
							{#if f.kind === 'dir'}
								<button type="button" class="dir" on:click={() => openDir(f)} disabled={filesLoading}>📂 {f.name}</button>
							{:else}
								<a href="#download"
									title={f.name}
									on:click|preventDefault={() => openSignedFile(tier, name, f.path)}>{f.name}</a>
								{#if f.provenance === 'untrusted' || f.provenance === 'unknown'}
									<!-- Etichetta visibile solo quando NON è verificata: marcare anche
									     i file fidati farebbe rumore su ogni riga e nessuno la
									     guarderebbe più. `unknown` = caricato prima della §3. -->
									<span class="prov-tag" class:unknown={f.provenance === 'unknown'}
										title={f.provenance === 'unknown'
											? 'Provenienza non registrata: file caricato prima che la classificazione esistesse'
											: 'Dichiarato come fonte esterna o non verificata'}>{f.provenance === 'unknown' ? '?' : '⚠'}</span>
								{/if}
								{#if /\.(html?|md|markdown|mdown|mkd)$/i.test(f.name)}
									<button type="button" class="artifact-open" title="Apri anteprima renderizzata (finestra separata)"
										on:click={() => openArtifact(f.path)}>🔎</button>
								{/if}
							{/if}
						</li>
					{:else}
						<li class="muted">{filesLoading ? 'caricamento…' : 'cartella vuota'}</li>
					{/each}
					</ul>
					<p class="files-hint">Carica i file dall'input della chat: 📎, trascinamento o incolla (⌘/Ctrl+V) di immagini.</p>
{/snippet}

<!-- /meta, /participants, /trigger, /data, /tools, /file (owner, 12 Nov 2026):
     each command opens its sidebar component in a popup. -->
<Modal open={chipAperto !== null} maxWidth={640} on:close={() => { chipAperto = null; void loadConnectedMcp(); }}>
	<h2 slot="title">{chipAperto ? CHIP_TITLE[chipAperto.popup]?.(chipAperto) ?? chipAperto.label : ''}</h2>
	<div class="composer-modal-body">
		{#if chipAperto}
			{#key `${tier}/${name}/${chipAperto.id}`}
				<ChipPopup {tier} {name} chip={chipAperto} box={roomBox} canEdit={isOwner || $isAdmin}
					on:changed={() => void loadConnectedMcp()} />
			{/key}
		{/if}
	</div>
</Modal>

<Modal open={comandoAperto !== null} maxWidth={720} on:close={chiudiComando}>
	<h2 slot="title">{comandoAperto ? COMANDI[comandoAperto].titolo : ''}</h2>
	<div class="cmd-body">
		{#if comandoAperto === 'meta'}{@render corpo_meta()}
		{:else if comandoAperto === 'participants'}{@render corpo_participants()}
		{:else if comandoAperto === 'trigger'}{@render corpo_trigger()}
		{:else if comandoAperto === 'data'}{@render corpo_data()}
		{:else if comandoAperto === 'listen'}{@render corpo_listen(false, 'add')}
		{:else if comandoAperto === 'unlisten'}{@render corpo_listen(false, 'remove')}
		{:else if comandoAperto === 'tools'}{@render corpo_tools(false)}
		{:else if comandoAperto === 'connect'}
			{#key `${tier}/${name}`}
				<ConnectPopup {tier} {name} imports={info?.meta?.data ?? []}
					indexCollection={info?.meta?.index?.collection ?? ''}
					canEdit={isOwner || $isAdmin} on:changed={() => { void refreshInfo(); void loadConnectedMcp(); }} />
			{/key}
		{:else if comandoAperto === 'mail'}
			{#key `${tier}/${name}`}
				<MailListsPopup {tier} {name}
					mailboxes={chips.filter((c) => c.kind === 'mail').map((c) => ({ id: c.id, label: c.label, send: !!roomBox?.mcp?.[c.id]?.send }))}
					canEdit={isOwner || $isAdmin} on:changed={() => void loadConnectedMcp()} />
			{/key}
		{:else if comandoAperto === 'file'}{@render corpo_file()}
		{/if}
	</div>
</Modal>

<style>
	.channel { display: flex; flex-direction: column; height: 100%; min-height: 0; }
	.head { flex: none; }
	.back { font-size: 12px; color: var(--fg-muted); text-decoration: none; }
	.title-row { display: flex; align-items: baseline; gap: 10px; }
	h1 { margin: 4px 0 0; font-size: 22px; }
	.tier { font-size: 11px; color: var(--fg-muted); border: 1px solid var(--border); border-radius: 999px; padding: 1px 8px; }
	.reset-context { margin-left: auto; background: transparent; border: 1px solid var(--border); color: var(--fg-muted); border-radius: 7px; padding: 5px 10px; font: inherit; font-size: 12px; cursor: pointer; }
	.reset-context:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); background: rgba(255,107,61,.08); }
	.reset-context:disabled { opacity: .5; cursor: default; }
	.tldr { margin: 4px 0 0; color: var(--fg-muted); font-size: 12.5px; }
	.tldr-btn { display: inline-flex; align-items: baseline; gap: 6px; max-width: 100%;
		background: none; border: none; padding: 0; text-align: left; cursor: pointer;
		font: inherit; color: var(--fg-muted); }
	.tldr-btn:hover { color: var(--accent); }
	.tldr-count { font-size: 11px; opacity: .8; white-space: nowrap; }
	.recap-timeline { list-style: none; margin: 8px 0 0; padding: 8px 0 4px 12px;
		border-left: 2px solid var(--border); display: flex; flex-direction: column; gap: 8px; }
	.recap-timeline li { display: flex; flex-direction: column; gap: 1px; font-size: 12px; }
	.recap-timeline li.current .recap-text { color: var(--fg); font-weight: 600; }
	.recap-timeline time { font-size: 10.5px; text-transform: uppercase; letter-spacing: .03em; color: var(--fg-muted); }
	.recap-timeline .recap-text { color: var(--fg-muted); }
	.err { color: var(--danger); font-size: 12px; margin: 8px 0; }
	.zip-all {
		font-size: 11px; padding: 1px 8px; margin-left: 8px;
		border: 1px solid var(--border); border-radius: 5px;
		background: transparent; color: var(--fg-muted); cursor: pointer;
	}
	.zip-all:disabled { opacity: 0.6; cursor: default; }
	.tier-btn { cursor: pointer; font: inherit; }
	.tier-warn-overlay { position: fixed; inset: 0; z-index: 60; display: flex; align-items: center; justify-content: center; background: rgba(0,0,0,.45); padding: 16px; }
	.tier-warn { background: var(--card-bg); border: 1px solid var(--border); border-left: 4px solid var(--warn, #e0a800); border-radius: 12px; max-width: 460px; width: 100%; padding: 18px 20px; box-shadow: 0 12px 40px rgba(0,0,0,.35); }
	.tw-head { display: flex; align-items: center; gap: 8px; font-size: 15px; margin-bottom: 8px; }
	.tw-icon { font-size: 18px; }
	.tw-msg { font-size: 13px; color: var(--fg); margin: 0 0 10px; line-height: 1.45; }
	.tw-sugg { margin: 0 0 10px; padding-left: 18px; font-size: 13px; color: var(--fg-muted); line-height: 1.5; }
	.tw-meta { font-size: 12px; color: var(--fg-muted); margin-bottom: 14px; }
	.tw-meta code { background: rgba(127,127,127,.15); padding: 1px 5px; border-radius: 4px; }
	.tw-actions { display: flex; gap: 8px; justify-content: flex-end; }
	.tw-btn { font-size: 13px; padding: 7px 14px; border-radius: 8px; border: 1px solid var(--accent); background: var(--accent); color: #fff; cursor: pointer; text-decoration: none; }
	.tw-btn.ghost { background: transparent; color: var(--fg-muted); border-color: var(--border); }
	.tw-btn:hover { filter: brightness(1.08); }
	.initial-loading { flex: 1 1 auto; min-height: 280px; display: flex; align-items: center; justify-content: center; gap: 14px; color: var(--fg-muted); border: 1px solid var(--border); border-radius: 12px; background: var(--card-bg); margin-top: 12px; }
	.initial-loading strong { display: block; color: var(--fg); font-size: 14px; margin-bottom: 3px; }
	.initial-loading div span { display: block; font-size: 12px; }
	.initial-spinner { width: 28px; height: 28px; border: 3px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin .75s linear infinite; flex: none; }
	@keyframes spin { to { transform: rotate(360deg); } }
	.body { display: flex; gap: 16px; flex: 1 1 auto; min-height: 0; margin-top: 12px; }
	.stream-wrap { position: relative; flex: 1 1 auto; display: flex; flex-direction: column; min-width: 0; }
	.timeline { position: relative; flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column; }
	.gate-pinned { flex: 0 0 auto; max-height: 40vh; overflow-y: auto; padding: 0 4px 6px;
		border-bottom: 1px solid var(--border); background: var(--bg); }
	.stream { flex: 1 1 auto; min-width: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; padding: 4px; }
	.new-messages {
		position: absolute;
		left: 50%;
		bottom: 10px;
		z-index: 24;
		transform: translateX(-50%);
		border: 1px solid color-mix(in srgb, var(--accent) 55%, var(--border));
		border-radius: 999px;
		padding: 7px 14px;
		background: var(--card-bg);
		color: var(--fg);
		font: inherit;
		font-size: 12px;
		font-weight: 700;
		box-shadow: 0 6px 22px rgba(0,0,0,.35);
		cursor: pointer;
	}
	.new-messages:hover { border-color: var(--accent); color: var(--accent); }
	.msg { background: var(--card-bg); border: 1px solid var(--border); border-radius: 10px; padding: 8px 12px; max-width: 80%; }
	/* Allineamento per AUTORE: i miei a destra, la controparte a sinistra
	   (vale per DM e canali di gruppo). Il bordo accent resta segnale per gli AI. */
	.msg.mine { align-self: flex-end; }
	.fonte-btn { font: inherit; font-size: 11px; padding: 1px 8px; margin: 4px 4px 0 0; cursor: pointer;
		border: 1px dashed var(--accent); border-radius: 999px; background: transparent; color: var(--accent); }
	.fonte-btn:hover:not(:disabled) { border-style: solid; }
	.fonte-btn:disabled { opacity: .5; cursor: default; }
	.orch-check { display: inline-flex; align-items: center; gap: 3px; font-size: 10px;
		color: var(--fg-muted); cursor: pointer; white-space: nowrap; }
	.orch-check input { margin: 0; }
	.orch-check.on { color: var(--accent); font-weight: 600; }
	.msg:not(.mine) { align-self: flex-start; }
	.msg.ai { border-color: color-mix(in srgb, var(--accent) 40%, var(--border)); }
	.msg.system {
		align-self: center;
		max-width: 92%;
		background: color-mix(in srgb, var(--accent) 7%, var(--card-bg));
		border-style: dashed;
		color: var(--muted);
	}
	/* --- Saldature fra i blocchi di uno stesso turno (clodia-platform#243) ---
	   Il backend pubblica un turno come N messaggi, uno per blocco. Renderli come
	   N bolle separate è ciò che a schermo sembra una risposta che collassa e
	   ricomincia. Qui i bordi fra blocchi consecutivi si aprono e il gap del
	   flex si annulla: resta UNA bolla che cresce. Il DOM non cambia — ogni
	   blocco conserva id, ancora, copia, allegati e pill. */
	.msg { position: relative; }
	.msg.cont-next {
		border-bottom: 0;
		border-bottom-left-radius: 0;
		border-bottom-right-radius: 0;
		padding-bottom: 2px;
	}
	.msg.cont-prev {
		margin-top: -10px; /* annulla il `gap: 10px` di .stream, senza toccarlo */
		border-top: 0;
		border-top-left-radius: 0;
		border-top-right-radius: 0;
		padding-top: 0;
	}
	/* L'intestazione di una continuazione esce dal flusso: se restasse dentro,
	   ripeterebbe nome e ora in mezzo al discorso — cioè lo spezzerebbe di
	   nuovo, con il CSS invece che con i bordi. Le azioni del blocco (copia,
	   rispondi) NON si perdono: compaiono passando sopra, dove già compaiono
	   quelle degli altri messaggi. */
	.msg-head.head-cont {
		position: absolute;
		top: 2px;
		right: 8px;
		gap: 4px;
		opacity: 0;
		transition: opacity .12s ease;
		background: var(--card-bg);
		border-radius: 6px;
		padding: 0 2px;
		z-index: 1;
	}
	.msg:hover .msg-head.head-cont { opacity: 1; }
	/* Eccezione: l'intestazione della coda in streaming porta il badge «sta
	   rispondendo», che è l'unico segnale che del testo sta ancora arrivando.
	   Nasconderlo fino all'hover renderebbe una risposta in corso
	   indistinguibile da una finita. */
	.msg-head.head-cont.head-live { opacity: 1; }
	.msg-head.head-cont .ts { font-size: 10px; }
	.system-icon { font-size: 0.9rem; }
	.msg-head { display: flex; gap: 7px; align-items: center; }
	.author { font-weight: 700; font-size: 12.5px; }
	.author-provider {
		font-size: 10px;
		text-transform: uppercase;
		letter-spacing: 0.04em;
		color: var(--fg-muted);
		opacity: 0.75;
	}
	.reply-btn, .copy-btn { background: transparent; border: none; color: var(--fg-muted); cursor: pointer; font-size: 13px; line-height: 1; padding: 2px 4px; border-radius: 5px; opacity: 0; transition: opacity .12s ease, background .12s ease; }
	.copy-btn { margin-left: auto; }
	.msg:hover .reply-btn, .msg:hover .copy-btn, .copy-btn.copied { opacity: 1; }
	.reply-btn:hover, .copy-btn:hover { background: rgba(255,107,61,.12); color: var(--accent); }
	/* 💭 ragionamento del turno concluso (clodia-platform#484). Come ↩ e 📋
	   compare all'hover, ma se il riquadro è APERTO resta visibile: un bottone
	   che sparisce mentre il suo pannello è aperto non si sa più come chiudere. */
	.think-btn { background: transparent; border: none; color: var(--fg-muted); cursor: pointer; font-size: 13px; line-height: 1; padding: 2px 4px; border-radius: 5px; opacity: 0; transition: opacity .12s ease, background .12s ease; }
	.msg:hover .think-btn, .think-btn.on { opacity: 1; }
	.think-btn:hover { background: rgba(255,107,61,.12); }
	/* Il testo del ragionamento è `pre`: va a capo dove l'agente lo ha mandato a
	   capo, come nel box live, e con `white-space: pre-wrap` non sfonda la bolla. */
	.think-stored { margin: 6px 0 2px; padding: 8px 10px; border-left: 2px solid color-mix(in srgb, var(--accent) 45%, var(--border)); background: color-mix(in srgb, var(--fg-muted) 7%, transparent); border-radius: 0 6px 6px 0; font-size: 12px; color: var(--fg-muted); }
	.think-stored pre { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; font-family: inherit; line-height: 1.5; }
	.think-wait, .think-cap, .think-err { display: block; font-style: italic; opacity: .85; margin-bottom: 4px; }
	.think-err { color: var(--danger, #c0392b); opacity: 1; }
	.think-retry { background: transparent; border: 1px solid var(--border); color: var(--fg); border-radius: 5px; font-size: 12px; padding: 2px 8px; cursor: pointer; }
	.think-retry:hover { background: rgba(255,107,61,.12); color: var(--accent); }
	/* 🎯 fissa come obiettivo: compare all'hover come ↩ e 📋, ma se il messaggio
	   È l'obiettivo resta SEMPRE visibile — riconoscere la bolla che regge il
	   lavoro del canale non deve dipendere dal passarci sopra col mouse. */
	.goal-btn { background: transparent; border: none; color: var(--fg-muted); cursor: pointer; font-size: 13px; line-height: 1; padding: 2px 4px; border-radius: 5px; opacity: 0; transition: opacity .12s ease, background .12s ease; }
	.msg:hover .goal-btn, .goal-btn.on { opacity: 1; }
	.goal-btn:hover { background: rgba(255,107,61,.12); }
	.goal-btn.on { filter: none; }
	.goal-btn:disabled { cursor: default; opacity: .5; }
	/* Didascalia dell'obiettivo: una riga sola, sotto la chat (#468). La
	   larghezza la detta il testo, che si tronca — i bottoni non devono mai
	   finire a capo, altrimenti la didascalia diventa la fascia di prima. */
	.goal-cap { display: flex; align-items: center; gap: 8px; margin: 4px 8px; padding: 4px 10px; border: 1px solid color-mix(in srgb, var(--accent) 40%, var(--border)); border-radius: 999px; background: color-mix(in srgb, var(--accent) 7%, var(--card-bg)); font-size: 12px; }
	/* Aspetta l'owner: si distingue, perché è l'unico stato in cui il lavoro è
	   fermo per una decisione che deve prendere chi guarda. */
	.goal-cap.attesa { border-color: color-mix(in srgb, #f59e0b 65%, var(--border)); background: color-mix(in srgb, #f59e0b 10%, var(--card-bg)); }
	.goal-cap-icon { font-size: 13px; line-height: 1; }
	.goal-cap-text { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--fg); }
	.goal-cap-stato { color: var(--fg-muted); white-space: nowrap; }
	.goal-act { font: inherit; font-size: 11px; padding: 2px 9px; border: 1px solid var(--border); border-radius: 999px; background: transparent; color: var(--fg); cursor: pointer; white-space: nowrap; }
	.goal-act:hover { border-color: var(--accent); color: var(--accent); }
	.goal-act.primary { border-color: color-mix(in srgb, #22c55e 60%, var(--border)); color: #22c55e; }
	.goal-act:disabled { opacity: .5; cursor: default; }
	.goal-cap-path { text-decoration: none; }
	.goal-full { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 13px; line-height: 1.5; margin: 0 0 10px; max-height: 55vh; overflow-y: auto; }

	/* "sta scrivendo…" */
	.typing { display: flex; align-items: center; gap: 8px; padding: 4px 8px; font-size: 12px; color: var(--fg-muted); font-style: italic; }
	.typing-dots { display: inline-flex; gap: 3px; }
	.typing-dots span { width: 5px; height: 5px; border-radius: 50%; background: var(--accent); opacity: .4; animation: td 1s infinite; }
	.typing-dots span:nth-child(2) { animation-delay: .2s; }
	.typing-dots span:nth-child(3) { animation-delay: .4s; }
	@keyframes td { 0%,60%,100% { opacity: .25; transform: translateY(0); } 30% { opacity: 1; transform: translateY(-2px); } }

	/* La risposta live usa la stessa bubble AI della timeline e cresce naturalmente. */
	.live-message { flex: none; }
	.live-badge { display: inline-flex; align-items: center; gap: 5px; color: var(--fg-muted); font-size: 10px; font-weight: 600; }
	.streaming-dot { width: 6px; height: 6px; flex: none; border-radius: 50%; background: var(--accent); animation: stream-pulse 1.2s ease-in-out infinite; }
	@keyframes stream-pulse { 0%, 100% { opacity: .35; } 50% { opacity: 1; } }

	.ts { font-size: 10.5px; color: var(--fg-muted); }
	.text { font-size: 13.5px; margin-top: 2px; }
	/* markdown renderizzato nei messaggi */
	.text.md :global(p) { margin: 0 0 0.5em; }
	.text.md :global(p:last-child) { margin-bottom: 0; }
	.text.md :global(ul), .text.md :global(ol) { margin: 0.3em 0; padding-left: 1.3em; }
	.text.md :global(li) { margin: 0.15em 0; }
	.text.md :global(code) { background: rgba(255,255,255,0.08); padding: 0 4px; border-radius: 3px; font-size: 0.9em; }
	.text.md :global(pre) { background: rgba(0,0,0,0.3); padding: 8px 10px; border-radius: 6px; overflow-x: auto; margin: 0.4em 0; }
	.text.md :global(pre code) { background: none; padding: 0; }
	/* `overflow-wrap: anywhere` perché ora i link nascono anche dagli URL scritti
	   nudi (clodia-platform#452), e un indirizzo lungo è un token unico che senza
	   questo allarga la bolla oltre la colonna invece di andare a capo. */
	.text.md :global(a) { color: #6fb6ff; text-decoration: underline; overflow-wrap: anywhere; }
	.text.md :global(strong) { color: var(--fg); font-weight: 700; }
	.text.md :global(h1), .text.md :global(h2), .text.md :global(h3) { font-size: 1.05em; margin: 0.3em 0; }
	.text.md :global(blockquote) { border-left: 3px solid var(--border); margin: 0.4em 0; padding-left: 8px; color: var(--fg-muted); }
	.text.md :global(table) { border-collapse: collapse; margin: 0.4em 0; }
	.text.md :global(td), .text.md :global(th) { border: 1px solid var(--border); padding: 2px 7px; font-size: 0.95em; }
	.quote { margin: 4px 0 2px; padding: 3px 0 3px 8px; border-left: 3px solid color-mix(in srgb, var(--accent) 50%, var(--border)); color: var(--fg-muted); font-style: italic; font-size: 12px; white-space: pre-wrap; }
	.reply-bar { position: absolute; bottom: calc(100% + 4px); left: 0; right: 0; z-index: 22; display: flex; align-items: center; gap: 8px; padding: 6px 10px; background: var(--card-bg); border: 1px solid var(--border); border-left: 3px solid var(--accent); border-radius: 8px; font-size: 12px; }
	.reply-to { font-weight: 700; color: var(--accent); flex-shrink: 0; }
	.reply-snip { color: var(--fg-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1 1 auto; min-width: 0; }
	.reply-x { background: transparent; border: none; color: var(--fg-muted); font-size: 16px; cursor: pointer; flex-shrink: 0; line-height: 1; }
	.reply-x:hover { color: var(--accent); }
	.pills { margin-top: 8px; display: flex; flex-wrap: wrap; gap: 6px; }
	.pill { background: transparent; border: 1px solid color-mix(in srgb, var(--accent) 45%, var(--border)); color: var(--fg); font: inherit; font-size: 12px; padding: 4px 11px; border-radius: 999px; cursor: pointer; transition: background .12s ease, border-color .12s ease; }
	.pill:hover:not(:disabled) { background: rgba(255,107,61,.1); border-color: var(--accent); }
	.pill.on { background: var(--accent); border-color: var(--accent); color: var(--accent-fg); font-weight: 700; }
	.pill-confirm { border-style: dashed; font-weight: 700; }
	.pill:disabled { opacity: .5; cursor: not-allowed; }
	.route-pills { padding-top: 6px; border-top: 1px dashed var(--border); }
	.route-done { font-size: 12px; color: var(--fg-muted); }

	/* widget invito squadra (marker <!-- invite=... -->) */
	.invite-team { margin-top: 8px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 10px; border: 1px dashed color-mix(in srgb, var(--accent) 45%, var(--border)); border-radius: 10px; background: rgba(127,127,127,.05); }
	.invite-agents { display: flex; flex-wrap: wrap; gap: 6px; }
	.invite-chip { background: transparent; border: 1px solid var(--border); color: var(--fg); font: inherit; font-size: 12px; padding: 3px 9px; border-radius: 999px; cursor: pointer; }
	.invite-chip.off { opacity: .45; text-decoration: line-through; }
	.invite-chip.in { border-color: var(--accent); color: var(--accent); cursor: default; opacity: .8; }
	.invite-go { margin-left: auto; background: var(--accent); border: 1px solid var(--accent); color: var(--accent-fg); font: inherit; font-size: 12px; font-weight: 700; padding: 5px 12px; border-radius: 999px; cursor: pointer; }
	.invite-go:disabled { opacity: .5; cursor: not-allowed; }
	.invite-note { margin-left: auto; font-size: 11px; color: var(--fg-muted); font-style: italic; }

	/* popup conferma proposta di job (marker <!-- job-proposal=id -->) */
	.jobprop { margin-top: 8px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 10px; border: 1px dashed color-mix(in srgb, var(--accent) 45%, var(--border)); border-radius: 10px; background: rgba(127,127,127,.05); font-size: 12px; }
	.jobprop-q { flex: 1; }
	.jobprop-done { color: var(--fg-muted); font-style: italic; }
	.jobprop-ok { background: var(--accent); border: 1px solid var(--accent); color: var(--accent-fg); font: inherit; font-size: 12px; font-weight: 700; padding: 5px 12px; border-radius: 999px; cursor: pointer; }
	.jobprop-ok:disabled { opacity: .5; cursor: not-allowed; }
	.jobprop-no { background: transparent; border: 1px solid var(--border); color: var(--fg); font: inherit; font-size: 12px; padding: 5px 12px; border-radius: 999px; cursor: pointer; }
	.atts { margin-top: 6px; display: flex; flex-wrap: wrap; gap: 6px; }
	.att, .files a { font-size: 12px; color: var(--accent); text-decoration: none; }
	.empty { color: var(--fg-muted); font-size: 13px; text-align: center; margin-top: 24px; }
	.composer { position: relative; flex: none; display: flex; align-items: flex-end; gap: 8px; padding-top: 8px; border-radius: 8px; }
	.composer.drag { outline: 2px dashed var(--accent); outline-offset: 3px; }
	.drop-hint { position: absolute; inset: 8px 0 0; z-index: 25; display: flex; align-items: center; justify-content: center; background: color-mix(in srgb, var(--accent) 12%, var(--card-bg)); border-radius: 8px; font-size: 13px; font-weight: 700; color: var(--accent); pointer-events: none; }
	.composer textarea { flex: 1 1 auto; min-width: 0; background: rgba(0,0,0,0.25); border: 1px solid var(--border); color: var(--fg); font: inherit; font-size: 13px; padding: 8px 10px; border-radius: 8px; resize: none; }
	.composer button { background: var(--accent); border: 1px solid var(--accent); color: var(--accent-fg); font-weight: 700; padding: 0 16px; border-radius: 8px; cursor: pointer; }
	.composer button:disabled { opacity: .5; cursor: not-allowed; }
	/* #714: the field is `.input-box`; the textarea inside has no frame of its own. */
	.input-box { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; background: rgba(0,0,0,0.25); border: 1px solid var(--border); border-radius: 8px; }
	.input-box:focus-within { border-color: var(--accent); }
	.composer .input-box textarea { background: transparent; border: none; border-radius: 8px 8px 0 0; padding: 8px 10px 2px; outline: none; }
	.input-tools { display: flex; align-items: center; gap: 2px; padding: 0 6px 4px; }
	.input-tools .clip, .input-tools .expand-input { background: transparent !important; border: 1px solid transparent !important; color: var(--fg-muted) !important; font-weight: 400; font-size: 12px; line-height: 1; height: 22px; min-width: 22px; padding: 0 4px !important; border-radius: 5px; }
	.input-tools .clip:hover, .input-tools .expand-input:hover { border-color: var(--accent) !important; color: var(--accent) !important; background: rgba(255,107,61,.08) !important; }
	.input-tools .clip:focus-visible, .input-tools .expand-input:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
	/* 🔌 and its chips sit in the same row (owner, 24 Nov 2026); the row wraps. */
	.input-tools { flex-wrap: wrap; }
	.input-tools .connect-input { background: transparent !important; border: 1px solid transparent !important; color: var(--fg-muted) !important; font-weight: 400; font-size: 12px; line-height: 1; height: 22px; min-width: 22px; padding: 0 4px !important; border-radius: 5px; }
	.input-tools .connect-input:hover { border-color: var(--accent) !important; background: rgba(255,107,61,.08) !important; }
	.input-tools .conn-chip { display: inline-flex; align-items: center; gap: 3px; max-width: 160px; height: 20px; padding: 0 7px !important; font-size: 11px; font-weight: 500; line-height: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; border-radius: 999px; background: rgba(127,127,127,.12) !important; border: 1px solid var(--border) !important; color: var(--fg) !important; }
	.input-tools .conn-chip:hover { border-color: var(--accent) !important; color: var(--accent) !important; }
	.room-inbox { background: transparent; border: none; padding: 0 .25rem; font-size: 1rem; line-height: 1; cursor: pointer; opacity: .85; }
	.room-inbox:hover:not(:disabled) { opacity: 1; }
	.room-inbox:disabled { cursor: default; opacity: .35; filter: grayscale(1); }
	.composer-modal-backdrop { position: fixed; inset: 0; z-index: 70; display: flex; align-items: center; justify-content: center; padding: 20px; background: rgba(0,0,0,.55); }
	.composer-modal { width: min(760px, 100%); max-height: min(720px, calc(100vh - 40px)); display: flex; flex-direction: column; gap: 12px; background: var(--card-bg); border: 1px solid var(--border); border-radius: 12px; padding: 16px; box-shadow: 0 18px 55px rgba(0,0,0,.45); }
	.composer-modal-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
	.composer-modal h2 { margin: 0; font-size: 16px; }
	.modal-close { width: 32px; height: 32px; border-radius: 8px; border: 1px solid var(--border); background: transparent; color: var(--fg-muted); font: inherit; font-size: 20px; cursor: pointer; }
	.modal-close:hover { color: var(--fg); border-color: var(--accent); }
	.composer-modal textarea { width: 100%; min-height: 320px; flex: 1 1 auto; resize: vertical; background: rgba(0,0,0,0.25); border: 1px solid var(--border); color: var(--fg); font: inherit; font-size: 14px; line-height: 1.5; padding: 12px; border-radius: 10px; }
	.composer-modal-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; color: var(--fg-muted); font-size: 12px; }
	.modal-send { background: var(--accent); border: 1px solid var(--accent); color: var(--accent-fg); font-weight: 700; padding: 8px 18px; border-radius: 8px; cursor: pointer; }
	.modal-send:disabled { opacity: .5; cursor: not-allowed; }
	.cmd-item { display: flex; flex-direction: column; align-items: flex-start; gap: 0; }
	.cmd-name { font-family: var(--mono); font-weight: 600; }
	.cmd-desc { font-size: 11px; color: var(--fg-muted); }
	.cmd-body { display: flex; flex-direction: column; gap: 8px; max-height: 70vh; overflow-y: auto; }
	.cmd-body > :global(*) { flex: none; }
	.mention-pop { position: absolute; bottom: calc(100% + 4px); left: 0; z-index: 20; list-style: none; margin: 0; padding: 4px; background: var(--card-bg); border: 1px solid var(--border); border-radius: 8px; box-shadow: 0 6px 20px rgba(0,0,0,.35); min-width: 180px; max-height: 220px; overflow-y: auto; }
	.mention-item { display: flex; align-items: center; gap: 7px; width: 100%; background: transparent; border: none; color: var(--fg); font: inherit; font-size: 12.5px; padding: 5px 8px; border-radius: 6px; cursor: pointer; text-align: left; }
	.mention-item.sel, .mention-item:hover { background: rgba(255, 107, 61, 0.12); }
	.files-hint { font-size: 11px; color: var(--fg-muted); margin: 8px 0 0; line-height: 1.4; }
	.prov-tag { font-size: 10px; margin-left: 4px; color: #d97706; cursor: help; }
	.prov-tag.unknown { color: var(--fg-muted); }
	.sec-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
	.artifact-open { margin-left: 4px; background: transparent; border: none; color: var(--fg-muted); cursor: pointer; font-size: 13px; padding: 0 3px; border-radius: 5px; }
	.artifact-open:hover { color: var(--accent); background: rgba(255,107,61,.12); }
	.remote-actions { display: flex; flex-wrap: wrap; gap: 6px; }
	.remote-actions button { font-size: 12px; padding: 4px 9px; border: 1px solid var(--border); background: transparent; color: var(--fg); border-radius: 7px; cursor: pointer; }
	.remote-actions button:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
	.remote-actions button:disabled { opacity: .5; cursor: default; }
	.crumbs { display: flex; flex-wrap: wrap; align-items: center; gap: 3px; margin-bottom: 6px; font-size: 11.5px; }
	.files-error {
		margin: 6px 0 8px;
		padding: 7px 9px;
		border: 1px solid var(--warn, #e0a800);
		border-radius: 4px;
		background: color-mix(in srgb, var(--warn, #e0a800) 8%, transparent);
		color: var(--fg);
		font-size: 12px;
		line-height: 1.45;
	}
	.files-spinner { width: 12px; height: 12px; margin-left: 6px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: files-spin .7s linear infinite; flex: none; }
	@keyframes files-spin { to { transform: rotate(360deg); } }
	.files.loading { opacity: .55; pointer-events: none; }
	.crumb { background: transparent; border: none; color: var(--fg-muted); cursor: pointer; padding: 1px 3px; border-radius: 4px; font: inherit; font-size: 11.5px; }
	.crumb:hover { color: var(--accent); }
	.crumb-sep { color: var(--fg-muted); opacity: .6; }
	.dir { background: transparent; border: none; color: var(--fg); cursor: pointer; font: inherit; font-size: 12px; padding: 0; text-align: left; }
	.dir:hover { color: var(--accent); }
	/* Link "apri su Drive" accanto a una cartella navigabile: discreto, non deve
	   competere col nome, che è l'azione primaria (navigare). */
	.ext { color: var(--muted); font-size: 11px; margin-left: 4px; text-decoration: none; }
	.ext:hover { color: var(--accent); }
	/* Larghezza via inline style (resize); flex:0 0 evita che venga compressa.
	   height:100% + min-height:0 → occupa tutta l'altezza del .body e scrolla
	   internamente invece di allungare la pagina. */
	.side.side-collapsed { flex: 0 0 32px; width: 32px; align-items: center; padding-top: 2px; }
	/* Always visible: it stays at the top of the column while the sections
	   scroll under it (owner, 13 Nov 2026). */
	.side-head { display: flex; justify-content: flex-end; margin-bottom: -8px;
		position: sticky; top: 0; z-index: 5; flex: none; background: var(--bg);
		padding: 2px 0; }
	.side-toggle { background: transparent; border: 1px solid var(--border); color: var(--fg-muted);
		border-radius: 4px; width: 22px; height: 22px; display: flex; align-items: center;
		justify-content: center; font-size: 14px; cursor: pointer; line-height: 1; padding: 0;
		flex-shrink: 0; transition: border-color 0.12s, color 0.12s; }
	.side-toggle:hover { border-color: var(--accent); color: var(--accent); }
	.side { flex: 0 0 220px; width: 220px; height: 100%; min-height: 0; display: flex; flex-direction: column; gap: 12px; overflow-y: auto; }
	.side-section { flex: none; min-width: 0; padding-bottom: 10px; border-bottom: 1px solid var(--border); }
	.side-section > summary {
		min-height: 30px;
		padding: 6px 2px;
		color: var(--fg-muted);
		cursor: pointer;
		font-size: 11px;
		font-weight: 700;
		text-transform: uppercase;
		letter-spacing: .06em;
		user-select: none;
	}
	.side-section > summary::marker { color: var(--fg-muted); }
	.side-section > summary:hover { color: var(--fg); }
	.side-section > summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 4px; }
	.side-section[open] > summary { margin-bottom: 6px; }
	.section-count, .section-status {
		float: right;
		margin-left: 6px;
		padding: 1px 6px;
		border-radius: 999px;
		background: rgba(127,127,127,.14);
		color: var(--fg-muted);
		font-size: 10px;
		font-weight: 600;
		letter-spacing: 0;
		text-transform: none;
	}
	.section-count.index-running { color: var(--accent); }
	.topic-meta { display: flex; flex-direction: column; gap: 8px; }
	.meta-field { display: grid; grid-template-columns: 58px minmax(0, 1fr); align-items: center; gap: 8px; margin: 6px 0; font-size: 12px; color: var(--fg-muted); }
	.meta-field > span:first-child { font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; }
	.meta-field select {
		width: 100%;
		min-width: 0;
		height: 28px;
		border: 1px solid var(--border);
		border-radius: 6px;
		background: var(--bg);
		color: var(--fg);
		font: inherit;
		font-size: 12px;
		padding: 0 8px;
	}
	.meta-field select:disabled { opacity: .55; }
	.meta-value { color: var(--fg); }
	.meta-open {
		margin: 4px 0 8px;
		height: 28px;
		border: 1px solid var(--border);
		border-radius: 6px;
		background: transparent;
		color: var(--fg);
		cursor: pointer;
		font-size: 12px;
		padding: 0 10px;
	}
	.meta-open:hover { border-color: var(--accent); }

	/* Divisore trascinabile tra chat e pannello destro. Sta nel gap del .body;
	   l'area cliccabile è più larga della barretta visibile (::before). */
	.side-resizer {
		flex: 0 0 6px;
		align-self: stretch;
		margin: 0 -5px; /* estende l'hit-area dentro il gap senza spostare i pannelli */
		cursor: col-resize;
		position: relative;
		touch-action: none;
	}
	.side-resizer::before {
		content: '';
		position: absolute;
		top: 0; bottom: 0; left: 50%;
		width: 2px;
		transform: translateX(-50%);
		background: var(--border);
		border-radius: 2px;
		transition: background 0.12s ease;
	}
	.side-resizer:hover::before,
	.side-resizer.active::before { background: var(--accent); width: 3px; }
	.parts, .files { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 4px; }
	.parts li { display: flex; justify-content: space-between; align-items: center; gap: 6px; font-size: 12.5px; }
	.part-id { display: inline-flex; align-items: center; gap: 7px; min-width: 0; }
	.part-col { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
	.part-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.part-provider {
		font-size: 10px;
		text-transform: uppercase;
		letter-spacing: 0.04em;
		color: var(--fg-muted);
		opacity: 0.75;
		white-space: nowrap;
		/* Col modello accanto al provider il chip è il doppio più lungo e la
		   colonna dei Partecipanti è stretta: senza taglio spingerebbe fuori
		   il pannello. Il valore per esteso resta nel `title`. */
		overflow: hidden;
		text-overflow: ellipsis;
	}

	/* Presenza: quattro stati, quattro colori, e nessuno che si legge come un
	   guasto. Il grigio è PIENO e non un cerchio vuoto: un contorno senza
	   riempimento somiglia a qualcosa che non ha finito di caricare, e un
	   indicatore che sembra rotto viene ignorato anche quando dice il vero. */
	.presenza {
		display: inline-block; width: 7px; height: 7px; border-radius: 50%;
		margin-right: 5px; vertical-align: 1px; flex: none;
	}
	.presenza-here { background: #16a34a; }        /* qui, in primo piano */
	.presenza-elsewhere { background: #eab308; }   /* nella webui, altro canale */
	.presenza-background { background: #3b82f6; }  /* webui aperta, guarda altro */
	.presenza-away { background: var(--border); }  /* non collegato */
	/* Termometro di contesto: occupazione della finestra del modello dell'agente. */
	.ctx-bar { display: block; width: 84px; height: 3px; border-radius: 2px; background: var(--border); overflow: hidden; }
	.ctx-fill { display: block; height: 100%; border-radius: 2px; transition: width .3s ease, background .3s ease; }
	/* Super-nodo multi-spawn (A13): il seed, e sotto una riga per istanza con
	   ordinale e stato. Rientrate sotto l'avatar così si legge la gerarchia
	   senza bisogno di una linea di collegamento. */
	.spawn-rows {
		list-style: none;
		margin: 2px 0 4px 30px;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 2px;
	}
	.spawn-row {
		display: flex;
		align-items: center;
		gap: 6px;
		font-size: 11px;
		opacity: 0.75;
	}
	.spawn-dot {
		width: 6px;
		height: 6px;
		border-radius: 50%;
		background: currentColor;
		opacity: 0.35;
		flex: none;
	}
	/* `working` è l'unico stato che si accende: una riga che pulsa quando NON
	   sta lavorando renderebbe il segnale inutile proprio quando serve. */
	.spawn-dot.working {
		opacity: 1;
		background: #22c55e;
		animation: spawn-pulse 1.6s ease-in-out infinite;
	}
	@keyframes spawn-pulse {
		0%, 100% { transform: scale(1); }
		50% { transform: scale(1.35); }
	}
	.spawn-ord {
		font-variant-numeric: tabular-nums;
		font-weight: 600;
	}
	.spawn-state { opacity: 0.8; }

	.part-warn { flex-shrink: 0; font-size: 12px; cursor: help; margin-left: 2px; }
	/* Non disponibile ORA (clodia-platform#190): il partecipante resta in lista,
	   smorzato. Un badge attenuato dice «c'è ma tace» meglio di un'assenza. */
	.part-unavailable { flex-shrink: 0; font-size: 12px; cursor: help; margin-left: 2px; opacity: 0.65; }
	/* Capacità dell'agente, non un punteggio: nessun bordo a pillola, che
	   leggerebbe come un valore. Sono icone accanto al nome. */
	.parts em { color: var(--fg-muted); font-style: normal; font-size: 11px; }
	.x { background: transparent; border: none; color: var(--fg-muted); cursor: pointer; font-size: 15px; }
	.addp { display: flex; gap: 6px; margin-top: 8px; }
	.addp-field { position: relative; flex: 1 1 auto; min-width: 0; }
	.addp-field input { width: 100%; box-sizing: border-box; background: rgba(0,0,0,0.25); border: 1px solid var(--border); color: var(--fg); font: inherit; font-size: 12px; padding: 5px 8px; border-radius: 6px; }
	.invite-pop { position: absolute; top: calc(100% + 4px); left: 0; right: 0; z-index: 20; list-style: none; margin: 0; padding: 4px; background: var(--card-bg); border: 1px solid var(--border); border-radius: 8px; box-shadow: 0 6px 20px rgba(0,0,0,.35); max-height: 200px; overflow-y: auto; }
	.invite-item { display: flex; align-items: center; gap: 6px; width: 100%; background: transparent; border: none; color: var(--fg); font: inherit; font-size: 12px; padding: 5px 7px; border-radius: 6px; cursor: pointer; text-align: left; }
	.invite-item:hover { background: rgba(255, 107, 61, 0.12); }
	.addp button { font-size: 11.5px; border: 1px solid var(--border); border-radius: 6px; padding: 5px 9px; background: transparent; color: var(--fg); cursor: pointer; white-space: nowrap; }
	.muted { color: var(--fg-muted); font-size: 12px; }

	.room-rules { margin-top: 8px; font-size: 12px; }
	.room-rules summary { cursor: pointer; font-size: 12px; color: var(--fg-muted); }
	/* Regole dello scope: distinte dai file del topic anche visivamente, perché
	   sono control-plane e non contenuto. */
	.rules-btn { display: inline-flex; align-items: center; gap: .4rem; background: none;
		border: 1px solid var(--border, #3a3a3a); border-radius: 6px; padding: .25rem .6rem;
		font: inherit; font-size: .82rem; color: inherit; cursor: pointer; opacity: .85; }
	.rules-btn:hover { opacity: 1; }
	.rules-dot { width: 6px; height: 6px; border-radius: 50%; background: #22c55e; }
	.rules-caret { opacity: .6; }
	.rules-panel { margin: .5rem 0 .25rem; padding: .7rem; border: 1px solid var(--border, #3a3a3a);
		border-radius: 8px; }
	.rules-note { margin: 0 0 .5rem; font-size: .8rem; opacity: .8; }
	.rules-legacy { margin: 0 0 .5rem; padding: .5rem .6rem; border-radius: 6px; font-size: .8rem;
		background: rgba(245, 158, 11, .12); border: 1px solid rgba(245, 158, 11, .4); }
	.rules-ta { width: 100%; box-sizing: border-box; font-family: ui-monospace, monospace;
		font-size: .82rem; padding: .5rem; border-radius: 6px;
		border: 1px solid var(--border, #3a3a3a); background: transparent; color: inherit; }
	.rules-actions { display: flex; align-items: center; gap: .5rem; margin-top: .5rem; flex-wrap: wrap; }
	.rules-hint { font-size: .76rem; opacity: .65; }

	/* Control-plane in sola lettura dentro Meta: si legge, non si naviga. */
	.meta-doc { margin-top: .5rem; }
	.meta-doc > summary { cursor: pointer; font-size: .78rem; opacity: .8;
		display: flex; justify-content: space-between; gap: .5rem; }
	.meta-doc > summary:hover { opacity: 1; }
	.meta-doc-size { opacity: .55; font-variant-numeric: tabular-nums; }
	.meta-doc-body { margin: .35rem 0 0; padding: .5rem; border-radius: 6px;
		border: 1px solid var(--border, #3a3a3a); background: transparent;
		font-family: ui-monospace, monospace; font-size: .72rem; line-height: 1.45;
		max-height: 16rem; overflow: auto; white-space: pre-wrap; word-break: break-word; }
	.meta-doc-empty { margin: .35rem 0 0; font-size: .76rem; opacity: .6; }

	/* Credenziale di scope: la provenienza si vede, il valore mai. */
	.cred-hint { margin: .3rem 0 0; font-size: .72rem; opacity: .7; line-height: 1.4; }
	.link-btn { background: none; border: none; padding: 0 0 0 .4rem; font: inherit;
		font-size: .72rem; color: inherit; opacity: .7; cursor: pointer;
		text-decoration: underline; }
	.link-btn:hover { opacity: 1; }

	/* Nota esplicativa sotto un campo meta: dice cosa comporta la scelta. */
	.meta-note { font-size: 11px; opacity: .7; margin: 2px 0 8px; line-height: 1.4; }

	/* Un form dentro una sezione della sidebar: campi in colonna. Nasce col
	   pannello Telegram (rimosso, issue #240) ma lo usa il pannello Proxy: il
	   nome non cita più un pannello solo, così la prossima rimozione non deve
	   indovinare se lo stile è ancora di qualcuno. */
	.side-form { display: flex; flex-direction: column; gap: 6px; }

	/* Immagine del topic: si cambia dal dialogo aperto dal monogramma. */
	/* `align-items: baseline` non è cosmesi: `.title-row` allinea i suoi figli
	   alla BASELINE, e la baseline di un flex container è quella del primo
	   figlio allineato a baseline — con `center` non ce n'è nessuno, il
	   browser la sintetizza dal bordo inferiore del bottone e il segno scende
	   di qualche pixel rispetto al titolo. Il bottone deve sparire dal
	   layout: stessa posizione che aveva il segno da solo. */
	.mark-btn {
		display: inline-flex; align-items: baseline; padding: 0; border: none;
		background: none; cursor: pointer; border-radius: 6px;
	}
	/* Il `margin-right: 6px` del segno resta DENTRO il bottone: la spaziatura
	   verso il titolo è identica a prima, al prezzo di un'area cliccabile larga
	   6px in più a destra. Spostarlo sul bottone servirebbe a poco e costerebbe
	   caro: `.mark` è scoped in TopicMark e l'override qui avrebbe la stessa
	   specificità in un altro file CSS — chi vince dipende dall'ordine con cui
	   i chunk vengono caricati, e una spaziatura decisa a testa o croce è
	   peggio di sei pixel di bersaglio in più. */
	.mark-btn:hover { opacity: .75; }
	.mark-btn:focus-visible { outline: 2px solid var(--accent, #ff6b3d); outline-offset: 2px; }
	/* Azioni del dialogo. `stretch` (il default) tirerebbe il selettore di file
	   per tutta l'altezza di «togli» lasciandone il testo in cima: due azioni
	   affiancate che non stanno sulla stessa riga ottica. */
	.logo-actions { align-items: center; }
	/* Qui scegliere il file è l'azione principale, non una nota a piè di
	   pannello: prende la forma dei bottoni accanto invece di quella del link. */
	.logo-actions .link-btn {
		display: inline-flex; align-items: center; font-size: 12px;
		padding: 4px 9px; border: 1px solid var(--border); border-radius: 7px;
		color: var(--fg); text-decoration: none; opacity: 1; cursor: pointer;
	}
	.logo-actions .link-btn:hover { border-color: var(--accent); color: var(--accent); }
	/* L'anteprima è QUADRATA e ritaglia come `TopicMark` (`object-fit: cover`):
	   con `contain` mostrerebbe l'immagine intera, cioè un inquadramento che in
	   testata non si vedrà mai — e contraddirebbe la riga qui sopra nel dialogo,
	   che avverte che i lati vengono tagliati. L'avvertimento e l'anteprima
	   devono dire la stessa cosa, o si crede all'anteprima. */
	.topic-logo-big {
		display: block; width: 120px; aspect-ratio: 1; margin: 4px 0 8px;
		border-radius: 8px; object-fit: cover;
		background: var(--surface-2, rgba(127, 127, 127, 0.12));
	}
	.link-btn.disabled { opacity: 0.5; pointer-events: none; }

	.egress-remove { background: transparent; border: none; color: var(--fg-muted);
		cursor: pointer; font-size: 11px; padding: 0 2px; line-height: 1; }
	.egress-remove:hover:not(:disabled) { color: var(--danger, #c0392b); }
	.egress-remove:disabled { opacity: .4; cursor: default; }
	.egress-quick-row { display: flex; gap: 6px; margin-top: 8px; }
	.shared-folder { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin: 4px 0; font-size: 11px; }
	.egress-quick-btn { font: inherit; font-size: 12px; padding: 4px 10px; cursor: pointer;
		border: 1px solid var(--border); border-radius: 999px; background: var(--bg); color: var(--fg);
		display: inline-flex; align-items: center; gap: 5px; }
	.egress-quick-btn:hover { border-color: var(--accent); }
	/* Loghi ufficiali al posto delle emoji generiche (23 set 2026, richiesta di
	   Davide): dimensione fissa così le icone (Drive, triangolo, e le altre)
	   restano allineati sulla stessa riga di testo del bottone. */
	.brand-icon { width: 14px; height: 14px; flex-shrink: 0; }
	.egress-quick-btn:disabled { opacity: 0.6; cursor: default; }
	/* Stato "connesso" (23 set 2026): distinguibile a colpo d'occhio, non solo
	   dal testo del bottone — così l'ambiguità che Davide ha segnalato non
	   torna al primo sguardo distratto. */
	.egress-quick-btn-connected { border-color: #2e7d32; color: #2e7d32; }
	.egress-quick-btn-connected:hover { border-color: #d32f2f; color: #d32f2f; }
	/* A group the bot joined by link, waiting for the owner (#549). */
	.egress-quick-btn-pending { border-color: #ed6c02; color: #ed6c02; }
	.egress-quick-input { width: 100%; box-sizing: border-box; font: inherit; font-size: 13px;
		padding: 6px 8px; border: 1px solid var(--border); border-radius: 8px;
		background: var(--bg); color: var(--fg); margin-top: 8px; }

	/* Presa d'atto sul cap SEAL del channel (clodia-platform#405): riquadro
	   d'avviso, non una riga qualsiasi — è l'unica cosa che separa una stanza
	   riservata da un provider che non la regge. */
	.seal-ack { display: flex; gap: 8px; align-items: flex-start; margin-top: 10px;
		font-size: 12px; line-height: 1.45; padding: 8px 10px; border-radius: 8px;
		border: 1px solid var(--warn, #b7791f); background: var(--warn-bg, rgba(183,121,31,.08)); }
	.seal-ack input { margin-top: 2px; flex: none; }


	/* Ruolo nello scope: si legge e basta, per tutti (#292). */
	.role-fixed { font-size: .7rem; opacity: .55; padding: 0 .3rem; }
	/* Display roles (#497): manager, staff, deputy, acting manager. */
	.role-badges { display: inline-flex; flex-wrap: wrap; gap: 3px; margin-left: auto; }
	.role-badge { font-size: 10px; line-height: 1.5; padding: 0 6px; border-radius: 999px; white-space: nowrap;
		border: 1px solid var(--border); color: var(--fg-muted); }
	.role-badge.role-manager, .role-badge.role-acting-manager { border-color: var(--accent); color: var(--accent); font-weight: 600; }
	.role-badge.role-sola-lettura { border-style: dashed; }
	.think-steps {
		list-style: none;
		margin: 0 0 0.4rem;
		padding: 0;
		font-size: 0.85em;
	}
	.think-steps li {
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
</style>

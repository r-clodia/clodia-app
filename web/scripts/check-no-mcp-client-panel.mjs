#!/usr/bin/env node
/**
 * La sidebar del topic non offre più né il «Client MCP» di una persona, né il
 * pannello «Proxy» che lo aveva superato.
 *
 * Storia in due passi. Il primo pannello (clodia-platform#242) emetteva un
 * frammento di configurazione con dentro un token da incollare in un client
 * esterno; il proxy l'ha superato — un sistema terzo entra come partecipante
 * con un nome, una chiave e un owner che l'ha ammesso, e riceve un CONTRATTO,
 * non un segreto da copiare. Questo controllo verificava che il primo non
 * tornasse e che il secondo restasse.
 *
 * Il secondo passo (Davide, 10 set 2026): anche il pannello Proxy sparisce
 * dalla sidebar del topic — sostituito da una sezione egress/ingress LOCALE
 * al topic, sola lettura, con un link alle impostazioni globali. L'emissione/
 * revoca dei grant proxy non è stata spostata altrove in questo giro: se
 * tornerà, sarà una decisione a sé, non un ritorno silenzioso di questa UI.
 *
 * Third step (clodia-platform#662, 9 Nov 2026): the room's lists leave the
 * sidebar and move into the Strumenti section, in the card of the tool they
 * serve, named for what they hold (Fonti / Destinazioni, Mittenti /
 * Destinatari, Gruppi e contatti). The required traces are now looked for in
 * that panel, and the old «Egress/Ingress» title must not come back.
 * Since #779 the list definitions live in `src/lib/roomLists.js`, shared with
 * the composer chip popups: the panel must import them from there.
 *
 * LIMITE DICHIARATO: è un controllo sul TESTO del file, non sul DOM reso. Vede
 * le tracce elencate qui sotto, non un pannello equivalente scritto con altre
 * parole o spostato in un componente nuovo. Sopra questo soffitto serve un test
 * di render (nel repo oggi non c'è un runner di componenti).
 */
import { readFileSync } from 'node:fs';

const PAGINA = 'src/routes/topics/[tier]/[name]/+page.svelte';
const PANNELLO = 'src/lib/components/TopicToolsPanel.svelte';
const LISTE = 'src/lib/roomLists.js';

/** Tracce dei due pannelli dismessi: se una torna, torna la credenziale
 *  incollata a mano o l'emissione di grant proxy da questa superficie. */
const VIETATI = [
	['Client MCP</span>', 'il titolo della sezione «Client MCP» (primo pannello)'],
	['collega un client', 'il bottone che apriva la coniazione per una persona'],
	['"anthropic-api"', 'le opzioni di provider del client di una persona'],
	["'anthropic-api'", 'il provider di default del client di una persona'],
	['configurazione MCP del client', 'le istruzioni per incollare il frammento'],
	['<span>Proxy</span>', 'il titolo della sezione «Proxy» (secondo pannello)'],
	['proxyCandidates', 'la scelta del principal tra i proxy della stanza'],
	['mcpFresh', 'il contratto reso al posto del segreto'],
	['issueTopicMcpClient', 'la funzione che coniava/revocava un grant proxy'],
	['ammetti un proxy', 'il bottone che apriva il form di arruolamento'],
	['<span>Egress/Ingress</span>', 'la sezione della sidebar sostituita dalle liste per strumento (#662)']
];

/** What must stay, in the Strumenti panel since #662: the room's lists. */
const RICHIESTI = [
	['getTopicEgressScope', 'la lettura delle liste locali del topic'],
	["from '$lib/roomLists.js'", 'le definizioni delle liste, condivise con i popup dei chip (#779)'],
	['/settings/egress', 'il link alle liste globali']
];

/** The list definitions, in `roomLists.js` since #779. */
const RICHIESTI_LISTE = [
	["title: 'Fonti'", 'la lista delle fonti web'],
	["title: 'Mittenti'", 'la lista dei mittenti email'],
	["title: 'Gruppi e contatti'", 'la lista delle chat']
];

const guasti = [];
let src;
try {
	src = readFileSync(PAGINA, 'utf8');
} catch {
	// Un ENOENT qui è un esito: la pagina è stata spostata e il controllo non
	// guarda più niente. Meglio rosso che verde per assenza.
	console.error(`pannello Client MCP/Proxy: ${PAGINA} assente — spostato o rinominato`);
	process.exit(1);
}

for (const [ago, cosa] of VIETATI) {
	if (src.includes(ago)) guasti.push(`ricompare «${ago}» — ${cosa}`);
}
let pannello = '';
try {
	pannello = readFileSync(PANNELLO, 'utf8');
} catch {
	guasti.push(`${PANNELLO} assente — spostato o rinominato`);
}
for (const [ago, cosa] of RICHIESTI) {
	if (!pannello.includes(ago)) guasti.push(`manca «${ago}» in ${PANNELLO} — ${cosa}`);
}
let liste = '';
try {
	liste = readFileSync(LISTE, 'utf8');
} catch {
	guasti.push(`${LISTE} assente — spostato o rinominato`);
}
for (const [ago, cosa] of RICHIESTI_LISTE) {
	if (!liste.includes(ago)) guasti.push(`manca «${ago}» in ${LISTE} — ${cosa}`);
}

if (guasti.length) {
	console.error(`sidebar del topic (${PAGINA}):`);
	for (const g of guasti) console.error(`  - ${g}`);
	process.exit(1);
}
console.log('sidebar del topic: nessun pannello «Client MCP»/«Proxy», liste della stanza negli Strumenti ✓');

#!/usr/bin/env node
// Owner, 29 Nov 2026: the ✉️ chip of a connected mailbox opens the room's mail
// lists — senders listened to and authorised recipients, with add and remove —
// not the list of what can be connected. The helpers are EXECUTED; the page
// is checked by text.
import { readFileSync } from 'node:fs';
import { mailLists, globalRecipients, entryUri } from '../src/lib/mailLists.js';

const fail = (m) => { console.error('check-mail-chip-lists: ' + m); process.exit(1); };
const l = mailLists({ ingress: ['mailfrom:*@acme.it', 'https://x.it', 'MAILFROM:B@x.it'], egress: ['mailto:c@y.it', 'outbox:s@z.it', 'mailto:c@y.it'] });
if (l.senders.join() !== '*@acme.it,b@x.it') fail('senders: the room mailfrom: entries');
if (l.recipients.join() !== 'c@y.it') fail('recipients: the room mailto: entries, once each');
if (globalRecipients(['mailto:g@x.it', 'https://a']).join() !== 'g@x.it') fail('the global recipients');
if (!('uri' in entryUri('sender', '*@acme.it')) || entryUri('sender', '*@acme.it').uri !== 'mailfrom:*@acme.it') fail('a sender may be a domain');
if (!('error' in entryUri('recipient', '*@acme.it'))) fail('a recipient is one address');
if (entryUri('recipient', ' Mario@Acme.it ').uri !== 'mailto:mario@acme.it') fail('a recipient address');
if (!('error' in entryUri('recipient', 'a@b.it, c@d.it'))) fail('never a list');

const page = readFileSync('src/routes/topics/[tier]/[name]/+page.svelte', 'utf8');
if (!/apriComando\(c\.kind === 'mail' \? 'mail' : 'connect'\)/.test(page)) fail('the ✉️ chip opens «Posta», the other chips «Connetti»');
if (!/<MailListsPopup /.test(page)) fail('the popup is mounted');
const pop = readFileSync('src/lib/components/MailListsPopup.svelte', 'utf8');
if (!/editTopicEgressScope\(tier, name, kind === 'sender' \? 'ingress' : 'egress', action, e\.uri\)/.test(pop)) fail('add and remove on the room lists');
if (!/\{#if canEdit\}/.test(pop)) fail('only the owner or an admin edits');

console.log('✉️ chip: senders and recipients of the room, add and remove ✓');

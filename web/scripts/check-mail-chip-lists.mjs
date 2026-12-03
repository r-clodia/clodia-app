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
if (!/if \(c\.popup === 'mail'\) apriComando\('mail'\);/.test(page)) fail('the ✉️ chip opens «Posta»');
if (!/<MailListsPopup /.test(page)) fail('the popup is mounted');
const pop = readFileSync('src/lib/components/MailListsPopup.svelte', 'utf8');
// #791: ONE list of subscribed contacts, both directions: added as `mailfrom:`,
// removed from both lists; each mailbox has its «Invio» opt-in.
if (!/editTopicEgressScope\(tier, name, 'ingress', 'allow', e\.uri\)/.test(pop)) fail('a contact is added to the room list');
if (!/for \(const e of contactEntries\(value\)\)[\s\S]{0,160}editTopicEgressScope\(tier, name, e\.direction, 'revoke', e\.uri\)/.test(pop)) fail('a contact is removed from both lists');
if (!/action: 'mailbox_send', mcp: id, on/.test(pop)) fail('each mailbox has its send opt-in');
const { contacts, contactEntries } = await import('../src/lib/mailLists.js');
if (contacts({ ingress: ['mailfrom:a@b.it', 'mailfrom:*@acme.it'], egress: ['mailto:c@d.it', 'mailto:a@b.it'] }).join() !== '*@acme.it,a@b.it,c@d.it')
	fail('contacts: mailfrom ∪ mailto, once each');
if (contactEntries('*@acme.it').length !== 1 || contactEntries('a@b.it').length !== 2) fail('a domain contact lives only in mailfrom');
if (!/\{#if canEdit\}/.test(pop)) fail('only the owner or an admin edits');

console.log('✉️ chip: subscribed contacts (one list), mailbox send opt-in ✓');

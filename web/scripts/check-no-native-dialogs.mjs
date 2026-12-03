#!/usr/bin/env node
// clodia-platform#794: the browser's `confirm()`, `alert()` and `prompt()`
// show nothing in the desktop app (Tauri, WebKit on macOS) and return at once:
// «Scollega», every «Revocare…?» and «Reset contesto» did nothing. The app asks
// with `askConfirm()` ($lib/stores/confirm), shown by the one `ConfirmHost` of
// the root layout. A component's OWN function named `confirm` is fine.
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const fail = [];
const walk = (d) => readdirSync(d).flatMap((n) => {
	const p = join(d, n);
	return statSync(p).isDirectory() ? walk(p) : [p];
});
for (const f of walk('src').filter((p) => /\.(svelte|ts|js)$/.test(p) && !/\.test\./.test(p))) {
	const src = readFileSync(f, 'utf8');
	const ownConfirm = /function confirm\s*\(/.test(src);
	src.split('\n').forEach((line, i) => {
		const code = line.replace(/\/\/.*$/, '').replace(/^\s*\*.*$/, '');
		for (const m of code.matchAll(/(?<![\w.$])(window\.)?(confirm|alert|prompt)\(/g)) {
			if (m[2] === 'confirm' && ownConfirm && !m[1]) continue;
			if (/function\s+$/.test(code.slice(0, m.index))) continue;
			fail.push(`${f}:${i + 1}: ${m[0]}…`);
		}
	});
}
const layout = readFileSync('src/routes/+layout.svelte', 'utf8');
if (!/<ConfirmHost \/>/.test(layout)) fail.push('src/routes/+layout.svelte: <ConfirmHost /> must be mounted once');
if (fail.length) {
	console.error('check-no-native-dialogs: use askConfirm() from $lib/stores/confirm:\n  ' + fail.join('\n  '));
	process.exit(1);
}
console.log('no browser dialogs: askConfirm() with the app\'s ConfirmHost ✓');

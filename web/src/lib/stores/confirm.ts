/**
 * In-app confirmation (clodia-platform#794): `await askConfirm(message)`
 * instead of the browser's `confirm()`.
 *
 * Inside the desktop app (Tauri, WebKit on macOS) `window.confirm`,
 * `alert` and `prompt` show nothing and return at once — `confirm()` gives
 * `false` — so every «Scollega», «Revocare…?» and «Reset contesto» did
 * nothing and sent no request (3 Dec 2026). One `ConfirmHost`, mounted in the
 * root layout, shows the question with the app's own `ConfirmDialog`; a guard
 * (`scripts/check-no-native-dialogs.mjs`) keeps the browser's dialogs out.
 */
import { writable } from 'svelte/store';

export interface ConfirmRequest {
	message: string;
	title: string;
	confirmLabel: string;
	destructive: boolean;
	resolve: (ok: boolean) => void;
}

export const confirmRequest = writable<ConfirmRequest | null>(null);

/** Ask the person to confirm; resolves true on «Conferma», false otherwise.
 *  A second question while one is open answers the first «no». */
export function askConfirm(
	message: string,
	opts: { title?: string; confirmLabel?: string; destructive?: boolean } = {}
): Promise<boolean> {
	return new Promise((resolve) => {
		confirmRequest.update((prev) => {
			prev?.resolve(false);
			return {
				message,
				title: opts.title ?? 'Confermare?',
				confirmLabel: opts.confirmLabel ?? 'Conferma',
				destructive: opts.destructive ?? true,
				resolve
			};
		});
	});
}

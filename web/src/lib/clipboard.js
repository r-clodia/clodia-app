/**
 * Copy text to the clipboard (clodia-platform#745).
 *
 * One helper for every "copy this" in the UI, so the fallback for contexts
 * without the Clipboard API (a hidden textarea and `execCommand('copy')`) and
 * the toasts are written once.
 */
import { toastError, toastSuccess } from '$lib/stores/toasts';

/** Copy `text`; true when it reached the clipboard.
 * @param {string} text @returns {Promise<boolean>} */
export async function copyText(text) {
	try {
		await navigator.clipboard.writeText(text);
		return true;
	} catch {
		const area = document.createElement('textarea');
		area.value = text;
		area.style.position = 'fixed';
		area.style.opacity = '0';
		document.body.appendChild(area);
		area.select();
		let ok = false;
		try {
			ok = document.execCommand('copy');
		} catch {
			ok = false;
		}
		area.remove();
		return ok;
	}
}

/** Copy an address and say so, or say how to copy it by hand.
 * @param {string} address @returns {Promise<void>} */
export async function copyAddress(address) {
	if (await copyText(address)) toastSuccess('Indirizzo copiato');
	else toastError('Copia non riuscita: seleziona l’indirizzo a mano');
}

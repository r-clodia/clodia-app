<script lang="ts">
	/** The one host of `askConfirm()` (clodia-platform#794), in the root layout. */
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import { confirmRequest } from '$lib/stores/confirm';

	function answer(ok: boolean) {
		const r = $confirmRequest;
		confirmRequest.set(null);
		r?.resolve(ok);
	}
</script>

<ConfirmDialog open={$confirmRequest !== null}
	title={$confirmRequest?.title ?? ''} message={$confirmRequest?.message ?? ''}
	confirmLabel={$confirmRequest?.confirmLabel ?? 'Conferma'}
	destructive={$confirmRequest?.destructive ?? true}
	on:confirm={() => answer(true)} on:cancel={() => answer(false)} />

<script lang="ts">
  import { onMount } from 'svelte'
  import { cargoSummary, type CommandResult } from './industry'
  import { t, tr } from './i18n'
  import { readAround } from './recorder'

  let { cargo, autoRecord = $bindable() }: { cargo?: CommandResult; autoRecord: boolean } = $props()
  let logSummary = $state.raw<any[]>([])
  let logNote = $state('')
  let logBusy = $state(false)
  let logMsg = $state('')
  let logFilter = $state('')
  let cargoState = $derived(cargoSummary(cargo))

  async function loadLog() {
    logBusy = true
    try {
      const q = logFilter.trim() ? `?limit=200&q=${encodeURIComponent(logFilter.trim())}` : '?limit=200'
      const r = await fetch(`/api/location-log${q}`, { signal: AbortSignal.timeout(5000) })
      const body = await r.json()
      if (r.ok) { logSummary = body.summary ?? [] }
    } catch { /* ignore */ } finally { logBusy = false }
  }

  async function recordCurrentCargo() {
    logBusy = true; logMsg = ''
    try {
      const items = (cargoState.items ?? []).slice(0, 200).map(it => ({
        type_name: it.name ?? it.type,
        name: it.name ?? it.type,
        quantity: it.quantity ?? it.amount ?? it.count,
        source: 'cargo-snapshot',
        location: logNote || 'current location',
        note: logNote || undefined,
      }))
      if (!items.length) { logMsg = $tr('Sem carga para registrar.', 'No cargo to record.'); return }
      const r = await fetch('/api/location-log/record', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Quartermaster': 'location-log' },
        body: JSON.stringify({ rows: items }),
        signal: AbortSignal.timeout(8000),
      })
      const body = await r.json()
      logMsg = r.ok ? `${$tr('Itens registrados', 'Items recorded')}: ${body.added ?? 0}` : $tr('Falha ao registrar.', 'Record failed.')
      await loadLog()
    } catch { logMsg = $tr('Falha ao registrar.', 'Record failed.') } finally { logBusy = false }
  }

  async function recordOverview() {
    logBusy = true; logMsg = ''
    try {
      const { system, contacts } = await readAround()
      const place = logNote || system || 'current location'
      const rows = contacts.map(c => ({
        ...c, system, name: c.type_name, location: place, source: 'overview-scan', note: logNote || undefined,
      }))
      if (!rows.length) { logMsg = $tr('Nada por perto para registrar agora.', 'Nothing nearby to record now.'); return }
      const r = await fetch('/api/location-log/record', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Quartermaster': 'location-log' },
        body: JSON.stringify({ rows }),
        signal: AbortSignal.timeout(8000),
      })
      const body = await r.json()
      logMsg = r.ok ? `${$tr('Itens registrados', 'Items recorded')}: ${body.added ?? 0}` : $tr('Falha ao registrar.', 'Record failed.')
      await loadLog()
    } catch { logMsg = $tr('Falha ao registrar.', 'Record failed.') } finally { logBusy = false }
  }

  onMount(() => { void loadLog() })
</script>

<div class="group">
  <label class="check"><input type="checkbox" bind:checked={autoRecord} /> {$t('autoRecord')}</label>
  <label class="field">{$t('locationNote')} <input bind:value={logNote} placeholder={$tr('sistema, estação ou nota', 'system, station or note')} /></label>
  <label class="field">{$t('filterLog')} <input bind:value={logFilter} placeholder={$tr('nome do item…', 'item name…')} oninput={() => void loadLog()} /></label>
  <div class="actions">
    <button disabled={logBusy} onclick={recordCurrentCargo}>{logBusy ? $t('working') : $t('recordCargo')}</button>
    <button disabled={logBusy} onclick={recordOverview}>{logBusy ? $t('working') : $t('recordNearby')}</button>
    <button disabled={logBusy} onclick={loadLog}>{$t('refreshLog')}</button>
  </div>
  {#if logMsg}<p class="notice" role="status">{logMsg}</p>{/if}
  <h3>{$tr('Recursos conhecidos', 'Known resources')}</h3>
  {#each logSummary.slice(0, 40) as r}
    <div class="seen"><strong>{r.type_name ?? r.name ?? '—'}</strong><span>{r.location ?? r.system ?? '—'} · {String(r.ts ?? '').slice(0, 16).replace('T', ' ')}</span></div>
  {:else}
    <p>{$tr('Nada registrado ainda.', 'No records yet.')}</p>
  {/each}
</div>

<style>
  .group { display:flex; flex-direction:column; gap:10px }
  .actions { display:flex; flex-wrap:wrap; gap:8px }
  .check { display:flex; gap:8px; align-items:flex-start; color:var(--ink) }
  .field { display:flex; flex-direction:column; gap:4px; color:var(--ink) }
  .field input { min-height:38px; font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); border-radius:6px; padding:6px 8px }
  .seen { display:flex; justify-content:space-between; gap:12px; padding:6px 0; border-bottom:1px solid var(--rule) }
  .seen span { text-align:right; color:var(--muted) }
  p { margin:0; font-size:12px; color:var(--muted) }
  .notice { color:var(--signal) }
</style>

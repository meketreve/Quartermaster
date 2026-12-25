<script lang="ts">
  import { onMount } from 'svelte'
  import { t, tr } from './i18n'

  let mods = $state.raw<any>(null)
  let modsBusy = $state(false)
  let modsMsg = $state('')

  async function loadModules() {
    modsBusy = true; modsMsg = ''
    try {
      const r = await fetch('/api/modules', { signal: AbortSignal.timeout(8000) })
      mods = await r.json()
    } catch { modsMsg = $tr('Não deu para carregar os módulos.', 'Could not load modules.') } finally { modsBusy = false }
  }

  async function modAction(command: string, module_id: number, label: string, extra: Record<string, unknown> = {}) {
    if (!confirm(`${label}\n\n${$tr('Isso muda o módulo no jogo. Continuar?', 'This changes the module in the game. Continue?')}`)) return
    modsBusy = true; modsMsg = ''
    try {
      const r = await fetch('/api/modules/action', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Quartermaster': 'modules' },
        body: JSON.stringify({ command, module_id, confirm: true, ...extra }),
        signal: AbortSignal.timeout(20000),
      })
      const out = await r.json()
      const inner = out.result
      modsMsg = (out.ok && inner?.ok) ? `${command}: ok.` : `${command}: ${inner?.error ?? out.error ?? 'failed'}.`
      await loadModules()
    } catch { modsMsg = `${command}: request failed (may have been applied).` } finally { modsBusy = false }
  }

  onMount(() => { void loadModules() })
</script>

<div class="group">
  <button disabled={modsBusy} onclick={loadModules}>{modsBusy ? $t('working') : $t('refreshModules')}</button>
  {#if modsMsg}<p class="notice" role="status">{modsMsg}</p>{/if}
          {#if mods}
    {#if !mods.available}<p class="warning">{mods.reason ?? $tr('Módulos indisponíveis (falta a permissão ship).', 'Modules unavailable (needs the ship grant).')}</p>{/if}
    {@const allMods = ((mods.commands?.list_modules?.result?.modules) ?? []) as any[]}
    {@const groups = [...new Set(allMods.map((m:any) => (m.group_name || m.category_name || $tr('Outros', 'Other'))))].sort((a:any,b:any)=>String(a).localeCompare(String(b)))}
    <div class="mod-groups">
      {#each groups as g}
        {@const items = allMods.filter((m:any) => (m.group_name || m.category_name || $tr('Outros', 'Other')) === g)}
        {@const on = items.filter((m:any)=>m.online).length}
        {@const power = items.reduce((s:number,m:any)=> s + (typeof m.power_draw==='number'?m.power_draw:0), 0)}
        <details class="mod-group" open={g==='Industry' || g==='Energy'}>
          <summary class="mod-group-head">
            <span class="chev">▸</span>
            <span class="gname">{g}</span>
            <span class="gcount">{items.length}</span>
            <span class="gmeta">{on} online{on !== items.length ? ` · ${items.length-on} offline` : ''}</span>
            <span class="gpower">{power ? power.toFixed(2) + ' MW' : ''}</span>
          </summary>
          <div class="mod-rows">
            {#each items as m}
              <div class="modline" class:mutedrow={!m.online}>
                <span class="mname">{m.name ?? m.type_name ?? m.module_id}</span>
                <span class="mstate" class:on={!!m.online} class:off={!m.online}>{m.online ? (m.active ? $tr('ativo', 'active') : 'online') : 'offline'}</span>
                <span class="mpower">{typeof m.power_draw==='number' ? m.power_draw.toFixed(2)+' MW' : ''}</span>
                <button class="ghost small" disabled={modsBusy} onclick={() => modAction('set_module_online', m.module_id, `${m.online ? $tr('Desligar', 'Set offline') : $tr('Ligar', 'Set online')} ${m.name ?? m.module_id}?`, {online: !m.online})}>{m.online ? $tr('Desligar', 'Set offline') : $tr('Ligar', 'Set online')}</button>
              </div>
            {/each}
          </div>
        </details>
      {:else}
        <p class="muted">{$tr('Nenhum módulo informado.', 'No modules reported.')}</p>
      {/each}
    </div>
  {/if}
</div>

<style>
  .group { display:flex; flex-direction:column; gap:10px }
  p { margin:0; font-size:12px; color:var(--muted) }
  .notice { color:var(--signal) }
  .warning { color:var(--warning) }
  .muted { color:var(--muted) }
  .mod-groups { display:flex; flex-direction:column; gap:6px }
  .mod-group { border:1px solid var(--rule); border-radius:6px; overflow:hidden; background:rgba(255,255,255,0.01) }
  .mod-group-head { display:flex; align-items:center; gap:10px; padding:10px 12px; cursor:pointer; list-style:none; color:var(--ink); font-size:12px }
  .mod-group-head::-webkit-details-marker { display:none }
  .chev { width:12px; color:var(--muted); transition:transform .12s }
  details[open] > .mod-group-head .chev { transform:rotate(90deg) }
  .gname { font-weight:600; letter-spacing:.03em; text-transform:uppercase }
  .gcount { color:var(--muted); min-width:24px }
  .gmeta { color:var(--muted); margin-left:auto }
  .gpower { color:var(--muted); min-width:84px; text-align:right; font-variant-numeric:tabular-nums }
  .mod-rows { border-top:1px solid var(--rule) }
  .modline { display:grid; grid-template-columns: minmax(0,1fr) auto auto; gap:10px; align-items:center; padding:8px 12px; border-bottom:1px solid var(--rule); font-size:12px }
  .modline:last-child { border-bottom:0 }
  .modline.mutedrow .mname { color:var(--muted) }
  .mname { color:var(--ink); overflow:hidden; text-overflow:ellipsis; white-space:nowrap }
  .mstate { text-transform:lowercase; color:var(--muted) }
  .mstate.on { color:var(--signal) }
  .mstate.off { color:var(--muted) }
  .mpower { color:var(--muted); text-align:right; font-variant-numeric:tabular-nums }
  .small { padding:4px 8px; font-size:11px }
  .mpower,.gpower { display:none }
</style>

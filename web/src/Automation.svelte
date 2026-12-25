<script lang="ts">
  import { visible } from './core'
  import { lang, said, tr } from './i18n'
  import CargoLimit from './CargoLimit.svelte'
  import StockRules from './StockRules.svelte'
  import { readAutomation, setAutomation, type Automation } from './automation'
  import Fold from './Fold.svelte'
  import Refuel from './Refuel.svelte'
  import Repair from './Repair.svelte'

  let auto = $state.raw<Automation>()
  let error = $state('')

  const text = {
    pt: {
      note: 'Roda no host: continua com a aba fechada. Quase tudo desliga quando o host reinicia.',
      care: 'Consumíveis', careHelp: 'Usa Thermal Salve, Psyche Inoculation e Phase Reagent quando o efeito arma, e Homeostatic Inoculation quando há ferimento. Fabrica o que faltar. Fica ligado mesmo após reiniciar.',
      keepEach: 'Manter de cada',
      cycle: 'Ciclo de mineração', cycleHelp: 'Minera e coleta. Com um piloto no raio (ou um NPC se aproximando a menos de 10 km), para os lasers, liga o Displacement Shield, coleta e refina. Desliga o shield só depois de 30 s sem ameaça, sem nada a coletar ou refinar. Termina com a carga cheia.',
      minutes: 'Duração em minutos (0 = até a carga encher)', mining: 'Minerando', shielded: 'Shield ligado', idle: 'Parado',
      refine: 'Auto-refino', refineHelp: 'Coleta jobs prontos e refina o minério da carga.',
      refineFilter: 'Só receitas com (vazio = todas)',
      stock: 'Estoque mínimo', stockHelp: 'Mantém a quantidade de cada item na carga, produzindo antes o insumo que faltar.',
      mine: 'Auto-mine', mineHelp: 'Pare a nave perto das rochas. Usa até dois lasers, tenta outra face antes de largar a rocha e recarrega a lente.',
      material: 'Preferir material (só vale para rochas já analisadas)',
      safety: 'Proteção do casco', hull: 'Pausar automações com casco abaixo de % (0 = nunca)', hullNow: 'Casco agora',
      mineFilter: 'Só asteroides com (vazio = todos)',
      collect: 'Coletar destroços e pedaços a até 2,5 km',
      alarm: 'Alarme de proximidade', alarmHelp: 'Toca para naves que não são suas e drones NPC no raio, ou qualquer um mirando em você. Rochas, carga, destroços e estruturas não contam.',
      overlay: 'Overlay no jogo', overlayHelp: 'Abra com o comando quartermaster overlay.', opacity: 'Opacidade',
      radius: 'Raio (km)', pause: 'Parar a mineração se houver ameaça (vale mesmo sem som)',
      clear: 'Sem ameaças', unknown: 'Sem leitura atual: não considere seguro', alert: 'ALERTA', off: 'Desligado',
      failed: 'Automação indisponível. Reinicie o host após atualizar.',
    },
    en: {
      note: 'Runs in the host: continues with the tab closed. Most of it turns off when the host restarts.',
      care: 'Consumables', careHelp: 'Uses Thermal Salve, Psyche Inoculation and Phase Reagent when the effect arms, and Homeostatic Inoculation when there is an injury. Prints what is missing. Stays on across restarts.',
      keepEach: 'Keep of each',
      cycle: 'Mining cycle', cycleHelp: 'Mines and collects. With a pilot in range (or an NPC closing in within 10 km) it stops the lasers, raises the Displacement Shield, collects and refines. The shield comes down only after 30 s with no threat and nothing left to collect or refine. Ends when the cargo is full.',
      minutes: 'Duration in minutes (0 = until cargo is full)', mining: 'Mining', shielded: 'Shield up', idle: 'Stopped',
      refine: 'Auto-refine', refineHelp: 'Collects finished jobs and refines the ore in cargo.',
      refineFilter: 'Only recipes containing (empty = all)',
      stock: 'Minimum stock', stockHelp: 'Keeps each item amount in cargo, making a missing input first.',
      mine: 'Auto-mine', mineHelp: 'Park near the rocks. Uses up to two lasers, tries another face before leaving a rock and reloads the lens.',
      material: 'Prefer material (only for rocks already analyzed)',
      safety: 'Hull protection', hull: 'Pause automations with hull below % (0 = never)', hullNow: 'Hull now',
      mineFilter: 'Only asteroids containing (empty = all)',
      collect: 'Collect wrecks and chunks within 2.5 km',
      alarm: 'Proximity alarm', alarmHelp: 'Sounds for ships that are not yours and NPC drones in range, or anyone targeting you. Rocks, cargo, wrecks and structures never count.',
      overlay: 'In-game overlay', overlayHelp: 'Open it with the quartermaster overlay command.', opacity: 'Opacity',
      radius: 'Radius (km)', pause: 'Stop mining when there is a threat (works with sound off)',
      clear: 'No threats', unknown: 'No current reading: do not treat as safe', alert: 'ALERT', off: 'Off',
      failed: 'Automation unavailable. Restart the host after updating.',
    },
  }
  let s = $derived(text[$lang === 'en' ? 'en' : 'pt'])

  $effect(() => {
    if (!$visible) return
    let stopped = false
    let timer: number
    async function poll() {
      try {
        const next = await readAutomation()
        if (!stopped) { auto = next; error = '' }
      } catch {
        if (!stopped) error = s.failed
      }
      if (!stopped) timer = window.setTimeout(poll, 2000)
    }
    void poll()
    return () => { stopped = true; clearTimeout(timer) }
  })

  async function send(change: Record<string, unknown>) {
    try {
      auto = await setAutomation(change)
      error = ''
    } catch (e) {
      error = e instanceof Error ? e.message : String(e)
    }
  }

</script>

{#if error}<p class="warning" role="alert">{error}</p>{/if}
{#if auto}
  <p class="note">{s.note}</p>
  <div class="cards">
    <Fold title={s.alarm} note={s[auto.alarm.state]} alert={auto.alarm.state === 'alert' || auto.alarm.state === 'unknown'}
      on={auto.enabled.alarm} change={alarm => send({ alarm })}>
      <p>{s.alarmHelp}</p>
      {@render radius(auto)}
      <label class="check"><input type="checkbox" checked={auto.enabled.stop_on_alarm} onchange={e => send({ stop_on_alarm: e.currentTarget.checked })} /> {s.pause}</label>
      <label class="check"><input type="checkbox" checked={auto.alarm_lines} onchange={e => send({ alarm_lines: e.currentTarget.checked })} /> {$tr('Linha vermelha no jogo até a ameaça', 'Red line in the game to the threat')}</label>
      {#if auto.messages.alarm_lines}<p class="warning">{$said(auto.messages.alarm_lines)}</p>{/if}
    </Fold>

    <Fold title={s.cycle} note={auto.enabled.cycle ? `${auto.phase === 'off' ? s.idle : s[auto.phase]}${auto.messages.cycle ? ` · ${auto.messages.cycle}` : ''}` : ''}
      alert={auto.phase === 'shielded'} on={auto.enabled.cycle} change={cycle => send({ cycle })}>
      <p>{s.cycleHelp}</p>
      {@render radius(auto)}
      <label class="field">{s.minutes}
        <input type="number" min="0" max="1440" value={auto.cycle_minutes}
          onchange={e => send({ cycle_minutes: Math.min(1440, Math.max(0, Math.round(e.currentTarget.valueAsNumber || 0))) })} />
      </label>
    </Fold>

    <Fold title={s.mine} note={auto.messages.mine} on={auto.enabled.mine} change={mine => send({ mine })}>
      <p>{s.mineHelp}</p>
      <label class="field">{s.mineFilter}
        <input value={auto.mine_filter} onchange={e => send({ mine_filter: e.currentTarget.value })} />
      </label>
      <label class="field">{s.material}
        <input value={auto.mine_material} onchange={e => send({ mine_material: e.currentTarget.value })} />
      </label>
      <CargoLimit feature="mine" limits={auto.cargo_limit} {send} />
    </Fold>

    <Fold title={s.collect} note={auto.messages.collect} on={auto.enabled.collect} change={collect => send({ collect })}>
      <CargoLimit feature="collect" limits={auto.cargo_limit} {send} />
    </Fold>

    <Fold title={s.refine} note={$said(auto.messages.refine)} on={auto.enabled.refine} change={refine => send({ refine })}>
      <p>{s.refineHelp}</p>
      <label class="field">{s.refineFilter}
        <input value={auto.refine_filter} onchange={e => send({ refine_filter: e.currentTarget.value })} />
      </label>
      <CargoLimit feature="refine" limits={auto.cargo_limit} {send} />
    </Fold>

    <Fold title={s.stock} note={$said(auto.messages.stock)} on={auto.enabled.stock} change={stock => send({ stock })}>
      <p>{s.stockHelp}</p>
      <StockRules {auto} {send} />
      <CargoLimit feature="stock" limits={auto.cargo_limit} {send} />
    </Fold>

    <Fold title={s.care} note={auto.messages.care} on={auto.enabled.care} change={care => send({ care })}>
      <p>{s.careHelp}</p>
      <label class="field">{s.keepEach}
        <input type="number" min="1" max="100" value={auto.care_keep}
          onchange={e => send({ care_keep: Math.min(100, Math.max(1, Math.round(e.currentTarget.valueAsNumber || 5))) })} />
      </label>
      {#each ['Thermal Salve', 'Psyche Inoculation', 'Phase Reagent', 'Homeostatic Inoculation'] as name (name)}
        <p>{name} <small>{auto.stock_status[name] ?? ''}</small></p>
      {/each}
    </Fold>

    <Refuel {auto} {send} />

    <Repair {auto} {send} />

    <Fold title={s.safety} note={auto.held || (auto.hull !== null ? `${s.hullNow}: ${auto.hull}%` : '')} alert={!!auto.held}>
      <label class="field">{s.hull}
        <input type="number" min="0" max="99" value={auto.hull_min}
          onchange={e => send({ hull_min: Math.min(99, Math.max(0, Math.round(e.currentTarget.valueAsNumber || 0))) })} />
      </label>
    </Fold>

    <Fold title={s.overlay}>
      <p>{s.overlayHelp}</p>
      <label class="field">{s.opacity} ({auto.overlay_opacity}%)
        <input type="range" min="40" max="100" value={auto.overlay_opacity}
          onchange={e => send({ overlay_opacity: Number(e.currentTarget.value) })} />
      </label>
    </Fold>
  </div>
{/if}

{#snippet radius(state: Automation)}
  <label class="field">{s.radius}
    <input type="number" min="1" max="10000" value={state.alarm_radius_m / 1000}
      onchange={e => send({ alarm_radius_m: Math.round(e.currentTarget.valueAsNumber * 1000) })} />
  </label>
{/snippet}

<style>
  .cards { display:flex; flex-direction:column; gap:8px }
  p { margin:0 }
  .field { display:flex; flex-direction:column; gap:4px; color:var(--ink); min-width:0 }
  .field input { font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); border-radius:6px; padding:6px 8px; min-height:38px; width:100% }
  .field input[type=number] { width:120px }
  .check { display:flex; gap:8px; align-items:flex-start; color:var(--ink) }
  small { color:var(--signal) }
  .warning { color:var(--warning) }
  .note { margin-bottom:10px }
</style>

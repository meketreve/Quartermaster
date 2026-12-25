<script lang="ts">
  import type { Automation } from './automation'
  import Fold from './Fold.svelte'
  import { said, tr } from './i18n'

  let { auto, send }: {
    auto: Automation | null | undefined
    send: (change: Record<string, unknown>) => unknown
  } = $props()
</script>

<Fold title={$tr('Auto-abastecer', 'Auto-refuel')} note={auto?.enabled.refuel ? $said(auto.messages.refuel) : ''} on={auto?.enabled.refuel} change={refuel => send({ refuel })}>
  <p>{$tr('Enche o tanque com o combustível da carga quando ele fica abaixo do nível. Confere uma vez por minuto e fica ligado mesmo após reiniciar.', 'Fills the tank from the cargo when it drops below the level. Checks once a minute and stays on across restarts.')}</p>
  <label>{$tr('Abastecer abaixo de %', 'Refuel below %')}
    <input type="number" min="1" max="95" value={auto?.refuel_min ?? 50}
      onchange={e => send({ refuel_min: Math.min(95, Math.max(1, Math.round(e.currentTarget.valueAsNumber || 50))) })} />
  </label>
  <label>{$tr('Só combustível com (vazio = o que houver mais)', 'Only fuel containing (empty = whichever there is most of)')}
    <input value={auto?.refuel_filter ?? ''} onchange={e => send({ refuel_filter: e.currentTarget.value })} />
  </label>
</Fold>

<style>
  p { margin:0 }
  label { display:flex; flex-direction:column; gap:4px; color:var(--ink); min-width:0 }
  input { font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); border-radius:6px; padding:6px 8px; min-height:38px; width:100% }
  input[type=number] { width:120px }
</style>

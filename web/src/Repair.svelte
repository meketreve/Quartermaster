<script lang="ts">
  import type { Automation } from './automation'
  import Fold from './Fold.svelte'
  import { said, tr } from './i18n'

  let { auto, send }: {
    auto: Automation | null | undefined
    send: (change: Record<string, unknown>) => unknown
  } = $props()
</script>

<Fold title={$tr('Auto-reparo', 'Auto-repair')} note={auto?.enabled.repair ? $said(auto.messages.repair) : ''} on={auto?.enabled.repair} change={repair => send({ repair })}>
  <p>{$tr('Liga a Section Repair Unit (SRU) quando o casco fica abaixo do nível e desliga quando ele está inteiro. O jogo não deixa a SRU funcionar com o Displacement Shield ativo: nesse caso, espera ele baixar. Fica ligado mesmo após reiniciar.', 'Starts the Section Repair Unit (SRU) when the hull drops below the level and stops it once the hull is whole. The game does not let the SRU run behind the Displacement Shield: it then waits for the shield to come down. Stays on across restarts.')}</p>
  <label>{$tr('Reparar abaixo de %', 'Repair below %')}
    <input type="number" min="1" max="95" value={auto?.repair_min ?? 70}
      onchange={e => send({ repair_min: Math.min(95, Math.max(1, Math.round(e.currentTarget.valueAsNumber || 70))) })} />
  </label>
</Fold>

<style>
  p { margin:0 }
  label { display:flex; flex-direction:column; gap:4px; color:var(--ink); min-width:0 }
  input { font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); border-radius:6px; padding:6px 8px; min-height:38px; width:120px }
</style>

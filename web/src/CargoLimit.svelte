<script lang="ts">
  import { lang } from './i18n'
  import type { Limited } from './automation'

  let { feature, limits, send }: {
    feature: Limited
    limits: Record<Limited, number> | undefined
    send: (change: Record<string, unknown>) => unknown
  } = $props()

  function save(input: HTMLInputElement) {
    const value = Math.min(100, Math.max(10, Math.round(input.valueAsNumber || 90)))
    input.value = String(value)
    void send({ cargo_limit: { [feature]: value } })
  }
</script>

<label title={$lang === 'en' ? '100 = no limit' : '100 = sem limite'}>
  {$lang === 'en' ? 'Run while cargo is below' : 'Ativo enquanto a carga for menor que'}
  <span><input type="number" min="10" max="100" step="5" value={limits?.[feature] ?? 90} disabled={!limits}
    onchange={e => save(e.currentTarget)} /> %</span>
</label>

<style>
  label { display:flex; justify-content:space-between; align-items:center; gap:8px; color:var(--ink) }
  span { display:flex; align-items:center; gap:4px; flex-shrink:0 }
  input { width:68px; font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); padding:4px 6px }
</style>

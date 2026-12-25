<script lang="ts">
  import { Workspace } from './core'
  import Guide from './Guide.svelte'
  import { tr } from './i18n'
  import Alerts from './ops/Alerts.svelte'
  import Ship from './ops/Ship.svelte'
  import Combat from './ops/Combat.svelte'
  import Storage from './ops/Storage.svelte'
  import Records from './ops/Records.svelte'
  import Fleet from './ops/Fleet.svelte'
  import Social from './ops/Social.svelte'
  import Build from './ops/Build.svelte'

  // Four panels fit the shared bar; each one stacks related instruments.
  const panels = ['Ship', 'Cargo', 'Social', 'Assets'] as const
</script>

<Workspace label="Ops" {panels} startClosed>
  {#snippet children()}
    <div class="scroll canvas">
      <section><h2>{$tr('Linha até o alvo', 'Line to a target')}</h2><Guide /></section>
      <Alerts />
    </div>
  {/snippet}
  {#snippet readings()}
    <span></span>
  {/snippet}
  {#snippet details(panel)}
    <div class="scroll panel">
      {#if panel === 'Ship'}<Ship /><hr /><Combat />
      {:else if panel === 'Cargo'}<Records /><hr /><Storage />
      {:else if panel === 'Social'}<Fleet /><hr /><Social />
      {:else}<Build />{/if}
    </div>
  {/snippet}
</Workspace>

<style>
  .canvas { height:100%; min-height:0; padding:16px 20px }
  section { max-width:640px; margin-bottom:24px }
  h2 { font-size:15px; margin:0 0 10px }
  .panel { flex:1; min-height:0; padding:12px; display:flex; flex-direction:column; gap:10px }
  .panel > :global(*) { flex-shrink:0 }
  hr { width:100%; border:0; border-top:1px solid var(--rule) }
</style>

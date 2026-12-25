<script lang="ts">
  import { onMount } from 'svelte'
  import { lang } from '../i18n'
  import { read, act } from '../ops'
  import { obj, pick, rows, rest, type Obj } from './loose'

  const t = (pt: string, en: string) => ($lang === 'en' ? en : pt)

  let busy = $state(false)
  let errors = $state<string[]>([])
  let fleet = $state<Obj>({})
  let structure = $state<Obj>({})
  let adverts = $state<Obj[]>([])
  let requests = $state<Obj[]>([])
  let broadcasts = $state<Obj[]>([])
  let nearby = $state<Obj[]>([])
  let found = $state<Obj[]>([])
  let moves = $state<Record<string, Obj[]>>({})
  let names = $state<Record<string, string>>({})
  let search = $state('')
  let ball = $state('')
  let distance = $state(0)
  let tag = $state('1')
  let advert = $state({ name: '', description: '', needs_approval: true, public: false, tribe: true })

  const inFleet = $derived(pick(fleet, 'fleet_id') !== undefined)
  const members = $derived(rows(fleet.members))
  const invited = $derived(Object.entries(fleet).some(([k, v]) => k.includes('invit') && !!v))
  const wings = $derived(rows(structure, 'wings'))
  const target = $derived(nearby.find(o => String(o.ball_id) === ball)?.ball_id)

  const tags = [...'0123456789ABCDEFGHIJXYZ']
  const calls: [string, string, string][] = [
    ['enemy_spotted', 'Inimigo avistado', 'Enemy spotted'], ['need_backup', 'Preciso de apoio', 'Need backup'],
    ['hold_position', 'Manter posição', 'Hold position'], ['in_position', 'Em posição', 'In position'],
    ['heal_armor', 'Reparar blindagem', 'Heal armor'], ['heal_shield', 'Reparar escudo', 'Heal shield'],
    ['heal_capacitor', 'Energia', 'Capacitor'], ['jump_beacon', 'Farol de salto', 'Jump beacon'],
    ['location', 'Minha posição', 'My location'],
  ]
  const aimed: [string, string, string][] = [
    ['target', 'Atacar alvo', 'Target'], ['warp_to', 'Warp para', 'Warp to'],
    ['align_to', 'Alinhar a', 'Align to'], ['jump_to', 'Saltar (stargate)', 'Jump to (gate)'],
  ]

  async function get(command: string, args: Obj = {}) {
    const reply = await read(command, args)
    if (!reply.ok) errors.push(`${command}: ${reply.error}`)
    return reply.ok ? reply.result : undefined
  }

  async function load() {
    busy = true
    errors = []
    moves = {}
    try {
      fleet = obj(await get('get_fleet'))
      adverts = rows(await get('list_fleet_adverts'), 'adverts', 'fleets')
      if (pick(fleet, 'fleet_id') !== undefined) {
        structure = obj(await get('get_fleet_structure'))
        broadcasts = rows(await get('list_fleet_broadcasts'), 'broadcasts')
        requests = rows(await get('list_fleet_join_requests'), 'requests', 'join_requests')
        nearby = rows(await get('list_nearby'), 'objects')
      } else {
        structure = {}
        broadcasts = []
        requests = []
      }
    } catch (e) { errors.push(String(e)) }
    busy = false
  }

  async function run(label: string, command: string, args: Obj = {}) {
    if (!confirm(`${label}?`)) return
    busy = true
    try {
      const reply = await act(command, args)
      await load()
      if (!reply.ok) errors.push(`${command}: ${reply.error}`)
    } catch (e) { errors.push(String(e)); busy = false }
  }

  async function find() {
    errors = []
    found = rows(await get('find_character', { name: search.trim() }), 'characters', 'matches', 'results')
  }

  async function loadMoves(id: unknown) {
    moves[String(id)] = rows(await get('list_fleet_moves', { character_id: id }), 'moves')
  }

  const who = (o: Obj) => String(pick(o, 'name', 'character_name', 'character_id') ?? '?')

  onMount(load)
</script>

<header><b>{t('Frota', 'Fleet')}</b><button disabled={busy} onclick={load}>{t('Atualizar', 'Refresh')}</button></header>
{#each errors as error}<p class="warning">{error}</p>{/each}

<fieldset disabled={busy}>
  {#if invited}
    <div class="buttons">
      <span>{t('Convite de frota pendente', 'Fleet invitation waiting')}</span>
      <button onclick={() => run(t('Aceitar convite', 'Accept invitation'), 'respond_fleet_invite', { accept: true })}>{t('Aceitar', 'Accept')}</button>
      <button onclick={() => run(t('Recusar convite', 'Decline invitation'), 'respond_fleet_invite', { accept: false })}>{t('Recusar', 'Decline')}</button>
    </div>
  {/if}

  {#if !inFleet}
    <p>{t('Você não está numa frota.', 'You are not in a fleet.')}</p>
    <button onclick={() => run(t('Criar frota', 'Create fleet'), 'create_fleet')}>{t('Criar frota', 'Create fleet')}</button>
  {:else}
    <div class="buttons">
      <button onclick={() => run(t('Sair da frota', 'Leave fleet'), 'leave_fleet')}>{t('Sair da frota', 'Leave fleet')}</button>
      <button onclick={() => run(t('Reagrupar a frota na minha nave', 'Regroup the fleet on my ship'), 'regroup_fleet')}>{t('Reagrupar', 'Regroup')}</button>
      <button onclick={() => run(t('Seguir warps da frota', 'Follow fleet warps'), 'set_takes_fleet_warp', { takes: true })}>{t('Seguir warp', 'Take warp')}</button>
      <button onclick={() => run(t('Ignorar warps da frota', 'Ignore fleet warps'), 'set_takes_fleet_warp', { takes: false })}>{t('Ignorar warp', 'Ignore warp')}</button>
    </div>

    <details open>
      <summary>{t('Membros', 'Members')} ({members.length})</summary>
      {#each members as m}
        {@const id = m.character_id}
        <div class="item">
          <b>{who(m)}</b> <small>{m.role ?? ''}{String(id) === String(fleet.boss_id) ? ' · boss' : ''}</small>
          <div class="buttons">
            <button onclick={() => run(`${t('Warp até', 'Warp to')} ${who(m)}`, 'warp_to_member', { character_id: id })}>Warp</button>
            <button onclick={() => run(`${t('Passar liderança para', 'Make leader:')} ${who(m)}`, 'make_fleet_leader', { character_id: id })}>{t('Líder', 'Leader')}</button>
            <button onclick={() => run(`${t('Expulsar', 'Kick')} ${who(m)}`, 'kick_fleet_member', { character_id: id })}>{t('Expulsar', 'Kick')}</button>
            <button onclick={() => loadMoves(id)}>{t('Mover…', 'Move…')}</button>
          </div>
          {#each moves[String(id)] ?? [] as move}
            <button onclick={() => run(`${t('Mover', 'Move')} ${who(m)}: ${rest(move)}`, 'move_fleet_member',
              { character_id: id, role: move.role, wing_id: move.wing_id ?? 0, squad_id: move.squad_id ?? 0 })}>{rest(move)}</button>
          {/each}
        </div>
      {/each}
    </details>

    <details>
      <summary>{t('Alas e esquadrões', 'Wings and squads')}</summary>
      <div class="buttons">
        <button onclick={() => run(t('Criar ala', 'Create wing'), 'create_wing')}>{t('Criar ala', 'New wing')}</button>
        <button onclick={() => run(t('Limpar watchlist', 'Clear watchlist'), 'clear_watchlist')}>{t('Limpar watchlist', 'Clear watchlist')}</button>
        <button onclick={() => run(t('Remover entrada automática em esquadrão', 'Remove auto-join squad'), 'set_auto_join_squad', { squad_id: 0 })}>{t('Sem auto-entrada', 'No auto-join')}</button>
      </div>
      {#each wings as wing}
        {@const wid = pick(wing, 'wing_id', 'id')}
        <div class="item">
          <b>{pick(wing, 'name') ?? wid}</b>
          <div class="buttons">
            <input aria-label={t('Novo nome da ala', 'New wing name')} placeholder={t('Novo nome', 'New name')} bind:value={names[`w${wid}`]} />
            <button disabled={!names[`w${wid}`]?.trim()} onclick={() => run(t('Renomear ala', 'Rename wing'), 'rename_wing', { wing_id: wid, name: names[`w${wid}`].trim() })}>{t('Renomear', 'Rename')}</button>
            <button onclick={() => run(t('Criar esquadrão', 'Create squad'), 'create_squad', { wing_id: wid })}>{t('Criar esquadrão', 'New squad')}</button>
          </div>
          {#each rows(wing.squads) as squad}
            {@const sid = pick(squad, 'squad_id', 'id')}
            <div class="item">
              <span>{pick(squad, 'name') ?? sid}</span>
              <div class="buttons">
                <input aria-label={t('Novo nome do esquadrão', 'New squad name')} placeholder={t('Novo nome', 'New name')} bind:value={names[`s${sid}`]} />
                <button disabled={!names[`s${sid}`]?.trim()} onclick={() => run(t('Renomear esquadrão', 'Rename squad'), 'rename_squad', { squad_id: sid, name: names[`s${sid}`].trim() })}>{t('Renomear', 'Rename')}</button>
                <button onclick={() => run(t('Novos membros entram neste esquadrão', 'New members join this squad'), 'set_auto_join_squad', { squad_id: sid })}>Auto</button>
                <button onclick={() => run(t('Pôr esquadrão na watchlist', 'Add squad to watchlist'), 'watch_squad', { squad_id: sid })}>{t('Observar', 'Watch')}</button>
              </div>
            </div>
          {/each}
        </div>
      {/each}
    </details>

    <details>
      <summary>{t('Comandos de frota', 'Fleet calls')}</summary>
      <div class="buttons">
        {#each calls as [kind, pt, en]}
          <button onclick={() => run(`Broadcast: ${t(pt, en)}`, 'fleet_broadcast', { kind })}>{t(pt, en)}</button>
        {/each}
      </div>
      <label>{t('Objeto próximo', 'Nearby object')}
        <select bind:value={ball}>
          <option value="">—</option>
          {#each nearby as o}<option value={String(o.ball_id)}>{pick(o, 'name', 'type_name') ?? o.ball_id} · {o.type_name ?? ''}</option>{/each}
        </select>
      </label>
      <div class="buttons">
        {#each aimed as [kind, pt, en]}
          <button disabled={target === undefined} onclick={() => run(`Broadcast: ${t(pt, en)}`, 'fleet_broadcast', { kind, ball_id: target })}>{t(pt, en)}</button>
        {/each}
      </div>
      <div class="buttons">
        <select aria-label={t('Distância do warp', 'Warp distance')} bind:value={distance}>
          {#each [0, 10000, 20000, 50000, 100000] as d}<option value={d}>{d / 1000} km</option>{/each}
        </select>
        <button disabled={target === undefined} onclick={() => run(t('Levar a FROTA em warp até o objeto', 'Warp the whole FLEET to the object'), 'warp_fleet_to', { ball_id: target, distance })}>{t('Warp da frota', 'Fleet warp')}</button>
        <select aria-label="Tag" bind:value={tag}>{#each tags as x}<option>{x}</option>{/each}</select>
        <button disabled={target === undefined} onclick={() => run(`Tag ${tag}`, 'tag_target', { ball_id: target, tag })}>{t('Marcar', 'Tag')}</button>
        <button disabled={target === undefined} onclick={() => run(t('Remover marca', 'Untag'), 'tag_target', { ball_id: target, tag: '' })}>{t('Desmarcar', 'Untag')}</button>
      </div>
      {#each broadcasts.slice(0, 15) as b}<p>{rest(b, 'time')}</p>{/each}
    </details>

    <details>
      <summary>{t('Pedidos de entrada', 'Join requests')} ({requests.length})</summary>
      {#each requests as r}
        <div class="buttons">
          <span>{who(r)}</span>
          <button onclick={() => run(`${t('Aceitar', 'Accept')} ${who(r)}`, 'answer_fleet_join_request', { character_id: r.character_id, accept: true })}>{t('Aceitar', 'Accept')}</button>
          <button onclick={() => run(`${t('Recusar', 'Reject')} ${who(r)}`, 'answer_fleet_join_request', { character_id: r.character_id, accept: false })}>{t('Recusar', 'Reject')}</button>
        </div>
      {/each}
    </details>

    <details>
      <summary>{t('Convidar piloto', 'Invite pilot')}</summary>
      <form class="buttons" onsubmit={e => { e.preventDefault(); void find() }}>
        <input aria-label={t('Nome do piloto', 'Pilot name')} placeholder={t('Nome (3+ letras)', 'Name (3+ letters)')} bind:value={search} />
        <button disabled={search.trim().length < 3}>{t('Buscar', 'Search')}</button>
      </form>
      {#each found as c}
        <div class="buttons">
          <span>{who(c)}</span>
          <button onclick={() => run(`${t('Convidar', 'Invite')} ${who(c)}`, 'invite_to_fleet', { character_id: c.character_id })}>{t('Convidar', 'Invite')}</button>
        </div>
      {/each}
    </details>

    <details>
      <summary>{t('Anúncio no Fleet Finder', 'Fleet Finder advert')}</summary>
      <input aria-label={t('Nome do anúncio', 'Advert name')} placeholder={t('Nome', 'Name')} bind:value={advert.name} />
      <input aria-label={t('Descrição', 'Description')} placeholder={t('Descrição', 'Description')} bind:value={advert.description} />
      <label><input type="checkbox" bind:checked={advert.needs_approval} /> {t('Exige aprovação', 'Needs approval')}</label>
      <label><input type="checkbox" bind:checked={advert.tribe} /> {t('Aberta à tribo', 'Open to tribe')}</label>
      <label><input type="checkbox" bind:checked={advert.public} /> {t('Pública', 'Public')}</label>
      <div class="buttons">
        <button disabled={!advert.name.trim()} onclick={() => run(t('Publicar anúncio', 'Publish advert'), 'advertise_fleet', { ...advert, name: advert.name.trim() })}>{t('Publicar', 'Publish')}</button>
        <button onclick={() => run(t('Remover anúncio', 'Remove advert'), 'remove_fleet_advert')}>{t('Remover', 'Remove')}</button>
      </div>
    </details>
  {/if}

  <details open={!inFleet}>
    <summary>{t('Frotas abertas', 'Open fleets')} ({adverts.length})</summary>
    {#each adverts as a}
      <div class="item">
        <b>{a.name ?? a.fleet_id}</b>
        <p>{rest(a, 'name', 'fleet_id')}</p>
        {#if !inFleet}
          <button onclick={() => run(`${t('Entrar na frota', 'Join fleet')} ${a.name ?? ''}`, 'apply_to_fleet', { fleet_id: a.fleet_id })}>{t('Entrar', 'Join')}</button>
        {/if}
      </div>
    {/each}
  </details>
</fieldset>

<style>
  header, .buttons { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin:4px 0 }
  header { justify-content:space-between }
  fieldset { border:0; padding:0; margin:0; min-width:0 }
  .item { border-bottom:1px solid var(--rule); padding:6px 0; overflow-wrap:anywhere }
  p { margin:4px 0; color:var(--muted); overflow-wrap:anywhere }
  p.warning { color:var(--warning) }
  input:not([type=checkbox]), select { min-width:0; max-width:100%; font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); padding:6px }
  details > input, label select { display:block; width:100%; margin:4px 0 }
  label { display:block }
</style>

<script lang="ts">
  import { onMount } from 'svelte'
  import { lang } from '../i18n'
  import { read, act } from '../ops'
  import { obj, pick, rows, rest, type Obj } from './loose'

  const t = (pt: string, en: string) => ($lang === 'en' ? en : pt)

  let busy = $state(false)
  let errors = $state<string[]>([])
  let objectives = $state<Obj[]>([])
  let tribe = $state<Obj>({})
  let members = $state<Obj[]>([])
  let applications = $state<Obj>({})
  let titles = $state<Obj[]>([])
  let expulsions = $state<Obj[]>([])
  let book = $state<Obj>({})
  let found = $state<Obj[]>([])
  let search = $state('')
  let details = $state({ description: '', url: '', applications: true })
  let tribeId = $state('')
  let application = $state('')
  let label = $state('')
  let renames = $state<Record<string, string>>({})
  let chosen = $state<Record<string, string>>({})

  // An NPC tribe has no member list, titles or expulsions.
  const npc = $derived(!!pick(tribe, 'npc', 'is_npc', 'npc_tribe'))
  const contacts = $derived(rows(book.contacts))
  const labels = $derived(rows(book.labels))
  const tribeContacts = $derived(rows(book.tribe_contacts))
  const blocked = $derived(rows(book.blocked))

  async function get(command: string, args: Obj = {}) {
    const reply = await read(command, args)
    if (!reply.ok) errors.push(`${command}: ${reply.error}`)
    return reply.ok ? reply.result : undefined
  }

  async function load() {
    busy = true
    errors = []
    try {
      objectives = rows(await get('list_objectives'), 'objectives')
      tribe = obj(await get('get_tribe'))
      details = {
        description: String(tribe.description ?? ''), url: String(tribe.url ?? ''),
        applications: !!pick(tribe, 'applications', 'takes_applications', 'accepts_applications'),
      }
      applications = obj(await get('list_tribe_applications'))
      book = obj(await get('list_contacts'))
      const player = !pick(tribe, 'npc', 'is_npc', 'npc_tribe')
      members = player ? rows(await get('list_tribe_members'), 'members') : []
      titles = player ? rows(await get('list_tribe_titles'), 'titles') : []
      // Directors only; a refusal is normal.
      const queue = player ? await read('list_tribe_pending_expulsions') : null
      expulsions = queue?.ok ? rows(queue.result, 'pending', 'expulsions') : []
    } catch (e) { errors.push(String(e)) }
    busy = false
  }

  async function run(text: string, command: string, args: Obj = {}) {
    if (!confirm(`${text}?`)) return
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

  const who = (o: Obj) => String(pick(o, 'name', 'character_name', 'applicant_name', 'applicant', 'character_id') ?? '?')

  onMount(load)
</script>

<header><b>Social</b><button disabled={busy} onclick={load}>{t('Atualizar', 'Refresh')}</button></header>
{#each errors as error}<p class="warning">{error}</p>{/each}

<fieldset disabled={busy}>
  <details open>
    <summary>{t('Missão atual / objetivos', 'Current mission / objectives')}</summary>
    {#if !objectives.length}<p>{t('Nenhum objetivo.', 'No objectives.')}</p>{/if}
    {#each objectives as o}
      <div class="item">
        <b>{o.completed ? '✓ ' : ''}{o.title ?? o.key}</b>
        <p>{o.description ?? ''}</p>
        {#each rows(o.tasks) as task}
          <div>{pick(task, 'done', 'completed') ? '✓' : '○'} {pick(task, 'title', 'text', 'description', 'name', 'label') ?? ''} <small>{task.value ?? ''} {task.keys ?? ''}</small></div>
        {/each}
        {#if !o.completed}
          <button onclick={() => run(`${t('Pular objetivo', 'Skip objective')}: ${o.title ?? o.key}`, 'skip_objective', { key: o.key })}>{t('Pular', 'Skip')}</button>
        {/if}
      </div>
    {/each}
    <div class="buttons">
      <button onclick={() => run(t('Pular o tutorial inteiro', 'Skip the whole tutorial'), 'skip_tutorial')}>{t('Pular tutorial', 'Skip tutorial')}</button>
      <button onclick={() => run(t('Recomeçar o tutorial', 'Restart the tutorial'), 'restart_tutorial')}>{t('Recomeçar tutorial', 'Restart tutorial')}</button>
    </div>
  </details>

  <details>
    <summary>{t('Buscar piloto', 'Find pilot')}</summary>
    <form class="buttons" onsubmit={e => { e.preventDefault(); void find() }}>
      <input aria-label={t('Nome do piloto', 'Pilot name')} placeholder={t('Nome (3+ letras)', 'Name (3+ letters)')} bind:value={search} />
      <button disabled={search.trim().length < 3}>{t('Buscar', 'Search')}</button>
    </form>
    {#each found as c}
      {@const id = c.character_id}
      <div class="item">
        <b>{who(c)}</b>
        <div class="buttons">
          <button onclick={() => run(`${t('Adicionar contato', 'Add contact')} ${who(c)}`, 'add_contact', { character_id: id })}>{t('+ Contato', '+ Contact')}</button>
          <button onclick={() => run(`${t('Observar', 'Watch')} ${who(c)}`, 'add_contact', { character_id: id, watchlist: true })}>+ Watchlist</button>
          <button onclick={() => run(`${t('Bloquear', 'Block')} ${who(c)}`, 'block_contact', { character_id: id, blocked: true })}>{t('Bloquear', 'Block')}</button>
          <button onclick={() => run(`${t('Convidar para a tribo', 'Invite to tribe')} ${who(c)}`, 'send_tribe_invitation', { character_id: id })}>{t('Convidar p/ tribo', 'Invite to tribe')}</button>
          <button onclick={() => run(`${t('Contato da tribo', 'Tribe contact')}: ${who(c)}`, 'set_tribe_contact', { character_id: id, add: true })}>{t('+ Contato da tribo', '+ Tribe contact')}</button>
        </div>
      </div>
    {/each}
  </details>

  <details>
    <summary>{t('Contatos', 'Contacts')} ({contacts.length})</summary>
    <div class="buttons">
      <input aria-label={t('Nova etiqueta', 'New label')} placeholder={t('Nova etiqueta', 'New label')} maxlength="40" bind:value={label} />
      <button disabled={!label.trim()} onclick={() => run(`${t('Criar etiqueta', 'Create label')} ${label}`, 'manage_contact_labels', { action: 'create', name: label.trim() })}>{t('Criar', 'Create')}</button>
    </div>
    {#each labels as l}
      {@const lid = pick(l, 'label_id', 'id')}
      <div class="buttons">
        <span>{l.name ?? lid}</span>
        <input aria-label={t('Novo nome da etiqueta', 'New label name')} placeholder={t('Novo nome', 'New name')} maxlength="40" bind:value={renames[String(lid)]} />
        <button disabled={!renames[String(lid)]?.trim()} onclick={() => run(t('Renomear etiqueta', 'Rename label'), 'manage_contact_labels', { action: 'rename', label_id: lid, name: renames[String(lid)].trim() })}>{t('Renomear', 'Rename')}</button>
        <button onclick={() => run(`${t('Excluir etiqueta', 'Delete label')} ${l.name ?? ''}`, 'manage_contact_labels', { action: 'delete', label_id: lid })}>{t('Excluir', 'Delete')}</button>
      </div>
    {/each}
    {#each contacts as c}
      {@const id = c.character_id}
      <div class="item">
        <b>{who(c)}</b> <small>{rest(c, 'name', 'character_id')}</small>
        <div class="buttons">
          <button onclick={() => run(`${t('Alterar watchlist de', 'Change watchlist for')} ${who(c)}`, 'edit_contact', { character_id: id, watchlist: !pick(c, 'watchlist', 'on_watchlist') })}>
            {pick(c, 'watchlist', 'on_watchlist') ? t('Deixar de observar', 'Unwatch') : t('Observar', 'Watch')}</button>
          <button onclick={() => run(`${t('Remover contato', 'Remove contact')} ${who(c)}`, 'remove_contact', { character_id: id })}>{t('Remover', 'Remove')}</button>
          <button onclick={() => run(`${t('Bloquear', 'Block')} ${who(c)}`, 'block_contact', { character_id: id, blocked: true })}>{t('Bloquear', 'Block')}</button>
          {#if labels.length}
            <select aria-label={t('Etiqueta', 'Label')} bind:value={chosen[String(id)]}>
              <option value={undefined}>{t('Etiqueta…', 'Label…')}</option>
              {#each labels as l}<option value={String(pick(l, 'label_id', 'id'))}>{l.name}</option>{/each}
            </select>
            <button disabled={!chosen[String(id)]} onclick={() => run(t('Aplicar etiqueta', 'Assign label'), 'manage_contact_labels', { action: 'assign', label_id: chosen[String(id)], character_ids: [id] })}>{t('Aplicar', 'Assign')}</button>
            <button disabled={!chosen[String(id)]} onclick={() => run(t('Tirar etiqueta', 'Remove label'), 'manage_contact_labels', { action: 'remove', label_id: chosen[String(id)], character_ids: [id] })}>{t('Tirar', 'Unassign')}</button>
          {/if}
        </div>
      </div>
    {/each}
    {#if tribeContacts.length}<h4>{t('Contatos da tribo', 'Tribe contacts')}</h4>{/if}
    {#each tribeContacts as c}
      <div class="buttons"><span>{who(c)}</span>
        <button onclick={() => run(`${t('Remover contato da tribo', 'Remove tribe contact')} ${who(c)}`, 'set_tribe_contact', { character_id: c.character_id, add: false })}>{t('Remover', 'Remove')}</button></div>
    {/each}
    {#if blocked.length}<h4>{t('Bloqueados', 'Blocked')}</h4>{/if}
    {#each blocked as c}
      <div class="buttons"><span>{who(c)}</span>
        <button onclick={() => run(`${t('Desbloquear', 'Unblock')} ${who(c)}`, 'block_contact', { character_id: c.character_id, blocked: false })}>{t('Desbloquear', 'Unblock')}</button></div>
    {/each}
  </details>

  <details>
    <summary>{t('Tribo', 'Tribe')}: {pick(tribe, 'name') ?? '—'}</summary>
    <p>{rest(tribe, 'name', 'description', 'offers', 'roles')}</p>
    <p>{tribe.description ?? ''}</p>
    {#if !npc}
      <input aria-label={t('Descrição da tribo', 'Tribe description')} placeholder={t('Descrição', 'Description')} bind:value={details.description} />
      <input aria-label="URL" placeholder="URL" bind:value={details.url} />
      <label><input type="checkbox" bind:checked={details.applications} /> {t('Aceita candidaturas', 'Takes applications')}</label>
      <button onclick={() => run(t('Salvar dados da tribo (diretor)', 'Save tribe details (director)'), 'edit_tribe_details', { ...details })}>{t('Salvar', 'Save')}</button>
    {/if}

    <h4>{t('Candidaturas', 'Applications')}</h4>
    {#each rows(applications.tribe) as a}
      <div class="item"><b>{who(a)}</b> <small>{a.status}</small><p>{a.text ?? ''}</p>
        {#if a.status === 'applied'}
          <div class="buttons">
            <button onclick={() => run(`${t('Aceitar', 'Accept')} ${who(a)}`, 'answer_tribe_application', { application_id: a.application_id, answer: 'accept' })}>{t('Aceitar', 'Accept')}</button>
            <button onclick={() => run(`${t('Recusar', 'Reject')} ${who(a)}`, 'answer_tribe_application', { application_id: a.application_id, answer: 'reject' })}>{t('Recusar', 'Reject')}</button>
          </div>
        {/if}
      </div>
    {/each}
    {#each rows(applications.mine) as a}
      <div class="item"><span>{t('Minha', 'Mine')}: {pick(a, 'tribe_name', 'tribe', 'tribe_id')}</span> <small>{a.status}</small>
        <div class="buttons">
          {#if a.status === 'invited' || a.status === 'invited_directly'}
            <button onclick={() => run(t('Entrar na tribo', 'Join the tribe'), 'answer_tribe_application', { application_id: a.application_id, answer: 'accept_invitation' })}>{t('Aceitar convite', 'Accept invite')}</button>
            <button onclick={() => run(t('Recusar convite', 'Decline invitation'), 'answer_tribe_application', { application_id: a.application_id, answer: 'decline_invitation' })}>{t('Recusar', 'Decline')}</button>
          {:else if a.status === 'applied'}
            <button onclick={() => run(t('Retirar candidatura', 'Withdraw application'), 'answer_tribe_application', { application_id: a.application_id, answer: 'withdraw' })}>{t('Retirar', 'Withdraw')}</button>
          {/if}
        </div>
      </div>
    {/each}
    <div class="buttons">
      <input aria-label={t('ID da tribo', 'Tribe ID')} placeholder={t('ID da tribo', 'Tribe ID')} inputmode="numeric" bind:value={tribeId} />
      <input aria-label={t('Texto da candidatura', 'Application text')} placeholder={t('Mensagem', 'Message')} bind:value={application} />
      <button disabled={!/^\d+$/.test(tribeId.trim())} onclick={() => run(`${t('Candidatar-se à tribo', 'Apply to tribe')} ${tribeId}`, 'apply_to_tribe', { tribe_id: tribeId.trim(), text: application })}>{t('Candidatar', 'Apply')}</button>
    </div>

    {#if members.length}<h4>{t('Membros', 'Members')} ({members.length})</h4>{/if}
    {#each members as m}
      {@const id = m.character_id}
      <div class="item">
        <b>{who(m)}</b> <small>{rest(m, 'name', 'character_id', 'titles')}</small>
        <div class="buttons">
          <input aria-label={t('Título', 'Title')} placeholder={t('Novo título', 'New title')} bind:value={renames[`m${id}`]} />
          <button disabled={!renames[`m${id}`]?.trim()} onclick={() => run(`${t('Mudar título de', 'Set title of')} ${who(m)}`, 'set_tribe_member', { character_id: id, title: renames[`m${id}`].trim() })}>{t('Salvar título', 'Set title')}</button>
          <button onclick={() => run(`${t('Apagar o título de', 'Clear the title of')} ${who(m)}`, 'set_tribe_member', { character_id: id, clear_title: true })}>{t('Sem título', 'Clear title')}</button>
        </div>
      </div>
    {/each}

    {#if titles.length}<h4>{t('Títulos', 'Titles')}</h4>{/if}
    {#each titles as title}
      {@const id = title.title_id}
      <div class="buttons">
        <span>{title.name ?? id}</span>
        <input aria-label={t('Nome do título', 'Title name')} placeholder={t('Novo nome', 'New name')} bind:value={renames[`t${id}`]} />
        <button disabled={!renames[`t${id}`]?.trim()} onclick={() => run(t('Renomear título', 'Rename title'), 'edit_tribe_title', { title_id: id, name: renames[`t${id}`].trim() })}>{t('Renomear', 'Rename')}</button>
      </div>
    {/each}

    {#if expulsions.length}<h4>{t('Expulsões pendentes', 'Pending expulsions')}</h4>{/if}
    {#each expulsions as x}<p>{rest(x)}</p>{/each}
  </details>
</fieldset>

<style>
  header, .buttons { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin:4px 0 }
  header { justify-content:space-between }
  fieldset { border:0; padding:0; margin:0; min-width:0 }
  .item { border-bottom:1px solid var(--rule); padding:6px 0; overflow-wrap:anywhere }
  p { margin:4px 0; color:var(--muted); overflow-wrap:anywhere }
  p.warning { color:var(--warning) }
  h4 { margin:10px 0 4px }
  input:not([type=checkbox]), select { min-width:0; max-width:100%; font:inherit; color:var(--ink); background:var(--canvas); border:1px solid var(--rule); padding:6px }
  details > input { display:block; width:100%; margin:4px 0 }
  label { display:block }
</style>

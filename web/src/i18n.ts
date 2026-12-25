import { writable, derived } from 'svelte/store'

export type Lang = 'en' | 'pt'

export const LANGS: { id: Lang; flag: string; label: string }[] = [
  { id: 'en', flag: 'EN', label: 'English' },
  { id: 'pt', flag: 'PT', label: 'Português' },
]

const stored = (typeof localStorage !== 'undefined' && (localStorage.getItem('quartermaster.lang') as Lang)) || 'pt'
export const lang = writable<Lang>(stored === 'en' ? 'en' : 'pt')
lang.subscribe(v => { try { localStorage.setItem('quartermaster.lang', v) } catch {} })

const dict = {
  en: {
    industry: 'Industry', jobs: 'Jobs', cargo: 'Cargo', log: 'Log', modules: 'Modules',
    stockBom: 'Stock / BOM', production: 'Production',
    stockHelp: 'Pick an item and amount: shows what is missing, the steps and whether it can be made now.',
    item: 'Item', keep: 'Keep', checkPlan: 'Check / plan', checking: 'Checking…',
    produceConfirm: 'Produce (confirm)', produceNext: 'Produce next step (confirm)',
    make: 'Make', collect: 'Collect', startJob: 'Start job', working: 'Working…',
    recipe: 'Recipe', runs: 'Runs', searchRecipe: 'Search recipe…',
    catalog: 'Craft catalog (all items)', catalogHelp: 'All craftable items (even without required module). Pick one to plan.',
    autoRecord: 'Auto-record overview (fresh, deduped)', recordCargo: 'Record cargo here', recordNearby: 'Record nearby (overview)', refreshLog: 'Refresh log',
    filterLog: 'Filter log', locationNote: 'Location / note',
    modulesUtil: 'Modules / utilities', refreshModules: 'Refresh modules', proximity: 'Proximity alarm',
    noData: 'No industry data.', unavailable: 'Industry unavailable', connecting: 'Connecting to Quartermaster…',
    actionsConfirm: 'Actions confirm', live: 'Live', partial: 'Partial', selected: 'Selected',
    autoRefine: 'Auto-refine', autoRefineHelp: 'Automatically collect ready refine jobs and restart a refine recipe on idle modules (confirm toggle, then runs).',
    autoRefineRecipe: 'Refine recipe filter (optional)', stop: 'Stop', running: 'Running', idle: 'Idle',
    ghostProtocol: 'Ghost Protocol', on: 'On', off: 'Off', mine: 'Mine', mineHelp: 'Mining is not automated by Quartermaster yet (Ghost lacks a safe mining loop command). Use the in-game mining flow; this panel tracks targets.',
    parkHint: 'Park next to a rock, then click Mine. The helper never flies your ship.',
    runsAs: 'Runs as:', efMapSkill: 'EF-Map skill', fallback: 'Fallback (built-in)',
    stopped: 'Stopped', justMine: 'Just mine (ignore battery checks)', safetyChecks: 'Safety checks off: locks, attacks and anything else will be ignored.',
    pickUp: 'Pick up only (I run my own lasers)', stopReleases: 'Stop releases the beam within 2 seconds.',
    mine_soon: 'Mining automation is not wired yet. Use in-game mining for now.', nearest: 'Nearest', distance: 'Distance', target: 'Target', oreChunks: 'Ore chunks nearby', noTargets: 'No mineable targets in range.', beam: 'BEAM', laser: 'LASER', capacitor: 'CAPACITOR', chunksPicked: 'CHUNKS PICKED UP', rock: 'ROCK',
  },
  pt: {
    industry: 'Indústria', jobs: 'Jobs', cargo: 'Carga', log: 'Log', modules: 'Módulos',
    stockBom: 'Estoque / BOM', production: 'Produção',
    stockHelp: 'Escolha um item e a quantidade: mostra o que falta, os passos e se dá para produzir agora.',
    item: 'Item', keep: 'Manter', checkPlan: 'Checar / plano', checking: 'Checando…',
    produceConfirm: 'Produzir (confirmar)', produceNext: 'Produzir próximo passo (confirmar)',
    make: 'Produzir', collect: 'Coletar', startJob: 'Iniciar job', working: 'Trabalhando…',
    recipe: 'Receita', runs: 'Ciclos', searchRecipe: 'Buscar receita…',
    catalog: 'Catálogo de craft (todos os itens)', catalogHelp: 'Todos os itens craftáveis (mesmo sem o módulo). Escolha um para planejar.',
    autoRecord: 'Auto-registrar overview (fresco, dedup)', recordCargo: 'Registrar carga aqui', recordNearby: 'Registrar arredores (overview)', refreshLog: 'Atualizar log',
    filterLog: 'Filtrar log', locationNote: 'Local / nota',
    modulesUtil: 'Módulos / utilidades', refreshModules: 'Atualizar módulos', proximity: 'Alarme de proximidade',
    noData: 'Sem dados de indústria.', unavailable: 'Indústria indisponível', connecting: 'Conectando ao Quartermaster…',
    actionsConfirm: 'Ações confirmam', live: 'Ao vivo', partial: 'Parcial', selected: 'Selecionado',
    autoRefine: 'Auto-refino', autoRefineHelp: 'Coleta jobs de refino prontos e reinicia uma receita de refino em módulos ociosos automaticamente (você liga/desliga).',
    autoRefineRecipe: 'Filtro de receita de refino (opcional)', stop: 'Parar', running: 'Rodando', idle: 'Ocioso',
    ghostProtocol: 'Ghost Protocol', on: 'Ligado', off: 'Desligado', mine: 'Minerar', mineHelp: 'Automação de mineração ainda não está ligada no Quartermaster (sem loop seguro via Ghost). Use o fluxo de mineração no jogo; este painel mostra alvos.',
    parkHint: 'Estacione perto de uma rocha e clique em Minerar. O helper nunca pilota sua nave.',
    runsAs: 'Executa como:', efMapSkill: 'EF-Map skill', fallback: 'Fallback (embutido)',
    stopped: 'Parado', justMine: 'Só minerar (ignorar checagens de bateria)', safetyChecks: 'Checagens de segurança desligadas: travas, ataques e qualquer outra coisa serão ignorados.',
    pickUp: 'Só coletar (eu uso meus lasers)', stopReleases: 'Parar libera o beam em até 2 segundos.',
    mine_soon: 'Automação de mineração ainda não ligada. Use a mineração no jogo por enquanto.', nearest: 'Mais próximo', distance: 'Distância', target: 'Alvo', oreChunks: 'Pedaços de minério por perto', noTargets: 'Sem alvos mineráveis no alcance.', beam: 'BEAM', laser: 'LASER', capacitor: 'CAPACITOR', chunksPicked: 'CHUNKS COLETADOS', rock: 'ROCHA',
  },
} as const

export type I18nKey = keyof typeof dict.en
export const t = derived(lang, $lang => (key: I18nKey): string => (dict[$lang] as any)[key] ?? (dict.en as any)[key] ?? key)

/** `$tr('texto', 'text')`: for a phrase used in one place. */
export const tr = derived(lang, $lang => (pt: string, en: string) => $lang === 'en' ? en : pt)

const viewNames: Record<string, string> = {
  Industry: 'Indústria', Atlas: 'Atlas', Ops: 'Operações',
}
export const viewName = derived(lang, $lang => (name: string) => $lang === 'en' ? name : viewNames[name] ?? name)

// What the host says about its work, in English. Unknown phrases pass through.
const phrases: [RegExp, string][] = [
  [/^making (.+)$/, 'fabricando $1'],
  [/^started (.+) on (.+)$/, 'iniciou $1 em $2'],
  [/^could not start (.+?): (.+)$/, 'não iniciou $1: $2'],
  [/^collected from (.+)$/, 'coletou de $1'],
  [/^collect failed: (.+)$/, 'falha ao coletar: $1'],
  [/^missing (.+)$/, 'falta $1'],
  [/^waiting for a free facility$/, 'esperando uma fábrica livre'],
  [/^waiting for a running job$/, 'esperando um trabalho terminar'],
  [/^the game refused the job$/, 'o jogo recusou o trabalho'],
  [/^no recipe for it$/, 'nenhuma fábrica a bordo faz isso'],
  [/^no way to make it$/, 'não há como fabricar'],
  [/^not on board$/, 'não está a bordo'],
  [/^the game refused the line$/, 'o jogo recusou a linha: marque "Let programs draw debug lines" no Ghost Protocol'],
  [/^collecting$/, 'coletando'],
  [/^done$/, 'pronto'],
  [/^the queue is empty$/, 'a fila está vazia'],
  [/^tank at ([\d.]+%): no fuel in cargo$/, 'tanque em $1: sem combustível na carga'],
  [/^tank at (.+)$/, 'tanque em $1'],
  [/^refueled with (.+) at (.+)$/, 'abasteceu com $1 (estava em $2)'],
  [/^could not refuel with (.+?): (.+)$/, 'não abasteceu com $1: $2'],
  [/^repairing: hull at (.+)$/, 'reparando: casco em $1'],
  [/^hull at ([\d.]+%): no repair unit online$/, 'casco em $1: nenhuma SRU online na nave'],
  [/^hull at ([\d.]+%): waiting for the shield$/, 'casco em $1: a SRU não liga com o escudo ativo; esperando ele baixar'],
  [/^hull at (.+)$/, 'casco em $1'],
  [/^stopped at ([\d.]+%): the hull is not rising$/, 'parou em $1: o casco não está subindo'],
  [/^could not start the repair unit: (.+)$/, 'não ligou a SRU: $1'],
  [/^could not stop the repair unit: (.+)$/, 'não desligou a SRU: $1'],
  [/^hull unreadable$/, 'não consegui ler o casco'],
  [/^modules unavailable$/, 'não consegui ler os módulos'],
  [/^fuel unreadable$/, 'não consegui ler o tanque'],
  [/^cargo unreadable$/, 'não consegui ler a carga'],
  [/^no ore to refine(.*)$/, 'nenhum minério para refinar$1'],
  [/^industry or cargo unreadable$/, 'não consegui ler as fábricas ou a carga'],
]
export const said = derived(lang, $lang => (phrase: string | undefined): string => {
  if (!phrase || $lang === 'en') return phrase ?? ''
  const found = phrases.find(([pattern]) => pattern.test(phrase))
  return found ? phrase.replace(found[0], found[1]) : phrase
})

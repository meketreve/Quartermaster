# O que sabemos do jogo

Medido ao vivo no projeto anterior. Os nomes de arquivos podem ser os de lá.

- [2026-12-22] [industry] [✓] `refuel` (Ghost, type_id=98667, amount=0 enche o que couber) e mutante; nao tratar `amount=0/loads=0` como carga efetiva (stack pequeno pode travar). - guard com streak/bail evita loop.
- [2026-12-22] [ghost] [✓] `pywintypes.error` escapava do `MessagePipe` em sessão reaproveitada: receitas/estoque davam 500 até reiniciar e `/api/industry` servia dado velho. - erros de transporte viram `Failure` na origem.
- [2026-12-22] [live] Ghost: `get_beam_state` usa `firing`/`hitting`/`range`/`failures`; jobs trazem `makes`; `list_known_systems`, `get_system_map`, `get_map_info`, `get_route` respondem. Coolant estava em 0 (falhas `TooHot`). - base do auto-mine e do atlas.
- [2026-12-22] [live] `list_known_systems` max 25; `get_system_map` só sistemas visitados (`unknown_system`); `collect_output` às vezes estoura o timeout e a tentativa seguinte resolve.
- [2026-12-22] [live] Pedaços de minério têm grupo "* Regoliths" (categoria 25); cascos pilotáveis são categoria 6 ("Modular"/"Assembly", inclusive as suas partes soltas, excluídas com `list_nearby mine=true`); drones são categoria 11 "* Drone". O alarme usa lista de permitidos, não de excluídos.
- [2026-12-23] [perf] [✓] Gargalo é a quantidade de leituras ao jogo, não o host: `list_recipes` leva 6-8 s e segura as outras. Leituras em lote (`call_batch`), uma vez por ciclo, receitas só com módulo livre.
- [2026-12-23] [perf] [✗] `list_recipes only_runnable=true`: responde menos dados, mas demora o mesmo. `list_overview lootable_only=true` vale: 81 KB -> 114 B sem saque por perto.
- [2026-12-23] [perf] [✗] Com refino+estoque+coleta ativos o cache de receitas quase não ajuda: cada início/coleta chama `_stale_recipes()` e relê tudo (8-10 s por módulo). Ao vivo: 13 leituras da nave ok, 285 perdidas em 195 s; ações deram timeout. Só cuidados: 76% ok.
- [2026-12-23] [perf] [✗] `recount()` ajusta `runs_covered` pela variação da carga (regra do jogo: min(have/per_run), teto `max_runs`; conferida em 148 receitas) e evita reler. Ao vivo com tudo ligado ainda só 33 ok/151 perdidas em 195 s: sobram travas ainda não atribuídas (`start_job` dá timeout em 10 s).
- [2026-12-23] [ghost] [✓] `start_job`/`collect_output` levam 11-33 s para responder ao vivo e `RPC.exchange` desiste em 10 s: a ação é aplicada e o host mostra timeout. Conferir `list_industry` antes de repetir. `call_batch` recusa ações. Corrigido no código: prazo de 60 s e trabalho industrial fora do ciclo (`_making`). Validado ao vivo num trabalho: `industry_job_ready` chegou em 3 s e uma coleta de ~22 s terminou sem timeout. Durante o trabalho o jogo quase não respondeu a nenhuma conexão por ~45 s: separar conexões não evita essa pausa, e o alarme também fica cego nela.
- [2026-12-23] [industry] [✓] O jogo só conta as 64 maiores pilhas de cada tipo; em "Any item carrying: X" conta um único tipo, quase sempre o mais abundante (exceções reconhecidas pelo `you_have`). Conferido em 99 receitas. - usar `countable`/`mark_picks`.
- [2026-12-23] [industry] [✓] Schemas marcados com Track: `tracked_recipe_ids` em `%LOCALAPPDATA%/CCP/EVE/*eve_frontier*/settings_*/core_char_<id>.dat`, salvo pelo cliente logo após marcar. `/api/tracked` lê sem perguntar ao jogo. - visto ao vivo com 1 e depois 3 marcados.
- [2026-12-23] [live] `list_targets` devolve números (ball ids) em `targeted_by`/`attacking_me`, não objetos: o alarme dizia "unknown ship". `get_direction` dá direção exata e distância entre centros de qualquer objeto. `read_commands` indexa por nome: não repetir o mesmo comando num lote.
- [2026-12-24] [industry] [✓] Emergency Printer e Emergency Assembler têm 33 receitas em comum (mesmo `recipe_id` e `run_seconds`), mas `max_runs` muda por máquina (nas vistas, 5 e 1). - a fila divide o item entre as livres (`_assign`), respeitando o limite de cada uma.
- [2026-12-24] [industry] [✓] Pedido do usuário: trabalho pronto é sempre coletado (`_deliver`), sem depender de chave, limite de carga ou casco. - não voltar a prender a coleta a uma automação.
- [2026-12-24] [live] [✓] Auto-abastecer visto no jogo: D-Fuel levou o tanque de 38,6% a 54,1%. `refuel` passou dos 10 s e deu timeout, mas foi aplicado: prazo de 60 s em `ACTION_S`. Com refino contínuo, inícios e coletas frequentes deixam o jogo quase sem responder.
- [2026-12-24] [live] [✓] SRU (grupo Repairer, 300 HP/12 s, 30 MJ/ciclo) não liga com o Displacement Shield ativo: `CreationError_DisplacementShieldSealed`. `list_abilities` diz `usable` mesmo assim. O motivo de uma recusa vem em `error.data.detail.game_reason`, que o `ghost.py` descarta.
- [2026-12-24] [perf] [✓] Lentidão do jogo medida: thread principal do `exefile` em 82-100% (Xeon 2,2 GHz), GPU 15-25%. Host parado: GPU do jogo ~20-25%; telemetria ao vivo (~5 pedidos/s): 4-15%. `list_recipes` leva 11-14 s por fábrica e bloqueia as outras respostas; com 4 fábricas, ~50 s a cada `RECIPES_S` (180 s). Nesse bloqueio a telemetria cai e relê o `catalog` (380 KB, estoura 10 s). Parar o host no meio deixa o jogo travado mais ~17 s. Uma aba do Chrome chegou a 110-120% de um núcleo; não confirmado se era o visualizador.
- [2026-12-24] [perf] [✓] Correção medida (`addons/calm.py`, receitas a cada 30 min, catálogo guardado), nave parada: GPU do jogo 10% na versão antiga, 15% desligado, 16% na nova; `get_vitals` de ~18 s para 0,1-0,2 s. Os primeiros ~2 min após iniciar o host ainda pesam (lê as receitas das 4 fábricas). Em voo não foi medido.

## Ideias para depois

### Linhas no espaço do jogo (`draw_line`, catálogo lido em 2026-12-23)
- `draw_line` (escopo `ui`, já concedido; opção "Let programs draw debug lines" marcada): dois pontos em metros no referencial de `get_ship_state.position`; `color` #rrggbb[aa], `width` 0.5-12, `seconds` 0.05-30, `key` substitui a linha anterior. Máximo de 64 linhas; só este cliente vê. Erros: `debug_lines_off`, `bad_color`. `clear_lines` apaga tudo. Conferido no jogo pelo usuário em 2026-12-23: a linha termina no marcador.
- [x] Guia até o alvo (`addons/guide.py`, `Guide.svelte`).
- [x] Linha vermelha até as ameaças do alarme (`Warnings` em `guide.py`); vista só com rochas no lugar das ameaças, falta uma ameaça real.
- [ ] Marcar a rocha do auto-mine e o que dá para saquear.
- [ ] Círculo de 2,5 km de coleta (~24 linhas).
- [ ] Ver a guia com a nave voando e com trabalho industrial em andamento.
- Não desenha texto. `list_overview` só dá direção e distância: a posição do contato é estimada (ver `world.py`).

### Ideia para depois: dados que o jogo salva em arquivos (pedido do usuário, 2026-12-23)
- Fonte: `core_char_<id>.dat` e `core_user_<id>.dat` em `%LOCALAPPDATA%/CCP/EVE/*eve_frontier*/settings_*/`. Só leitura: com o jogo aberto ele sobrescreve. Não abrir tokens, EveMail nem `cache/cef`.
- [ ] Rota do mapa: `autopilot_waypoints` (estava vazio). Confirmar com uma rota traçada no jogo que o Frontier preenche.
- [ ] Destroços já vistos: `viewedWrecks`. Descobrir o formato antes de usar.
- [ ] `hud_notice_printable_recipe_ids`: parece ser o aviso de "dá para imprimir"; pouco valor, o painel já calcula.
- Também há: objetivos do tutorial (`npe_objectives_completed_<id>`), notas, busca do mapa, `featureflags.keys`.

### Ideia para depois: LLM integrada ao jogo (pedido do usuário, 2026-12-23)
- Objetivo: um workflow de LLM mais rápido e com mais funções que a CHISTA (módulo de IA do próprio jogo). **Não começar sem o usuário pedir.**
- Lição a considerar: o jogo é o gargalo (leituras de até 10 s, ações de até 33 s). A LLM deve ler o estado que o host já tem em cache, e não perguntar ao jogo a cada passo.
- A decidir com o usuário: quais funções, qual modelo (local ou API) e custo, voz ou texto, onde aparece (overlay ou painel), e o que ela pode fazer sem confirmar.


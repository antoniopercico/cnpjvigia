# Mapa de medição

GA4: propriedade "CNPJ Vigia" (571822805, conta 288157834), fluxo `G-FCJVKV40Q7`. Código: `site/portal/medicao.js`.
Só mede em `cnpjvigia.com.br`. Para não contar o próprio acesso, abra uma vez `https://cnpjvigia.com.br/?interno=1` em cada aparelho (`?interno=0` desfaz).

**Regra:** nunca enviar CNPJ, razão social, nome, telefone ou o valor digitado. Recursos de publicidade ficam negados.

## Funil

Leitura da matéria → `clique_consulta` → `consulta_iniciada` → `consulta_concluida` → `generate_lead`

## Eventos

| Evento | Quando | Parâmetros próprios | Principal |
|---|---|---|---|
| `page_view` | abre a página (automático) | | |
| `leitura_concluida` | chegou às fontes da matéria e ficou o tempo mínimo (15 a 45 s) | | |
| `clique_consulta` | clicou para consultar o CNPJ | `local` | |
| `consulta_iniciada` | enviou um CNPJ válido | `manchete` | |
| `consulta_concluida` | o resultado apareceu | `faixa`, `manchete` | sim |
| `consulta_erro` | a consulta falhou | `codigo`, `manchete` | |
| `clique_lista_espera` | clicou para ir à lista | `local` | |
| `generate_lead` | entrou na lista de espera | `manchete`, `informou_cnpj`, `apos_consulta` | sim |
| `calculadora_usada` | calculou o limite do MEI | `resultado` | |
| `clique_calculadora` | clicou para a calculadora | `local` | |
| `clique_materia` | clicou em uma matéria | `local`, `destino` | |
| `click`, `scroll` | link externo (fontes) e 90% da página (automáticos) | | |

Todos levam `tipo_pagina` e, nas matérias, `editoria` e `materia`.

- `faixa`: em_ordem, atencao, risco
- `resultado`: dentro_do_limite, volta_automatica, precisa_pedir, fora_do_mei
- `local`: topo, menu, manchete, destaques, lista, agenda, ferramenta, faixa_servico, lateral, leia_tambem, noticias_inicio, resultado, barra_movel, rodape, texto

## Links de divulgação (UTM)

Sempre em minúsculas e sem acento: `?utm_source=ORIGEM&utm_medium=MEIO&utm_campaign=CAMPANHA&utm_content=PECA`

| Onde | source | medium | campaign | content |
|---|---|---|---|---|
| Instagram, link da bio | instagram | social | bio | |
| Instagram, stories | instagram | social | slug da matéria | stories |
| Instagram, impulsionado | instagram | paid_social | slug da matéria | nome da peça |
| WhatsApp | whatsapp | mensagem | slug da matéria | |
| LinkedIn | linkedin | social | slug da matéria | |

Nunca usar UTM em links internos.

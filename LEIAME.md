# CNPJ Vigia — API e página

Consulta grátis que cruza três bases públicas e devolve uma nota de saúde fiscal de 0 a 100:

- Receita Federal: cadastro do CNPJ (via BrasilAPI, com cache de 24 h)
- PGFN: dívida ativa da União, previdenciária e do FGTS (dados abertos, trimestrais)
- CGU: CEIS e CNEP (sanções, atualização diária)

## Arquivos
- `app.py`: API (FastAPI). `GET /api/consulta/{cnpj}`, `POST /api/lead`, e a página em `/`.
- `importar.py`: carrega PGFN e sanções num SQLite (`alerta.db`, cerca de 1,2 GB).
- `site/index.html`: a página. Ajuste `CFG.whatsapp` e `CFG.pixel` no fim do arquivo.
- `deploy/`: instalação numa VPS (systemd, Caddy com HTTPS e cron de atualização).

## Instalar na VPS (Ubuntu/Debian, 2 GB de RAM e 5 GB de disco livres)
1. Troque o domínio em `deploy/Caddyfile` e aponte o DNS (registro A) para o IP da VPS.
2. Copie a pasta para a VPS e rode `sudo bash deploy/instalar.sh` de dentro dela.
3. A primeira carga da PGFN leva de 10 a 20 minutos. Depois o cron cuida de tudo.

Leads ficam na tabela `leads` do `alerta.db`. Para exportar:
`sqlite3 -header -csv /opt/alerta-cnpj/alerta.db "select * from leads" > leads.csv`

## Na sua VPS da Hostinger (tem Coolify)
A VPS já roda o Coolify, que ocupa as portas 80 e 443. Use o Coolify em vez do `deploy/instalar.sh`:
1. Suba esta pasta num repositório privado no GitHub.
2. No Coolify: New Resource > repositório > Build Pack "Dockerfile", porta 8000.
3. Em Storages, monte um volume em `/data` (é onde fica o banco).
4. Em Domains, coloque o domínio escolhido. O Coolify emite o HTTPS.
5. Em Scheduled Tasks, crie:
   - `cd /data && python /app/importar.py sancoes`, todo dia às 6h10 (`10 6 * * *`)
   - `cd /data && python /app/importar.py pgfn`, toda segunda às 3h20 (`20 3 * * 1`)

## Portal de notícias
- `portal.py`: capa (`/noticias`), editorias, matérias, agenda, calculadora do MEI, RSS e sitemaps.
- Nova matéria: crie `conteudo/endereco-da-materia.md` copiando o cabeçalho de uma existente. `ordem` define a posição entre as do mesmo dia (1 é a manchete). Data futura fica fora do ar até a hora marcada.
- `foto: nome` usa `site/portal/fotos/nome-1600.webp`, `nome-800.webp` e `nome-og.jpg` (1200x630).
- Prazos ficam em `conteudo/agenda.json` e somem sozinhos quando vencem.
- Ao corrigir uma matéria publicada, preencha `atualizado`.
- Publicação: a VPS confere a branch `main` a cada 10 minutos (`deploy/atualizar.sh`) e publica sozinha. Se o site não responder, volta para a versão anterior. Registro em `/var/log/cnpjvigia-deploy.log`.
- Fluxo das matérias: o editor (Claude) apura, testa (`python -m pytest -q test_portal.py`) e publica direto na `main`. O que não tiver confirmação em fonte primária fica numa branch `pauta/AAAA-MM-DD` e não vai ao ar.
- Pauta diária: tarefa agendada no Claude, de segunda a sexta de manhã. O Antonio acompanha pelo resumo e pode pedir para tirar ou corrigir.
- Medição: mapa de eventos, funil e padrão de UTM em `docs/medicao.md`.

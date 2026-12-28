"""API do CNPJ Vigia: junta Receita (cadastro), PGFN (dívida ativa) e CGU (sanções)
numa consulta só, com uma nota de saúde de 0 a 100.

Rodar:  uvicorn app:app --host 0.0.0.0 --port 8000
"""
import hmac
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from datetime import date, datetime, timedelta

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import portal

DB = os.environ.get("ALERTA_DB", "alerta.db")
SITE = os.environ.get("ALERTA_SITE", "site/index.html")
CACHE_HORAS = 24
LIMITE_POR_MINUTO = 20

app = FastAPI(title="CNPJ Vigia", docs_url=None, redoc_url=None)
_acessos = defaultdict(deque)
app.include_router(portal.rota)


class EnderecoUnico:
    """Leva o www para o domínio principal (301) e responde HEAD como GET sem corpo."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        host = dict(scope["headers"]).get(b"host", b"").decode("latin-1")
        if host == "www.cnpjvigia.com.br" and scope["method"] in ("GET", "HEAD"):
            qs = scope["query_string"].decode("latin-1")
            url = "https://cnpjvigia.com.br" + scope.get("raw_path", scope["path"].encode()).decode("latin-1") + ("?" + qs if qs else "")
            return await Response(status_code=301, headers={"Location": url})(scope, receive, send)
        if scope["method"] != "HEAD":
            return await self.app(scope, receive, send)

        async def sem_corpo(msg):
            if msg["type"] == "http.response.body":
                msg = {**msg, "body": b""}
            await send(msg)
        await self.app({**scope, "method": "GET"}, receive, sem_corpo)


app.add_middleware(EnderecoUnico)


def db():
    c = sqlite3.connect(DB, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS cache(cnpj TEXT PRIMARY KEY, criado REAL, dados TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS leads(criado TEXT DEFAULT (datetime('now')), nome TEXT,"
              " whatsapp TEXT, cnpj TEXT, razao_social TEXT, nota INTEGER, origem TEXT)")
    return c


def limitar(req: Request):
    ip = req.headers.get("x-forwarded-for", req.client.host if req.client else "?").split(",")[0]
    fila, agora = _acessos[ip], time.time()
    while fila and agora - fila[0] > 60:
        fila.popleft()
    if len(fila) >= LIMITE_POR_MINUTO:
        raise HTTPException(429, "Muitas consultas seguidas. Tente de novo em um minuto.")
    fila.append(agora)


def valido(c):
    if len(c) != 14 or len(set(c)) == 1:
        return False
    def dv(n):
        s, p = 0, n - 7
        for i in range(n):
            s += int(c[i]) * p
            p = 9 if p == 2 else p - 1
        r = s % 11
        return 0 if r < 2 else 11 - r
    return dv(12) == int(c[12]) and dv(13) == int(c[13])


class ErroFonte(Exception):
    pass


def receita(conn, cnpj):
    row = conn.execute("SELECT criado, dados FROM cache WHERE cnpj=?", (cnpj,)).fetchone()
    if row and time.time() - row["criado"] < CACHE_HORAS * 3600:
        return json.loads(row["dados"])
    req = urllib.request.Request(f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}",
                                 headers={"User-Agent": "cnpjvigia/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            dados = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise ErroFonte()
    except Exception:
        raise ErroFonte()
    conn.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?)", (cnpj, time.time(), json.dumps(dados)))
    conn.commit()
    return dados


def dividas(conn, cnpj):
    linhas = conn.execute("SELECT * FROM pgfn WHERE raiz=?", (cnpj[:8],)).fetchall()
    out = {"principal": [], "corresponsavel": [], "filiais": []}
    for r in linhas:
        item = {"grupo": r["grupo"], "inscricoes": r["inscricoes"], "valor": r["valor"],
                "em_cobranca": r["em_cobranca"], "suspensas": r["suspensas"],
                "ajuizadas": r["ajuizadas"], "ultima_inscricao": r["ultima_inscricao"]}
        if r["cnpj"] != cnpj:
            out["filiais"].append({**item, "cnpj": r["cnpj"]})
        elif r["tipo_devedor"].lower().startswith("princ"):
            out["principal"].append(item)
        else:
            out["corresponsavel"].append(item)
    return out


def sancoes(conn, cnpj):
    hoje = date.today().isoformat()
    rows = conn.execute("SELECT * FROM sancoes WHERE raiz=?", (cnpj[:8],)).fetchall()
    return [{"cadastro": r["cadastro"], "categoria": r["categoria"], "inicio": r["inicio"],
             "fim": r["fim"], "orgao": r["orgao"], "vigente": (not r["fim"]) or r["fim"] >= hoje}
            for r in rows]


def brl(v):
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


PGFN = "PGFN, dívida ativa da União"
RECEITA = "Receita Federal, cadastro do CNPJ"
CGU = "CGU, cadastros CEIS e CNEP"


def avaliar(rec, div, sanc):
    """Nota de 0 a 100 e as pendências, da mais grave à mais leve.

    Cada pendência traz a fonte, o valor (quando houver) e o próximo passo.
    rec, div ou sanc podem vir como None quando a base não respondeu.
    """
    nota, achados = 100, []

    def achado(peso, nivel, titulo, texto, fonte, acao, valor=None):
        nonlocal nota
        nota -= peso
        achados.append({"nivel": nivel, "titulo": titulo, "texto": texto, "fonte": fonte,
                        "acao": acao, "valor": valor, "peso": peso})

    rec = rec or {}
    sit = (rec.get("descricao_situacao_cadastral") or "").upper()
    if sit and sit != "ATIVA":
        achado(60, "critico", f"CNPJ {sit.lower()} na Receita",
               "Fora da situação ativa, a empresa não pode emitir nota nem operar normalmente.", RECEITA,
               "Peça ao contador o motivo e o caminho para reativar o CNPJ no e-CAC.")

    if div is not None:
        cobr = [d for d in div["principal"] if d["em_cobranca"]]
        if cobr:
            total = sum(d["valor"] for d in cobr)
            achado(35, "critico", "Dívida ativa em cobrança",
                   f"{sum(d['inscricoes'] for d in cobr)} inscrição(ões) em cobrança. "
                   "Pode gerar protesto em cartório e impede a certidão negativa.", PGFN,
                   "Consulte as inscrições no Regularize (PGFN) e veja se cabe parcelamento ou transação.", total)
            aju = sum(d["ajuizadas"] for d in div["principal"])
            if aju:
                achado(10, "critico", "Dívida já cobrada na Justiça",
                       f"{aju} inscrição(ões) em execução fiscal. Nessa fase o juiz pode mandar penhorar bens e bloquear conta.",
                       PGFN, "Fale com o contador ou um advogado tributarista antes que haja penhora.")
        elif div["principal"]:
            achado(10, "atencao", "Dívida ativa suspensa ou garantida",
                   "Existe inscrição na PGFN com cobrança suspensa, parcelada ou garantida.", PGFN,
                   "Confira se as parcelas estão em dia. Atraso faz a cobrança voltar.",
                   sum(d["valor"] for d in div["principal"]))
        if div["corresponsavel"]:
            achado(10, "atencao", "Corresponsável por dívida de terceiro",
                   "O CNPJ aparece como corresponsável em inscrição de outro devedor.", PGFN,
                   "Descubra no Regularize de quem é a dívida e por que a empresa foi incluída.",
                   sum(d["valor"] for d in div["corresponsavel"]))
        filiais = [d for d in div["filiais"] if d["em_cobranca"]]
        if filiais:
            achado(10, "atencao", "Outro estabelecimento com dívida ativa",
                   "Matriz ou filial com a mesma raiz de CNPJ tem dívida em cobrança.", PGFN,
                   "Veja a dívida desse estabelecimento: ela pode travar a certidão do grupo todo.",
                   sum(d["valor"] for d in filiais))

    if sanc is not None:
        vig = [x for x in sanc if x["vigente"]]
        if vig:
            achado(30, "critico", "Sanção vigente no governo federal",
                   f"{vig[0]['categoria']} ({vig[0]['cadastro']}). Impede contratar com o poder público.", CGU,
                   "Leia a decisão do órgão que aplicou a sanção e veja o prazo e se cabe recurso.")

    exc = rec.get("data_exclusao_do_simples")
    if exc and not rec.get("opcao_pelo_simples"):
        try:
            if datetime.strptime(exc[:10], "%Y-%m-%d").date() > date.today() - timedelta(days=730):
                achado(10, "atencao", "Saiu do Simples Nacional recentemente",
                       f"Exclusão em {exc[8:10]}/{exc[5:7]}/{exc[:4]}. Se não foi escolha da empresa, pode ter sido por débito.",
                       RECEITA, "Pergunte ao contador o motivo e se ainda dá para voltar ao Simples.")
        except ValueError:
            pass

    nota = max(0, min(100, nota))
    faixa = "em_ordem" if nota >= 80 else "atencao" if nota >= 50 else "risco"
    return nota, faixa, achados


def reforma(rec):
    if rec.get("opcao_pelo_mei"):
        return "MEI segue com recolhimento mensal fixo na reforma. Fique de olho no limite de faturamento e no DAS em dia."
    if rec.get("opcao_pelo_simples"):
        return ("No Simples, seus clientes empresas passam a usar crédito de IBS e CBS das suas notas. "
                "A lei prevê a opção de recolher esses tributos por fora do Simples. Vale decidir com o seu contador.")
    return ("A partir de 1º de março de 2027 a CBS substitui PIS e Cofins. O crédito das suas compras passa a depender "
            "de o fornecedor ter recolhido o imposto, e o cadastro fiscal dos produtos precisa estar certo.")


@app.get("/api/consulta/{cnpj:path}")
def consulta(cnpj: str, req: Request):
    limitar(req)
    c = re.sub(r"\D", "", cnpj)
    if not valido(c):
        raise HTTPException(400, "CNPJ inválido.")
    conn = db()
    fontes = {}
    try:
        rec = receita(conn, c)
        if rec is None:
            raise HTTPException(404, "CNPJ não encontrado na base da Receita.")
        row = conn.execute("SELECT criado FROM cache WHERE cnpj=?", (c,)).fetchone()
        fontes["receita"] = {"ok": True, "atualizado": datetime.fromtimestamp(row["criado"]).isoformat(timespec="minutes") if row else None}
    except ErroFonte:
        rec = None
        fontes["receita"] = {"ok": False}
    try:
        div = dividas(conn, c)
    except sqlite3.Error:
        div = None
    try:
        sanc = sancoes(conn, c)
    except sqlite3.Error:
        sanc = None
    try:
        meta = dict(conn.execute("SELECT chave, valor FROM meta").fetchall())
    except sqlite3.Error:
        meta = {}
    fontes["pgfn"] = {"ok": div is not None and bool(meta.get("pgfn_trimestre")), "base": meta.get("pgfn_trimestre")}
    fontes["sancoes"] = {"ok": sanc is not None and bool(meta.get("sancoes_dia")), "base": meta.get("sancoes_dia")}
    if not any(f["ok"] for f in fontes.values()):
        raise HTTPException(503, "As bases públicas não responderam agora. Tente de novo em instantes.")
    nota, faixa, achados = avaliar(rec, div, sanc)
    rec = rec or {}
    return {
        "cnpj": c,
        "consultado_em": datetime.now().isoformat(timespec="minutes"),
        "parcial": not all(f["ok"] for f in fontes.values()),
        "empresa": {k: rec.get(k) for k in (
            "razao_social", "nome_fantasia", "descricao_situacao_cadastral", "data_situacao_cadastral",
            "data_inicio_atividade", "cnae_fiscal_descricao", "porte", "capital_social", "municipio", "uf",
            "opcao_pelo_simples", "opcao_pelo_mei", "data_opcao_pelo_simples", "data_exclusao_do_simples")}
        if rec else None,
        "socios": [{"nome": s.get("nome_socio"), "qualificacao": s.get("qualificacao_socio"),
                    "desde": s.get("data_entrada_sociedade")} for s in rec.get("qsa") or []],
        "dividas": div, "sancoes": sanc,
        "nota": nota, "faixa": faixa, "achados": achados, "reforma": reforma(rec) if rec else None,
        "fontes": fontes,
    }


class Lead(BaseModel):
    nome: str
    whatsapp: str
    cnpj: str | None = None
    razao_social: str | None = None
    nota: int | None = None
    origem: str | None = None


@app.post("/api/lead")
def lead(l: Lead, req: Request):
    limitar(req)
    zap = re.sub(r"\D", "", l.whatsapp)
    if len(l.nome.strip()) < 2 or not 10 <= len(zap) <= 11:
        raise HTTPException(400, "Nome e WhatsApp com DDD são obrigatórios.")
    conn = db()
    conn.execute("INSERT INTO leads(nome, whatsapp, cnpj, razao_social, nota, origem) VALUES (?,?,?,?,?,?)",
                 (l.nome.strip()[:120], zap, re.sub(r"\D", "", l.cnpj or "")[:14], (l.razao_social or "")[:200],
                  l.nota, (l.origem or "")[:300]))
    conn.commit()
    return JSONResponse({"ok": True}, status_code=201)


@app.get("/")
def pagina():
    with open(SITE, encoding="utf-8") as f:
        return HTMLResponse(f.read().replace("<!--NOTICIAS-->", portal.bloco_inicial())
                            .replace("medicao.js?v=1", "medicao.js?v=" + portal.env.globals["V"]))


@app.get("/admin/leads.csv", include_in_schema=False)
def exportar_leads(token: str = ""):
    """Planilha com os cadastros da lista de espera. Só abre com o ADMIN_TOKEN configurado no servidor."""
    chave = os.environ.get("ADMIN_TOKEN", "")
    if not chave or len(chave) < 24 or not hmac.compare_digest(token, chave):
        raise HTTPException(404, "Not Found")
    import csv, io
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["criado_utc", "nome", "whatsapp", "cnpj", "razao_social", "nota", "origem"])
    for r in db().execute("SELECT criado, nome, whatsapp, cnpj, razao_social, nota, origem FROM leads ORDER BY criado DESC"):
        w.writerow(list(r))
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=leads-cnpjvigia.csv", "Cache-Control": "no-store"})


@app.get("/privacidade", include_in_schema=False)
def privacidade():
    return FileResponse(os.path.join(os.path.dirname(SITE), "privacidade.html"))


@app.get("/termos", include_in_schema=False)
def termos():
    return FileResponse(os.path.join(os.path.dirname(SITE), "termos.html"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(os.path.join(os.path.dirname(SITE), "marca", "icone-32.png"), media_type="image/png")


_MARCA = os.path.join(os.path.dirname(SITE), "marca")
if os.path.isdir(_MARCA):
    app.mount("/marca", StaticFiles(directory=_MARCA), name="marca")

_PORTAL = os.path.join(os.path.dirname(SITE), "portal")
if os.path.isdir(_PORTAL):
    app.mount("/portal", StaticFiles(directory=_PORTAL), name="portal")

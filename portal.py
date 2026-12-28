"""Portal de notícias do CNPJ Vigia.

Cada matéria é um arquivo em conteudo/*.md: cabeçalho "chave: valor" entre linhas ---,
depois o texto em Markdown. O endereço é o nome do arquivo. As datas da agenda ficam em
conteudo/agenda.json.
"""
import hashlib
import json
import os
import re
from datetime import date, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import markdown
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

RAIZ = Path(__file__).resolve().parent
CONTEUDO = Path(os.environ.get("PORTAL_CONTEUDO", RAIZ / "conteudo"))
BASE = os.environ.get("PORTAL_URL", "https://cnpjvigia.com.br")
SP = ZoneInfo("America/Sao_Paulo")

EDITORIAS = {
    "reforma": ("Reforma tributária", "CBS, IBS, split payment e nota fiscal, traduzidos para quem tem empresa pequena."),
    "simples": ("Simples Nacional", "Prazos, DAS, enquadramento e o que muda na rotina de quem está no Simples."),
    "mei": ("MEI", "Limite, desenquadramento, contratação e obrigações do microempreendedor individual."),
    "gestao": ("Gestão e IA", "Tecnologia, dinheiro e rotina do pequeno negócio, com dados e fonte."),
}
MESES = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
SEMANA = "segunda-feira terça-feira quarta-feira quinta-feira sexta-feira sábado domingo".split()


def hoje():
    return datetime.now(SP).date()


def extenso(d):
    return f"{'1º' if d.day == 1 else d.day} de {MESES[d.month - 1]} de {d.year}"


def curta(d):
    return f"{'1º' if d.day == 1 else d.day} {MESES[d.month - 1][:3]}. {d.year}"


def _ler(arq):
    _, cab, corpo = arq.read_text("utf-8").split("---\n", 2)
    m = {}
    for linha in cab.strip().splitlines():
        k, v = linha.split(":", 1)
        k, v = k.strip(), v.strip()
        if k in ("resumo", "fonte"):
            m.setdefault(k, []).append(v)
        else:
            m[k] = v
    if m["editoria"] not in EDITORIAS:
        raise ValueError(f"{arq.name}: editoria desconhecida")
    m["slug"] = arq.stem
    m["publicado"] = datetime.fromisoformat(m["publicado"]).replace(tzinfo=SP)
    m["atualizado"] = datetime.fromisoformat(m["atualizado"]).replace(tzinfo=SP) if m.get("atualizado") else m["publicado"]
    m["fontes"] = [tuple(p.strip() for p in f.rsplit("|", 1)) for f in m.pop("fonte", [])]
    html = markdown.markdown(corpo, extensions=["tables", "attr_list"])
    m["html"] = Markup(html.replace("<table>", '<div class="tabela"><table>').replace("</table>", "</table></div>"))
    m["palavras"] = len(re.sub(r"<[^>]+>", " ", html).split())
    m["minutos"] = max(1, round(m["palavras"] / 200))
    m["ordem"] = int(m.get("ordem", 50))
    m["editoria_nome"] = EDITORIAS[m["editoria"]][0]
    m["url"] = f"/noticias/{m['slug']}"
    return m


def carregar():
    itens = [_ler(a) for a in CONTEUDO.glob("*.md")]
    return sorted(itens, key=lambda m: (-m["publicado"].toordinal(), m["ordem"], m["slug"]))


MATERIAS = carregar()
POR_SLUG = {m["slug"]: m for m in MATERIAS}
AGENDA = [{**x, "data": date.fromisoformat(x["data"])}
          for x in json.loads((CONTEUDO / "agenda.json").read_text("utf-8"))]


def publicadas():
    agora = datetime.now(SP)
    return [m for m in MATERIAS if m["publicado"] <= agora]


def proximos(n=None):
    h = hoje()
    return [x for x in AGENDA if x["data"] >= h][:n]


_estaticos = [RAIZ / "site" / "portal" / n for n in ("portal.css", "medicao.js")]
env = Environment(loader=FileSystemLoader(RAIZ / "templates"), autoescape=select_autoescape(["html", "xml"]),
                  trim_blocks=True, lstrip_blocks=True)
env.globals.update(EDITORIAS=EDITORIAS, BASE=BASE, MESES=MESES,
                   V=hashlib.md5(b"".join(p.read_bytes() for p in _estaticos)).hexdigest()[:8])
env.filters.update(extenso=extenso, curta=curta, iso=lambda d: d.isoformat(),
                   ld=lambda o: Markup(json.dumps(o, ensure_ascii=False).replace("<", "\\u003c")))

rota = APIRouter()


def pagina(modelo, status=200, **ctx):
    h = hoje()
    ctx.setdefault("atual", "")
    html = env.get_template(modelo).render(hoje=h, hoje_semana=SEMANA[h.weekday()], proximo=(proximos(1) or [None])[0], **ctx)
    html = html.replace("R$ ", "R$\u00a0").replace("nº ", "nº\u00a0")
    return HTMLResponse(html, status_code=status, headers={"Cache-Control": "public, max-age=300"})


def _org():
    return {"@type": "Organization", "name": "CNPJ Vigia", "url": BASE,
            "logo": {"@type": "ImageObject", "url": f"{BASE}/marca/icone-512.png"}}


def _trilha(*itens):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": n, "item": BASE + u} for i, (n, u) in enumerate(itens, 1)]}


@rota.get("/noticias")
def capa():
    ms = publicadas()
    return pagina("capa.html", materias=ms, agenda=proximos(7), atual="capa")


@rota.get("/noticias/editoria/{ed}")
def editoria(ed: str):
    if ed not in EDITORIAS:
        raise HTTPException(404, "Editoria não encontrada.")
    return pagina("editoria.html", ed=ed, nome=EDITORIAS[ed][0], texto=EDITORIAS[ed][1], atual=ed,
                  materias=[m for m in publicadas() if m["editoria"] == ed], agenda=proximos(4))


@rota.get("/noticias/feed.xml")
def feed():
    xml = env.get_template("feed.xml").render(materias=publicadas()[:30], rfc=format_datetime)
    return Response(xml, media_type="application/rss+xml; charset=utf-8")


@rota.get("/noticias/politica-editorial")
def politica():
    return pagina("politica.html")


@rota.get("/noticias/{slug}")
def materia(slug: str):
    m = POR_SLUG.get(slug)
    if not m or m not in publicadas():
        return pagina("404.html", 404, materias=publicadas()[:3])
    outras = [x for x in publicadas() if x is not m]
    outras.sort(key=lambda x: x["editoria"] != m["editoria"])
    dados = {"@context": "https://schema.org", "@graph": [
        {"@type": "NewsArticle", "headline": m["titulo"], "description": m["linha"],
         "datePublished": m["publicado"].isoformat(), "dateModified": m["atualizado"].isoformat(),
         "articleSection": m["editoria_nome"], "inLanguage": "pt-BR", "mainEntityOfPage": BASE + m["url"],
         "image": [f"{BASE}/portal/fotos/{m['foto']}-1600.webp"], "wordCount": m["palavras"],
         "author": {**_org(), "name": "Redação CNPJ Vigia", "url": f"{BASE}/noticias/politica-editorial"},
         "publisher": _org(), "citation": [u for _, u in m["fontes"]]},
        _trilha(("Notícias", "/noticias"), (m["editoria_nome"], f"/noticias/editoria/{m['editoria']}"), (m["titulo"], m["url"]))]}
    return pagina("materia.html", m=m, outras=outras[:3], dados=dados, atual=m["editoria"], agenda=proximos(3))


@rota.get("/agenda")
def agenda():
    return pagina("agenda.html", agenda=proximos(), atual="agenda")


@rota.get("/calculadora-limite-mei")
def calculadora():
    return pagina("calculadora.html", atual="calc")


# Verificação do Google Search Console. Não remover: o Google confere de novo periodicamente.
GSC = "google99d7c6919dee1bc9.html"


@rota.get("/" + GSC)
def verificacao_google():
    return HTMLResponse("google-site-verification: " + GSC)


@rota.get("/robots.txt")
def robots():
    return PlainTextResponse(f"User-agent: *\nAllow: /\nDisallow: /admin/\nDisallow: /api/\n\n"
                             f"Sitemap: {BASE}/sitemap.xml\nSitemap: {BASE}/sitemap-noticias.xml\n")


@rota.get("/sitemap.xml")
def sitemap():
    ms = publicadas()
    ult = max((m["atualizado"] for m in ms), default=None)
    urls = [("/", None), ("/noticias", ult), ("/agenda", None), ("/calculadora-limite-mei", None),
            ("/noticias/politica-editorial", None)]
    urls += [(f"/noticias/editoria/{e}", None) for e in EDITORIAS if any(m["editoria"] == e for m in ms)]
    urls += [(m["url"], m["atualizado"]) for m in ms]
    return Response(env.get_template("sitemap.xml").render(urls=urls), media_type="application/xml")


@rota.get("/sitemap-noticias.xml")
def sitemap_noticias():
    corte = datetime.now(SP) - timedelta(days=2)
    return Response(env.get_template("sitemap-noticias.xml").render(materias=[m for m in publicadas() if m["publicado"] >= corte]),
                    media_type="application/xml")


def bloco_inicial():
    """Trecho com as três matérias mais recentes, inserido na página inicial da consulta."""
    return env.get_template("_inicio.html").render(materias=publicadas()[:3])

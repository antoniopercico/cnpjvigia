import json
import re
import xml.dom.minidom

from fastapi.testclient import TestClient

import app as A
import portal as P

c = TestClient(A.app)
assert P.publicadas(), "nenhuma matéria publicada"


def test_paginas_abrem_e_links_internos_existem():
    fila, vistos = ["/", "/noticias"], set()
    while fila:
        u = fila.pop()
        if u in vistos:
            continue
        vistos.add(u)
        r = c.get(u)
        assert r.status_code == 200, u
        if "text/html" in r.headers["content-type"]:
            for h in re.findall(r'(?:href|src)="(/[^"#?]*)', r.text):
                fila.append(h)
    assert {m["url"] for m in P.MATERIAS} <= vistos


def test_materia_tem_fonte_resumo_foto_e_dados_estruturados():
    for m in P.MATERIAS:
        assert m["fontes"] and len(m["resumo"]) == 3 and len(m["titulo_seo"]) <= 60
        assert (P.RAIZ / f"site/portal/fotos/{m['foto']}-og.jpg").exists()
        h = c.get(m["url"]).text
        d = json.loads(re.search(r'ld\+json">(.*?)</script>', h, re.S).group(1))
        assert d["@graph"][0]["headline"] .replace("\u00a0", " ") == m["titulo"] and h.count("<h1") == 1


def test_xml_valido_e_404():
    for u in ("/noticias/feed.xml", "/sitemap.xml", "/sitemap-noticias.xml"):
        xml.dom.minidom.parseString(c.get(u).content)
    assert c.get("/noticias/nao-existe").status_code == 404
    assert c.get("/noticias/editoria/x").status_code == 404


def test_head_e_www():
    r = c.head("/noticias")
    assert r.status_code == 200 and not r.content
    r = c.get("/noticias?a=1", headers={"host": "www.cnpjvigia.com.br"}, follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "https://cnpjvigia.com.br/noticias?a=1"
    r = c.get("/", headers={"host": "www.cnpjvigia.com.br"}, follow_redirects=False)
    assert r.headers["location"] == "https://cnpjvigia.com.br/"
    assert c.get("/").status_code == 200


def test_paginas_tem_medicao_e_contexto():
    m = P.publicadas()[0]
    for u, t in (("/", "inicio"), ("/noticias", "capa"), (m["url"], "materia"), ("/agenda", "agenda"),
                 ("/calculadora-limite-mei", "calculadora"), ("/noticias/editoria/mei", "editoria")):
        h = c.get(u).text
        assert f'data-tipo="{t}"' in h and h.count("/portal/medicao.js?v=") == 1, u
    assert f'data-materia="{m["slug"]}"' in c.get(m["url"]).text

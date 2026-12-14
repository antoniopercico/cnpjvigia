"""Importa as bases públicas para um SQLite compacto, consultado pela API.

Fontes (todas públicas, sem autorização):
- PGFN, dívida ativa da União e do FGTS, base completa publicada a cada trimestre
  https://dadosabertos.pgfn.gov.br/
- CGU, Portal da Transparência: CEIS e CNEP (empresas inidôneas, suspensas e punidas)

Uso:
    python importar.py pgfn [2026_trimestre_03]   # baixa e importa as 3 bases da PGFN (sem argumento: a mais recente)
    python importar.py pgfn-local arquivo.zip GRUPO  # importa um zip já baixado
    python importar.py sancoes [20261211]            # CEIS + CNEP (sem argumento: de ontem)
"""
import csv
import io
import sqlite3
import sys
import tempfile
import time
import urllib.request
import zipfile

import os
DB = os.environ.get("ALERTA_DB", "alerta.db")
PGFN = "https://dadosabertos.pgfn.gov.br/{tri}/Dados_abertos_{arq}.zip"
GRUPOS = {"Sistema_SIDA": "geral", "Previdenciario": "previdenciaria", "FGTS": "fgts",
          "Nao_Previdenciario": "geral"}
CGU = "https://portaldatransparencia.gov.br/download-de-dados/{cad}/{dia}"


def so_digitos(s):
    return "".join(c for c in s if c.isdigit())


def conectar(path=DB):
    db = sqlite3.connect(path)
    db.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS pgfn(
      cnpj TEXT, raiz TEXT, grupo TEXT, tipo_devedor TEXT,
      inscricoes INTEGER, valor REAL, em_cobranca INTEGER, suspensas INTEGER,
      ajuizadas INTEGER, ultima_inscricao TEXT, nome TEXT, uf TEXT);
    CREATE INDEX IF NOT EXISTS pgfn_cnpj ON pgfn(cnpj);
    CREATE INDEX IF NOT EXISTS pgfn_raiz ON pgfn(raiz);
    CREATE TABLE IF NOT EXISTS sancoes(
      cnpj TEXT, raiz TEXT, cadastro TEXT, categoria TEXT, inicio TEXT, fim TEXT,
      orgao TEXT, uf_orgao TEXT);
    CREATE INDEX IF NOT EXISTS sancoes_raiz ON sancoes(raiz);
    CREATE TABLE IF NOT EXISTS meta(chave TEXT PRIMARY KEY, valor TEXT);
    CREATE TABLE IF NOT EXISTS leads(
      criado TEXT DEFAULT (datetime('now')), nome TEXT, whatsapp TEXT, cnpj TEXT,
      razao_social TEXT, nota INTEGER, origem TEXT);
    """)
    return db


def baixar(url):
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    with urllib.request.urlopen(url, timeout=120) as r:
        while bloco := r.read(1 << 20):
            tmp.write(bloco)
    tmp.close()
    return tmp.name


def data_iso(br):
    d = br.strip().split("/")
    return f"{d[2]}-{d[1]}-{d[0]}" if len(d) == 3 else ""


def importar_pgfn_zip(db, caminho, grupo):
    """Lê o zip em streaming, só pessoas jurídicas, e agrega por CNPJ."""
    db.execute("DROP TABLE IF EXISTS stg")
    db.execute("CREATE TEMP TABLE stg(cnpj TEXT, tipo TEXT, situacao TEXT, ajuizado INTEGER,"
               " data TEXT, valor REAL, nome TEXT, uf TEXT)")
    linhas = 0
    with zipfile.ZipFile(caminho) as z:
        for nome in z.namelist():
            if not nome.lower().endswith(".csv"):
                continue
            with z.open(nome) as f:
                leitor = csv.DictReader(io.TextIOWrapper(f, encoding="latin-1", newline=""), delimiter=";")
                lote = []
                for r in leitor:
                    if r.get("TIPO_PESSOA", "").startswith("Pessoa f"):
                        continue
                    cnpj = so_digitos(r.get("CPF_CNPJ", ""))
                    if len(cnpj) != 14:
                        continue
                    try:
                        valor = float(r.get("VALOR_CONSOLIDADO", "0").replace(",", ".") or 0)
                    except ValueError:
                        valor = 0.0
                    lote.append((cnpj, r.get("TIPO_DEVEDOR", ""), r.get("TIPO_SITUACAO_INSCRICAO", ""),
                                 1 if r.get("INDICADOR_AJUIZADO", "").upper().startswith("S") else 0,
                                 data_iso(r.get("DATA_INSCRICAO", "")), valor,
                                 r.get("NOME_DEVEDOR", ""), r.get("UF_DEVEDOR", "")))
                    if len(lote) >= 50000:
                        db.executemany("INSERT INTO stg VALUES (?,?,?,?,?,?,?,?)", lote)
                        linhas += len(lote)
                        lote = []
                db.executemany("INSERT INTO stg VALUES (?,?,?,?,?,?,?,?)", lote)
                linhas += len(lote)
    db.execute("DELETE FROM pgfn WHERE grupo=?", (grupo,))
    db.execute("""
      INSERT INTO pgfn SELECT cnpj, substr(cnpj,1,8), ?, tipo, count(*), round(sum(valor),2),
        sum(situacao LIKE 'Em cobran%'), sum(situacao NOT LIKE 'Em cobran%'), sum(ajuizado),
        max(data), max(nome), max(uf)
      FROM stg GROUP BY cnpj, tipo""", (grupo,))
    db.execute("DROP TABLE stg")
    db.commit()
    return linhas


def importar_pgfn(db, trimestre):
    for arq, grupo in [("Sistema_SIDA", "geral"), ("Previdenciario", "previdenciaria"), ("FGTS", "fgts")]:
        t = time.time()
        caminho = baixar(PGFN.format(tri=trimestre, arq=arq))
        n = importar_pgfn_zip(db, caminho, grupo)
        print(f"PGFN {grupo}: {n} inscrições de PJ em {time.time() - t:.0f}s")
    db.execute("INSERT OR REPLACE INTO meta VALUES ('pgfn_trimestre', ?)", (trimestre,))
    db.commit()


def ultimo_trimestre():
    with urllib.request.urlopen("https://dadosabertos.pgfn.gov.br/", timeout=30) as r:
        html = r.read().decode("latin-1")
    import re
    return sorted(set(re.findall(r"20\d{2}_trimestre_0[1-4]", html)))[-1]


def importar_sancoes(db, dia):
    db.execute("DELETE FROM sancoes")
    total = 0
    for cad in ("ceis", "cnep"):
        caminho = baixar(CGU.format(cad=cad, dia=dia))
        with zipfile.ZipFile(caminho) as z:
            for nome in z.namelist():
                with z.open(nome) as f:
                    leitor = csv.reader(io.TextIOWrapper(f, encoding="latin-1", newline=""), delimiter=";")
                    cab = next(leitor)
                    i = {c: n for n, c in enumerate(cab)}
                    col = lambda r, nomecol: r[i[nomecol]] if nomecol in i else ""
                    lote = []
                    for r in leitor:
                        if col(r, "TIPO DE PESSOA") != "J":
                            continue
                        cnpj = so_digitos(col(r, "CPF OU CNPJ DO SANCIONADO"))
                        if len(cnpj) != 14:
                            continue
                        lote.append((cnpj, cnpj[:8], cad.upper(), col(r, "CATEGORIA DA SANÇÃO"),
                                     data_iso(col(r, "DATA INÍCIO SANÇÃO")), data_iso(col(r, "DATA FINAL SANÇÃO")),
                                     col(r, "ÓRGÃO SANCIONADOR"), col(r, "UF ÓRGÃO SANCIONADOR")))
                    db.executemany("INSERT INTO sancoes VALUES (?,?,?,?,?,?,?,?)", lote)
                    total += len(lote)
    db.execute("INSERT OR REPLACE INTO meta VALUES ('sancoes_dia', ?)", (dia,))
    db.commit()
    print(f"Sanções: {total} registros de empresas")


if __name__ == "__main__":
    cmd = sys.argv[1]
    db = conectar()
    if cmd == "pgfn":
        tri = sys.argv[2] if len(sys.argv) > 2 else ultimo_trimestre()
        atual = dict(db.execute("SELECT chave, valor FROM meta").fetchall()).get("pgfn_trimestre")
        if tri == atual:
            print("PGFN já está no trimestre", tri)
        else:
            importar_pgfn(db, tri)
            db.execute("VACUUM")
    elif cmd == "pgfn-local":
        print(importar_pgfn_zip(db, sys.argv[2], sys.argv[3]), "inscrições")
    elif cmd == "sancoes":
        from datetime import date, timedelta
        dia = sys.argv[2] if len(sys.argv) > 2 else (date.today() - timedelta(days=1)).strftime("%Y%m%d")
        importar_sancoes(db, dia)

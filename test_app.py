import app as A
from fastapi.testclient import TestClient

BASE = {"descricao_situacao_cadastral": "ATIVA", "opcao_pelo_simples": True, "razao_social": "X LTDA"}
SEM = {"principal": [], "corresponsavel": [], "filiais": []}
D = lambda **k: {"grupo": "geral", "inscricoes": 2, "valor": 15000.5, "em_cobranca": 2, "suspensas": 0,
                 "ajuizadas": 0, "ultima_inscricao": "2026-01-10", **k}

def test_cnpj_valido():
    assert A.valido("19131243000197") and A.valido("11222333000181")
    assert not A.valido("11222333000182") and not A.valido("11111111111111")

def test_empresa_limpa_nota_100():
    n, f, a = A.avaliar(BASE, SEM, [])
    assert (n, f, a) == (100, "em_ordem", [])

def test_divida_em_cobranca_ajuizada():
    n, f, a = A.avaliar(BASE, {**SEM, "principal": [D(ajuizadas=1)]}, [])
    assert n == 55 and f == "atencao" and a[0]["valor"] == 15000.50
    assert all(x["fonte"] and x["acao"] for x in a)

def test_inapta_com_sancao_vira_risco():
    rec = {**BASE, "descricao_situacao_cadastral": "INAPTA"}
    n, f, a = A.avaliar(rec, SEM, [{"vigente": True, "categoria": "Suspensão", "cadastro": "CEIS"}])
    assert n == 10 and f == "risco" and len(a) == 2

def test_divida_suspensa_e_alerta_leve():
    n, _, a = A.avaliar(BASE, {**SEM, "principal": [D(em_cobranca=0, suspensas=2)]}, [])
    assert n == 90 and a[0]["nivel"] == "atencao"

def test_api_ponta_a_ponta(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "DB", str(tmp_path / "t.db"))
    import importar; importar.conectar(A.DB).close()
    monkeypatch.setattr(A, "receita", lambda conn, c: {**BASE, "qsa": [{"nome_socio": "ANA"}]})
    c = TestClient(A.app)
    assert c.get("/api/consulta/11222333000182").status_code == 400
    r = c.get("/api/consulta/11.222.333/0001-81").json()
    assert r["nota"] == 100 and r["socios"][0]["nome"] == "ANA" and "Simples" in r["reforma"]
    assert c.post("/api/lead", json={"nome": "Ana", "whatsapp": "(11) 99999-0000", "cnpj": "11222333000181"}).status_code == 201
    assert c.post("/api/lead", json={"nome": "A", "whatsapp": "1"}).status_code == 400


def test_sem_receita_avalia_so_o_que_respondeu():
    n, f, a = A.avaliar(None, {**SEM, "principal": [D()]}, None)
    assert n == 65 and [x["titulo"] for x in a] == ["Dívida ativa em cobrança"]


def test_rota_com_receita_fora_do_ar(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(A, "receita", lambda conn, c: (_ for _ in ()).throw(A.ErroFonte()))
    r = TestClient(A.app).get("/api/consulta/19131243000197")
    assert r.status_code == 200
    j = r.json()
    assert j["parcial"] is True and j["fontes"]["receita"]["ok"] is False and j["empresa"] is None

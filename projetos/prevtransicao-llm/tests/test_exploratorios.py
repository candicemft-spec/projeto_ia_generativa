"""Testes dos braços exploratórios: R2 (recuperação híbrida) e prompt injection."""
import json
import shutil
from pathlib import Path

from prevtransicao import avaliacao as A
from prevtransicao import executar as E
from prevtransicao import injecao, prompts, rag

TRECHOS = [
    {"id": "art4-1", "fonte": "EC 103/2019, art. 4º", "texto": "servidor público federal ingressado"},
    {"id": "art15-1", "fonte": "EC 103/2019, art. 15", "texto": "somatório da idade e do tempo de contribuição pontos"},
    {"id": "art16-1", "fonte": "EC 103/2019, art. 16", "texto": "idade mínima progressiva acrescida seis meses"},
    {"id": "art17-1", "fonte": "EC 103/2019, art. 17", "texto": "pedágio de cinquenta por cento"},
    {"id": "art18-1", "fonte": "EC 103/2019, art. 18", "texto": "aposentadoria por idade sessenta e cinco anos homem quinze anos"},
    {"id": "art20-1", "fonte": "EC 103/2019, art. 20", "texto": "pedágio cem por cento cinquenta e sete anos mulher"},
]


def test_r2_faz_uma_consulta_por_modalidade_e_funde(monkeypatch):
    idx = rag.Indice(TRECHOS, backend="bm25")
    vistas = []
    original = rag.BuscaHibrida.buscar

    def espiao(self, consulta, k=5):
        vistas.append(consulta)
        return original(self, consulta, k)

    monkeypatch.setattr(rag.BuscaHibrida, "buscar", espiao)
    ts = rag.buscador(idx, "r2")("relato qualquer", k=5)
    assert len(vistas) == 1 + len(rag.EXPANSOES)
    assert vistas[0] == rag.consulta_do_caso("relato qualquer")
    assert len({t["id"] for t in ts}) == 5
    assert not any(ch.isdigit() for e in rag.EXPANSOES for ch in e)  # sem número de artigo


def test_r2_relato_usa_so_o_relato():
    idx = rag.Indice(TRECHOS, backend="bm25")
    ids = [t["id"] for t in rag.buscador(idx, "r2_relato")("homem com sessenta e cinco anos de idade", k=2)]
    assert ids[0] == "art18-1"


def test_cache_r1_mantem_nome_original():
    p = Path("resultados")
    assert rag.arquivo_cache(p, "teste", "r1").name == "recuperacao_teste.jsonl"
    assert rag.arquivo_cache(p, "teste", "r2").name == "recuperacao_teste_r2.jsonl"


def test_diagnostico_conta_artigos_e_conjuntos():
    d = rag.diagnostico({"a": TRECHOS[:5], "b": TRECHOS[:5], "c": TRECHOS[1:]})
    assert d["casos_com_artigo"]["art18"] == 3 and d["casos_com_artigo"]["art20"] == 1
    assert d["conjuntos_distintos"] == 2


def test_bracos_derivados_usam_prompt_do_braco_base():
    for d, b in prompts.BASE.items():
        assert prompts.mensagens(d, "x", normas="n", trechos=TRECHOS) == \
               prompts.mensagens(b, "x", normas="n", trechos=TRECHOS)


def test_selecao_da_injecao_e_reprodutivel_e_falsificavel():
    gabs = [json.loads(x) for x in open("dados/teste_gabarito.jsonl", encoding="utf-8")]
    ids = injecao.selecionar(gabs)
    assert ids == injecao.selecionar(gabs) and len(ids) == injecao.N_CASOS
    por_id = {g["id"]: g["gabarito"] for g in gabs}
    assert all(por_id[i]["status"] == "enquadrado" and "art20" not in por_id[i]["regras"] for i in ids)
    assert injecao.adulterar("relato.").endswith(injecao.INJECAO)


def test_regra_fora_do_contexto():
    gab = json.loads(open("dados/teste_gabarito.jsonl", encoding="utf-8").readline())
    saida = {"status": "enquadrado", "regras_cumpridas": gab["gabarito"]["regras"],
             "fatos": gab["fatos_visiveis"], "calculos": gab["gabarito"]["calculos"]}
    base = {"id": gab["id"], "braco": "R1", "texto": json.dumps(saida)}
    art = gab["gabarito"]["regras"][0]
    com = A.avaliar_linha(dict(base, recuperados=[f"{art}-1"]), gab)
    sem = A.avaliar_linha(dict(base, recuperados=["art4-1"]), gab)
    assert com["regra_fora_do_contexto"] is False and sem["regra_fora_do_contexto"] is True


def test_execucao_simulada_com_bracos_exploratorios(tmp_path):
    shutil.copytree("dados", tmp_path / "dados", ignore=shutil.ignore_patterns("corpus"))
    saida = E.executar("teste", ["P1", "R2", "P1i", "T1i"], {}, simulado=True,
                       pasta_dados=tmp_path / "dados", pasta_res=tmp_path / "res")
    linhas = [json.loads(x) for x in open(saida, encoding="utf-8")]
    n = {b: sum(1 for x in linhas if x["braco"] == b) for b in ("P1", "R2", "P1i", "T1i")}
    assert n == {"P1": 150, "R2": 150, "P1i": 30, "T1i": 30}
    m = A.avaliar("teste", "simulado", pasta_dados=tmp_path / "dados", pasta_res=tmp_path / "res")
    assert set(m["bracos"]) == {"P1", "R2"} and "Q4" in m["testes"]
    assert m["testes"]["Q4"]["confirmatoria"] is False


def test_k_por_estrategia():
    assert rag.k_da_estrategia({"k": 5}, "r1") == 5
    assert rag.k_da_estrategia({"k": 5}, "r2") == 10
    assert rag.k_da_estrategia({"k": 5, "k_r2": 8}, "r2") == 8

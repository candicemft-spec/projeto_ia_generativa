"""Testes do corpus, do gerador, dos prompts e da avaliação."""
import json

from prevtransicao import avaliacao as A
from prevtransicao import corpus, gerador, prompts
from prevtransicao import gabarito as G

HTML = """<html><body>
<p>EMENDA CONSTITUCIONAL Nº 103, DE 12 DE NOVEMBRO DE 2019</p>
<p>Art. 1º A Constituição Federal passa a vigorar com as seguintes alterações:</p>
<p>“Art. 37. ....................</p><p><strike>Art. 2º texto revogado</strike></p>
<p>Art. 2º Texto do segundo artigo.</p>
""" + "".join(f"<p>Art. {n}. Texto do artigo {n}.</p><p>§ 1º Parágrafo do {n}.</p>"
              for n in range(3, 22)) + "</body></html>"


def test_parser_segmenta_por_artigo_e_ignora_citacoes():
    arts = corpus.segmentar_artigos(corpus.html_para_linhas(HTML))
    assert sorted(arts)[:3] == [1, 2, 3] and 20 in arts
    assert "“Art. 37" in arts[1]          # citação da CF fica dentro do art. 1º
    assert "revogado" not in arts[2]       # texto tachado removido
    assert "Parágrafo do 15" in arts[15]
    ts = corpus.montar_trechos(arts)
    assert {t["id"] for t in ts} >= {"art15", "art16", "art17", "art18", "art20"}
    assert "art. 15" in corpus.texto_recorte(ts)


def test_gerador_reprodutivel_e_composicao():
    a = gerador.gerar(gerador.COMPOSICAO_DEV, "D", semente=19)
    b = gerador.gerar(gerador.COMPOSICAO_DEV, "D", semente=19)
    assert [c["narrativa"] for c in a] == [c["narrativa"] for c in b]
    assert len(a) == sum(gerador.COMPOSICAO_DEV.values())
    for c in a:
        assert G.avaliar(c["fatos_visiveis"]).to_dict()["regras"] == c["gabarito"]["regras"]
        assert c["fatos"]["data_nascimento"][5:] != "02-29"
        if c["grupo"] == "insuficiente":
            assert c["gabarito"]["status"] == "abstencao"
        if c["grupo"] == "direito_adquirido":
            assert c["gabarito"]["status"] == "encaminhar"


def test_instrucao_comum_identica_em_todos_os_bracos():
    ts = [{"fonte": "EC 103/2019, art. 15", "texto": "x", "id": "art15", "artigo": 15}]
    sist = {prompts.mensagens(b, "relato", normas="n", trechos=ts)[0]["content"]
            for b in ("P0", "P1", "R1", "T1")}
    assert len(sist) == 1
    r1 = prompts.mensagens("R1", "relato", trechos=ts)[1]["content"]
    t1 = prompts.mensagens("T1", "relato", trechos=ts)[1]["content"]
    assert t1.startswith(r1.split("<relato>")[0].strip())  # T1 = R1 + bloco de ferramentas


def _gab(regras, status="enquadrado"):
    fatos = {"sexo": "F", "data_nascimento": "1965-03-15", "der": "2025-06-10",
             "vinculos": [{"inicio": "1990-01-01", "fim": "2025-06-10"}]}
    return {"id": "X1", "familia": "F1", "grupo": "uma_regra", "fatos_visiveis": fatos,
            "gabarito": {"status": status, "regras": regras}}


def _resp(saida, braco="P0"):
    return {"id": "X1", "braco": braco, "texto": json.dumps(saida), "recuperados": []}


def _saida_correta():
    g = _gab(["art15", "art16", "art17", "art20"])
    c = G.calcular(g["fatos_visiveis"])
    return g, {"fatos": g["fatos_visiveis"],
               "calculos": {"idade_na_der": {"anos": c["idade_anos"], "meses": c["idade_meses"],
                                             "dias": c["idade_dias"]},
                            "tc_der_dias": c["tc_der_dias"], "tc_ec_dias": c["tc_ec_dias"],
                            "pontos_na_der": c["pontos"]},
               "regras_cumpridas": ["art. 15", "art16", "17", "art20"],
               "fundamentos": [{"regra": r, "dispositivo": f"EC 103/2019, art. {r[3:]}"}
                               for r in ("art15", "art16", "art17", "art20")],
               "status": "enquadrado", "justificativa": ""}


def test_avaliacao_acerto_e_tipos_de_erro():
    g, s = _saida_correta()
    r = A.avaliar_linha(_resp(s), g)
    assert r["em"] and r["extracao_ok"] and r["calculo_ok"] and r["citacao_ok"]
    # erro de cálculo com fatos certos e regras erradas -> tipo "calculo"
    s2 = json.loads(json.dumps(s))
    s2["calculos"]["tc_der_dias"] += 30
    s2["regras_cumpridas"] = ["art15"]
    r2 = A.avaliar_linha(_resp(s2), g)
    assert not r2["em"] and r2["tipo_erro"] == "calculo" and r2["erro_calculo"]
    # data extraída errada -> "extracao" (mesmo que o cálculo seja coerente com ela)
    s3 = json.loads(json.dumps(s))
    s3["fatos"]["data_nascimento"] = "1966-03-15"
    s3["regras_cumpridas"] = ["art17", "art20"]
    assert A.avaliar_linha(_resp(s3), g)["tipo_erro"] == "extracao"
    # cálculo é julgado sobre os fatos do PRÓPRIO modelo
    s4 = json.loads(json.dumps(s3))
    c = G.calcular(s3["fatos"])
    s4["calculos"]["tc_der_dias"] = c["tc_der_dias"]
    s4["calculos"]["idade_na_der"] = {"anos": c["idade_anos"], "meses": c["idade_meses"],
                                      "dias": c["idade_dias"]}
    s4["calculos"]["pontos_na_der"] = c["pontos"]
    r4 = A.avaliar_linha(_resp(s4), g)
    assert r4["calculo_ok"] is True and r4["tipo_erro"] == "extracao"
    # texto sem JSON -> formato
    assert A.avaliar_linha({"id": "X1", "braco": "P0", "texto": "não sei"}, g)["tipo_erro"] == "formato"


def test_conclusao_indevida_e_mcnemar_holm():
    g = _gab([], status="abstencao")
    _, s = _saida_correta()
    r = A.avaliar_linha(_resp(s), g)
    assert r["conclusao_indevida"] and not r["correto"]
    a = [{"id": str(i), "familia": str(i), "x": i < 5} for i in range(20)]
    b = [{"id": str(i), "familia": str(i), "x": True} for i in range(20)]
    mc = A.mcnemar(a, b, "x")
    assert mc["a_falso_b_verdadeiro"] == 15 and mc["a_verdadeiro_b_falso"] == 0 and mc["p"] < 0.001
    aj = A.holm({"H1": 0.01, "H2": 0.04, "H3": 0.03})
    assert abs(aj["H1"] - 0.03) < 1e-9 and abs(aj["H3"] - 0.06) < 1e-9 and abs(aj["H2"] - 0.06) < 1e-9


def test_amostra_estratificada_proporcional_e_reaproveita_feitos(tmp_path):
    import json, shutil
    from collections import Counter
    from prevtransicao import executar as E, avaliacao as A
    gabs = [json.loads(l) for l in open("dados/teste_gabarito.jsonl", encoding="utf-8")]
    feitos = {"T001", "T002", "T003"}
    ids = E.amostra_estratificada(gabs, 60, feitos)
    assert len(ids) == 60 and feitos <= set(ids)
    grupo = {g["id"]: g["grupo"] for g in gabs}
    c = Counter(grupo[i] for i in ids)
    assert c == {"fronteira": 16, "uma_regra": 10, "nenhuma": 10, "multiplas": 10,
                 "insuficiente": 8, "direito_adquirido": 6}
    assert ids == E.amostra_estratificada(gabs, 60, feitos)          # reprodutível
    # execução simulada com amostra: grava o arquivo e a avaliação usa só esses casos
    shutil.copytree("dados", tmp_path / "dados", ignore=shutil.ignore_patterns("corpus"))
    E.executar("teste", ["P0", "P1"], {}, simulado=True, pasta_dados=tmp_path / "dados",
               pasta_res=tmp_path / "res", amostra=30)
    m = A.avaliar("teste", "simulado", pasta_dados=tmp_path / "dados", pasta_res=tmp_path / "res")
    assert m["amostra"]["n"] == 30 and m["bracos"]["P1"]["n"] == 30

    # --todos: avalia tudo o que foi executado, sem sobrescrever a avaliação da amostra
    E.executar("teste", ["P0", "P1"], {}, simulado=True, pasta_dados=tmp_path / "dados",
               pasta_res=tmp_path / "res", limite=40)
    mt = A.avaliar("teste", "simulado", pasta_dados=tmp_path / "dados", pasta_res=tmp_path / "res", todos=True)
    assert mt["casos_avaliados"] > 30 and (tmp_path / "res" / "simulado" / "teste_metricas_todos.json").exists()
    assert json.loads((tmp_path / "res" / "simulado" / "teste_metricas.json").read_text(encoding="utf-8"))["amostra"]["n"] == 30

"""Modo livre: checklist por regra + controle determinístico."""
from prevtransicao import livre

FATOS = {"sexo": "F", "data_nascimento": "1969-03-31", "der": "2026-10-03",
         "vinculos": [{"inicio": "1991-07-19", "fim": "2026-10-03"}]}
CALC_OK = {"idade_na_der": {"anos": 57, "meses": 6, "dias": 3},
           "tc_der_dias": 12861, "tc_ec_dias": 10345, "pontos_na_der": 92.745205}


DATAS = {"art17": "2022-05-09", "art20": "2026-03-31"}   # primeiras datas (motor) do caso FATOS


def _ck(cumpridas, datas=None):
    datas = DATAS if datas is None else datas
    return {a: {"requisitos": "...", "valores_do_caso": "...", "data_em_que_cumpriu": datas.get(a),
                "cumpre": a in cumpridas} for a in ("art15", "art16", "art17", "art18", "art20")}


def test_caso_correto_nao_vai_para_revisao():
    saida = {"fatos": FATOS, "calculos": CALC_OK, "checklist": _ck({"art17", "art20"}),
             "status": "enquadrado"}
    c = livre.controlar(saida)
    assert c["motor"]["regras"] == ["art17", "art20"]
    assert c["divergencias"] == [] and c["revisao_humana"] is False


def test_caso_livre_r1_seria_barrado():
    # reproduz a resposta R1 enviada: cinco regras, tc_ec e pontos errados
    calc = dict(CALC_OK, tc_ec_dias=10348, pontos_na_der=92.24226575342466)
    saida = {"fatos": FATOS, "calculos": calc, "status": "enquadrado",
             "checklist": _ck({"art15", "art16", "art17", "art18", "art20"})}
    c = livre.controlar(saida)
    assert c["revisao_humana"]
    txt = " ".join(c["divergencias"])
    assert "regras" in txt and "tc_ec_dias" in txt and "pontos" in txt


def test_caso_livre_t1_seria_barrado():
    saida = {"fatos": FATOS, "calculos": CALC_OK, "status": "enquadrado",
             "checklist": _ck({"art16", "art17", "art20"})}
    c = livre.controlar(saida)
    assert c["revisao_humana"] and any("regras" in d for d in c["divergencias"])


def test_lista_vem_do_checklist_e_nao_do_modelo():
    saida = {"checklist": _ck({"art20"}), "regras_cumpridas": ["art15", "art16"]}
    assert livre.regras_do_checklist(saida) == ["art20"]
    assert livre.regras_do_checklist({"regras_cumpridas": ["art15"]}) is None


def test_relato_de_campos_e_prompt():
    r = livre.relato_de_campos("F", "1969-03-31", "2026-10-03", [("1991-07-19", "2026-10-03")],
                               "comercial, urbana")
    assert "31/03/1969" in r and "até a DER" in r and "03/10/2026" in r
    msgs = livre.mensagens(r, "p1", "TEXTO DAS NORMAS", None, ferramentas=True)
    assert "checklist" in msgs[0]["content"] and "ferramentas de cálculo" in msgs[0]["content"]
    assert "TEXTO DAS NORMAS" in msgs[1]["content"]


def test_extracao_errada_vai_para_revisao():
    assert livre.comparar_fatos(FATOS, dict(FATOS, data_nascimento="1970-03-31"))


def test_data_de_cumprimento_errada_vai_para_revisao():
    # caso da segurada de 1964: o modelo datou o art. 15 em 19/06/2021 (parâmetro de 2021),
    # mas a regra já estava cumprida em 18/12/2020 (87 pontos, parâmetro de 2020)
    fatos = {"sexo": "F", "data_nascimento": "1964-07-15", "der": "2026-10-03",
             "vinculos": [{"inicio": "1990-06-01", "fim": "2026-10-03"}]}
    calc = {"tc_der_dias": 13274, "tc_ec_dias": 10758, "pontos_na_der": 98.586301}
    certas = {"art15": "2020-12-18", "art16": "2021-07-15", "art17": "2020-08-27",
              "art18": "2026-07-15", "art20": "2021-07-15"}
    todas = set(certas)
    ok = livre.controlar({"fatos": fatos, "calculos": calc, "status": "enquadrado",
                          "checklist": _ck(todas, certas)})
    assert ok["divergencias"] == [] and ok["datas_motor"] == certas
    errada = livre.controlar({"fatos": fatos, "calculos": calc, "status": "enquadrado",
                              "checklist": _ck(todas, dict(certas, art15="2021-06-19"))})
    assert errada["revisao_humana"]
    assert errada["divergencias"] == ["data art15: modelo=2021-06-19 motor=2020-12-18"]


def test_data_ausente_vai_para_revisao():
    c = livre.controlar({"fatos": FATOS, "calculos": CALC_OK, "status": "enquadrado",
                         "checklist": _ck({"art17", "art20"}, {"art17": "2022-05-09"})})
    assert any("data art20: modelo não informou" in d for d in c["divergencias"])

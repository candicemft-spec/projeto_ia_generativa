"""RMI por regra e regra mais vantajosa (prevtransicao/rmi.py)."""
import pytest

from prevtransicao import gabarito as G
from prevtransicao import rmi

FATOS = {"sexo": "F", "data_nascimento": "1969-03-31", "der": "2026-10-03",
         "vinculos": [{"inicio": "1991-07-19", "fim": "2026-10-03"}]}


def _sal(valor, fatos=FATOS):
    return rmi.salarios_sinteticos(fatos["vinculos"][0]["inicio"], fatos["der"], valor)


def test_coeficiente_art26():
    assert rmi.coeficiente_art26("F", 35 * 365)[0] == 1.0     # 60% + 2% x 20
    assert rmi.coeficiente_art26("M", 35 * 365)[0] == 0.9     # 60% + 2% x 15
    assert rmi.coeficiente_art26("F", 14 * 365)[0] == 0.6
    assert rmi.coeficiente_art26("F", 40 * 365)[0] == 1.1     # sem limite superior


def test_fator_previdenciario_conferido_a_mao():
    # Tc = 12861/365 + 5 = 40,2356; Id = 57,5096; Es = 25,0 (IBGE 2024, 57 anos)
    # f = (40,2356 x 0,31 / 25) x (1 + (57,5096 + 40,2356 x 0,31) / 100) = 0,8481
    fp = rmi.fator_previdenciario("F", float(G.idade_decimal(G._d("1969-03-31"), G._d("2026-10-03"))), 12861, 25.0)
    assert fp["fator"] == 0.8481


def test_caso_da_segurada_art20_e_o_mais_vantajoso():
    res = rmi.calcular(FATOS, _sal(5000.0), ["art17", "art20"])
    por = {o["regra"]: o["rmi"] for o in res["opcoes"]}
    assert por == {"art20": 5000.0, "art17": 4240.5}
    assert res["mais_vantajosa"] == "art20" and res["diferenca_mensal"] == 759.5
    assert res["media"]["competencias"] == 387   # 07/1994 a 09/2026


def test_teto_e_piso():
    alto = rmi.calcular(FATOS, _sal(20000.0), ["art20"])
    assert alto["media"]["limitada_ao_teto"] and alto["opcoes"][0]["rmi"] == 8475.55
    baixo = rmi.calcular(FATOS, _sal(1000.0), ["art17"])
    assert baixo["salario_beneficio"] == 1621.0
    assert baixo["opcoes"][0]["rmi"] == 1621.0 and baixo["opcoes"][0]["ajuste"] == "elevada ao salário mínimo"


def test_homem_pontos_usa_limiar_de_20_anos():
    fatos = {"sexo": "M", "data_nascimento": "1960-01-10", "der": "2026-10-03",
             "vinculos": [{"inicio": "1985-02-01", "fim": "2026-10-03"}]}
    regras = G.avaliar(fatos).to_dict()["regras"]
    assert "art15" in regras
    res = rmi.calcular(fatos, rmi.salarios_sinteticos("1985-02-01", "2026-10-03", 4000.0), regras,
                       es_informada=20.0)
    o = {x["regra"]: x for x in res["opcoes"]}["art15"]
    anos = G.tc_dias(fatos["vinculos"], G._d("2026-10-03")) // 365
    assert o["multiplicador"] == round(0.60 + 0.02 * (anos - 20), 4)


def test_expectativa_fora_da_tabua_exige_valor_informado():
    fatos = dict(FATOS, der="2027-03-01", vinculos=[{"inicio": "1991-07-19", "fim": "2027-03-01"}])
    with pytest.raises(ValueError):
        rmi.calcular(fatos, _sal(5000.0, fatos), ["art17"],
                     params={**rmi.carregar_parametros(), "limites": {"2027": {"piso": 1, "teto": 9e9, "fonte": "teste"}}})


def test_csv_em_formato_brasileiro(tmp_path):
    p = tmp_path / "sal.csv"
    p.write_text("competencia;valor\n1994-06;999,00\n1994-07;1.234,56\n1994-08;2.000,00\n", encoding="utf-8")
    s = rmi.ler_salarios(p)
    assert s[1]["valor"] == 1234.56
    assert rmi.media(s, 1e9)["competencias"] == 2   # 06/1994 fica de fora (art. 26, caput)

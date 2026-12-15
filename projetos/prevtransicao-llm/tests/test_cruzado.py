"""Validação cruzada: implementação A (gabarito) x implementação B (ferramentas).

As duas foram escritas de forma independente; aqui comparamos milhares de
entradas aleatórias. Discordância indica erro em uma delas.
"""
import random
from datetime import date, timedelta

from prevtransicao import ferramentas as B
from prevtransicao import gabarito as A


def _aleatorio(rng):
    nasc = date(1950, 1, 1) + timedelta(days=rng.randrange(0, 30 * 365))
    if (nasc.month, nasc.day) == (2, 29):
        nasc += timedelta(days=1)
    ref = date(2019, 1, 1) + timedelta(days=rng.randrange(0, 8 * 365))
    vs, ini = [], nasc + timedelta(days=rng.randrange(16 * 365, 26 * 365))
    for _ in range(rng.randint(1, 4)):
        fim = ini + timedelta(days=rng.randrange(30, 15 * 365))
        vs.append({"inicio": ini.isoformat(), "fim": fim.isoformat()})
        ini = fim + timedelta(days=rng.randrange(1, 3 * 365))
    return nasc, ref, vs


def test_idade_tc_pontos_pedagio_concordam():
    rng = random.Random(42)
    for _ in range(3000):
        nasc, ref, vs = _aleatorio(rng)
        if ref < nasc:
            continue
        ia = A.idade_completa(nasc, ref)
        ib = B.calcular_idade(nasc.isoformat(), ref.isoformat())
        assert (ia.years, ia.months, ia.days) == (ib["anos"], ib["meses"], ib["dias"]), (nasc, ref)
        assert abs(float(A.idade_decimal(nasc, ref)) - ib["idade_decimal"]) < 1e-5
        assert A.tc_dias(vs, ref) == B.calcular_tempo_contribuicao(vs, ref.isoformat())["dias"]
        for sexo in "FM":
            pa = A.calcular({"sexo": sexo, "data_nascimento": nasc.isoformat(),
                             "der": ref.isoformat(), "vinculos": vs})
            pb = B.calcular_pontos(nasc.isoformat(), vs, ref.isoformat())
            assert abs(pa["pontos"] - pb["pontos"]) < 1e-5
            ped = B.calcular_pedagio(vs, sexo, 100)
            assert pa["faltante_ec_dias"] == ped["faltante_dias"]
            assert pa["tc_ec_dias"] == ped["tc_em_13_11_2019_dias"]


def test_data_em_que_completa_concorda_com_atingiu_idade():
    rng = random.Random(7)
    for _ in range(2000):
        nasc, ref, _ = _aleatorio(rng)
        anos, meses = rng.randint(50, 66), rng.choice([0, 6])
        alvo = date.fromisoformat(B.data_em_que_completa(nasc.isoformat(), anos, meses)["data"])
        assert A.atingiu_idade(nasc, alvo, anos, meses)
        assert not A.atingiu_idade(nasc, alvo - timedelta(days=1), anos, meses)


def test_executar_devolve_erro_em_json():
    assert "erro" in B.executar("inexistente", "{}")
    assert "erro" in B.executar("calcular_idade", '{"data_nascimento": "x"}')

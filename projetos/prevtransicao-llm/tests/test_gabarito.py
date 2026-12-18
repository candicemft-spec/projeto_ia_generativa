"""Testes do gabarito (implementação A).

Nível 2 da validação: testes unitários, com ênfase nos limites de elegibilidade.
O caso `test_caso_conferido_a_mao` foi calculado manualmente (contas no
docstring), sem usar nenhuma das implementações.
"""
from datetime import date, timedelta

from prevtransicao import gabarito as G

EC = date(2019, 11, 13)


def _fatos(sexo, nasc, der, vinculos):
    return {"sexo": sexo, "data_nascimento": nasc, "der": der,
            "vinculos": [{"inicio": a, "fim": b} for a, b in vinculos]}


def test_caso_conferido_a_mao():
    """Mulher, nascida em 15/03/1965, vínculo de 01/01/1990 até a DER (10/06/2025).

    TC em 13/11/2019: 29 anos (1990-2018) x 365 + 7 bissextos = 10.592; +317 dias de 2019
    = 10.909 dias (< 10.950: sem direito adquirido; > 10.220: acesso ao art. 17).
    Faltante = 41 dias. TC na DER: 35 x 365 + 9 bissextos = 12.784; +161 = 12.945 dias.
    Idade na DER: 60 anos e 87 dias -> decimal 60,238; pontos = 60,238 + 35,466 = 95,70.
    art15 (2025, F: 92) sim; art16 (59a0m) sim; art17 (>= 10.970,5) sim;
    art18 (62 anos) não; art20 (57 anos e >= 10.991) sim.
    """
    r = G.avaliar(_fatos("F", "1965-03-15", "2025-06-10", [("1990-01-01", "2025-06-10")]))
    assert r.status == "enquadrado"
    assert r.calculos["tc_ec_dias"] == 10909
    assert r.calculos["tc_der_dias"] == 12945
    assert r.calculos["idade_anos"] == 60
    assert abs(r.calculos["pontos"] - (60 + 87 / 365 + 12945 / 365)) < 1e-9
    assert set(r.regras) == {"art15", "art16", "art17", "art20"}


def test_parametros_conferem_com_formula_da_matriz():
    for ano in range(2019, 2035):
        k = max(0, ano - 2019)
        assert G._parametro_ano(G.PONTOS_ART15["F"], ano) == min(86 + k, 100)
        assert G._parametro_ano(G.PONTOS_ART15["M"], ano) == min(96 + k, 105)
        a, m = G._parametro_ano(G.IDADE_ART16["F"], ano)
        assert a * 12 + m == min(56 * 12 + 6 * k, 62 * 12)
        a, m = G._parametro_ano(G.IDADE_ART16["M"], ano)
        assert a * 12 + m == min(61 * 12 + 6 * k, 65 * 12)
        a, m = G._parametro_ano(G.IDADE_ART18["F"], ano)
        assert a * 12 + m == min(60 * 12 + 6 * k, 62 * 12)
        assert G._parametro_ano(G.IDADE_ART18["M"], ano) == (65, 0)


def test_fronteira_art20_um_dia():
    """Homem com 12.410 dias em 13/11/2019 (faltam 365): art. 20 exige 13.140 dias."""
    inicio = EC - timedelta(days=12409)
    der_ok = inicio + timedelta(days=13139)
    for der, esperado in ((der_ok, True), (der_ok - timedelta(days=1), False)):
        f = _fatos("M", "1958-01-01", der.isoformat(), [(inicio.isoformat(), der.isoformat())])
        r = G.avaliar(f)
        assert r.calculos["tc_ec_dias"] == 12410
        assert ("art20" in r.regras) is esperado
        assert "art17" in r.regras  # exige >= 12.957,5


def test_fronteira_art17_meio_dia():
    """Homem, faltam 365 dias: pedágio 50% = 182,5 -> exige 12.957,5, ou seja, 12.958."""
    inicio = EC - timedelta(days=12409)
    for tc, esperado in ((12958, True), (12957, False)):
        der = inicio + timedelta(days=tc - 1)
        f = _fatos("M", "1975-01-01", der.isoformat(), [(inicio.isoformat(), der.isoformat())])
        assert ("art17" in G.avaliar(f).regras) is esperado


def test_acesso_art17_estritamente_maior():
    """Mulher precisa de MAIS DE 28 anos (10.220 dias) em 13/11/2019."""
    for tc_ec, esperado in ((10221, True), (10220, False)):
        inicio = EC - timedelta(days=tc_ec - 1)
        der = date(2025, 12, 1)
        f = _fatos("F", "1975-01-01", der.isoformat(), [(inicio.isoformat(), der.isoformat())])
        r = G.avaliar(f)
        assert r.calculos["tc_ec_dias"] == tc_ec
        assert ("art17" in r.regras) is esperado


def test_fronteira_art16_meio_ano():
    """2026: mulher precisa de 59 anos e 6 meses. Nascida em 10/01/1967 tem 58a11m em
    31/12/2025 (não cumpria os 59a0m de 2025) e completa 59a6m em 10/07/2026."""
    for der, esperado in (("2026-07-10", True), ("2026-07-09", False)):
        f = _fatos("F", "1967-01-10", der, [("1992-01-01", der)])
        assert ("art16" in G.avaliar(f).regras) is esperado


def test_fronteira_art18_virada_de_ano():
    """Mulher nascida em 10/01/1962: em 2022 exige 61a6m (10/07/2023 seria 61a6m)...
    Em 31/12/2022 tem 60a11m (não cumpre 61a6m); em 2023 exige 62 anos (10/01/2024)."""
    vinc = [("2000-01-01", "2019-01-01")]
    f22 = _fatos("F", "1962-01-10", "2022-12-31", vinc)
    f23 = _fatos("F", "1962-01-10", "2024-01-10", vinc)
    f23b = _fatos("F", "1962-01-10", "2024-01-09", vinc)
    assert "art18" not in G.avaliar(f22).regras
    assert "art18" in G.avaliar(f23).regras
    assert "art18" not in G.avaliar(f23b).regras


def test_requisito_cumprido_em_ano_anterior_e_preservado():
    """Mulher atinge os pontos de 2023 em dezembro de 2023, mas não os de 2024 em janeiro.

    Vínculo encerrado em 2023 (TC congelado). Com DER em 2024, a regra do art. 15 deve
    continuar cumprida, pois os requisitos foram atingidos sob o parâmetro de 2023.
    """
    # procura um nascimento que dê >= 90 em 31/12/2023 e < 91 em 15/01/2024
    vinc = [("1991-01-01", "2023-12-31")]
    achou = False
    for offset in range(0, 1500):
        nasc = (date(1966, 1, 1) + timedelta(days=offset)).isoformat()
        f23 = _fatos("F", nasc, "2023-12-31", vinc)
        f24 = _fatos("F", nasc, "2024-01-15", vinc)
        c23, c24 = G.calcular(f23), G.calcular(f24)
        if c23["pontos"] >= 90 and c24["pontos"] < 91 and c23["tc_ec_dias"] < 10950:
            assert "art15" in G.avaliar(f23).regras
            assert "art15" in G.avaliar(f24).regras  # preservada
            assert "art15" not in G.regras_na_data(f24, date(2024, 1, 15), c24["tc_ec_dias"])
            achou = True
            break
    assert achou


def test_direito_adquirido_por_tempo():
    for tc_ec, status in ((10950, "encaminhar"), (10949, "enquadrado")):
        inicio = EC - timedelta(days=tc_ec - 1)
        f = _fatos("F", "1970-05-05", "2024-03-01", [(inicio.isoformat(), "2024-03-01")])
        assert G.avaliar(f).status == status


def test_direito_adquirido_por_idade():
    # Homem com 65 anos e 15+ anos de TC em 13/11/2019
    f = _fatos("M", "1954-11-13", "2022-01-10", [("2000-01-01", "2022-01-10")])
    assert G.avaliar(f).status == "encaminhar"
    # um dia mais novo: não completou 65 em 13/11/2019
    f = _fatos("M", "1954-11-14", "2022-01-10", [("2000-01-01", "2022-01-10")])
    assert G.avaliar(f).status == "enquadrado"


def test_abstencao_quando_falta_dado():
    f = _fatos("F", None, "2025-01-01", [("1990-01-01", "2025-01-01")])
    assert G.avaliar(f).status == "abstencao"
    f = _fatos("F", "1965-01-01", "2025-01-01", [("1990-01-01", None)])
    assert G.avaliar(f).status == "abstencao"


def test_ano_bissexto_conta_29_de_fevereiro():
    assert G.tc_dias([{"inicio": "2020-02-28", "fim": "2020-03-01"}], date(2030, 1, 1)) == 3
    assert G.tc_dias([{"inicio": "2021-02-28", "fim": "2021-03-01"}], date(2030, 1, 1)) == 2


def test_nenhuma_regra():
    f = _fatos("M", "1980-01-01", "2024-01-01", [("2005-01-01", "2024-01-01")])
    r = G.avaliar(f)
    assert r.status == "enquadrado" and r.regras == []


def test_primeiras_datas_coincidem_com_as_regras_do_motor():
    """Verificação dia a dia x atalho de 31/12 + DER: mesmas regras em todos os casos."""
    import json
    n = 0
    for split in ("dev", "teste"):
        for linha in open(f"dados/{split}_gabarito.jsonl", encoding="utf-8"):
            g = json.loads(linha)
            fatos = g["fatos"]
            r = G.avaliar(fatos)
            if r.status != "enquadrado":
                continue
            datas = G.primeiras_datas(fatos)
            assert list(datas) == r.regras, g["id"]
            assert all(d <= date.fromisoformat(str(fatos["der"])) for d in datas.values())
            n += 1
    assert n > 50

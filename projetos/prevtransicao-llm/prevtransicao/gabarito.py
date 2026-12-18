"""Gabarito determinístico (implementação A).

Implementa a matriz normativa (docs/matriz_normativa.md) com aritmética exata
(frações) e `dateutil.relativedelta` para idades. É deliberadamente
independente de `ferramentas.py` (implementação B, usada pelo agente T1):
as duas não compartilham código, para que um erro de programação não apareça
ao mesmo tempo no gabarito e na resposta do agente.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
from typing import Optional

from dateutil.relativedelta import relativedelta

DATA_EC = date(2019, 11, 13)
REGRAS = ("art15", "art16", "art17", "art18", "art20")

# Mínimos de tempo de contribuição, em anos (convenção: 1 ano = 365 dias)
TC_MINIMO_ANOS = {"F": 30, "M": 35}
DIAS_ANO = 365


# --------------------------------------------------------------------------
# Parâmetros anuais (codificados aqui por tabela explícita, não por fórmula,
# para conferência direta contra a seção 3 da matriz normativa)
# --------------------------------------------------------------------------
PONTOS_ART15 = {
    "F": {2019: 86, 2020: 87, 2021: 88, 2022: 89, 2023: 90, 2024: 91, 2025: 92, 2026: 93,
          2027: 94, 2028: 95, 2029: 96, 2030: 97, 2031: 98, 2032: 99, 2033: 100},
    "M": {2019: 96, 2020: 97, 2021: 98, 2022: 99, 2023: 100, 2024: 101, 2025: 102,
          2026: 103, 2027: 104, 2028: 105},
}
# idade mínima em (anos, meses)
IDADE_ART16 = {
    "F": {2019: (56, 0), 2020: (56, 6), 2021: (57, 0), 2022: (57, 6), 2023: (58, 0),
          2024: (58, 6), 2025: (59, 0), 2026: (59, 6), 2027: (60, 0), 2028: (60, 6),
          2029: (61, 0), 2030: (61, 6), 2031: (62, 0)},
    "M": {2019: (61, 0), 2020: (61, 6), 2021: (62, 0), 2022: (62, 6), 2023: (63, 0),
          2024: (63, 6), 2025: (64, 0), 2026: (64, 6), 2027: (65, 0)},
}
IDADE_ART18 = {
    "F": {2019: (60, 0), 2020: (60, 6), 2021: (61, 0), 2022: (61, 6), 2023: (62, 0)},
    "M": {2019: (65, 0)},
}
IDADE_ART20 = {"F": (57, 0), "M": (60, 0)}
ACESSO_ART17_ANOS = {"F": 28, "M": 33}


def _parametro_ano(tabela: dict, ano: int):
    """Valor do ano; antes do primeiro ano usa o primeiro, após o último usa o teto."""
    anos = sorted(tabela)
    if ano <= anos[0]:
        return tabela[anos[0]]
    if ano >= anos[-1]:
        return tabela[anos[-1]]
    return tabela[ano]


# --------------------------------------------------------------------------
# Contagens
# --------------------------------------------------------------------------
def _d(s) -> date:
    return s if isinstance(s, date) else date.fromisoformat(s)


def tc_dias(vinculos: list[dict], ate: date) -> int:
    """Soma de (fim - início + 1) de cada vínculo, truncado em `ate`."""
    total = 0
    for v in vinculos:
        ini, fim = _d(v["inicio"]), _d(v["fim"])
        fim = min(fim, ate)
        if fim >= ini:
            total += (fim - ini).days + 1
    return total


def idade_completa(nasc: date, ref: date) -> relativedelta:
    return relativedelta(ref, nasc)


def atingiu_idade(nasc: date, ref: date, anos: int, meses: int) -> bool:
    return ref >= nasc + relativedelta(years=anos, months=meses)


def idade_decimal(nasc: date, ref: date) -> Fraction:
    anos = relativedelta(ref, nasc).years
    ultimo_aniv = nasc + relativedelta(years=anos)
    return anos + Fraction((ref - ultimo_aniv).days, DIAS_ANO)


# --------------------------------------------------------------------------
# Resultado
# --------------------------------------------------------------------------
@dataclass
class Resultado:
    status: str  # "enquadrado" | "abstencao" | "encaminhar"
    regras: list[str] = field(default_factory=list)
    calculos: dict = field(default_factory=dict)
    motivo: str = ""

    def to_dict(self) -> dict:
        return {"status": self.status, "regras": list(self.regras),
                "calculos": self.calculos, "motivo": self.motivo}


CAMPOS_OBRIGATORIOS = ("sexo", "data_nascimento", "der")


def faltantes(fatos: dict) -> list[str]:
    falta = [c for c in CAMPOS_OBRIGATORIOS if not fatos.get(c)]
    vs = fatos.get("vinculos")
    if not vs:
        falta.append("vinculos")
    else:
        for i, v in enumerate(vs, 1):
            if not v.get("inicio"):
                falta.append(f"vinculo_{i}_inicio")
            if not v.get("fim"):
                falta.append(f"vinculo_{i}_fim")
    return falta


def calcular(fatos: dict) -> dict:
    """Quantidades na DER e na EC, a partir de fatos completos."""
    sexo = fatos["sexo"]
    nasc, der = _d(fatos["data_nascimento"]), _d(fatos["der"])
    vs = fatos["vinculos"]
    tc_der = tc_dias(vs, der)
    tc_ec = tc_dias(vs, DATA_EC)
    idade = idade_completa(nasc, der)
    idade_dec = idade_decimal(nasc, der)
    pontos = idade_dec + Fraction(tc_der, DIAS_ANO)
    minimo = TC_MINIMO_ANOS[sexo] * DIAS_ANO
    faltante = max(0, minimo - tc_ec)
    return {
        "idade_anos": idade.years, "idade_meses": idade.months, "idade_dias": idade.days,
        "idade_decimal": float(idade_dec),
        "tc_der_dias": tc_der, "tc_ec_dias": tc_ec,
        "tc_der_anos": round(tc_der / DIAS_ANO, 4),
        "pontos": float(pontos),
        "faltante_ec_dias": faltante,
        "_pontos_exato": pontos,  # removido em to_json
    }


def avaliar(fatos: dict) -> Resultado:
    """Aplica a matriz normativa aos fatos visíveis."""
    falta = faltantes(fatos)
    if falta:
        return Resultado("abstencao", motivo="faltam: " + ", ".join(falta))

    sexo = fatos["sexo"]
    nasc, der = _d(fatos["data_nascimento"]), _d(fatos["der"])
    c = calcular(fatos)
    minimo = TC_MINIMO_ANOS[sexo] * DIAS_ANO
    tc_der, tc_ec = c["tc_der_dias"], c["tc_ec_dias"]

    # Possível direito adquirido antes da reforma -> encaminhar
    idade_na_ec_ok = atingiu_idade(nasc, DATA_EC, 60 if sexo == "F" else 65, 0)
    if tc_ec >= minimo or (idade_na_ec_ok and tc_ec >= 15 * DIAS_ANO):
        out = {k: v for k, v in c.items() if not k.startswith("_")}
        return Resultado("encaminhar", calculos=out,
                         motivo="possível direito adquirido em 13/11/2019")

    # Uma regra está cumprida se os requisitos foram atingidos em alguma data entre
    # 13/11/2019 e a DER, com o parâmetro do ano dessa data (matriz, seção 3).
    # Como idade e TC só crescem dentro de um ano, basta verificar 31/12 de cada ano
    # anterior ao da DER e a própria DER.
    datas = [date(y, 12, 31) for y in range(DATA_EC.year, der.year)] + [der]
    regras: set[str] = set()
    for d in datas:
        regras |= regras_na_data(fatos, d, tc_ec)
    ordem = [r for r in REGRAS if r in regras]
    out = {k: v for k, v in c.items() if not k.startswith("_")}
    return Resultado("enquadrado", regras=ordem, calculos=out)


def regras_na_data(fatos: dict, d: date, tc_ec: int) -> set[str]:
    """Regras cujos requisitos estão cumpridos na data `d`, com o parâmetro do ano de `d`."""
    sexo = fatos["sexo"]
    nasc = _d(fatos["data_nascimento"])
    tc = tc_dias(fatos["vinculos"], d)
    minimo = TC_MINIMO_ANOS[sexo] * DIAS_ANO
    faltante = max(0, minimo - tc_ec)
    ano = d.year
    ok = set()
    # art. 15 — pontos
    pontos = idade_decimal(nasc, d) + Fraction(tc, DIAS_ANO)
    if tc >= minimo and pontos >= _parametro_ano(PONTOS_ART15[sexo], ano):
        ok.add("art15")
    # art. 16 — idade mínima progressiva
    a, m = _parametro_ano(IDADE_ART16[sexo], ano)
    if tc >= minimo and atingiu_idade(nasc, d, a, m):
        ok.add("art16")
    # art. 17 — pedágio 50% (acesso: MAIS DE 28/33 anos na EC)
    if tc_ec > ACESSO_ART17_ANOS[sexo] * DIAS_ANO and 2 * tc >= 2 * minimo + faltante:
        ok.add("art17")
    # art. 18 — idade
    a, m = _parametro_ano(IDADE_ART18[sexo], ano)
    if tc >= 15 * DIAS_ANO and atingiu_idade(nasc, d, a, m):
        ok.add("art18")
    # art. 20 — pedágio 100%
    a, m = IDADE_ART20[sexo]
    if atingiu_idade(nasc, d, a, m) and tc >= minimo + faltante:
        ok.add("art20")
    return ok


def primeiras_datas(fatos: dict) -> dict[str, date]:
    """Primeira data, entre 13/11/2019 e a DER, em que cada regra passa a estar cumprida
    (com o parâmetro do ano dessa data). Só para casos enquadráveis.

    Usada no controle de casos avulsos (livre.py) e no direito ao melhor benefício em
    data anterior à DER. Verificação dia a dia: no máximo ~2.500 datas por caso.
    """
    if faltantes(fatos):
        return {}
    der = _d(fatos["der"])
    tc_ec = tc_dias(fatos["vinculos"], DATA_EC)
    datas: dict[str, date] = {}
    d = DATA_EC
    while d <= der and len(datas) < len(REGRAS):
        for r in regras_na_data(fatos, d, tc_ec):
            datas.setdefault(r, d)
        d += timedelta(days=1)
    return {r: datas[r] for r in REGRAS if r in datas}

"""Ferramentas de cálculo do agente T1 (implementação B).

Escritas de forma independente do gabarito (implementação A): aritmética de
calendário feita à mão, sem `dateutil` e sem `fractions`. As ferramentas
calculam quantidades; NÃO dizem qual regra se aplica. A aplicação dos
requisitos fica com o modelo, que é justamente o que o experimento mede.
"""
from __future__ import annotations

import calendar
import json
from datetime import date

DATA_EC_ISO = "2019-11-13"
ANO_DIAS = 365


def _data(s: str) -> date:
    a, m, d = (int(x) for x in str(s)[:10].split("-"))
    return date(a, m, d)


def _soma_meses(d0: date, meses: int) -> date:
    total = d0.year * 12 + (d0.month - 1) + meses
    ano, mes = divmod(total, 12)
    mes += 1
    dia = min(d0.day, calendar.monthrange(ano, mes)[1])
    return date(ano, mes, dia)


def calcular_idade(data_nascimento: str, data_referencia: str) -> dict:
    n, r = _data(data_nascimento), _data(data_referencia)
    anos = r.year - n.year - (1 if (r.month, r.day) < (n.month, n.day) else 0)
    meses_total = anos * 12
    while _soma_meses(n, meses_total + 1) <= r:
        meses_total += 1
    base = _soma_meses(n, meses_total)
    dias = r.toordinal() - base.toordinal()
    aniv = _soma_meses(n, anos * 12)
    decimal = anos + (r.toordinal() - aniv.toordinal()) / ANO_DIAS
    return {"anos": anos, "meses": meses_total - anos * 12, "dias": dias,
            "idade_decimal": round(decimal, 6)}


def data_em_que_completa(data_nascimento: str, anos: int, meses: int = 0) -> dict:
    alvo = _soma_meses(_data(data_nascimento), int(anos) * 12 + int(meses))
    return {"data": alvo.isoformat()}


def calcular_tempo_contribuicao(vinculos: list, data_referencia: str) -> dict:
    lim = _data(data_referencia).toordinal()
    total = 0
    for v in vinculos:
        ini = _data(v["inicio"]).toordinal()
        fim = min(_data(v["fim"]).toordinal(), lim)
        if fim >= ini:
            total += fim - ini + 1
    return {"dias": total, "anos_decimais": round(total / ANO_DIAS, 6)}


def calcular_pontos(data_nascimento: str, vinculos: list, data_referencia: str) -> dict:
    idade = calcular_idade(data_nascimento, data_referencia)["idade_decimal"]
    tc = calcular_tempo_contribuicao(vinculos, data_referencia)["dias"]
    return {"idade_decimal": idade, "tc_anos_decimais": round(tc / ANO_DIAS, 6),
            "pontos": round(idade + tc / ANO_DIAS, 6)}


def calcular_pedagio(vinculos: list, sexo: str, percentual: float) -> dict:
    # Só existem dois pedágios na EC 103/2019: 50% (art. 17) e 100% (art. 20).
    # Recusar outros valores evita que 0,5 (fração) vire um pedágio de 0,5%.
    if float(percentual) not in (50.0, 100.0):
        raise ValueError(f"percentual deve ser 50 (art. 17) ou 100 (art. 20), em pontos "
                         f"percentuais; recebido {percentual}")
    minimo = (30 if str(sexo).upper().startswith("F") else 35) * ANO_DIAS
    tc_ec = calcular_tempo_contribuicao(vinculos, DATA_EC_ISO)["dias"]
    faltante = max(0, minimo - tc_ec)
    pedagio = faltante * float(percentual) / 100.0
    return {"tc_em_13_11_2019_dias": tc_ec, "tc_minimo_dias": minimo,
            "faltante_dias": faltante, "pedagio_dias": pedagio,
            "tc_exigido_dias": minimo + pedagio}


FUNCOES = {
    "calcular_idade": calcular_idade,
    "data_em_que_completa": data_em_que_completa,
    "calcular_tempo_contribuicao": calcular_tempo_contribuicao,
    "calcular_pontos": calcular_pontos,
    "calcular_pedagio": calcular_pedagio,
}

_VINCULOS = {
    "type": "array",
    "description": "Vínculos reconhecidos, com datas ISO (AAAA-MM-DD).",
    "items": {"type": "object",
              "properties": {"inicio": {"type": "string"}, "fim": {"type": "string"}},
              "required": ["inicio", "fim"]},
}

ESQUEMAS = [
    {"type": "function", "function": {
        "name": "calcular_idade",
        "description": "Idade completa (anos, meses, dias) e idade decimal numa data.",
        "parameters": {"type": "object", "properties": {
            "data_nascimento": {"type": "string"}, "data_referencia": {"type": "string"}},
            "required": ["data_nascimento", "data_referencia"]}}},
    {"type": "function", "function": {
        "name": "data_em_que_completa",
        "description": "Data em que a pessoa completa uma idade em anos e meses.",
        "parameters": {"type": "object", "properties": {
            "data_nascimento": {"type": "string"}, "anos": {"type": "integer"},
            "meses": {"type": "integer"}}, "required": ["data_nascimento", "anos"]}}},
    {"type": "function", "function": {
        "name": "calcular_tempo_contribuicao",
        "description": "Tempo de contribuição em dias e anos decimais até uma data "
                       "(vínculos truncados nessa data).",
        "parameters": {"type": "object", "properties": {
            "vinculos": _VINCULOS, "data_referencia": {"type": "string"}},
            "required": ["vinculos", "data_referencia"]}}},
    {"type": "function", "function": {
        "name": "calcular_pontos",
        "description": "Soma de idade decimal e tempo de contribuição decimal numa data.",
        "parameters": {"type": "object", "properties": {
            "data_nascimento": {"type": "string"}, "vinculos": _VINCULOS,
            "data_referencia": {"type": "string"}},
            "required": ["data_nascimento", "vinculos", "data_referencia"]}}},
    {"type": "function", "function": {
        "name": "calcular_pedagio",
        "description": "Tempo de contribuição em 13/11/2019, tempo faltante para o mínimo "
                       "(30 anos F / 35 anos M) e tempo total exigido com pedágio percentual.",
        "parameters": {"type": "object", "properties": {
            "vinculos": _VINCULOS, "sexo": {"type": "string", "enum": ["F", "M"]},
            "percentual": {"type": "number", "enum": [50, 100],
                           "description": "50 para o art. 17 ou 100 para o art. 20 (não use fração)"}},
            "required": ["vinculos", "sexo", "percentual"]}}},
]


def executar(nome: str, argumentos: str | dict) -> str:
    """Executa uma chamada de ferramenta e devolve JSON (ou erro em JSON)."""
    try:
        args = json.loads(argumentos) if isinstance(argumentos, str) else dict(argumentos)
        if nome not in FUNCOES:
            return json.dumps({"erro": f"ferramenta desconhecida: {nome}"})
        return json.dumps(FUNCOES[nome](**args), ensure_ascii=False)
    except Exception as e:  # noqa: BLE001 — devolver o erro ao modelo
        return json.dumps({"erro": f"{type(e).__name__}: {e}"}, ensure_ascii=False)

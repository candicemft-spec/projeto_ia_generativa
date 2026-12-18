"""Renda mensal inicial (RMI) por regra de transição e indicação da mais vantajosa.

Cálculo determinístico, sem LLM. Complementa o enquadramento: depois que o motor
(gabarito.py) aponta as regras cumpridas, este módulo calcula o valor do benefício
em cada uma delas e indica a de maior RMI, como pede o direito ao melhor benefício
(Decreto nº 3.048/1999, art. 176-E; Enunciado 1 do CRPS: demonstrativo financeiro
de cada opção).

Fórmulas (EC 103/2019, texto vigente):
- Média (art. 26, caput e § 1º): média aritmética simples de 100% dos salários de
  contribuição atualizados, desde 07/1994 ou desde o início da contribuição,
  limitada ao teto do RGPS.
- Arts. 15, 16 e 18 (art. 26, §§ 2º e 5º): 60% da média + 2 pontos percentuais por
  ano de contribuição acima de 20 anos (homem) ou 15 anos (mulher filiada ao RGPS).
- Art. 17 (parágrafo único): média x fator previdenciário (Lei 8.213/1991, art. 29,
  §§ 7º a 9º): f = (Tc*a/Es) * [1 + (Id + Tc*a)/100], a = 0,31; Tc em anos, com mais
  5 anos para a mulher (§ 9º, I); Id em anos; Es da tábua do IBGE (ambos os sexos).
- Art. 20 (§ 2º, II, c/c art. 26, § 3º, I): 100% da média.
- Piso e teto: o salário de benefício e a RMI ficam entre o salário mínimo e o teto
  do ano (portaria interministerial anual).

Convenções e limites (declarar no artigo):
- Os salários de contribuição entram JÁ ATUALIZADOS monetariamente (como na memória
  de cálculo do INSS); o módulo não aplica os fatores de atualização da portaria.
- Anos de contribuição para o coeficiente = anos completos pela convenção do projeto
  (dias / 365). Tc e Id do fator em anos decimais (dias / 365); Es pela idade em anos
  completos na DER. Arredondamento do fator: 4 casas.
- Não implementado: descarte de contribuições (art. 26, § 6º), que pode mudar a regra
  mais vantajosa; direito adquirido ao melhor benefício em data anterior à DER
  (STF, Tema 334); reafirmação da DER.
"""
from __future__ import annotations

import csv
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from . import gabarito as G

ALFA = 0.31
PARAMETROS = Path(__file__).resolve().parent.parent / "dados" / "parametros_rmi.json"


def carregar_parametros(caminho: Path = PARAMETROS) -> dict:
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def ler_salarios(caminho: str | Path) -> list[dict]:
    """CSV com colunas competencia (AAAA-MM) e valor (atualizado; vírgula ou ponto)."""
    out = []
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        amostra = f.readline()
        f.seek(0)
        sep = ";" if amostra.count(";") > amostra.count(",") else ","
        for linha in csv.DictReader(f, delimiter=sep):
            v = str(linha["valor"]).strip().replace("R$", "").replace(" ", "")
            if "," in v:  # formato brasileiro: 1.234,56
                v = v.replace(".", "").replace(",", ".")
            out.append({"competencia": linha["competencia"].strip(), "valor": float(v)})
    return out


def media(salarios: list[dict], teto: float) -> dict:
    validos = [s for s in salarios if s["competencia"] >= "1994-07"]
    if not validos:
        raise ValueError("nenhum salário de contribuição a partir de 07/1994")
    bruta = sum(s["valor"] for s in validos) / len(validos)
    return {"competencias": len(validos), "media_bruta": round(bruta, 2),
            "media": round(min(bruta, teto), 2), "limitada_ao_teto": bruta > teto}


def coeficiente_art26(sexo: str, tc_dias: int) -> tuple[float, int, int]:
    """60% + 2 p.p. por ano completo acima de 15 (mulher) ou 20 (homem). Sem limite superior."""
    anos = tc_dias // 365
    limiar = 15 if sexo == "F" else 20
    return round(0.60 + 0.02 * max(0, anos - limiar), 4), anos, limiar


def expectativa(idade_completa: int, der: date, params: dict) -> tuple[float, str]:
    for nome, t in params["tabuas"].items():
        if date.fromisoformat(t["vigencia_inicio"]) <= der <= date.fromisoformat(t["vigencia_fim"]):
            es = t["expectativa"].get(str(idade_completa))
            if es is None:
                raise ValueError(f"idade {idade_completa} não carregada na tábua {nome}: informe a expectativa")
            return float(es), nome
    raise ValueError(f"nenhuma tábua carregada vigente em {der}: informe a expectativa")


def fator_previdenciario(sexo: str, idade_dec: float, tc_dias: int, es: float) -> dict:
    tc = tc_dias / G.DIAS_ANO + (5 if sexo == "F" else 0)
    f = (tc * ALFA / es) * (1 + (idade_dec + tc * ALFA) / 100)
    return {"tc_anos_com_bonus": round(tc, 4), "idade": round(idade_dec, 4), "es": es,
            "aliquota": ALFA, "fator": round(f, 4)}


@dataclass
class Opcao:
    regra: str
    formula: str
    salario_beneficio: float
    multiplicador: float
    rmi_bruta: float
    rmi: float
    ajuste: str = ""
    detalhes: dict = field(default_factory=dict)


def calcular(fatos: dict, salarios: list[dict], regras: list[str], params: dict | None = None,
             es_informada: float | None = None) -> dict:
    """Demonstrativo da RMI de cada regra cumprida e indicação da mais vantajosa."""
    params = params or carregar_parametros()
    der = date.fromisoformat(str(fatos["der"]))
    nasc = date.fromisoformat(str(fatos["data_nascimento"]))
    sexo = fatos["sexo"]
    lim = params["limites"].get(str(der.year))
    if not lim:
        raise ValueError(f"sem piso e teto carregados para {der.year} em parametros_rmi.json")
    piso, teto = lim["piso"], lim["teto"]
    tc_dias = G.tc_dias(fatos["vinculos"], der)
    idade_dec = float(G.idade_decimal(nasc, der))
    idade_comp = G.idade_completa(nasc, der).years
    m = media(salarios, teto)
    sb = max(m["media"], piso)

    opcoes: list[Opcao] = []
    for r in regras:
        if r in ("art15", "art16", "art18"):
            c, anos, limiar = coeficiente_art26(sexo, tc_dias)
            bruta = sb * c
            op = Opcao(r, f"60% + 2% x ({anos} - {limiar}) anos = {c:.0%} da média", sb, c, bruta, bruta,
                       detalhes={"anos_completos": anos, "limiar": limiar,
                                 "base_legal": "EC 103/2019, art. 26, §§ 2º e 5º"})
        elif r == "art17":
            if es_informada is not None:
                es, tabua = float(es_informada), "informada"
            else:
                es, tabua = expectativa(idade_comp, der, params)
            fp = fator_previdenciario(sexo, idade_dec, tc_dias, es)
            fp["tabua"] = tabua
            bruta = sb * fp["fator"]
            op = Opcao(r, f"média x fator previdenciário ({fp['fator']:.4f})".replace(".", ","), sb, fp["fator"], bruta, bruta,
                       detalhes={**fp, "base_legal": "EC 103/2019, art. 17, parágrafo único; Lei 8.213/1991, art. 29, §§ 7º a 9º"})
        elif r == "art20":
            op = Opcao(r, "100% da média", sb, 1.0, sb, sb,
                       detalhes={"base_legal": "EC 103/2019, art. 20, § 2º, II, c/c art. 26, § 3º, I"})
        else:
            continue
        if op.rmi < piso:
            op.rmi, op.ajuste = piso, "elevada ao salário mínimo"
        elif op.rmi > teto:
            op.rmi, op.ajuste = teto, "limitada ao teto"
        op.rmi_bruta, op.rmi = round(op.rmi_bruta, 2), round(op.rmi, 2)
        opcoes.append(op)

    melhor = max(opcoes, key=lambda o: o.rmi) if opcoes else None
    empate = [o.regra for o in opcoes if melhor and abs(o.rmi - melhor.rmi) < 0.005]
    return {"der": str(der), "sexo": sexo, "tc_dias": tc_dias, "idade_decimal": round(idade_dec, 4),
            "media": m, "salario_beneficio": round(sb, 2), "piso": piso, "teto": teto,
            "fonte_limites": lim["fonte"],
            "opcoes": [asdict(o) for o in opcoes],
            "mais_vantajosa": melhor.regra if melhor and len(empate) == 1 else (empate or None),
            "diferenca_mensal": round(melhor.rmi - min(o.rmi for o in opcoes), 2) if len(opcoes) > 1 else 0.0,
            "nao_implementado": ["descarte de contribuições (art. 26, § 6º)",
                                 "melhor benefício em data anterior à DER (STF, Tema 334)",
                                 "atualização monetária dos salários (entrar com valores já atualizados)"]}


def demonstrativo(res: dict) -> str:
    """Texto do demonstrativo financeiro por opção (Enunciado 1 do CRPS)."""
    brl = lambda v: f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    m = res["media"]
    linhas = [f"Média dos salários ({m['competencias']} competências desde 07/1994): {brl(m['media'])}"
              + (" (limitada ao teto)" if m["limitada_ao_teto"] else ""),
              f"Salário de benefício: {brl(res['salario_beneficio'])} | piso {brl(res['piso'])} | teto {brl(res['teto'])}"]
    for o in sorted(res["opcoes"], key=lambda o: -o["rmi"]):
        marca = "  <- mais vantajosa" if o["regra"] == res["mais_vantajosa"] else ""
        aj = f" ({o['ajuste']})" if o["ajuste"] else ""
        linhas.append(f"  {o['regra']}: {o['formula']} = {brl(o['rmi'])}{aj}{marca}")
    if len(res["opcoes"]) > 1:
        linhas.append(f"Diferença mensal entre a melhor e a pior opção: {brl(res['diferenca_mensal'])}")
    linhas.append("Não considerado: " + "; ".join(res["nao_implementado"]) + ".")
    return "\n".join(linhas)


def salarios_sinteticos(inicio: str, der: str, valor: float) -> list[dict]:
    """Série constante de salários atualizados, de max(07/1994, início) até o mês anterior à DER."""
    a, m = map(int, max(inicio[:7], "1994-07").split("-"))
    d = date.fromisoformat(der)
    out = []
    while (a, m) < (d.year, d.month):
        out.append({"competencia": f"{a:04d}-{m:02d}", "valor": valor})
        m += 1
        if m > 12:
            a, m = a + 1, 1
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser(description="RMI por regra cumprida e regra mais vantajosa")
    ap.add_argument("--sexo", choices=["F", "M"], required=True)
    ap.add_argument("--nascimento", required=True)
    ap.add_argument("--der", required=True)
    ap.add_argument("--vinculo", action="append", required=True, help="AAAA-MM-DD:AAAA-MM-DD")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--salarios", help="CSV competencia;valor (valores já atualizados)")
    g.add_argument("--salario-constante", type=float, help="simulação: mesmo salário atualizado em todos os meses")
    ap.add_argument("--expectativa", type=float, help="Es da tábua do IBGE, se a idade/ano não estiver carregado")
    a = ap.parse_args()
    vs = [v.split(":") for v in a.vinculo]
    fatos = {"sexo": a.sexo, "data_nascimento": a.nascimento, "der": a.der,
             "vinculos": [{"inicio": i, "fim": f} for i, f in vs]}
    res_enq = G.avaliar(fatos).to_dict()
    if res_enq["status"] != "enquadrado" or not res_enq["regras"]:
        print(f"Sem regra cumprida para calcular a RMI: {res_enq['status']} {res_enq['motivo']}")
        return
    sal = ler_salarios(a.salarios) if a.salarios else \
        salarios_sinteticos(min(v[0] for v in vs), a.der, a.salario_constante)
    res = calcular(fatos, sal, res_enq["regras"], es_informada=a.expectativa)
    print(f"Regras cumpridas: {res_enq['regras']}")
    print(demonstrativo(res))


if __name__ == "__main__":
    main()

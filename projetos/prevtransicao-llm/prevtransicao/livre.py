"""Modo de uso para casos avulsos, com as correções sugeridas pelo experimento.

Não altera os braços pré-registrados (P0, P1, R1, T1). É o desenho recomendado
para usar o sistema na prática:

1. Norma no contexto: por padrão o texto integral dos arts. 15, 16, 17, 18 e 20
   (como no P1). Alternativa: recuperação r2 (expansão de consulta, 10 trechos).
   Uma busca que traga só parte do recorte deixa o modelo sem base para decidir.
2. Checklist por regra: o modelo preenche, para cada artigo, o requisito exigido,
   o valor do caso e se cumpre. A lista de regras é DERIVADA desses campos pelo
   código; o modelo não escreve a lista final. Isso elimina a contradição entre
   a lista do JSON e a justificativa.
3. Controle determinístico: o motor do gabarito recalcula tudo a partir dos fatos
   que o modelo extraiu. Qualquer divergência (status, regras ou cálculos) marca o
   caso para revisão humana. A decisão proposta é a do motor; o modelo extrai os
   fatos e explica. A extração continua sendo o ponto a conferir no processo.

Uso:
    python -m prevtransicao.livre --sexo F --nascimento 1969-03-31 --der 2026-10-03 \\
        --vinculo 1991-07-19:2026-10-03
    python -m prevtransicao.livre --relato-arquivo relato.txt
    python -m prevtransicao.livre ... --contexto r2 --ferramentas
    python -m prevtransicao.livre ... --salarios salarios.csv   # + RMI por regra (rmi.py)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path

from . import gabarito as G
from . import prompts
from .avaliacao import TOL, extrair_json

ADENDO_CHECKLIST = """\
AJUSTE DO FORMATO (prevalece sobre o formato acima)
Não escreva o campo "regras_cumpridas". No lugar dele, escreva o campo "checklist", \
com as cinco regras, nesta forma:
"checklist": {
  "art15": {"requisitos": "o que a norma exige no ano em que seria atingido",
            "valores_do_caso": "valores do caso usados na comparação",
            "data_em_que_cumpriu": "AAAA-MM-DD (a PRIMEIRA data em que os requisitos foram atingidos, testando o parâmetro de cada ano desde 13/11/2019)" | null,
            "cumpre": true | false},
  "art16": {...}, "art17": {...}, "art18": {...}, "art20": {...}
}
O campo "cumpre" é a sua conclusão final para cada regra: não corrija conclusões \
dentro dos textos. A lista de regras cumpridas será derivada desse campo. Se o \
status não for "enquadrado", marque "cumpre": false em todas."""


def relato_de_campos(sexo: str, nascimento: str, der: str, vinculos: list[tuple[str, str]],
                     atividade: str | None = None) -> str:
    """Monta um relato no mesmo estilo dos casos sintéticos."""
    br = lambda s: dt.date.fromisoformat(s).strftime("%d/%m/%Y")
    quem = "A segurada, do sexo feminino" if sexo == "F" else "O segurado, do sexo masculino"
    nasc = "nasceu" if sexo == "F" else "nasceu"
    partes = []
    for i, (ini, fim) in enumerate(vinculos, 1):
        ate = "até a DER" if fim == der else f"até {br(fim)}"
        partes.append(f"vínculo {i}: de {br(ini)} {ate}")
    ativ = f" Atividade {atividade}." if atividade else ""
    return (f"Trata-se de requerimento de aposentadoria protocolado em {br(der)}. {quem}, "
            f"{nasc} em {br(nascimento)}. Constam como reconhecidos os seguintes períodos "
            f"de contribuição: {'; '.join(partes)}.{ativ} Não há períodos especiais, "
            f"vínculos concomitantes nem outras contribuições a considerar.")


def mensagens(relato: str, contexto: str, normas: str, trechos: list[dict] | None,
              ferramentas: bool) -> list[dict]:
    braco = "P1" if contexto == "p1" else ("T1" if ferramentas else "R1")
    msgs = prompts.mensagens(braco, relato, normas=normas, trechos=trechos)
    if contexto == "p1" and ferramentas:  # norma integral + ferramentas
        msgs[0]["content"] += "\n\n" + prompts.BLOCO_T1_FERR
    msgs[0]["content"] += "\n\n" + ADENDO_CHECKLIST
    return msgs


def regras_do_checklist(saida: dict) -> list[str] | None:
    ck = saida.get("checklist")
    if not isinstance(ck, dict):
        return None
    return [a for a in G.REGRAS if isinstance(ck.get(a), dict) and ck[a].get("cumpre") is True]


def controlar(saida: dict) -> dict:
    """Recalcula com o motor determinístico a partir dos fatos extraídos pelo modelo."""
    fatos = saida.get("fatos") or {}
    regras_modelo = regras_do_checklist(saida)
    div = []
    if regras_modelo is None:
        div.append("resposta sem checklist válido")
    try:
        motor = G.avaliar(fatos).to_dict()
    except Exception as e:  # fatos malformados
        return {"motor": None, "regras_modelo": regras_modelo,
                "divergencias": div + [f"fatos extraídos inválidos: {e}"], "revisao_humana": True}
    if saida.get("status") != motor["status"]:
        div.append(f"status: modelo={saida.get('status')} motor={motor['status']}")
    if regras_modelo is not None and sorted(regras_modelo) != sorted(motor["regras"]):
        div.append(f"regras: modelo={sorted(regras_modelo)} motor={sorted(motor['regras'])}")
    c, m = saida.get("calculos") or {}, motor["calculos"] or {}
    for campo in ("tc_der_dias", "tc_ec_dias"):
        if m.get(campo) is not None and c.get(campo) != m[campo]:
            div.append(f"{campo}: modelo={c.get(campo)} motor={m[campo]}")
    if m.get("pontos") is not None:
        try:
            if abs(float(c.get("pontos_na_der")) - float(m["pontos"])) > TOL["pontos"]:
                div.append(f"pontos: modelo={c.get('pontos_na_der')} motor={round(float(m['pontos']), 4)}")
        except (TypeError, ValueError):
            div.append(f"pontos: modelo={c.get('pontos_na_der')} motor={round(float(m['pontos']), 4)}")
    # datas: a primeira data de cumprimento de cada regra (relevante para o melhor
    # benefício em data anterior à DER e para a auditoria) também é conferida
    datas_motor = {}
    if motor["status"] == "enquadrado":
        datas_motor = {r: d.isoformat() for r, d in G.primeiras_datas(fatos).items()}
        ck = saida.get("checklist") or {}
        for r in sorted(set(regras_modelo or []) & set(datas_motor)):
            dm = (ck.get(r) or {}).get("data_em_que_cumpriu")
            if not dm:
                div.append(f"data {r}: modelo não informou; motor={datas_motor[r]}")
            elif str(dm)[:10] != datas_motor[r]:
                div.append(f"data {r}: modelo={dm} motor={datas_motor[r]}")
    return {"motor": motor, "datas_motor": datas_motor, "regras_modelo": regras_modelo,
            "divergencias": div, "revisao_humana": bool(div) or motor["status"] != "enquadrado"}


def comparar_fatos(dados: dict, extraidos: dict) -> list[str]:
    """Quando o caso veio em campos, confere a extração do modelo contra eles."""
    dif = []
    for k in ("sexo", "data_nascimento", "der"):
        if dados.get(k) != extraidos.get(k):
            dif.append(f"fato {k}: informado={dados.get(k)} extraído={extraidos.get(k)}")
    if dados.get("vinculos") != extraidos.get("vinculos"):
        dif.append("fato vinculos: extração difere do informado")
    return dif


def executar(relato: str, cfg: dict, contexto: str = "p1", ferramentas: bool = False,
             fatos_informados: dict | None = None, salarios: list | None = None,
             expectativa: float | None = None) -> dict:
    from . import corpus, rag
    from .llm import Cliente
    trechos_corpus = corpus.carregar(Path("dados/corpus/trechos.jsonl"))
    normas = corpus.texto_recorte(trechos_corpus)
    trechos = None
    if contexto == "r2":
        r = cfg["rag"]
        idx = rag.Indice(trechos_corpus, r["backend"], r["modelo"],
                         r.get("ollama_url", "http://localhost:11434"))
        trechos = rag.buscador(idx, "r2")(relato, k=rag.k_da_estrategia(r, "r2"))
    m = cfg["modelo"]
    chave = os.environ.get(m.get("api_key_env", ""), "")
    if not chave and "localhost" not in m["base_url"]:
        raise SystemExit(f"defina a variável de ambiente {m.get('api_key_env')}")
    cli = Cliente(m["nome"], m["base_url"], chave or "ollama",
                  temperatura=m.get("temperatura", 0.0), max_tokens=m.get("max_tokens", 4000),
                  extra=m.get("extra", {}), timeout=m.get("timeout", 180))
    resp = cli.responder(mensagens(relato, contexto, normas, trechos, ferramentas),
                         usar_ferramentas=ferramentas)
    saida = extrair_json(resp.texto or "") or {}
    ctrl = controlar(saida) if saida else {"motor": None, "regras_modelo": None,
                                           "divergencias": ["resposta sem JSON válido"],
                                           "revisao_humana": True}
    if fatos_informados and saida:
        dif = comparar_fatos(fatos_informados, saida.get("fatos") or {})
        ctrl["divergencias"] += dif
        ctrl["revisao_humana"] = ctrl["revisao_humana"] or bool(dif)
    rmi_res = None
    motor = ctrl.get("motor")
    if salarios and motor and motor["status"] == "enquadrado" and motor["regras"]:
        from . import rmi
        try:
            # a RMI usa os fatos extraídos e as regras do MOTOR, nunca a lista do modelo
            rmi_res = rmi.calcular(saida["fatos"], salarios, motor["regras"], es_informada=expectativa)
        except ValueError as e:
            rmi_res = {"erro": str(e)}
    return {"modelo": m["nome"], "contexto": contexto, "ferramentas": ferramentas,
            "relato": relato, "trechos": [t["id"] for t in trechos] if trechos else "norma integral",
            "saida_modelo": saida, "controle": ctrl,
            "decisao_proposta": ctrl["motor"], "rmi": rmi_res,
            "tokens": {"entrada": resp.tokens_entrada, "saida": resp.tokens_saida},
            "erro": resp.erro}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--relato", help="texto do relato")
    ap.add_argument("--relato-arquivo", help="arquivo .txt com o relato")
    ap.add_argument("--sexo", choices=["F", "M"])
    ap.add_argument("--nascimento", help="AAAA-MM-DD")
    ap.add_argument("--der", help="AAAA-MM-DD")
    ap.add_argument("--vinculo", action="append", default=[], help="AAAA-MM-DD:AAAA-MM-DD (repita)")
    ap.add_argument("--atividade", help="ex.: comercial, urbana")
    ap.add_argument("--contexto", choices=["p1", "r2"], default="p1")
    ap.add_argument("--ferramentas", action="store_true")
    ap.add_argument("--salarios", help="CSV competencia;valor (já atualizados) para calcular a RMI por regra")
    ap.add_argument("--salario-constante", type=float, help="simulação: mesmo salário atualizado em todos os meses")
    ap.add_argument("--expectativa", type=float, help="Es do IBGE, se a idade/ano não estiver na tábua carregada")
    ap.add_argument("--config", default="config.toml")
    a = ap.parse_args()

    from .executar import carregar_config
    fatos = None
    if a.relato_arquivo:
        relato = Path(a.relato_arquivo).read_text(encoding="utf-8")
    elif a.relato:
        relato = a.relato
    elif a.sexo and a.nascimento and a.der and a.vinculo:
        vs = [tuple(v.split(":")) for v in a.vinculo]
        relato = relato_de_campos(a.sexo, a.nascimento, a.der, vs, a.atividade)
        fatos = {"sexo": a.sexo, "data_nascimento": a.nascimento, "der": a.der,
                 "vinculos": [{"inicio": i, "fim": f} for i, f in vs]}
    else:
        ap.error("informe --relato, --relato-arquivo ou os campos --sexo, --nascimento, --der e --vinculo")

    salarios = None
    if a.salarios:
        from .rmi import ler_salarios
        salarios = ler_salarios(a.salarios)
    elif a.salario_constante:
        if not fatos:
            ap.error("--salario-constante exige os campos --sexo, --nascimento, --der e --vinculo")
        from .rmi import salarios_sinteticos
        salarios = salarios_sinteticos(min(v["inicio"] for v in fatos["vinculos"]), fatos["der"],
                                       a.salario_constante)
    out = executar(relato, carregar_config(a.config), a.contexto, a.ferramentas, fatos,
                   salarios, a.expectativa)
    pasta = Path("resultados/livre")
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / f"caso_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    destino.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    c, mo = out["controle"], out["decisao_proposta"]
    print(f"Contexto: {out['contexto']}{' + ferramentas' if out['ferramentas'] else ''} | modelo: {out['modelo']}")
    print(f"Regras segundo o modelo (checklist): {c['regras_modelo']}")
    if mo:
        print(f"Decisão proposta (motor determinístico): {mo['status']} {mo['regras']} {mo['motivo']}")
    if c["divergencias"]:
        print("REVISÃO HUMANA — divergências:")
        for d in c["divergencias"]:
            print("  -", d)
    elif c["revisao_humana"]:
        print("REVISÃO HUMANA — caso não enquadrável automaticamente")
    else:
        print("Modelo e motor concordam. Conferir os fatos extraídos contra o processo.")
    if out.get("rmi"):
        if "erro" in out["rmi"]:
            print("RMI não calculada:", out["rmi"]["erro"])
        else:
            from .rmi import demonstrativo
            print("\nDemonstrativo por regra cumprida (direito ao melhor benefício):")
            print(demonstrativo(out["rmi"]))
    print(f"Detalhes em {destino}")


if __name__ == "__main__":
    main()

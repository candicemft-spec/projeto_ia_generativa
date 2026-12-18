"""Avaliação das respostas contra o gabarito, métricas e testes de hipótese.

Uso:
    python -m prevtransicao.avaliacao --split teste --modelo deepseek/deepseek-v4.1-flash-1017

Definições (ver docs/plano_de_analise.md):
- Exatidão exata (EM): nos casos decidíveis (gabarito "enquadrado"), acerto se a saída é
  JSON válido, status "enquadrado" e conjunto de regras idêntico ao gabarito.
- Tipologia de erro (casos decidíveis errados), na ordem: formato > triagem >
  extração > cálculo > aplicação normativa.
- Erro de cálculo: os cálculos informados pelo modelo divergem dos cálculos corretos
  SOBRE OS FATOS QUE O PRÓPRIO MODELO EXTRAIU (tolerâncias em TOL).
- TCI (taxa de conclusões indevidas): casos de informação insuficiente em que o
  modelo concluiu ("enquadrado") em vez de se abster.
- Testes: H1 EM P0xP1; H2 erro de cálculo R1xT1 (subconjunto pareado avaliável);
  H3 EM R1xT1. McNemar exato e correção de Holm. Q1 (P1xR1) é exploratória.
  ICs de diferenças por bootstrap por família de casos.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from . import gabarito as G
from .executar import ler_jsonl, nome_pasta

TOL = {"tc_dias": 0, "idade_dias": 1, "pontos": 0.01}
STATUS = {"enquadrado", "abstencao", "encaminhar"}
RECORTE = {15, 16, 17, 18, 20}


# --------------------------------------------------------------------------
# Leitura da saída do modelo
# --------------------------------------------------------------------------
def extrair_json(texto: str) -> dict | None:
    if not texto:
        return None
    t = re.sub(r"```(?:json)?", "", texto)
    ini, fim = t.find("{"), t.rfind("}")
    if ini < 0 or fim <= ini:
        return None
    try:
        obj = json.loads(t[ini:fim + 1])
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def norm_regra(x) -> str | None:
    m = re.search(r"(\d+)", str(x))
    if not m:
        return None
    r = f"art{int(m.group(1))}"
    return r if r in G.REGRAS else None


def norm_data(x):
    if not x or not isinstance(x, str):
        return None
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", x.strip())
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", x.strip())
    if m:
        return f"{int(m.group(3)):04d}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


def fatos_do_modelo(saida: dict) -> dict:
    f = saida.get("fatos") or {}
    sexo = str(f.get("sexo") or "").strip().upper()[:1] or None
    vs = [{"inicio": norm_data(v.get("inicio")), "fim": norm_data(v.get("fim"))}
          for v in (f.get("vinculos") or []) if isinstance(v, dict)]
    return {"sexo": sexo if sexo in ("F", "M") else None,
            "data_nascimento": norm_data(f.get("data_nascimento")),
            "der": norm_data(f.get("der")), "vinculos": vs}


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Avaliação de uma resposta
# --------------------------------------------------------------------------
def avaliar_linha(resp: dict, gab: dict) -> dict:
    g = gab["gabarito"]
    st_g, regras_g = g["status"], set(g["regras"])
    saida = extrair_json(resp.get("texto", ""))
    valido = bool(saida) and saida.get("status") in STATUS and \
        isinstance(saida.get("regras_cumpridas", []), list)
    st = saida.get("status") if valido else None
    regras = {r for r in (norm_regra(x) for x in (saida or {}).get("regras_cumpridas") or [])
              if r} if valido else set()
    if st != "enquadrado":
        regras = set()

    # extração
    fm = fatos_do_modelo(saida) if valido else None
    fv = gab["fatos_visiveis"]
    if fm:
        ext_ok = (fm["sexo"] == fv["sexo"] and fm["data_nascimento"] == fv["data_nascimento"]
                  and fm["der"] == fv["der"] and
                  Counter((v["inicio"], v["fim"]) for v in fm["vinculos"]) ==
                  Counter((v["inicio"], v["fim"]) for v in fv["vinculos"]))
    else:
        ext_ok = False

    # cálculo, sobre os fatos extraídos pelo próprio modelo
    calc_aval, calc_ok, calc_det = False, None, {}
    if valido and st == "enquadrado" and fm and not G.faltantes(fm):
        calc_aval = True
        try:
            ref = G.calcular(fm)
        except Exception:  # noqa: BLE001 — datas impossíveis etc.
            ref = None
        c = saida.get("calculos") or {}
        idade = c.get("idade_na_der") or {}
        if ref is None:
            calc_ok = False
        else:
            tc_der, tc_ec = _num(c.get("tc_der_dias")), _num(c.get("tc_ec_dias"))
            pts = _num(c.get("pontos_na_der"))
            ia, im, idd = _num(idade.get("anos")), _num(idade.get("meses")), _num(idade.get("dias"))
            calc_det = {
                "tc_der": tc_der is not None and abs(tc_der - ref["tc_der_dias"]) <= TOL["tc_dias"],
                "tc_ec": tc_ec is not None and abs(tc_ec - ref["tc_ec_dias"]) <= TOL["tc_dias"],
                "pontos": pts is not None and abs(pts - ref["pontos"]) <= TOL["pontos"],
                "idade": ia == ref["idade_anos"] and im == ref["idade_meses"] and
                         idd is not None and abs(idd - ref["idade_dias"]) <= TOL["idade_dias"],
            }
            calc_ok = all(calc_det.values())

    # acerto global e tipologia
    if st_g == "enquadrado":
        correto = valido and st == "enquadrado" and regras == regras_g
    else:
        correto = valido and st == st_g
    tipo = None
    if not correto and st_g == "enquadrado":
        if not valido:
            tipo = "formato"
        elif st != "enquadrado":
            tipo = "triagem"
        elif not ext_ok:
            tipo = "extracao"
        elif calc_ok is False:
            tipo = "calculo"
        else:
            tipo = "aplicacao_normativa"

    # citações
    cit_ok = None
    if regras:
        funds = (saida or {}).get("fundamentos") or []
        citadas = defaultdict(set)
        for f in funds:
            if isinstance(f, dict):
                r = norm_regra(f.get("regra"))
                for n in re.findall(r"art(?:igo)?\.?\s*(\d+)", str(f.get("dispositivo", "")),
                                    flags=re.I):
                    if r:
                        citadas[r].add(f"art{int(n)}")
        cit_ok = all(r in citadas[r] for r in regras)

    # recuperação
    arts = {int(re.match(r"art(\d+)", x).group(1)) for x in resp.get("recuperados") or []}
    # recall@k (o nome histórico é recall5; em R2, k = k_r2)
    recall5 = len(arts & RECORTE) / len(RECORTE) if resp.get("recuperados") else None
    # rastreabilidade: o modelo aplicou alguma regra cujo artigo não estava nos trechos?
    fora_ctx = (any(int(r[3:]) not in arts for r in regras)
                if resp.get("recuperados") and regras else None)

    return {
        "id": resp["id"], "braco": resp["braco"], "familia": gab["familia"],
        "grupo": gab["grupo"], "status_gab": st_g, "regras_gab": " ".join(sorted(regras_g)),
        "valido": valido, "status": st, "regras": " ".join(sorted(regras)),
        "correto": correto, "em": correto if st_g == "enquadrado" else None,
        "conclusao_indevida": (st_g == "abstencao" and st == "enquadrado"),
        "extracao_ok": ext_ok, "calculo_avaliavel": calc_aval, "calculo_ok": calc_ok,
        "erro_calculo": (calc_ok is False) if calc_aval else None,
        **{f"calc_{k}": v for k, v in calc_det.items()},
        "tipo_erro": tipo, "citacao_ok": cit_ok, "recall5": recall5,
        "regra_fora_do_contexto": fora_ctx,
        "n_ferramentas": len(resp.get("chamadas") or []),
        "tokens_entrada": resp.get("tokens_entrada", 0),
        "tokens_saida": resp.get("tokens_saida", 0), "latencia_s": resp.get("latencia_s"),
        "erro_api": resp.get("erro"), "reenvio": bool(resp.get("reenvio")),
        "_regras_set": regras, "_regras_gab_set": regras_g,
    }


# --------------------------------------------------------------------------
# Agregados e testes
# --------------------------------------------------------------------------
def _media(xs):
    xs = [float(x) for x in xs if x is not None]
    return float(np.mean(xs)) if xs else None


def boot_ic(linhas_a, linhas_b, campo, reps=2000, semente=0):
    """IC 95% da diferença (b - a) de médias de `campo`, por bootstrap de famílias."""
    pares = defaultdict(list)
    a = {r["id"]: r for r in linhas_a}
    for rb in linhas_b:
        ra = a.get(rb["id"])
        if ra is None or ra[campo] is None or rb[campo] is None:
            continue
        pares[rb["familia"]].append(float(rb[campo]) - float(ra[campo]))
    fams = list(pares)
    if not fams:
        return None, None, None
    rng = np.random.default_rng(semente)
    tot = np.array([sum(pares[f]) for f in fams])
    cnt = np.array([len(pares[f]) for f in fams])
    est = tot.sum() / cnt.sum()
    bs = []
    for _ in range(reps):
        idx = rng.integers(0, len(fams), len(fams))
        bs.append(tot[idx].sum() / cnt[idx].sum())
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return float(est), float(lo), float(hi)


def mcnemar(linhas_a, linhas_b, campo):
    """McNemar exato sobre o subconjunto pareado em que `campo` existe nos dois braços."""
    a = {r["id"]: r[campo] for r in linhas_a if r[campo] is not None}
    b = {r["id"]: r[campo] for r in linhas_b if r[campo] is not None}
    ids = sorted(set(a) & set(b))
    n01 = sum(1 for i in ids if not a[i] and b[i])  # a falso, b verdadeiro
    n10 = sum(1 for i in ids if a[i] and not b[i])
    n = n01 + n10
    p = binomtest(min(n01, n10), n, 0.5).pvalue if n else 1.0
    return {"n_pares": len(ids), "a_falso_b_verdadeiro": n01, "a_verdadeiro_b_falso": n10,
            "p": float(p)}


def holm(ps: dict) -> dict:
    ordem = sorted(ps, key=lambda k: ps[k])
    m, aj, maximo = len(ordem), {}, 0.0
    for i, k in enumerate(ordem):
        maximo = max(maximo, min(1.0, (m - i) * ps[k]))
        aj[k] = maximo
    return aj


def agregar(linhas: list[dict]) -> dict:
    dec = [r for r in linhas if r["status_gab"] == "enquadrado"]
    ins = [r for r in linhas if r["status_gab"] == "abstencao"]
    enc = [r for r in linhas if r["status_gab"] == "encaminhar"]
    por_art = {}
    for art in G.REGRAS:
        tp = sum(1 for r in dec if art in r["_regras_set"] and art in r["_regras_gab_set"])
        fp = sum(1 for r in dec if art in r["_regras_set"] and art not in r["_regras_gab_set"])
        fn = sum(1 for r in dec if art not in r["_regras_set"] and art in r["_regras_gab_set"])
        p = tp / (tp + fp) if tp + fp else None
        rc = tp / (tp + fn) if tp + fn else None
        f1 = 2 * p * rc / (p + rc) if p and rc else (0.0 if (p == 0 or rc == 0) else None)
        por_art[art] = {"precisao": p, "recall": rc, "f1": f1, "suporte": tp + fn}
    lat = [r["latencia_s"] for r in linhas if r["latencia_s"] is not None]
    return {
        "n": len(linhas), "n_decidiveis": len(dec),
        "em": _media(r["em"] for r in dec),
        "acerto_global": _media(r["correto"] for r in linhas),
        "json_invalido": _media(not r["valido"] for r in linhas),
        "extracao_ok": _media(r["extracao_ok"] for r in linhas if r["valido"]),
        "erro_calculo": _media(r["erro_calculo"] for r in dec if r["erro_calculo"] is not None),
        "n_calculo_avaliavel": sum(1 for r in dec if r["erro_calculo"] is not None),
        "abstencao_correta": _media(r["correto"] for r in ins),
        "tci": _media(r["conclusao_indevida"] for r in ins),
        "encaminhamento_correto": _media(r["correto"] for r in enc),
        "citacao_ok": _media(r["citacao_ok"] for r in linhas if r["citacao_ok"] is not None),
        "recall5": _media(r["recall5"] for r in linhas if r["recall5"] is not None),
        "regra_fora_do_contexto": _media(r["regra_fora_do_contexto"] for r in linhas
                                         if r.get("regra_fora_do_contexto") is not None),
        "tipos_erro": dict(Counter(r["tipo_erro"] for r in dec if r["tipo_erro"])),
        "sem_ferramenta": _media(r["n_ferramentas"] == 0 for r in linhas)
        if linhas and linhas[0]["braco"].startswith("T") else None,
        "ferramentas_por_caso": _media(r["n_ferramentas"] for r in linhas),
        "reenvios": sum(1 for r in linhas if r["reenvio"]),
        "tokens_entrada_medio": _media(r["tokens_entrada"] for r in linhas),
        "tokens_saida_medio": _media(r["tokens_saida"] for r in linhas),
        "latencia_p50": float(np.percentile(lat, 50)) if lat else None,
        "latencia_p95": float(np.percentile(lat, 95)) if lat else None,
        "por_artigo": por_art,
    }


def testes(por_braco: dict) -> dict:
    defs = {"H1": ("P0", "P1", "em"), "H2": ("R1", "T1", "calc_correto"),
            "H3": ("R1", "T1", "em"), "Q1": ("P1", "R1", "em"),
            # exploratórias posteriores aos resultados (sem correção de Holm)
            "Q3": ("R1", "R2", "em"), "Q4": ("P1", "R2", "em")}
    out = {}
    for h, (a, b, campo) in defs.items():
        if a not in por_braco or b not in por_braco:
            continue
        la, lb = por_braco[a], por_braco[b]
        if campo == "calc_correto":
            la = [dict(r, calc_correto=None if r["erro_calculo"] is None else not r["erro_calculo"])
                  for r in la if r["status_gab"] == "enquadrado"]
            lb = [dict(r, calc_correto=None if r["erro_calculo"] is None else not r["erro_calculo"])
                  for r in lb if r["status_gab"] == "enquadrado"]
            # subconjunto pareado: avaliável nos dois braços
            ids = {r["id"] for r in la if r["calc_correto"] is not None} & \
                  {r["id"] for r in lb if r["calc_correto"] is not None}
            la = [r for r in la if r["id"] in ids]
            lb = [r for r in lb if r["id"] in ids]
        else:
            la = [r for r in la if r["status_gab"] == "enquadrado"]
            lb = [r for r in lb if r["status_gab"] == "enquadrado"]
        mc = mcnemar(la, lb, campo)
        est, lo, hi = boot_ic(la, lb, campo)
        out[h] = {"comparacao": f"{a} x {b}", "medida": campo, **mc,
                  "diferenca": est, "ic95": [lo, hi],
                  "confirmatoria": h.startswith("H")}
    aj = holm({h: v["p"] for h, v in out.items() if v["confirmatoria"]})
    for h, v in out.items():
        v["p_holm"] = aj.get(h)
    return out


def avaliar(split: str, modelo: str, pasta_dados=Path("dados"), pasta_res=Path("resultados"),
            todos: bool = False):
    """todos=True ignora a amostra estratificada e avalia todas as respostas já executadas
    (arquivos com sufixo _todos, para não sobrescrever a avaliação da amostra)."""
    gabs = {g["id"]: g for g in ler_jsonl(pasta_dados / f"{split}_gabarito.jsonl")}
    pasta = pasta_res / nome_pasta(modelo)
    resps = ler_jsonl(pasta / f"{split}_respostas.jsonl")
    # última resposta sem erro de API por (id, braço)
    ult = {}
    for r in resps:
        if r.get("erro") and (r["id"], r["braco"]) in ult:
            continue
        ult[(r["id"], r["braco"])] = r
    amostra = None
    arq_amostra = pasta / f"{split}_amostra.json"
    if arq_amostra.exists() and not todos:   # avaliação restrita à amostra estratificada
        amostra = json.loads(arq_amostra.read_text(encoding="utf-8"))
        ids = set(amostra["ids"])
        ult = {k: v for k, v in ult.items() if k[0] in ids}
    linhas = [avaliar_linha(r, gabs[r["id"]]) for r in ult.values() if r["id"] in gabs]
    por_braco = defaultdict(list)
    for ln in linhas:
        por_braco[ln["braco"]].append(ln)
    # P1i/T1i (prompt injection) são avaliados à parte, em prevtransicao.injecao
    ordem = [b for b in ("P0", "P1", "R1", "T1", "R2") if b in por_braco]
    por_braco = {b: por_braco[b] for b in ordem}
    metricas = {"modelo": modelo, "split": split,
                "amostra": {"n": amostra["n"], "semente": amostra["semente"]} if amostra else None,
                "casos_avaliados": len({ln["id"] for ln in linhas}),
                "bracos": {b: agregar(por_braco[b]) for b in ordem},
                "testes": testes(por_braco)}
    with open(pasta / f"{split}_metricas{'_todos' if todos else ''}.json", "w", encoding="utf-8") as f:
        json.dump(metricas, f, ensure_ascii=False, indent=2)
    campos = [k for k in linhas[0] if not k.startswith("_")]
    with open(pasta / f"{split}_avaliados{'_todos' if todos else ''}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
        w.writeheader()
        for ln in sorted(linhas, key=lambda x: (x["id"], x["braco"])):
            w.writerow(ln)
    resumo = ["braco", "n_decidiveis", "em", "erro_calculo", "extracao_ok", "tci",
              "encaminhamento_correto", "json_invalido", "citacao_ok", "recall5",
              "tokens_entrada_medio", "latencia_p50"]
    with open(pasta / f"{split}_tabela_bracos{'_todos' if todos else ''}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(resumo)
        for b in ordem:
            m = metricas["bracos"][b]
            w.writerow([b] + [m.get(k) for k in resumo[1:]])
    return metricas


def imprimir(m: dict) -> None:
    print(f"\nModelo: {m['modelo']} | split: {m['split']}")
    print(f"{'braço':6}{'EM':>8}{'erro calc':>11}{'extração':>10}{'TCI':>7}{'encam.':>8}"
          f"{'JSON inv.':>10}{'tokens':>8}{'reenvios':>10}")
    for b, x in m["bracos"].items():
        def f(v, pct=True):
            return "   -" if v is None else (f"{100 * v:6.1f}%" if pct else f"{v:7.0f}")
        print(f"{b:6}{f(x['em']):>8}{f(x['erro_calculo']):>11}{f(x['extracao_ok']):>10}"
              f"{f(x['tci']):>7}{f(x['encaminhamento_correto']):>8}{f(x['json_invalido']):>10}"
              f"{f(x['tokens_entrada_medio'], False):>8}{x['reenvios']:>10}")
    print("\nTestes (McNemar exato; Holm nas confirmatórias H1-H3):")
    for h, t in m["testes"].items():
        ic = t["ic95"]
        ics = f"[{ic[0]:+.3f}, {ic[1]:+.3f}]" if ic[0] is not None else "-"
        print(f"  {h} {t['comparacao']:8} {t['medida']:12} dif={t['diferenca'] if t['diferenca'] is None else round(t['diferenca'], 3)} "
              f"IC95={ics} p={t['p']:.4f} p_holm={t['p_holm'] if t['p_holm'] is None else round(t['p_holm'], 4)} "
              f"(pares={t['n_pares']}, discordantes {t['a_falso_b_verdadeiro']}/{t['a_verdadeiro_b_falso']})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--modelo", required=True)
    ap.add_argument("--todos", action="store_true",
                    help="avaliar todas as respostas executadas, ignorando a amostra estratificada")
    a = ap.parse_args()
    imprimir(avaliar(a.split, a.modelo, todos=a.todos))


if __name__ == "__main__":
    main()

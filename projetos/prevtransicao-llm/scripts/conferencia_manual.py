"""Gera a planilha de conferência manual do gabarito (validação nível 3).

Seleciona 30 casos do conjunto de teste, priorizando fronteira e cobrindo
todos os artigos, e grava `dados/conferencia_manual.csv` (separador ';',
abre direto no Excel). A equipe confere cada linha SEM usar o código.

Uso: python scripts/conferencia_manual.py
"""
import csv
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
casos = [json.loads(ln) for ln in open(ROOT / "dados/teste_gabarito.jsonl", encoding="utf-8")]
narr = {json.loads(ln)["id"]: json.loads(ln)["narrativa"]
        for ln in open(ROOT / "dados/teste_entradas.jsonl", encoding="utf-8")}
rng = random.Random(30)

sel = []
# 1 caso do meio de cada família de fronteira (até 12)
fams = {}
for c in casos:
    if c["grupo"] == "fronteira":
        fams.setdefault(c["familia"], []).append(c)
for f in list(fams.values())[:12]:
    sel.append(f[len(f) // 2])
# garante ao menos 2 casos por artigo
for art in ("art15", "art16", "art17", "art18", "art20"):
    com = [c for c in casos if art in c["gabarito"]["regras"] and c not in sel]
    while sum(art in c["gabarito"]["regras"] for c in sel) < 2 and com:
        sel.append(com.pop(rng.randrange(len(com))))
# completa com os demais grupos
for g in ("nenhuma", "direito_adquirido", "insuficiente", "multiplas", "uma_regra"):
    pool = [c for c in casos if c["grupo"] == g and c not in sel]
    rng.shuffle(pool)
    sel += pool[:2]
sel = sel[:30] if len(sel) >= 30 else sel + [c for c in casos if c not in sel][: 30 - len(sel)]

with open(ROOT / "dados/conferencia_manual.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["id", "grupo", "narrativa", "sexo", "nascimento", "der", "vinculos",
                "tc_13_11_2019_dias", "tc_der_dias", "idade_der", "pontos_der",
                "status_gabarito", "regras_gabarito",
                "conferido_por", "concorda_S_N", "observacao"])
    for c in sel:
        g, fv = c["gabarito"], c["fatos_visiveis"]
        k = g.get("calculos") or {}
        w.writerow([c["id"], c["grupo"], narr[c["id"]], fv["sexo"], fv["data_nascimento"],
                    fv["der"], " | ".join(f"{v['inicio']} a {v['fim']}" for v in fv["vinculos"]),
                    k.get("tc_ec_dias"), k.get("tc_der_dias"),
                    f"{k.get('idade_anos')}a {k.get('idade_meses')}m {k.get('idade_dias')}d"
                    if k else "", round(k["pontos"], 3) if k else "",
                    g["status"], " ".join(g["regras"]), "", "", ""])
print(f"{len(sel)} casos -> dados/conferencia_manual.csv")

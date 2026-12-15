"""Gráficos para slides e artigo (PNG, 200 dpi).

Uso: python -m prevtransicao.graficos --split teste --modelo <nome>
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .avaliacao import boot_ic  # noqa: E402
from .executar import nome_pasta  # noqa: E402

AZUL = "#257de0"
CATEG = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]  # validado (light)
TEXTO, TEXTO2, GRADE = "#1f1f1f", "#6b6b6b", "#e6e6e6"
TIPOS = [("formato", "Formato"), ("triagem", "Triagem"), ("extracao", "Extração"),
         ("calculo", "Cálculo"), ("aplicacao_normativa", "Aplicação normativa")]


def _estilo(ax, titulo, subtitulo=None):
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color(GRADE)
    ax.tick_params(colors=TEXTO2, length=0)
    ax.yaxis.grid(True, color=GRADE, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_title(titulo, loc="left", fontsize=13, fontweight="bold", color=TEXTO, pad=22)
    if subtitulo:
        ax.text(0, 1.02, subtitulo, transform=ax.transAxes, fontsize=9.5, color=TEXTO2)


def _ler_avaliados(pasta: Path, split: str):
    import csv

    def conv(v):
        return {"True": True, "False": False, "": None}.get(v, v)
    with open(pasta / f"{split}_avaliados.csv", encoding="utf-8") as f:
        linhas = [{k: conv(v) for k, v in r.items()} for r in csv.DictReader(f)]
    por = defaultdict(list)
    for r in linhas:
        por[r["braco"]].append(r)
    return por


def em_por_braco(m, por, pasta, split, simulado=False):
    bracos = list(m["bracos"])
    vals = [100 * (m["bracos"][b]["em"] or 0) for b in bracos]
    los, his = [], []
    for b in bracos:
        dec = [r for r in por[b] if r["status_gab"] == "enquadrado"]
        zero = [dict(r, em=False, id=r["id"]) for r in dec]
        est, lo, hi = boot_ic(zero, dec, "em")
        los.append(100 * (est - lo) if est is not None else 0)
        his.append(100 * (hi - est) if est is not None else 0)
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=200)
    x = np.arange(len(bracos))
    ax.bar(x, vals, width=0.55, color=AZUL, zorder=2)
    ax.errorbar(x, vals, yerr=[los, his], fmt="none", ecolor=TEXTO2, capsize=4, lw=1, zorder=3)
    for xi, v, h in zip(x, vals, his):
        ax.text(xi + 0.08, v + 1.5, f"{v:.0f}%", ha="left", va="bottom", fontsize=10,
                color=TEXTO, fontweight="bold")
    ax.set_xticks(x, bracos, fontsize=11, color=TEXTO)
    ax.set_ylim(0, 110)
    ax.set_ylabel("Exatidão exata (% dos casos decidíveis)", color=TEXTO2, fontsize=9.5)
    n = m["bracos"][bracos[0]]["n_decidiveis"]
    _estilo(ax, "Exatidão exata do enquadramento por configuração",
            f"n = {n} casos decidíveis por braço; barras de erro: IC 95% por bootstrap de famílias")
    if simulado:
        _marca_simulado(fig)
    fig.tight_layout()
    fig.savefig(pasta / f"{split}_fig_em.png")
    plt.close(fig)


def tipos_de_erro(m, pasta, split, simulado=False):
    bracos = list(m["bracos"])
    fig, ax = plt.subplots(figsize=(7.5, 4.4), dpi=200)
    x = np.arange(len(bracos))
    base = np.zeros(len(bracos))
    for (k, rot), cor in zip(TIPOS, CATEG):
        v = np.array([m["bracos"][b]["tipos_erro"].get(k, 0) for b in bracos], dtype=float)
        ax.bar(x, v, bottom=base, width=0.55, color=cor, label=rot, zorder=2,
               edgecolor="white", linewidth=2)
        for xi, vi, bi in zip(x, v, base):
            if vi >= 2:
                ax.text(xi, bi + vi / 2, f"{int(vi)}", ha="center", va="center",
                        fontsize=9, color=TEXTO)
        base += v
    for xi, t in zip(x, base):
        ax.text(xi, t + 0.6, f"{int(t)}", ha="center", fontsize=10, color=TEXTO,
                fontweight="bold")
    ax.set_xticks(x, bracos, fontsize=11, color=TEXTO)
    ax.set_ylabel("Casos decidíveis com erro", color=TEXTO2, fontsize=9.5)
    ax.set_ylim(0, max(base.max() * 1.18, 1))
    ax.legend(frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(1.0, 1.0),
              labelcolor=TEXTO)
    _estilo(ax, "Onde estão os erros: composição por tipo",
            "contagens absolutas; tipo atribuído na ordem formato > triagem > extração > "
            "cálculo > aplicação")
    if simulado:
        _marca_simulado(fig)
    fig.tight_layout()
    fig.savefig(pasta / f"{split}_fig_tipos_erro.png")
    plt.close(fig)


def custo(m, pasta, split, simulado=False):
    bracos = list(m["bracos"])
    v = [m["bracos"][b]["tokens_entrada_medio"] or 0 for b in bracos]
    fig, ax = plt.subplots(figsize=(7, 3.8), dpi=200)
    x = np.arange(len(bracos))
    ax.bar(x, v, width=0.55, color=AZUL, zorder=2)
    for xi, vi in zip(x, v):
        ax.text(xi, vi * 1.02 + 20, f"{vi:,.0f}".replace(",", "."), ha="center",
                fontsize=10, color=TEXTO)
    ax.set_xticks(x, bracos, fontsize=11, color=TEXTO)
    ax.set_ylabel("Tokens de entrada por caso (média)", color=TEXTO2, fontsize=9.5)
    _estilo(ax, "Custo de contexto por configuração",
            "T1 soma os tokens de todas as rodadas de chamada de ferramenta")
    if simulado:
        _marca_simulado(fig)
    fig.tight_layout()
    fig.savefig(pasta / f"{split}_fig_tokens.png")
    plt.close(fig)


def _marca_simulado(fig):
    fig.text(0.5, 0.5, "DADOS SIMULADOS — NÃO SÃO RESULTADOS", ha="center", va="center",
             fontsize=20, color="#ec4647", alpha=0.25, rotation=20, fontweight="bold")


def gerar(split: str, modelo: str, pasta_res=Path("resultados")):
    pasta = pasta_res / nome_pasta(modelo)
    m = json.loads((pasta / f"{split}_metricas.json").read_text(encoding="utf-8"))
    por = _ler_avaliados(pasta, split)
    sim = modelo == "simulado"
    em_por_braco(m, por, pasta, split, sim)
    tipos_de_erro(m, pasta, split, sim)
    custo(m, pasta, split, sim)
    return sorted(pasta.glob(f"{split}_fig_*.png"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--modelo", required=True)
    a = ap.parse_args()
    for p in gerar(a.split, a.modelo):
        print(p)


if __name__ == "__main__":
    main()

"""Executa os braços sobre um conjunto de casos e grava as respostas brutas.

Uso:
    python -m prevtransicao.executar --split dev --bracos P0,P1,R1,T1
    python -m prevtransicao.executar --split teste --limite 20       # piloto
    python -m prevtransicao.executar --split dev --simulado          # teste sem rede

A execução é retomável: pares (caso, braço) já gravados são pulados.
Saída: resultados/<modelo>/<split>_respostas.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from . import corpus, prompts, rag
from .llm import Cliente, ClienteSimulado

BRACOS = ("P0", "P1", "R1", "T1")


def ler_jsonl(p: Path) -> list[dict]:
    with open(p, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f if ln.strip()]


def carregar_config(caminho: str = "config.toml") -> dict:
    with open(caminho, "rb") as f:
        return tomllib.load(f)


def nome_pasta(modelo: str) -> str:
    return modelo.replace("/", "__").replace(":", "_")


def executar(split: str, bracos: list[str], cfg: dict, limite: int | None = None,
             simulado: bool = False, trabalhadores: int | None = None,
             pasta_dados: Path = Path("dados"), pasta_res: Path = Path("resultados")):
    entradas = ler_jsonl(pasta_dados / f"{split}_entradas.jsonl")
    if limite:
        entradas = entradas[:limite]

    if simulado:
        gabs = {g["id"]: g for g in ler_jsonl(pasta_dados / f"{split}_gabarito.jsonl")}
        cliente = ClienteSimulado(gabs)
        modelo = "simulado"
    else:
        m = cfg["modelo"]
        chave = os.environ.get(m.get("api_key_env", "OPENROUTER_API_KEY"), "")
        if not chave and "localhost" not in m["base_url"]:
            raise SystemExit(f"defina a variável de ambiente {m.get('api_key_env')}")
        cliente = Cliente(m["nome"], m["base_url"], chave or "ollama",
                          temperatura=m.get("temperatura", 0.0),
                          max_tokens=m.get("max_tokens", 4000),
                          extra=m.get("extra", {}))
        modelo = m["nome"]

    # Contexto normativo
    trechos_por_caso: dict = {}
    normas = ""
    if not simulado:
        trechos = corpus.carregar(pasta_dados / "corpus" / "trechos.jsonl")
        normas = corpus.texto_recorte(trechos)
        if any(b in ("R1", "T1") for b in bracos):
            r = cfg["rag"]
            cache = pasta_res / f"recuperacao_{split}.jsonl"
            precisa = not cache.exists() or len(ler_jsonl(cache)) < len(entradas)
            indice = rag.Indice(trechos, r["backend"], r["modelo"],
                                r.get("ollama_url", "http://localhost:11434")) if precisa else None
            if indice is None:
                trechos_por_caso = {x["id"]: x["trechos"] for x in ler_jsonl(cache)}
            else:
                trechos_por_caso = rag.recuperar_todos(indice, entradas, cache, k=r.get("k", 5))

    saida = pasta_res / nome_pasta(modelo) / f"{split}_respostas.jsonl"
    saida.parent.mkdir(parents=True, exist_ok=True)
    feitos = set()
    if saida.exists():
        feitos = {(x["id"], x["braco"]) for x in ler_jsonl(saida) if not x.get("erro")}
    tarefas = [(e, b) for e in entradas for b in bracos if (e["id"], b) not in feitos]
    print(f"{len(tarefas)} execuções pendentes ({modelo}, {split})")

    trava = threading.Lock()

    def rodar(e, b):
        if simulado:
            resp = cliente.responder_caso(e["id"], b)
            recup = []
        else:
            ts = trechos_por_caso.get(e["id"], []) if b in ("R1", "T1") else None
            msgs = prompts.mensagens(b, e["narrativa"], normas=normas, trechos=ts)
            resp = cliente.responder(msgs, usar_ferramentas=(b == "T1"))
            recup = [t["id"] for t in (ts or [])]
        reg = {"id": e["id"], "braco": b, "modelo": modelo,
               "quando": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "texto": resp.texto, "chamadas": resp.chamadas,
               "tokens_entrada": resp.tokens_entrada, "tokens_saida": resp.tokens_saida,
               "latencia_s": resp.latencia_s, "rodadas": resp.rodadas,
               "reenvio": resp.reenvio, "finish_reasons": resp.fins,
               "recuperados": recup, "erro": resp.erro}
        with trava:
            with open(saida, "a", encoding="utf-8") as f:
                f.write(json.dumps(reg, ensure_ascii=False) + "\n")
        return reg

    n_trab = trabalhadores or cfg.get("execucao", {}).get("trabalhadores", 4)
    erros = 0
    with ThreadPoolExecutor(max_workers=1 if simulado else n_trab) as ex:
        futs = [ex.submit(rodar, e, b) for e, b in tarefas]
        for i, f in enumerate(as_completed(futs), 1):
            if f.result().get("erro"):
                erros += 1
            if i % 20 == 0 or i == len(futs):
                print(f"  {i}/{len(futs)} concluídas ({erros} com erro)")
    return saida


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--bracos", default=",".join(BRACOS))
    ap.add_argument("--limite", type=int)
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--simulado", action="store_true")
    ap.add_argument("--trabalhadores", type=int)
    a = ap.parse_args()
    cfg = {} if a.simulado else carregar_config(a.config)
    executar(a.split, a.bracos.split(","), cfg, a.limite, a.simulado, a.trabalhadores)


if __name__ == "__main__":
    main()

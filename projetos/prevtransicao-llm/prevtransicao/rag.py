"""Recuperação de trechos normativos (braços R1/T1 e, exploratório, R2).

Embeddings: por padrão o mesmo modelo do laboratório da disciplina
(qwen3-embedding:0.6b), via Ollama ou via sentence-transformers
(`Qwen/Qwen3-Embedding-0.6B`). Há também um backend BM25, usado só nos testes
automáticos (sem rede).

Estratégias:
- r1 (pré-registrada): consulta = frase fixa + relato; busca densa; top-k.
- r2 (exploratória, posterior aos resultados): expansão de consulta
  (multi-query). Além da consulta de r1, uma subconsulta por modalidade de
  aposentadoria (vocabulário do domínio, sem número de artigo); cada uma passa
  por busca híbrida densa + BM25, e as listas são fundidas por Reciprocal Rank
  Fusion (RRF, k=60). Usa k_r2 trechos (padrão 10): no dev, o art. 18 ficava
  na 8ª a 12ª posição em r1 e na 4ª a 10ª em r2, logo abaixo do corte de 5.
- r2_relato (descartada no dev): consulta só com o relato + busca híbrida.
  Recall@5 caiu de 0,77 (r1) para 0,29: o relato não traz o vocabulário das
  regras. Mantida apenas para reprodutibilidade.

A recuperação é feita UMA vez por caso e gravada em cache, para que R1 e T1
recebam exatamente os mesmos trechos (a ferramenta passa a ser a única
diferença entre os dois braços).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

CONSULTA_FIXA = ("Regras de transição da EC 103/2019 para aposentadoria no RGPS: "
                 "pontos, idade mínima, pedágio, tempo de contribuição.")


def _tokens(s: str) -> list[str]:
    return re.findall(r"\w+", s.lower())


class Indice:
    def __init__(self, trechos: list[dict], backend: str = "ollama",
                 modelo: str = "qwen3-embedding:0.6b",
                 ollama_url: str = "http://localhost:11434"):
        self.trechos = trechos
        self.backend = backend
        self.modelo = modelo
        self.ollama_url = ollama_url.rstrip("/")
        textos = [f"{t['fonte']}\n{t['texto']}" for t in trechos]
        if backend == "bm25":
            from rank_bm25 import BM25Okapi
            self._bm25 = BM25Okapi([_tokens(x) for x in textos])
        elif backend == "st":
            from sentence_transformers import SentenceTransformer
            self._st = SentenceTransformer(modelo)
            self._emb = self._st.encode(textos, normalize_embeddings=True)
        elif backend == "ollama":
            self._emb = self._ollama(textos)
        else:
            raise ValueError(f"backend desconhecido: {backend}")

    def _ollama(self, textos: list[str]) -> np.ndarray:
        import requests
        r = requests.post(f"{self.ollama_url}/api/embed",
                          json={"model": self.modelo, "input": textos}, timeout=600)
        r.raise_for_status()
        m = np.array(r.json()["embeddings"], dtype=float)
        return m / np.linalg.norm(m, axis=1, keepdims=True)

    def _consulta(self, texto: str) -> np.ndarray:
        if self.backend == "st":
            try:
                return self._st.encode([texto], prompt_name="query", normalize_embeddings=True)[0]
            except (KeyError, ValueError):
                return self._st.encode([texto], normalize_embeddings=True)[0]
        q = ("Instruct: Dado o relato de um processo de aposentadoria, recupere os "
             f"dispositivos normativos aplicáveis\nQuery: {texto}")
        return self._ollama([q])[0]

    def buscar(self, consulta: str, k: int = 5) -> list[dict]:
        if self.backend == "bm25":
            s = self._bm25.get_scores(_tokens(consulta))
        else:
            s = self._emb @ self._consulta(consulta)
        ordem = np.argsort(-np.asarray(s))[:k]
        return [dict(self.trechos[i], score=float(s[i])) for i in ordem]


def consulta_do_caso(narrativa: str) -> str:
    return f"{CONSULTA_FIXA}\n\nRelato: {narrativa}"


ESTRATEGIAS = ("r1", "r2", "r2_relato")


def k_da_estrategia(cfg_rag: dict, estrategia: str) -> int:
    """r1 mantém o k pré-registrado; r2 usa k_r2 (padrão 10)."""
    if estrategia == "r1":
        return cfg_rag.get("k", 5)
    return cfg_rag.get("k_r2", 10)

# Subconsultas de r2: uma por modalidade de aposentadoria do RGPS, escritas com o
# vocabulário do domínio e sem citar número de artigo.
EXPANSOES = (
    "Aposentadoria por idade do segurado filiado ao Regime Geral de Previdência Social "
    "até a data de entrada em vigor da Emenda: idade mínima e tempo mínimo de contribuição.",
    "Aposentadoria do segurado do Regime Geral pela soma da idade e do tempo de "
    "contribuição, em pontos, acrescida a cada ano.",
    "Aposentadoria do segurado do Regime Geral por tempo de contribuição com idade "
    "mínima acrescida de seis meses a cada ano.",
    "Aposentadoria do segurado do Regime Geral com período adicional de contribuição "
    "(pedágio) sobre o tempo que faltava na data de entrada em vigor da Emenda.",
    "Aposentadoria do segurado do Regime Geral com idade mínima e período adicional "
    "correspondente ao tempo que faltava para atingir o tempo de contribuição.",
)


def _rrf(listas: list[list[dict]], k: int, k_rrf: int = 60) -> list[dict]:
    pont: dict[str, float] = {}
    por_id: dict[str, dict] = {}
    for lista in listas:
        for pos, t in enumerate(lista):
            pont[t["id"]] = pont.get(t["id"], 0.0) + 1.0 / (k_rrf + pos + 1)
            por_id[t["id"]] = t
    ordem = sorted(pont, key=lambda x: -pont[x])[:k]
    return [dict(por_id[i], score=pont[i]) for i in ordem]


class BuscaHibrida:
    """Fusão RRF entre a busca do índice (densa) e BM25 sobre os mesmos trechos."""

    def __init__(self, indice: Indice, k_rrf: int = 60, candidatos: int = 20):
        from rank_bm25 import BM25Okapi
        self.indice = indice
        self.k_rrf = k_rrf
        self.candidatos = candidatos
        self._bm25 = BM25Okapi([_tokens(f"{t['fonte']}\n{t['texto']}") for t in indice.trechos])

    def buscar(self, consulta: str, k: int = 5) -> list[dict]:
        n = len(self.indice.trechos)
        c = min(self.candidatos, n)
        s_bm = np.asarray(self._bm25.get_scores(_tokens(consulta)))
        lex = [dict(self.indice.trechos[i]) for i in np.argsort(-s_bm)[:c]]
        den = [t for t in self.indice.buscar(consulta, k=c)]
        return _rrf([den, lex], k=k, k_rrf=self.k_rrf)


def buscador(indice: Indice, estrategia: str):
    """Devolve uma função (narrativa, k) -> trechos para a estratégia."""
    if estrategia == "r1":
        return lambda narrativa, k=5: indice.buscar(consulta_do_caso(narrativa), k=k)
    hib = BuscaHibrida(indice)
    if estrategia == "r2_relato":
        return lambda narrativa, k=5: hib.buscar(narrativa, k=k)
    if estrategia == "r2":
        def buscar(narrativa: str, k: int = 5) -> list[dict]:
            consultas = [consulta_do_caso(narrativa), *EXPANSOES]
            return _rrf([hib.buscar(c, k=hib.candidatos) for c in consultas], k=k)
        return buscar
    raise ValueError(f"estratégia desconhecida: {estrategia}")


def arquivo_cache(pasta_res: Path, split: str, estrategia: str) -> Path:
    # r1 mantém o nome original do cache, já usado nos resultados pré-registrados
    sufixo = "" if estrategia == "r1" else f"_{estrategia}"
    return pasta_res / f"recuperacao_{split}{sufixo}.jsonl"


def recuperar_todos(indice: Indice, entradas: list[dict], cache: Path, k: int = 5,
                    estrategia: str = "r1") -> dict:
    """Recupera (ou lê do cache) os k trechos de cada caso. Retorna {id: [trechos]}."""
    feitos: dict[str, list] = {}
    if cache.exists():
        with open(cache, encoding="utf-8") as f:
            for ln in f:
                r = json.loads(ln)
                feitos[r["id"]] = r["trechos"]
    buscar = buscador(indice, estrategia)
    cache.parent.mkdir(parents=True, exist_ok=True)
    with open(cache, "a", encoding="utf-8") as f:
        for e in entradas:
            if e["id"] in feitos:
                continue
            ts = buscar(e["narrativa"], k=k)
            feitos[e["id"]] = ts
            f.write(json.dumps({"id": e["id"], "backend": indice.backend,
                                "modelo": indice.modelo, "estrategia": estrategia,
                                "trechos": ts},
                               ensure_ascii=False) + "\n")
    return feitos


def diagnostico(trechos_por_caso: dict) -> dict:
    """Recall@k por artigo do recorte e número de conjuntos distintos de trechos."""
    recorte = (15, 16, 17, 18, 20)
    n = len(trechos_por_caso)
    presenca = {a: 0 for a in recorte}
    conjuntos = set()
    for ts in trechos_por_caso.values():
        arts = {int(m.group(1)) for t in ts if (m := re.match(r"art(\d+)", t["id"]))}
        for a in recorte:
            presenca[a] += a in arts
        conjuntos.add(tuple(sorted(t["id"] for t in ts)))
    return {"casos": n, "conjuntos_distintos": len(conjuntos),
            "recall5_medio": sum(presenca.values()) / (len(recorte) * n) if n else None,
            "casos_com_artigo": {f"art{a}": presenca[a] for a in recorte}}


def main():
    """Mede a recuperação sem chamar o LLM. Ajuste o R2 olhando SÓ o split dev.

    python -m prevtransicao.rag --split dev --estrategias r1,r2
    """
    import argparse
    import tomllib
    from . import corpus
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--estrategias", default="r1,r2")
    ap.add_argument("--k", type=int, help="sobrepõe o k do config (só diagnóstico)")
    ap.add_argument("--config", default="config.toml")
    a = ap.parse_args()
    with open(a.config, "rb") as f:
        r = tomllib.load(f)["rag"]
    trechos = corpus.carregar(Path("dados/corpus/trechos.jsonl"))
    with open(f"dados/{a.split}_entradas.jsonl", encoding="utf-8") as f:
        entradas = [json.loads(x) for x in f if x.strip()]
    indice = Indice(trechos, r["backend"], r["modelo"], r.get("ollama_url", "http://localhost:11434"))
    for est in a.estrategias.split(","):
        tpc = recuperar_todos(indice, entradas, arquivo_cache(Path("resultados"), a.split, est),
                              k=a.k or k_da_estrategia(r, est), estrategia=est)
        print(est, json.dumps(diagnostico(tpc), ensure_ascii=False))


if __name__ == "__main__":
    main()

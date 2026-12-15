"""Recuperação de trechos normativos (braços R1 e T1).

Embeddings: por padrão o mesmo modelo do laboratório da disciplina
(qwen3-embedding:0.6b), via Ollama ou via sentence-transformers
(`Qwen/Qwen3-Embedding-0.6B`). Há também um backend BM25, usado só nos testes
automáticos (sem rede).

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


def recuperar_todos(indice: Indice, entradas: list[dict], cache: Path, k: int = 5) -> dict:
    """Recupera (ou lê do cache) os k trechos de cada caso. Retorna {id: [trechos]}."""
    feitos: dict[str, list] = {}
    if cache.exists():
        with open(cache, encoding="utf-8") as f:
            for ln in f:
                r = json.loads(ln)
                feitos[r["id"]] = r["trechos"]
    cache.parent.mkdir(parents=True, exist_ok=True)
    with open(cache, "a", encoding="utf-8") as f:
        for e in entradas:
            if e["id"] in feitos:
                continue
            ts = indice.buscar(consulta_do_caso(e["narrativa"]), k=k)
            feitos[e["id"]] = ts
            f.write(json.dumps({"id": e["id"], "backend": indice.backend,
                                "modelo": indice.modelo, "trechos": ts},
                               ensure_ascii=False) + "\n")
    return feitos

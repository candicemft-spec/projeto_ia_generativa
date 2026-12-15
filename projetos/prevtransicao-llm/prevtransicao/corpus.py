"""Corpus normativo: download e segmentação da EC 103/2019 por artigo.

O texto oficial é baixado do Planalto quando o pipeline roda (Colab ou máquina
local). Também é possível salvar a página manualmente em
`dados/corpus/emc103.htm` (Arquivo > Salvar como... no navegador).

Segmentação: um trecho por artigo da EC (dispositivo). Artigos muito longos
(o art. 1º, que altera a Constituição) são subdivididos em blocos de parágrafos
de até `max_chars` caracteres, identificados como `art1-b2`, `art1-b3` etc.
"""
from __future__ import annotations

import html as htmllib
import json
import re
from pathlib import Path

URL_EC103 = "https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc103.htm"
ARTIGOS_RECORTE = (15, 16, 17, 18, 20)
PASTA = Path("dados/corpus")


def baixar_ec103(destino: Path = PASTA / "emc103.htm") -> Path:
    import requests  # disponível no Colab

    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        return destino
    r = requests.get(URL_EC103, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "latin-1"
    destino.write_text(r.text, encoding="utf-8")
    return destino


def html_para_linhas(html: str) -> list[str]:
    html = re.sub(r"(?is)<(script|style|strike|s|del)\b.*?</\1>", " ", html)  # remove revogados
    html = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</h\d>", "\n", html)
    texto = htmllib.unescape(re.sub(r"(?s)<[^>]+>", " ", html))
    linhas = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in texto.splitlines()]
    return [ln for ln in linhas if ln]


_ART = re.compile(r"^Art\.\s*(\d+)\s*[ºo°]?\s*[.\-–]?\s*")


def segmentar_artigos(linhas: list[str]) -> dict[int, str]:
    """Agrupa linhas por artigo da própria EC.

    Linhas que começam com aspas (dispositivos da Constituição citados dentro do
    art. 1º) não abrem artigo novo. Só aceita a numeração em sequência (1, 2, 3...).
    """
    artigos: dict[int, list[str]] = {}
    atual, esperado = None, 1
    for ln in linhas:
        m = _ART.match(ln)
        if m and int(m.group(1)) == esperado:
            atual, esperado = esperado, esperado + 1
            artigos[atual] = [ln]
        elif atual is not None:
            artigos[atual].append(ln)
    return {k: "\n".join(v) for k, v in artigos.items()}


def montar_trechos(artigos: dict[int, str], max_chars: int = 3000) -> list[dict]:
    trechos = []
    for n, texto in sorted(artigos.items()):
        if len(texto) <= max_chars:
            trechos.append({"id": f"art{n}", "artigo": n, "texto": texto})
            continue
        bloco, k = [], 1
        for ln in texto.splitlines():
            if sum(len(x) for x in bloco) + len(ln) > max_chars and bloco:
                trechos.append({"id": f"art{n}-b{k}", "artigo": n, "texto": "\n".join(bloco)})
                bloco, k = [], k + 1
            bloco.append(ln)
        if bloco:
            trechos.append({"id": f"art{n}-b{k}", "artigo": n, "texto": "\n".join(bloco)})
    for t in trechos:
        t["fonte"] = f"EC 103/2019, art. {t['artigo']}" + (
            f" (parte {t['id'].split('-b')[1]})" if "-b" in t["id"] else "")
    return trechos


def construir(html_path: Path | None = None, saida: Path = PASTA / "trechos.jsonl") -> list[dict]:
    html_path = html_path or baixar_ec103()
    raw = Path(html_path).read_bytes()
    try:
        html = raw.decode("utf-8")
    except UnicodeDecodeError:
        html = raw.decode("latin-1")
    artigos = segmentar_artigos(html_para_linhas(html))
    faltam = [a for a in ARTIGOS_RECORTE if a not in artigos]
    if faltam:
        raise ValueError(f"artigos do recorte não encontrados no HTML: {faltam}")
    trechos = montar_trechos(artigos)
    saida.parent.mkdir(parents=True, exist_ok=True)
    with open(saida, "w", encoding="utf-8") as f:
        for t in trechos:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    return trechos


def carregar(caminho: Path = PASTA / "trechos.jsonl") -> list[dict]:
    with open(caminho, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f]


def texto_recorte(trechos: list[dict]) -> str:
    """Normas integrais do recorte (contexto do braço P1)."""
    partes = [f"[{t['fonte']}]\n{t['texto']}" for t in trechos if t["artigo"] in ARTIGOS_RECORTE]
    return "\n\n".join(partes)


if __name__ == "__main__":
    ts = construir()
    print(f"{len(ts)} trechos gravados em {PASTA / 'trechos.jsonl'}")

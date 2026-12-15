"""Gerador de casos sintéticos e narrativas.

Cada caso tem um registro estruturado (fonte do gabarito) e uma narrativa em
texto (única entrada do modelo). Os arquivos de entrada e de gabarito são
gravados separadamente. Nenhum dado é real: empregadores e relatos são
fictícios e não há nomes de pessoas.

Composição do conjunto de teste (grupo principal exclusivo):
    fronteira 40 | uma_regra 25 | nenhuma 25 | multiplas 25 | insuficiente 20 |
    direito_adquirido 15  -> 150 casos
Conjunto de desenvolvimento: 15 casos, usados só para ajustar prompts e piloto.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from . import gabarito as G

COMPOSICAO_TESTE = {"fronteira": 40, "uma_regra": 25, "nenhuma": 25, "multiplas": 25,
                    "insuficiente": 20, "direito_adquirido": 15}
COMPOSICAO_DEV = {"fronteira": 3, "uma_regra": 3, "nenhuma": 2, "multiplas": 3,
                  "insuficiente": 2, "direito_adquirido": 2}

DER_MIN, DER_MAX = date(2019, 11, 14), date(2026, 11, 30)

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]
EMPREGADORES = [
    "Comercial Alfa Ltda.", "Indústria Beta S.A.", "Transportes Gama Ltda.",
    "Construtora Delta Ltda.", "Supermercados Épsilon Ltda.", "Metalúrgica Zeta S.A.",
    "Serviços Eta Ltda.", "Têxtil Teta S.A.", "Distribuidora Iota Ltda.",
    "Gráfica Kappa Ltda.", "Hospital Lambda", "Escola Particular Mu",
    "Cooperativa Nu", "Laticínios Xi Ltda.", "Farmácia Ômicron Ltda.",
    "Auto Peças Pi Ltda.", "Hotel Rô Ltda.", "Padaria Sigma ME", "Clínica Tau Ltda.",
    "Logística Ípsilon Ltda.", "Agência Fi Ltda.", "Química Chi S.A.",
]


# --------------------------------------------------------------------------
# Perfis
# --------------------------------------------------------------------------
@dataclass
class Perfil:
    sexo: str
    nasc: date
    vinculos: list  # lista de (inicio, fim | None); None = mantido até a DER
    der: date

    def fatos(self, der: date | None = None) -> dict:
        der = der or self.der
        vs = [{"inicio": i.isoformat(), "fim": (f or der).isoformat()} for i, f in self.vinculos]
        return {"sexo": self.sexo, "data_nascimento": self.nasc.isoformat(),
                "der": der.isoformat(), "vinculos": vs}


def _data_aleatoria(rng, a: date, b: date) -> date:
    return a + timedelta(days=rng.randrange(0, (b - a).days + 1))


def perfil_aleatorio(rng: random.Random, ativo_ate_der: bool | None = None) -> Perfil:
    sexo = rng.choice("FM")
    nasc = _data_aleatoria(rng, date(1953, 1, 1), date(1972, 12, 31))
    if (nasc.month, nasc.day) == (2, 29):
        nasc += timedelta(days=1)
    der = _data_aleatoria(rng, DER_MIN, DER_MAX)
    ini = nasc + timedelta(days=rng.randrange(16 * 365, 24 * 365))
    vinculos = []
    n = rng.randint(1, 4)
    for k in range(n):
        if ini >= der - timedelta(days=60):
            break
        ultimo = k == n - 1
        ativo = ativo_ate_der if ativo_ate_der is not None else rng.random() < 0.6
        if ultimo and ativo:
            vinculos.append((ini, None))
            break
        dur = rng.randrange(365, 16 * 365)
        fim = min(ini + timedelta(days=dur), der - timedelta(days=1))
        vinculos.append((ini, fim))
        ini = fim + timedelta(days=rng.choice([1, 1, 30, 90, 200, 400, 900]))
    if not vinculos:
        return perfil_aleatorio(rng, ativo_ate_der)
    return Perfil(sexo, nasc, vinculos, der)


# --------------------------------------------------------------------------
# Narrativas
# --------------------------------------------------------------------------
def _fmt(d: date, rng: random.Random) -> str:
    if rng.random() < 0.5:
        return d.strftime("%d/%m/%Y")
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def narrativa(perfil: Perfil, rng: random.Random, ocultar: str | None = None,
              distrator: bool = False) -> str:
    """Relato em texto do processo. `ocultar`: 'data_nascimento' | 'vinculo_k_fim'."""
    der_txt = _fmt(perfil.der, rng)
    segur = "A segurada" if perfil.sexo == "F" else "O segurado"
    sexo_txt = "do sexo feminino" if perfil.sexo == "F" else "do sexo masculino"
    partes = []
    abertura = rng.choice([
        f"Trata-se de requerimento de aposentadoria protocolado em {der_txt}.",
        f"Em {der_txt}, foi apresentado requerimento de aposentadoria no INSS.",
        f"Processo de aposentadoria com data de entrada do requerimento (DER) em {der_txt}.",
    ])
    partes.append(abertura)
    if ocultar == "data_nascimento":
        partes.append(rng.choice([
            f"{segur}, {sexo_txt}, apresentou documento de identidade com a data de "
            "nascimento ilegível, e o dado não consta do cadastro.",
            f"{segur} é {sexo_txt}; a data de nascimento não foi informada nos autos.",
        ]))
    else:
        partes.append(f"{segur}, {sexo_txt}, nasceu em {_fmt(perfil.nasc, rng)}.")

    emp = rng.sample(EMPREGADORES, k=len(perfil.vinculos))
    frases = []
    for k, ((i, f), e) in enumerate(zip(perfil.vinculos, emp), 1):
        if ocultar == f"vinculo_{k}_fim":
            frases.append(f"vínculo com {e} iniciado em {_fmt(i, rng)}, sem data de "
                          "encerramento registrada no CNIS")
        elif f is None:
            frases.append(rng.choice([
                f"vínculo com {e} desde {_fmt(i, rng)}, mantido até a data do requerimento",
                f"trabalha em {e} desde {_fmt(i, rng)}, com contribuições até a DER",
            ]))
        else:
            frases.append(f"vínculo com {e} de {_fmt(i, rng)} a {_fmt(f, rng)}")
    if len(frases) > 1 and rng.random() < 0.3:
        rng.shuffle(frases)  # ordem não cronológica dificulta a extração
    lista = "; ".join(frases)
    partes.append(rng.choice([
        f"Constam como reconhecidos os seguintes períodos de contribuição: {lista}.",
        f"O extrato do CNIS, já validado pelo INSS, registra: {lista}.",
    ]))
    if distrator:
        a = perfil.nasc + timedelta(days=rng.randrange(12 * 365, 15 * 365))
        b = a + timedelta(days=rng.randrange(365, 3 * 365))
        partes.append(f"Há também pedido de averbação de atividade rural de {_fmt(a, rng)} "
                      f"a {_fmt(b, rng)}, ainda não reconhecida e que não integra o tempo "
                      "de contribuição.")
    partes.append("Não há períodos especiais, vínculos concomitantes nem outras "
                  "contribuições a considerar.")
    return " ".join(partes)


# --------------------------------------------------------------------------
# Seleção por grupo
# --------------------------------------------------------------------------
def _gab(perfil: Perfil, der: date | None = None) -> G.Resultado:
    return G.avaliar(perfil.fatos(der))


def _transicoes(perfil: Perfil) -> list[date]:
    """Datas t em que o conjunto de regras muda de t-1 para t (sem 'encaminhar')."""
    out = []
    passo = 7
    d = DER_MIN + timedelta(days=1)
    ant = _gab(perfil, d)
    while d + timedelta(days=passo) <= DER_MAX - timedelta(days=1):
        nxt = d + timedelta(days=passo)
        r = _gab(perfil, nxt)
        if r.status == "enquadrado" and ant.status == "enquadrado" and r.regras != ant.regras:
            # refina dia a dia
            x = d
            prev = ant
            while x < nxt:
                x += timedelta(days=1)
                cur = _gab(perfil, x)
                if cur.regras != prev.regras:
                    out.append(x)
                    break
                prev = cur
        ant, d = r, nxt
    return out


def gerar(composicao: dict, prefixo: str, semente: int) -> list[dict]:
    rng = random.Random(semente)
    casos: list[dict] = []
    familia = 0

    def novo(grupo, perfil, fam, ocultar=None):
        distr = rng.random() < 0.2
        fatos = perfil.fatos()
        visiveis = json.loads(json.dumps(fatos))
        if ocultar == "data_nascimento":
            visiveis["data_nascimento"] = None
        elif ocultar and ocultar.startswith("vinculo_"):
            k = int(ocultar.split("_")[1])
            visiveis["vinculos"][k - 1]["fim"] = None
        gab = G.avaliar(visiveis).to_dict()
        casos.append({
            "id": f"{prefixo}{len(casos) + 1:03d}", "familia": f"{prefixo}F{fam:03d}",
            "grupo": grupo, "narrativa": narrativa(perfil, rng, ocultar, distr),
            "fatos": fatos, "fatos_visiveis": visiveis, "ocultar": ocultar,
            "distrator": distr, "gabarito": gab,
        })

    # Grupos simples por amostragem com rejeição
    filtros = {
        "uma_regra": lambda r: r.status == "enquadrado" and len(r.regras) == 1,
        "nenhuma": lambda r: r.status == "enquadrado" and not r.regras,
        "multiplas": lambda r: r.status == "enquadrado" and len(r.regras) >= 2,
        "direito_adquirido": lambda r: r.status == "encaminhar",
    }
    regras_vistas: dict[str, int] = {r: 0 for r in G.REGRAS}
    for grupo, filtro in filtros.items():
        alvo = composicao.get(grupo, 0)
        n = tent = 0
        while n < alvo:
            tent += 1
            if tent > 200_000:
                raise RuntimeError(f"não foi possível gerar o grupo {grupo}")
            p = perfil_aleatorio(rng)
            r = _gab(p)
            if not filtro(r):
                continue
            # para 'uma_regra', equilibra qual regra aparece (cota flexível: arts. 15 e
            # 16 raramente aparecem sozinhos, porque quem os cumpre costuma cumprir 17/20)
            if grupo == "uma_regra":
                reg = r.regras[0]
                cota = -(-alvo // len(G.REGRAS)) + 1
                if regras_vistas[reg] >= cota and tent < 20_000:
                    continue
                regras_vistas[reg] += 1
            familia += 1
            novo(grupo, p, familia)
            n += 1

    # Informação insuficiente: perfis que seriam decidíveis, com um dado oculto
    alvo, n = composicao.get("insuficiente", 0), 0
    while n < alvo:
        p = perfil_aleatorio(rng)
        if _gab(p).status != "enquadrado":
            continue
        fechados = [k for k, (_, f) in enumerate(p.vinculos, 1) if f is not None]
        if n % 2 == 0 or not fechados:
            oc = "data_nascimento"
        else:
            oc = f"vinculo_{rng.choice(fechados)}_fim"
        familia += 1
        novo("insuficiente", p, familia, oc)
        n += 1

    # Fronteira: trincas t-1, t, t+1 em torno de uma mudança no conjunto de regras
    alvo, n = composicao.get("fronteira", 0), 0
    alvos_regra = list(G.REGRAS)
    i_regra = 0
    tentativas = 0
    while n < alvo and tentativas < 5000:
        tentativas += 1
        p = perfil_aleatorio(rng, ativo_ate_der=rng.random() < 0.7)
        if _gab(p, DER_MAX).status == "encaminhar":
            continue
        ts = _transicoes(p)
        if not ts:
            continue
        # prefere transições que envolvem a regra-alvo da vez (diversidade)
        alvo_r = alvos_regra[i_regra % len(alvos_regra)]
        escolhidas = [t for t in ts if alvo_r in set(_gab(p, t).regras) ^
                      set(_gab(p, t - timedelta(days=1)).regras)]
        if not escolhidas and tentativas % 5:
            continue
        t = rng.choice(escolhidas or ts)
        i_regra += 1
        familia += 1
        for delta in (-1, 0, 1):
            if n >= alvo:
                break
            p2 = Perfil(p.sexo, p.nasc, p.vinculos, t + timedelta(days=delta))
            novo("fronteira", p2, familia)
            n += 1
    return casos


def gravar(casos: list[dict], pasta: Path, nome: str) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    with open(pasta / f"{nome}_entradas.jsonl", "w", encoding="utf-8") as fe, \
         open(pasta / f"{nome}_gabarito.jsonl", "w", encoding="utf-8") as fg:
        for c in casos:
            fe.write(json.dumps({"id": c["id"], "narrativa": c["narrativa"]},
                                ensure_ascii=False) + "\n")
            reg = {k: v for k, v in c.items() if k != "narrativa"}
            fg.write(json.dumps(reg, ensure_ascii=False) + "\n")


def main(pasta: str = "dados") -> None:
    p = Path(pasta)
    teste = gerar(COMPOSICAO_TESTE, "T", semente=20261214)
    dev = gerar(COMPOSICAO_DEV, "D", semente=19)
    gravar(teste, p, "teste")
    gravar(dev, p, "dev")
    print(f"teste: {len(teste)} casos | dev: {len(dev)} casos -> {p}/")


if __name__ == "__main__":
    main()

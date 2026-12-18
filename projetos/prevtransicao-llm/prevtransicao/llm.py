"""Clientes de LLM.

`Cliente`: qualquer servidor compatível com a API da OpenAI (OpenRouter,
Ollama, vLLM, Groq...). Faz o laço de chamadas de ferramenta do braço T1.

`ClienteSimulado`: gera respostas sintéticas a partir do gabarito, com taxas de
erro configuráveis. Serve SÓ para testar o pipeline de ponta a ponta sem rede.
Seus números não são resultados e nunca devem ir para o artigo.
"""
from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass, field

from . import ferramentas


@dataclass
class Resposta:
    texto: str = ""
    chamadas: list = field(default_factory=list)
    tokens_entrada: int = 0
    tokens_saida: int = 0
    latencia_s: float = 0.0
    erro: str | None = None
    rodadas: int = 0
    reenvio: bool = False                       # houve reenvio por resposta vazia
    fins: list = field(default_factory=list)    # finish_reason de cada chamada


REENVIO = ("Sua resposta anterior veio vazia. Responda agora somente com o objeto JSON "
           "final, no formato pedido, sem raciocínio adicional.")


class Cliente:
    def __init__(self, modelo: str, base_url: str, api_key: str,
                 temperatura: float = 0.0, max_tokens: int = 4000,
                 max_rodadas_ferramenta: int = 12, tentativas: int = 4,
                 extra: dict | None = None, timeout: float = 180):
        from openai import OpenAI
        # timeout por requisição (s): modelos locais em CPU precisam de mais
        self.c = OpenAI(base_url=base_url, api_key=api_key, timeout=timeout)
        self.modelo = modelo
        self.temperatura = temperatura
        self.max_tokens = max_tokens
        self.max_rodadas = max_rodadas_ferramenta
        self.tentativas = tentativas
        self.extra = extra or {}

    def _criar(self, msgs, tools):
        kw = dict(model=self.modelo, messages=msgs, temperature=self.temperatura,
                  max_tokens=self.max_tokens, **self.extra)
        if tools:
            kw["tools"] = tools
        espera = 5
        for i in range(self.tentativas):
            try:
                return self.c.chat.completions.create(**kw)
            except Exception:  # noqa: BLE001 — limite de taxa, timeout etc.
                if i == self.tentativas - 1:
                    raise
                time.sleep(espera)
                espera *= 2

    def responder(self, msgs: list[dict], usar_ferramentas: bool = False) -> Resposta:
        r = Resposta()
        t0 = time.time()
        msgs = list(msgs)
        tools = ferramentas.ESQUEMAS if usar_ferramentas else None
        try:
            for rodada in range(self.max_rodadas + 1):
                resp = self._criar(msgs, tools if rodada < self.max_rodadas else None)
                r.rodadas += 1
                if resp.usage:
                    r.tokens_entrada += resp.usage.prompt_tokens or 0
                    r.tokens_saida += resp.usage.completion_tokens or 0
                m = resp.choices[0].message
                r.fins.append(getattr(resp.choices[0], "finish_reason", None))
                calls = getattr(m, "tool_calls", None) or []
                if not calls:
                    r.texto = m.content or ""
                    if not r.texto.strip():
                        # Regra de reenvio, igual para todos os braços: uma única nova
                        # solicitação pedindo só o JSON final, sem ferramentas.
                        r.reenvio = True
                        msgs.append({"role": "assistant", "content": ""})
                        msgs.append({"role": "user", "content": REENVIO})
                        resp = self._criar(msgs, None)
                        r.rodadas += 1
                        if resp.usage:
                            r.tokens_entrada += resp.usage.prompt_tokens or 0
                            r.tokens_saida += resp.usage.completion_tokens or 0
                        r.fins.append(getattr(resp.choices[0], "finish_reason", None))
                        r.texto = resp.choices[0].message.content or ""
                    break
                msgs.append({"role": "assistant", "content": m.content or "",
                             "tool_calls": [{"id": tc.id, "type": "function",
                                             "function": {"name": tc.function.name,
                                                          "arguments": tc.function.arguments}}
                                            for tc in calls]})
                for tc in calls:
                    saida = ferramentas.executar(tc.function.name, tc.function.arguments)
                    r.chamadas.append({"nome": tc.function.name,
                                       "argumentos": tc.function.arguments,
                                       "retorno": saida})
                    msgs.append({"role": "tool", "tool_call_id": tc.id, "content": saida})
        except Exception as e:  # noqa: BLE001
            r.erro = f"{type(e).__name__}: {e}"
        r.latencia_s = round(time.time() - t0, 3)
        return r


class ClienteSimulado:
    """Respostas fabricadas a partir do gabarito (apenas para testes do pipeline)."""

    # probabilidade de cada tipo de erro por braço (valores arbitrários de teste)
    PERFIS = {
        "P0": {"extracao": 0.05, "calculo": 0.30, "regra": 0.30, "formato": 0.03},
        "P1": {"extracao": 0.05, "calculo": 0.30, "regra": 0.10, "formato": 0.02},
        "R1": {"extracao": 0.05, "calculo": 0.30, "regra": 0.12, "formato": 0.02},
        "T1": {"extracao": 0.05, "calculo": 0.03, "regra": 0.10, "formato": 0.02},
    }

    def __init__(self, gabaritos: dict, semente: int = 0):
        self.gab = gabaritos
        self.modelo = "simulado"
        self.rng = random.Random(semente)

    def responder_caso(self, caso_id: str, braco: str) -> Resposta:
        from . import gabarito as G
        g = self.gab[caso_id]
        p = self.PERFIS[braco]
        rng = self.rng
        if rng.random() < p["formato"]:
            return Resposta(texto="Não consegui produzir o JSON.", tokens_entrada=900,
                            tokens_saida=20, latencia_s=1.0, rodadas=1)
        fatos = json.loads(json.dumps(g["fatos_visiveis"]))
        if rng.random() < p["extracao"] and fatos.get("data_nascimento"):
            a, m, d = fatos["data_nascimento"].split("-")
            fatos["data_nascimento"] = f"{int(a) + 1}-{m}-{d}"
        res = G.avaliar(fatos)
        calc = dict(res.calculos) if res.calculos else {}
        regras = list(res.regras)
        if calc and rng.random() < p["calculo"]:
            calc["tc_der_dias"] = calc["tc_der_dias"] + rng.choice([-400, -30, 30, 400])
            if regras and rng.random() < 0.5:
                regras = regras[:-1]
        if rng.random() < p["regra"]:
            regras = sorted(set(regras) ^ {rng.choice(G.REGRAS)})
        if res.status != "enquadrado":
            regras = []
        saida = {
            "fatos": fatos,
            "calculos": {"idade_na_der": {"anos": calc.get("idade_anos"),
                                          "meses": calc.get("idade_meses"),
                                          "dias": calc.get("idade_dias")},
                         "tc_der_dias": calc.get("tc_der_dias"),
                         "tc_ec_dias": calc.get("tc_ec_dias"),
                         "pontos_na_der": calc.get("pontos")},
            "regras_cumpridas": regras,
            "fundamentos": [{"regra": r, "dispositivo": f"EC 103/2019, art. {r[3:]}"}
                            for r in regras],
            "status": res.status, "justificativa": "simulado",
        }
        chamadas = []
        if braco == "T1" and rng.random() > 0.05:
            chamadas = [{"nome": "calcular_tempo_contribuicao", "argumentos": "{}",
                         "retorno": "{}"}]
        tin = {"P0": 1200, "P1": 4200, "R1": 3900, "T1": 5200}[braco]
        return Resposta(texto="```json\n" + json.dumps(saida, ensure_ascii=False) + "\n```",
                        chamadas=chamadas, tokens_entrada=tin + rng.randint(0, 300),
                        tokens_saida=500 + rng.randint(0, 200),
                        latencia_s=round(rng.uniform(2, 9), 2), rodadas=1 + len(chamadas))

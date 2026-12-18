"""Testa o laço de ferramentas do Cliente com um servidor falso (sem rede)."""
import json
from types import SimpleNamespace as NS

from prevtransicao.llm import Cliente


class _Falso:
    """Primeira chamada pede uma ferramenta; a segunda devolve o JSON final."""

    def __init__(self):
        self.mensagens_recebidas = []
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kw):
        self.mensagens_recebidas.append(kw["messages"])
        uso = NS(prompt_tokens=100, completion_tokens=10)
        if len(self.mensagens_recebidas) == 1:
            tc = NS(id="c1", function=NS(name="calcular_idade", arguments=json.dumps(
                {"data_nascimento": "1965-03-15", "data_referencia": "2025-06-10"})))
            msg = NS(content=None, tool_calls=[tc])
        else:
            msg = NS(content='{"status": "abstencao"}', tool_calls=None)
        return NS(choices=[NS(message=msg)], usage=uso)


def test_laco_de_ferramentas():
    c = Cliente.__new__(Cliente)
    c.c, c.modelo, c.temperatura, c.max_tokens = _Falso(), "falso", 0.0, 100
    c.max_rodadas, c.tentativas, c.extra = 5, 1, {}
    r = c.responder([{"role": "user", "content": "oi"}], usar_ferramentas=True)
    assert r.erro is None and r.rodadas == 2
    assert r.texto == '{"status": "abstencao"}'
    assert r.tokens_entrada == 200 and len(r.chamadas) == 1
    assert json.loads(r.chamadas[0]["retorno"])["anos"] == 60
    ultima = c.c.mensagens_recebidas[-1]
    assert ultima[-1]["role"] == "tool" and ultima[-1]["tool_call_id"] == "c1"


class _Vazio(_Falso):
    """Responde vazio na primeira vez e com JSON no reenvio."""

    def create(self, **kw):
        self.mensagens_recebidas.append(kw["messages"])
        uso = NS(prompt_tokens=50, completion_tokens=5)
        texto = "" if len(self.mensagens_recebidas) == 1 else '{"status": "encaminhar"}'
        return NS(choices=[NS(message=NS(content=texto, tool_calls=None),
                              finish_reason="stop")], usage=uso)


def test_reenvio_quando_resposta_vazia():
    c = Cliente.__new__(Cliente)
    c.c, c.modelo, c.temperatura, c.max_tokens = _Vazio(), "falso", 0.0, 100
    c.max_rodadas, c.tentativas, c.extra = 5, 1, {}
    r = c.responder([{"role": "user", "content": "oi"}])
    assert r.reenvio and r.texto == '{"status": "encaminhar"}' and r.rodadas == 2
    assert c.c.mensagens_recebidas[-1][-1]["content"].startswith("Sua resposta anterior")


def test_pedagio_recusa_percentual_em_fracao():
    import json
    from prevtransicao import ferramentas as F
    v = [{"inicio": "1991-07-19", "fim": "2026-10-03"}]
    erro = json.loads(F.executar("calcular_pedagio", {"vinculos": v, "sexo": "F", "percentual": 0.5}))
    assert "erro" in erro and "50" in erro["erro"]
    ok = json.loads(F.executar("calcular_pedagio", {"vinculos": v, "sexo": "F", "percentual": 50}))
    assert ok["pedagio_dias"] == 302.5 and ok["tc_exigido_dias"] == 11252.5

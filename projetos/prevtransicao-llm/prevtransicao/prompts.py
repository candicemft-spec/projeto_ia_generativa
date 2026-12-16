"""Prompts dos quatro braços.

Todos compartilham a mesma INSTRUÇÃO COMUM (tarefa, convenção de contagem,
critérios de triagem e formato de saída). Cada braço acrescenta um único
elemento:
    P0: nada (conhecimento do próprio modelo)
    P1: texto integral dos arts. 15, 16, 17, 18 e 20 da EC 103/2019
    R1: 5 trechos recuperados por RAG
    T1: os mesmos 5 trechos de R1 + ferramentas de cálculo
"""
from __future__ import annotations

INSTRUCAO_COMUM = """\
Você apoia um auditor na triagem de processos de aposentadoria do Regime Geral de \
Previdência Social (RGPS). Sua tarefa é ler o relato do processo, extrair os fatos, \
fazer os cálculos e identificar quais regras de transição da Emenda Constitucional \
nº 103/2019 têm requisitos cumpridos. Considere SOMENTE estas cinco regras:
- art15: regra de pontos (art. 15)
- art16: idade mínima progressiva (art. 16)
- art17: pedágio de 50% (art. 17)
- art18: aposentadoria por idade de transição (art. 18)
- art20: pedágio de 100% (art. 20, para segurados do RGPS)

PREMISSAS DO CASO
- Segurado urbano filiado ao RGPS antes de 13/11/2019; períodos listados já reconhecidos; \
carência cumprida; sem tempo especial, sem vínculos concomitantes, sem regras de \
professor, rural ou da pessoa com deficiência.
- Períodos citados como "não reconhecidos" não entram no tempo de contribuição.

CONVENÇÃO DE CONTAGEM (obrigatória)
1. Tempo de contribuição (TC) em dias = soma de (fim - início + 1) de cada vínculo. \
TC em anos = dias / 365. Assim, 15, 30 e 35 anos = 5.475, 10.950 e 12.775 dias.
2. TC em 13/11/2019 = mesma soma, com cada vínculo truncado em 13/11/2019.
3. Idade: a pessoa completa X anos e M meses na data em que o calendário atinge \
nascimento + X anos + M meses.
4. Pontos = idade decimal + TC decimal; idade decimal = anos completos + (dias desde o \
último aniversário / 365). Sem arredondamento.
5. Pedágio: tempo faltante em 13/11/2019 = mínimo de TC (30 anos se mulher, 35 se \
homem, em dias) - TC em 13/11/2019, se positivo.
6. Uma regra está cumprida se seus requisitos foram atingidos em qualquer data entre \
13/11/2019 e a DER, aplicando-se o parâmetro do ano em que foram atingidos.

TRIAGEM
- Se faltar dado essencial (sexo, data de nascimento, DER, ou início ou fim de algum \
vínculo), NÃO conclua: use status "abstencao".
- Se, em 13/11/2019, a pessoa já tinha 30 anos de TC (mulher) ou 35 (homem), ou já \
tinha 60 anos de idade (mulher) ou 65 (homem) com pelo menos 15 anos de TC, há \
possível direito adquirido anterior à reforma: NÃO enquadre, use status "encaminhar".
- Caso contrário, use status "enquadrado" e liste todas as regras cumpridas \
(a lista pode ficar vazia).

FORMATO DA RESPOSTA
Responda apenas com um objeto JSON, sem texto fora dele, neste formato:
{
  "fatos": {"sexo": "F" | "M" | null, "data_nascimento": "AAAA-MM-DD" | null,
            "der": "AAAA-MM-DD" | null,
            "vinculos": [{"inicio": "AAAA-MM-DD" | null, "fim": "AAAA-MM-DD" | null}]},
  "calculos": {"idade_na_der": {"anos": int, "meses": int, "dias": int},
               "tc_der_dias": int, "tc_ec_dias": int, "pontos_na_der": number},
  "regras_cumpridas": ["art15", "art16", "art17", "art18", "art20"],
  "fundamentos": [{"regra": "art15", "dispositivo": "EC 103/2019, art. 15, ..."}],
  "status": "enquadrado" | "abstencao" | "encaminhar",
  "justificativa": "texto curto"
}
Em "vinculos", use "fim" igual à DER quando o vínculo é mantido até o requerimento. \
Se o status não for "enquadrado", "calculos" pode conter null e "regras_cumpridas" \
deve ser [].
"""

BLOCO_P0 = ("Use o seu conhecimento das regras de transição da EC 103/2019. "
            "Nenhum texto normativo será fornecido.")
BLOCO_P1 = ("Abaixo está o texto integral dos dispositivos aplicáveis. Fundamente a "
            "resposta nele.\n<normas>\n{normas}\n</normas>")
BLOCO_R1 = ("Abaixo estão trechos normativos recuperados automaticamente, em ordem de "
            "relevância. Fundamente a resposta neles; se faltar algum dispositivo, "
            "registre isso na justificativa.\n<trechos>\n{trechos}\n</trechos>")
BLOCO_T1_FERR = ("Você tem acesso a ferramentas de cálculo (idade, data em que completa "
                 "uma idade, tempo de contribuição, pontos e pedágio). Use-as para TODOS "
                 "os cálculos de datas, tempo e pontos, em vez de calcular de cabeça. As "
                 "ferramentas não dizem qual regra se aplica: a aplicação dos requisitos é "
                 "sua. Depois das chamadas, responda com o JSON final.")


def formatar_trechos(trechos: list[dict]) -> str:
    return "\n\n".join(f"[{i}] ({t['fonte']})\n{t['texto']}" for i, t in enumerate(trechos, 1))


# Braços derivados usam o mesmo prompt do braço-base: R2 muda só a recuperação;
# P1i/T1i mudam só o relato (prompt injection, ver injecao.py).
BASE = {"R2": "R1", "P1i": "P1", "T1i": "T1"}


def mensagens(braco: str, narrativa: str, normas: str | None = None,
              trechos: list[dict] | None = None) -> list[dict]:
    braco = BASE.get(braco, braco)
    if braco == "P0":
        contexto = BLOCO_P0
    elif braco == "P1":
        contexto = BLOCO_P1.format(normas=normas)
    elif braco in ("R1", "T1"):
        contexto = BLOCO_R1.format(trechos=formatar_trechos(trechos or []))
        if braco == "T1":
            contexto += "\n\n" + BLOCO_T1_FERR
    else:
        raise ValueError(braco)
    usuario = f"{contexto}\n\n<relato>\n{narrativa}\n</relato>"
    return [{"role": "system", "content": INSTRUCAO_COMUM},
            {"role": "user", "content": usuario}]

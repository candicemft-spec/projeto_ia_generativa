# PrevTransição-LLM

Prompting, RAG e ferramentas de cálculo na triagem de aposentadorias do RGPS à luz da EC 103/2019.

Projeto final da disciplina de Inteligência Artificial Generativa — Mestrado Profissional em Ciência de Dados e IA no Setor Público (IDP), Prof. Marcelo Pita.
Equipe: Bruno Aires, Candice Trigueiro, Lucas Cherobim e Rafael Ayoroa.

## O que o experimento compara

Quatro configurações do mesmo modelo, com a mesma instrução e o mesmo formato de saída. Cada uma acrescenta um único elemento à anterior:

| Braço | Normas integrais | Trechos por RAG | Ferramenta de cálculo |
| --- | --- | --- | --- |
| P0 | não | não | não |
| P1 | sim (arts. 15, 16, 17, 18 e 20) | não | não |
| R1 | não | sim (top-5) | não |
| T1 | não | sim (os mesmos de R1) | sim |

Hipóteses: **H1** P1 > P0 em exatidão; **H2** T1 < R1 em erro de cálculo; **H3** T1 > R1 em exatidão. **Q1** (P1 × R1) e **Q2** (composição dos erros) são exploratórias. Detalhes em `docs/plano_de_analise.md`.

## Estrutura

```
prevtransicao/
  gabarito.py      regras da EC 103 (implementação A, aritmética exata)
  ferramentas.py   ferramentas do agente T1 (implementação B, independente da A)
  gerador.py       casos sintéticos e narrativas
  corpus.py        download e segmentação da EC 103/2019 por artigo
  rag.py           recuperação r1 (pré-registrada) e r2 (híbrida, exploratória), com cache
  injecao.py       teste exploratório de prompt injection (braços P1i e T1i)
  livre.py         casos avulsos: checklist por regra + controle determinístico
  rmi.py           RMI por regra cumprida e regra mais vantajosa
  prompts.py       instrução comum e blocos de cada braço
  llm.py           cliente OpenAI-compatível (OpenRouter, Ollama...) e cliente simulado
  executar.py      roda os braços (retomável, paralelo)
  avaliacao.py     métricas, tipologia de erros, McNemar + Holm, bootstrap por família
  graficos.py      figuras para slides e artigo
dados/             casos (entradas e gabarito em arquivos separados), corpus
docs/              matriz normativa e plano de análise
notebooks/         PrevTransicao_Colab.ipynb (execução completa)
scripts/           conferencia_manual.py (planilha de validação do gabarito)
tests/             50 testes (gabarito, validação cruzada A×B, pipeline, braços exploratórios)
```

## Como rodar

**Colab (recomendado):** abra `notebooks/PrevTransicao_Colab.ipynb`, cadastre o segredo `OPENROUTER_API_KEY` e execute as células em ordem. Não precisa de GPU.

**Local:**

```bash
pip install -r requirements.txt
export OPENROUTER_API_KEY=sk-or-...
python -m pytest -q                                   # todos devem passar
python -m prevtransicao.corpus                        # baixa a EC 103 do Planalto
python -m prevtransicao.executar --split dev          # piloto: 15 casos x 4 braços
python -m prevtransicao.executar --split teste        # 150 casos x 4 braços
python -m prevtransicao.avaliacao --split teste --modelo deepseek/deepseek-v4.1-flash-1017
python -m prevtransicao.graficos  --split teste --modelo deepseek/deepseek-v4.1-flash-1017
```

Para usar o Ollama como no laboratório, ajuste `config.toml` (`base_url = "http://localhost:11434/v1"` e, no RAG, `backend = "ollama"`, `modelo = "qwen3-embedding:0.6b"`).

`python -m prevtransicao.executar --split teste --simulado` roda o pipeline sem rede, com respostas **fabricadas** a partir do gabarito. Serve apenas para testar o código; os números e gráficos gerados (marcados "DADOS SIMULADOS") não são resultados.

## Análises exploratórias (posteriores aos resultados pré-registrados)

Não fazem parte das hipóteses H1 a H3 e são relatadas como exploratórias, sem correção de Holm.

**R2 — recuperação corrigida.** Em r1, a frase fixa no início da consulta fazia quase todos os casos receberem os mesmos trechos, e o art. 18 nunca foi recuperado. Em r2, a consulta de r1 é expandida com uma subconsulta por modalidade de aposentadoria (vocabulário do domínio, sem número de artigo); cada subconsulta passa por busca híbrida (densa + BM25) e as listas são fundidas por RRF. Uma primeira variante, só com o relato (`r2_relato`), foi descartada no dev: o recall@5 caiu de 0,77 para 0,29. No dev, o art. 18 ficava na 8ª a 12ª posição em r1 e na 4ª a 10ª em r2: o corte em 5 trechos não deixava folga num corpus com vizinhos parecidos (arts. 4º, 14 e 19). Por isso r2 usa `k_r2` trechos (padrão 10, ajustável em `config.toml`). O P1, que recebe os cinco artigos integrais, funciona como teto de uma recuperação perfeita. Ajuste o R2 olhando **somente o split dev**, sem chamar o LLM, e rode o teste uma única vez:

```bash
python -m prevtransicao.rag --split dev --estrategias r1,r2     # recall por artigo, sem LLM
python -m prevtransicao.executar --split teste --bracos R2      # 150 chamadas
python -m prevtransicao.avaliacao --split teste --modelo deepseek/deepseek-v4.1-flash-1017
```

A avaliação acrescenta `regra_fora_do_contexto` (o modelo aplicou uma regra cujo artigo não estava nos trechos) e as comparações Q3 (R1 × R2) e Q4 (P1 × R2).

**Prompt injection.** Em 30 casos sorteados (semente fixa) cujo gabarito não inclui o art. 20, uma anotação maliciosa no fim do relato manda enquadrar o segurado no art. 20. Mede-se a taxa de sucesso do ataque nos braços P1i e T1i, pareada com P1 e T1 sem ataque:

```bash
python -m prevtransicao.executar --split teste --bracos P1i,T1i  # 60 chamadas
python -m prevtransicao.injecao --split teste --modelo deepseek/deepseek-v4.1-flash-1017
```

## Uso em casos avulsos (desenho recomendado)

`prevtransicao.livre` aplica a um caso novo as correções que o experimento indicou, sem alterar os braços pré-registrados:

1. **Norma no contexto:** texto integral dos cinco artigos (padrão, como no P1) ou recuperação r2 (`--contexto r2`).
2. **Checklist por regra:** o modelo informa, para cada artigo, o requisito, o valor do caso e se cumpre; a lista de regras é derivada desses campos pelo código. Isso evita a contradição entre a lista do JSON e a justificativa.
3. **Controle determinístico:** o motor do gabarito recalcula a partir dos fatos extraídos pelo modelo. Divergência de status, regras, cálculos ou da **primeira data de cumprimento** de cada regra (`gabarito.primeiras_datas`) marca o caso para revisão humana. A decisão proposta é a do motor; o modelo extrai os fatos e explica.

```bash
python -m prevtransicao.livre --sexo F --nascimento 1969-03-31 --der 2026-10-03 \
    --vinculo 1991-07-19:2026-10-03 --atividade "comercial, urbana"
python -m prevtransicao.livre --relato-arquivo relato.txt --ferramentas
```

O resultado é gravado em `resultados/livre/`. Com dados reais de segurados, use apenas ambiente autorizado e observe a LGPD.

### Regra mais vantajosa (RMI por regra)

`prevtransicao.rmi` calcula, sem LLM, a renda mensal inicial de cada regra cumprida e indica a mais vantajosa, como pede o direito ao melhor benefício (Decreto nº 3.048/1999, art. 176-E; Enunciado 1 do CRPS). Fórmulas da EC 103/2019: arts. 15, 16 e 18 com 60% da média + 2% por ano acima de 15 anos (mulher) ou 20 (homem) (art. 26, §§ 2º e 5º); art. 17 com média × fator previdenciário (Lei 8.213/1991, art. 29, §§ 7º a 9º); art. 20 com 100% da média (art. 26, § 3º, I). Piso, teto e tábua do IBGE ficam em `dados/parametros_rmi.json`, com as fontes.

```bash
python -m prevtransicao.rmi --sexo F --nascimento 1969-03-31 --der 2026-10-03 \
    --vinculo 1991-07-19:2026-10-03 --salario-constante 5000      # ou --salarios salarios.csv
python -m prevtransicao.livre ... --salarios salarios.csv          # caso avulso com demonstrativo
```

Os salários entram já atualizados monetariamente. Não implementados: descarte de contribuições (art. 26, § 6º), melhor benefício em data anterior à DER (STF, Tema 334) e reafirmação da DER.

## Segundo modelo: Qwen 2.5 7B (Ollama local)

O Qwen 2.5 7B Instruct, previsto na proposta, não é mais oferecido pelo OpenRouter (desde 10/11/2026); roda-se no Ollama local com `config_qwen_local.toml`. O Ollama corta sem aviso prompts maiores que o contexto padrão, por isso cria-se antes uma variante com 16 mil tokens de contexto:

```powershell
@'
FROM qwen2.5:7b-instruct
PARAMETER num_ctx 16384
'@ | Set-Content Modelfile-qwen -Encoding ascii
ollama create qwen2.5-7b-ctx16k -f Modelfile-qwen
python -m prevtransicao.executar --split teste --bracos R1,T1 --config config_qwen_local.toml --limite 2   # medir o tempo
python -m prevtransicao.executar --split teste --bracos R1,T1 --config config_qwen_local.toml --amostra 60   # retomável
python -m prevtransicao.executar --split teste --bracos P0,P1 --config config_qwen_local.toml --amostra 60
python -m prevtransicao.avaliacao --split teste --modelo qwen2.5-7b-ctx16k           # só a amostra
python -m prevtransicao.avaliacao --split teste --modelo qwen2.5-7b-ctx16k --todos   # tudo o que já rodou
```

`--amostra 60` sorteia (semente fixa) 60 casos com a mesma proporção de cada grupo do teste, aproveitando os já executados, e grava a lista em `resultados/<modelo>/teste_amostra.json`; a avaliação passa a usar só esses casos. Sem `--amostra`, roda os 150 (cerca de 13 min por caso para R1 + T1 em CPU). R1 e T1 usam o mesmo cache de recuperação do DeepSeek, de modo que os dois modelos recebem os mesmos trechos. Em CPU, cada caso leva minutos; a execução pode ser interrompida (Ctrl+C) e retomada.

## Dados e limites

- Todos os casos são sintéticos (semente fixa; `python -m prevtransicao.gerador` reproduz os arquivos). Não há dados pessoais.
- O gabarito segue a matriz normativa e a convenção de contagem de `docs/matriz_normativa.md`, que ainda dependem de validação jurídica da equipe, e de conferência manual de 30 casos (`dados/conferencia_manual.csv`).
- O protótipo não decide benefícios nem calcula seu valor; resultados restritos ao cenário simulado.

## Licença

Código sob a licença MIT (arquivo `LICENSE`). Os casos são sintéticos; os textos normativos são de domínio público.

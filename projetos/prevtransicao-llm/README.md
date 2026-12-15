# PrevTransição-LLM

Prompting, RAG e ferramentas de cálculo na triagem de aposentadorias do RGPS à luz da EC 103/2019.

Projeto final da disciplina de Inteligência Artificial Generativa — Mestrado Profissional em Ciência de Dados e IA no Setor Público (IDP), Prof. Marcelo Pita.
Equipe: Bruno Aires de Sousa, Candice Maria Freire Trigueiro Escórcio, Lucas Dornelles Cherobim e Rafael Ayoroa Ramos.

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
  rag.py           recuperação (qwen3-embedding:0.6b) com cache por caso
  prompts.py       instrução comum e blocos de cada braço
  llm.py           cliente OpenAI-compatível (OpenRouter, Ollama...) e cliente simulado
  executar.py      roda os braços (retomável, paralelo)
  avaliacao.py     métricas, tipologia de erros, McNemar + Holm, bootstrap por família
  graficos.py      figuras para slides e artigo
dados/             casos (entradas e gabarito em arquivos separados), corpus
docs/              matriz normativa e plano de análise
notebooks/         PrevTransicao_Colab.ipynb (execução completa)
scripts/           conferencia_manual.py (planilha de validação do gabarito)
tests/             21 testes (gabarito, validação cruzada A×B, pipeline)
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

## Dados e limites

- Todos os casos são sintéticos (semente fixa; `python -m prevtransicao.gerador` reproduz os arquivos). Não há dados pessoais.
- O gabarito segue a matriz normativa e a convenção de contagem de `docs/matriz_normativa.md`, que ainda dependem de validação jurídica da equipe, e de conferência manual de 30 casos (`dados/conferencia_manual.csv`).
- O protótipo não decide benefícios nem calcula seu valor; resultados restritos ao cenário simulado.

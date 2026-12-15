# Plano de análise (definido antes da execução)

## Conjuntos
- **Teste:** 150 casos (fronteira 40, uma regra 25, nenhuma 25, múltiplas 25, informação insuficiente 20, possível direito adquirido 15). Casos de fronteira formam famílias de 3 (DER no dia anterior, no dia e no dia seguinte a uma mudança de enquadramento).
- **Desenvolvimento:** 15 casos, usados só no piloto e para ajustar prompts. Nenhum ajuste é feito olhando o teste.

## Medidas por resposta
| Medida | Definição |
| --- | --- |
| Exatidão exata (EM) | Casos decidíveis: JSON válido, status "enquadrado" e conjunto de regras idêntico ao gabarito. Abstenção indevida ou saída inválida = erro. |
| Extração correta | Sexo, nascimento, DER e conjunto de vínculos iguais aos fatos visíveis no relato. |
| Erro de cálculo | Idade (anos e meses exatos; dias ±1), TC na DER e em 13/11/2019 (exatos) ou pontos (±0,01) divergem dos valores corretos **calculados sobre os fatos que o próprio modelo extraiu**. |
| Tipo de erro | Para decidíveis errados, na ordem: formato > triagem (abstém ou encaminha indevidamente) > extração > cálculo > aplicação normativa. |
| TCI | Casos de informação insuficiente em que o modelo concluiu ("enquadrado"). |
| Encaminhamento correto | Casos de possível direito adquirido marcados "encaminhar". |
| Citação correta | Toda regra listada tem fundamento citando o artigo correspondente. |
| Recall@5 | Fração dos 5 artigos do recorte presentes nos 5 trechos recuperados (R1/T1). |
| Ferramenta não usada | T1 sem nenhuma chamada de ferramenta. |
| Custo | Tokens de entrada e saída por caso (T1 soma todas as rodadas); latência p50/p95. |

## Testes confirmatórios (correção de Holm sobre H1–H3)
| Hipótese | Comparação | Medida | Teste |
| --- | --- | --- | --- |
| H1 | P0 × P1 | EM | McNemar exato, casos decidíveis |
| H2 | R1 × T1 | erro de cálculo | McNemar exato, subconjunto pareado em que o cálculo é avaliável nos dois braços |
| H3 | R1 × T1 | EM | McNemar exato, casos decidíveis |

Exploratórias, sem correção: **Q1** P1 × R1 (EM, cobertura, tokens, latência); **Q2** composição dos erros em contagens absolutas e proporções.

Todas as diferenças são relatadas com IC 95% por bootstrap de famílias (2.000 reamostragens). Diferença não significativa não é interpretada como equivalência. Confirmar H2 e H3 juntas não prova que a melhora aritmética causou a melhora do enquadramento: os pares discordantes de H3 são lidos caso a caso.

## Ameaças à validade (para a seção de limitações)
- Casos sintéticos e convenção de contagem simplificada; resultados não se transferem diretamente para processos reais.
- Distribuição desigual de regras (o art. 16 raramente aparece isolado, pois quem o cumpre costuma cumprir outra regra).
- Um único modelo; efeito teto possível com modelo forte (motivo para o segundo modelo opcional).
- O gabarito e as ferramentas foram escritos pela mesma equipe, embora em implementações independentes e com validação cruzada.

# Triagem de projetos de lei por tema

A Câmara dos Deputados recebe cerca de 6 mil projetos de lei por ano, e servidores marcam à mão os temas de cada um. Este projeto treina um modelo para isso, compara com três LLMs nos mesmos projetos e mede quanto do trabalho dá para encaminhar sem revisão.

![Página com o classificador e as comparações](docs/pagina.png)

A página classifica qualquer ementa no próprio navegador e mostra as palavras que pesaram. Para usar, abra `site/index.html`.

## Quem acerta mais

Nota F1 em 600 projetos sorteados de 2026. 100% seria marcar exatamente os temas que a Câmara marcou. Entre parênteses, a margem de 95% da diferença, reamostrando projetos.

| | Nota | Contra o modelo simples | Somado ao modelo simples |
|---|---|---|---|
| Modelo simples (regressão logística) | 65,6% | | |
| Claude Haiku 5.5 | 69,7% | +4,1 (2,1 a 6,2) | 71,5% |
| Claude Sonnet 5.6 | 71,6% | +6,0 (4,0 a 8,0) | 72,0% |
| Gemini 4 Hydrogen, esforço médio | 72,2% | +6,5 (4,6 a 8,5) | **73,3%** |

- **O teto não é 100%.** Achei 963 pares de projetos diferentes com a mesma ementa. Os temas que a Câmara deu a um e a outro concordam em 75,4%, e são idênticos em 42% dos pares. É uma referência aproximada: ementa repetida costuma ser de assunto parecido, e não representa todos os projetos.
- **Gemini e Sonnet empatam:** 0,6 ponto de diferença, com margem de -0,8 a 1,9.
- **Somar o modelo simples ajuda o Haiku (+1,8) e o Gemini (+1,2).** No Sonnet o ganho cabe na margem de erro.
- **O modelo simples custa quase nada:** leva menos de 1 milissegundo por projeto, no navegador, sem enviar texto a ninguém. Os LLMs gastaram de 0,3 a 2,4 segundos por projeto, em lotes de 25; nos dois Claude, foram cerca de 370 tokens de entrada por projeto.

Nos 5.990 projetos de 2026, o modelo simples faz 67,4% (66,8% a 68,0%).

## Quanto dá para automatizar

Se a tarefa for só mandar o projeto para o tema principal, o modelo simples resolve boa parte. Escolhi em 2025 a segurança mínima que dava 95% de acerto e apliquei em 2026:

| | Projetos de 2026 | Acerto do tema principal |
|---|---|---|
| Encaminha sozinho | 87% | 93,4% |
| Vai para uma pessoa | 13% | 60,6% |

**A meta de 95% não se repetiu:** faltou 1,6 ponto. Quem usar a regra precisa medir de novo de tempos em tempos e deixar folga no corte.

## Como funciona

| Peça | O que faz |
|---|---|
| `triagem/coletar.py` | Baixa os projetos de lei de 2019 a 2026 pela API da Câmara, tema por tema, e confere cada total com o que a API informa |
| `triagem/classico.py` | Palavras e pares de palavras, uma regressão logística por tema, um corte por tema |
| `triagem/llm.py` | Pede a mesma classificação a um LLM e só aceita tema da lista oficial |
| `triagem/avaliar.py` | Notas, margens de erro, concordância da Câmara, triagem e combinação dos modelos |
| `triagem/pagina.py` | Leva o modelo e os resultados para a página |

- **Treino:** 26.427 projetos de 2019 a 2024. **Escolhas** (cortes, segurança, peso da combinação): 2025. **Prova:** 2026.
- **Só a ementa original entra.** Quando o texto muda na tramitação, a Câmara acrescenta uma "NOVA EMENTA" depois da classificação. Ela sai, porque não existiria na hora de classificar.
- **O LLM recebe** a lista de temas e 40 projetos de 2025 já classificados. Nenhum exemplo se repete nas amostras medidas.

## Rodar

```bash
pip install -r requirements.txt pytest playwright
python -m triagem.classico        # treina em cerca de 20 segundos
python -m triagem.avaliar
python -m triagem.pagina

python -m pytest -q testes/test_triagem.py    # 12 testes, sem internet
python testes/sabotar.py                      # devolve 12 erros ao código e confere que os testes pegam
python testes/conferir.py --sabotar           # refaz 80 números em SQL
python testes/test_pagina.py                  # a página decide igual ao Python nos 5.990 projetos
```

Os dados, as previsões do modelo simples e as respostas dos LLMs já estão no repositório. Treinar de novo em outra máquina pode trocar o tema de um ou outro projeto e mexer na última casa. Para refazer: `python -m triagem.coletar` e `python -m triagem.llm claude claude-sonnet-5-6`.

## Limites

- A nota mede concordância com a Câmara, que também diverge de si mesma. Parte dos "erros" pode ser uma marcação razoável.
- Os projetos e os temas são públicos. Um LLM pode ter visto alguns no treino, e isso não dá para descartar.
- Dois temas têm menos de 100 exemplos e ficaram sem modelo simples: Ciências Exatas e da Terra, e Ciências Sociais e Humanas. Contam como erro.
- Cada LLM rodou uma vez, com um pedido só. Outro pedido daria outra nota.

Dados: [Dados Abertos da Câmara dos Deputados](https://dadosabertos.camara.leg.br/). Código sob licença MIT.

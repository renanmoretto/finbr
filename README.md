# finbr

**CLI para dados do mercado financeiro brasileiro.** Ações da B3, demonstrações da CVM, índices, qualquer série do Banco Central (SGS), DI1, COTAHIST e notícias da B3 — direto do terminal. Sem API key, sem cadastro, com saída JSON/CSV para scripts e agentes de IA (Grok Bot, Muse, Dots, Claude Duet e outros).

> **English:** finbr is a command-line tool and Python library for Brazilian financial market data — B3 stocks (fundamentals, dividends, financial statements, prices), Ibovespa and other indices, Central Bank macro series (CDI, SELIC, IPCA, any SGS series), DI1 futures, COTAHIST files, the B3 business-day calendar and a stock screener. No API key, no signup. JSON/CSV output makes it a drop-in data source for scripts and personal AI agents (Grok Bot, Muse, Dots, Claude Duet and others). Try it: `uvx finbr macro cdi`. Commands and docs are in Portuguese.

```bash
$ finbr macro cdi
0.144

$ finbr acao PETR4
                            PETR4 — resumo
┏━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ campo                ┃ valor                                     ┃
┡━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ papel                │ PETR4                                     │
│ cotacao              │ 40.69                                     │
│ setor                │ Petróleo, Gás e Biocombustíveis           │
│ ...                  │ ...                                       │
└──────────────────────┴───────────────────────────────────────────┘

$ finbr acao PETR4 resultados
                         PETR4 — resultados (anual, CVM)
┏━━━━━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━┓
┃ data       ┃ conta   ┃ descricao                              ┃ valor            ┃
┡━━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━┩
│ 2025-12-31 │ 3.01    │ Receita de Venda de Bens e/ou Serviços │ 497,549,000,000  │
│ 2025-12-31 │ 3.02    │ Custo dos Bens e/ou Serviços Vendidos  │ -260,551,000,000 │
│ 2025-12-31 │ 3.03    │ Resultado Bruto                        │ 236,998,000,000  │
│ 2025-12-31 │ 3.11    │ Lucro/Prejuízo Consolidado do Período  │ 110,605,000,000  │
│ ...        │ ...     │ ...                                    │ ...              │
└────────────┴─────────┴────────────────────────────────────────┴──────────────────┘
```

## Instalação

**Recomendado** (instala `finbr` no PATH globalmente, isolado em venv próprio):

```bash
uv tool install finbr
```

**Sem instalar** (execução efêmera):

```bash
uvx finbr macro cdi
```

**Pip clássico**:

```bash
pip install finbr
```

**Versão de desenvolvimento** (direto do GitHub):

```bash
uv tool install git+https://github.com/renanmoretto/finbr
```

## Para agentes de IA

Feito para agentes de IA que rodam comandos: dados reais do mercado brasileiro em vez de chute.

- **Zero setup:** `uvx finbr <comando>` roda sem instalar, sem API key, sem cadastro.
- **Saída estruturada:** `-f json` em todo subcomando; sem TTY a saída já sai em CSV.
- **Autoexplicativo:** `finbr --help` e `finbr <comando> --help` listam tudo.
- **Datas relativas:** `--since -1y`, `ontem`, `-5d`.

| Pergunta | Comando |
|---|---|
| Qual o CDI hoje? | `finbr macro cdi` |
| Quanto valem R$ 1000 de jan/2020 corrigidos pelo IPCA? | `finbr macro corrigir 1000 --de 2020-01 -f json` |
| IPCA acumulado em 12 meses | `finbr macro acumulado ipca -f json` |
| Ações com P/L < 10 e dividend yield > 6% | `finbr screener -w "p_l > 0 and p_l < 10 and dy > 6" --sort dy --desc -f json` |
| DRE anual da PETR4 (CVM) | `finbr acao PETR4 resultados -f json` |
| Número de ações da SIMH3 por trimestre (CVM) | `finbr acao SIMH3 capital -f json` |
| Fatos relevantes da SIMH3 nos últimos 6 meses (CVM) | `finbr acao SIMH3 documentos --tipo "fato relevante" --since -6m -f json` |
| Fechamento de PETR4, VALE3 e ITUB4 no último ano | `finbr acao PETR4,VALE3,ITUB4 precos --since -1y -f csv` |
| Notícias da PETR4 na última semana | `finbr b3 noticias --since -7d --ticker PETR4 -f json` |
| Quantos dias úteis até o vencimento do DI1F27? | `finbr di1 DI1F27 dias` |

Para usar, mande o link deste repositório para o seu agente e peça para ele usar o `finbr`.

## Visão geral dos comandos

```
finbr acao <ticker> [verbo]   — info, dividendos, resultados, balanco, fluxo, capital, documentos, precos, ...
finbr indice <nome> [verbo]   — precos, composicao
finbr macro <verbo>           — cdi, selic, ipca, acumulado, corrigir, serie, buscar, info
finbr di1 <ticker> <verbo>    — vencimento, dias, taxa, pu, dv01
finbr b3 cotahist <dia|ano>   — arquivos COTAHIST da B3
finbr b3 noticias             — plantão de notícias
finbr dus <verbo>             — calendário de dias úteis (B3)
finbr cache <verbo>           — info, limpar (cache em disco)
finbr screener                — screener de ações
```

Todo comando aceita `--help`. Por exemplo: `finbr acao --help`, `finbr macro ipca --help`.

## Formatos de saída

Por padrão, a CLI imprime **tabela colorida** quando rodando interativamente, e **CSV** quando a saída é piped/redirecionada — ou seja, "faz a coisa certa" automaticamente.

```bash
finbr macro buscar cdi                  # tabela bonita no terminal
finbr macro buscar cdi | head           # CSV, pronto pra pipe
finbr macro buscar cdi -f json | jq .   # JSON para jq
finbr macro ipca -o ipca.csv            # salva CSV
finbr b3 cotahist ano 2024 -o 2024.parquet # salva Parquet
```

Flags universais:

- `-f, --format {auto,table,json,csv,parquet}` — formato explícito.
- `-o, --output FILE` — salva em arquivo (formato inferido da extensão).

## Datas flexíveis

Onde for aceitar uma data, vale:

```
2024-01-15      # ISO
2024-01         # primeiro dia do mês
today, hoje
yesterday, ontem
-5d   -2w   -3m   -1y
```

Exemplos:

```bash
finbr acao PETR4 precos --since -1y
finbr b3 cotahist dia ontem
finbr macro ipca --since 2020-01-01
finbr dus delta today -n -5
```

## Cache

Downloads de COTAHIST, séries do SGS e arquivos da CVM ficam em cache em disco, então repetir um comando é instantâneo.

```bash
finbr cache info                         # onde está e quanto ocupa
finbr cache limpar                       # apaga tudo
FINBR_NO_CACHE=1 finbr macro cdi         # ignora o cache nesta chamada
```

- Diretório: `~/.cache/finbr` (ou `$XDG_CACHE_HOME/finbr`; `FINBR_CACHE_DIR` sobrescreve).
- Validade: SGS 1h; COTAHIST de pregões e anos encerrados não expira; ano corrente 6h, dia corrente 1h; CVM 1 dia (ano corrente e anterior) ou 30 dias (anos mais antigos).
- Vale também para o uso como biblioteca (`sgs.get`, `cotahist.get`, `cotahist.get_ano`).

## Exemplos

### Ações

```bash
finbr acao PETR4                         # resumo: cotação, setor, múltiplos, balanço resumido (Fundamentus)
finbr acao PETR4 dividendos              # histórico de proventos (Fundamentus)
finbr acao PETR4 resultados              # DRE anual dos últimos anos (CVM)
finbr acao PETR4 resultados --periodo trimestral --ano-inicio 2024
finbr acao PETR4 balanco                 # balanço patrimonial (CVM)
finbr acao PETR4 fluxo --individual      # fluxo de caixa da controladora (CVM)
finbr acao PETR4 resultados --completo   # inclui contas abertas pela empresa
finbr acao SIMH3 capital                 # número de ações e tesouraria por trimestre (CVM)
finbr acao BBSE3 documentos              # documentos dos últimos 12 meses, com link do PDF (CVM)
finbr acao BBSE3 documentos --tipo release
finbr acao PETR4 precos --since -1y      # preços do último ano (Yahoo)
finbr acao PETR4,VALE3,ITUB4 precos      # fechamento de vários tickers, um por coluna
finbr acao PETR4,VALE3 precos --campo volume
```

Vários tickers vão separados por vírgula (o token seguinte é o verbo) e só valem para `precos`.

`resultados`, `balanco` e `fluxo` vêm dos dados abertos da CVM (DFP anual e ITR trimestral), exatamente como a empresa entregou: valores em reais, formato longo (`ticker, data, conta, descricao, valor`), com o plano de contas padronizado da CVM (`3.01` receita, `3.11` lucro, `1` ativo total, `6.01` caixa operacional...). Consolidado por padrão, com fallback para o individual. No trimestral, os valores de DRE e fluxo são do próprio trimestre (o 4º é o ano menos os 9 meses). O primeiro uso baixa os arquivos da CVM (~13 MB por ano no anual, ~30 MB no trimestral); depois fica em cache.

`capital` mostra as ações do capital integralizado (ON, PN e total) e as em tesouraria a cada trimestre, também da CVM. Cerca de um quarto das empresas informa em milhares sem indicar isso no arquivo; o `finbr` detecta a escala comparando com o formulário de referência (FRE) e devolve sempre em unidades (nesses casos, com precisão de mil ações). Algumas empresas informam o total já sem as ações em tesouraria. O primeiro uso baixa ~50 MB por ano pedido.

`documentos` lista o que a empresa entregou à CVM (fatos relevantes, releases, comunicados, atas...), do mais recente para o mais antigo, com o link direto do PDF. `--tipo` aceita o nome da categoria ou do tipo, ou um trecho dele, sem diferenciar acentos e maiúsculas; `--since` e `--until` filtram pela data de entrega. A CVM atualiza essa lista uma vez por semana, então os documentos dos últimos dias podem faltar. Histórico desde 2003 (~2 MB por ano).

### Índices

```bash
finbr indice IBOV                        # composição atual
finbr indice IBOV precos                 # série histórica completa
finbr indice SMLL precos --ano-inicio 2015 --ano-fim 2023
```

### Macro

```bash
finbr macro cdi                          # CDI ao ano
finbr macro cdi --diario                 # CDI diário
finbr macro selic
finbr macro ipca --since -5y             # IPCA mensal dos últimos 5 anos
finbr macro serie 12 --since 2024-01-01  # série SGS arbitrária
finbr macro buscar inflacao              # buscar séries SGS (populares + catálogo de dados abertos do BCB)
finbr macro buscar 433                   # código numérico vai direto à série
finbr macro info 433                     # nome, periodicidade, unidade e último valor
```

Acumulado e correção de valores (`ipca`, `igpm`, `inpc`, `cdi`, `selic`):

```bash
finbr macro acumulado ipca               # IPCA acumulado em 12 meses
finbr macro acumulado cdi --de 2023-01-01 --ate 2024-01-01
finbr macro corrigir 1000 --de 2020-01   # R$ 1000 de jan/2020 corrigidos pelo IPCA até hoje
finbr macro corrigir 1000 --de 2020-01 --ate 2023-12 --indice igpm
```

Índices mensais contam do mês de `--de` ao mês de `--ate`, ambos inclusive; os diários (CDI, SELIC) vão de `--de` (inclusive) a `--ate` (exclusive) — a mesma convenção da Calculadora do Cidadão do Banco Central. A saída mostra o período efetivamente usado.

### DI1 (futuros)

```bash
finbr di1 DI1F26                         # default: data de vencimento
finbr di1 DI1F26 vencimento              # data de vencimento
finbr di1 DI1F26 dias                    # dias úteis até o vencimento
finbr di1 DI1F26 pu 0.12                 # preço unitário dado taxa
finbr di1 DI1F26 taxa 95000              # taxa dado PU
finbr di1 DI1F26 dv01 0.12               # DV01
```

### B3

```bash
finbr b3 cotahist dia 2024-10-15         # cotações de um pregão
finbr b3 cotahist ano 2024 -o 2024.parquet
finbr b3 noticias                        # plantão de hoje
finbr b3 noticias --since -7d --ticker PETR4
```

### Dias úteis

```bash
finbr dus proximo                        # próximo dia útil
finbr dus ultimo                         # dia útil anterior
finbr dus delta today -n -5              # 5 dias úteis atrás
finbr dus dif 2024-01-01 2024-06-01      # nº de dias úteis entre datas
finbr dus eh-util 2024-12-25             # "não"
finbr dus feriados 2024                  # feriados do ano
```

### Screener

```bash
finbr screener --limit 20                # 20 primeiras linhas
finbr screener -o screener.csv           # exporta tudo
finbr screener --where "p_l > 0 and p_l < 10 and dy > 6" --sort dy --desc
finbr screener -w "roe > 15" -w "liquidez_2meses > 1e7" -c ticker,price,p_l,roe
```

- `-w, --where EXPR` — filtro sobre as colunas; pode repetir (combinados com AND).
- `-s, --sort COL` / `--desc` — ordenação.
- `-c, --colunas A,B,C` — colunas exibidas.

Dados da tabela geral do Fundamentus. Percentuais vêm em pontos (`dy > 6` = 6%); valores ausentes vêm como 0. Colunas: `ticker`, `price`, `p_l`, `p_vp`, `psr`, `dy`, `p_ativo`, `p_cap_giro`, `p_ebit`, `p_ativ_circ_liq`, `ev_ebit`, `ev_ebitda`, `margem_bruta`, `margem_ebit`, `margem_liquida`, `liquidez_corrente`, `roic`, `roe`, `liquidez_2meses`, `patrimonio_liquido`, `div_liq_patrimonio`, `cresc_receita_5a`.

## Como biblioteca Python

Também é uma biblioteca Python:

```python
import finbr

finbr.cdi()                              # 0.144
finbr.selic()
finbr.ipca()                             # pd.DataFrame

from finbr import sgs, dias_uteis
from finbr.b3 import di1, indices, cotahist, plantao_noticias
from finbr import cvm, fundamentus

sgs.get(12, data_inicio='2024-01-01')
finbr.correcao.acumulado('ipca')         # IPCA 12 meses
finbr.correcao.corrigir(1000, 'ipca', '2020-01-01')
indices.preco_historico('IBOV', ano_inicio=2020)
fundamentus.detalhes('PETR4')
cvm.demonstracao('PETR4', 'resultados', periodo='trimestral')
cvm.capital('SIMH3')                     # número de ações por trimestre
cvm.documentos('BBSE3', tipo='release')  # documentos com link do PDF
di1.taxa('DI1F26', preco_unitario=95000)
dias_uteis.proximo()
```

## Fontes de dados

O `finbr` não hospeda dados: cada comando busca na fonte pública e devolve o resultado. Os dados pertencem às suas fontes — B3, Banco Central do Brasil (SGS e dados abertos), CVM (dados abertos), Fundamentus e Yahoo Finance — e o projeto não tem vínculo com nenhuma delas. Use com moderação e respeite os termos de uso de cada fonte. As requisições se identificam como `finbr/<versão>` no User-Agent. Nada aqui é recomendação de investimento.

## Licença

MIT

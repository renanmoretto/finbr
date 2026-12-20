# finbr

**CLI para dados do mercado financeiro brasileiro.** Ações, índices, macro (CDI/SELIC/IPCA), DI1, COTAHIST, notícias da B3 — direto do terminal. Sem API key, sem cadastro, com saída JSON/CSV para scripts e agentes de IA (Claude Code, Codex, Grok, Gemini CLI, Cursor).

> **English:** finbr is a command-line tool and Python library for Brazilian financial market data — B3 stocks (fundamentals, dividends, financial statements, prices), Ibovespa and other indices, Central Bank macro series (CDI, SELIC, IPCA, any SGS series), DI1 futures, COTAHIST files, the B3 business-day calendar and a stock screener. No API key, no signup. JSON/CSV output makes it a drop-in data source for scripts and AI agents (Claude Code, ChatGPT/Codex, Grok, Gemini CLI, Cursor). Try it: `uvx finbr macro cdi`. Commands and docs are in Portuguese.

```bash
$ finbr macro cdi
0.144

$ finbr acao PETR4
                            PETR4 — resumo
┏━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ campo                ┃ valor                                     ┃
┡━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ nome                 │ PETROBRAS PN                              │
│ preco                │ 38.42                                     │
│ valor_de_mercado     │ 501,000,000,000                           │
│ ...                  │ ...                                       │
└──────────────────────┴───────────────────────────────────────────┘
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

O `finbr` foi feito para ser usado por agentes de IA que rodam comandos no terminal — **Claude Code**, **Claude**, **ChatGPT / Codex CLI**, **Grok**, **Gemini CLI**, **Cursor**, **GitHub Copilot**, **OpenCode**, **Aider** — para responder perguntas sobre o mercado brasileiro com dados reais em vez de chutar.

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
| Compare PETR4, VALE3 e ITUB4 | `finbr comparar PETR4 VALE3 ITUB4 -f json` |
| Notícias da PETR4 na última semana | `finbr b3 noticias --since -7d --ticker PETR4 -f json` |
| Quantos dias úteis até o vencimento do DI1F27? | `finbr di1 DI1F27 dias` |

Para seu agente usar o `finbr` sozinho, adicione ao `CLAUDE.md` / `AGENTS.md` / `GEMINI.md` do seu projeto:

```markdown
Para dados do mercado financeiro brasileiro (ações da B3, Ibovespa, CDI, SELIC, IPCA,
DI1, dias úteis), use a CLI `finbr`: `uvx finbr <comando> -f json`.
Rode `uvx finbr --help` para ver os comandos.
```

## Visão geral dos comandos

```
finbr acao <ticker> [verbo]   — info, multiplos, dividendos, resultados, balanco, fluxo, precos, ...
finbr indice <nome> [verbo]   — precos, composicao
finbr macro <verbo>           — cdi, selic, ipca, acumulado, corrigir, serie, buscar, info
finbr di1 <ticker> <verbo>    — vencimento, dias, taxa, pu, dv01
finbr b3 cotahist <dia|ano>   — arquivos COTAHIST da B3
finbr b3 noticias             — plantão de notícias
finbr dus <verbo>             — calendário de dias úteis (B3)
finbr cache <verbo>           — info, limpar (cache em disco)
finbr screener                — screener de ações
finbr comparar <tickers...>   — indicadores de várias ações lado a lado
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

Downloads de COTAHIST e séries do SGS ficam em cache em disco, então repetir um comando é instantâneo.

```bash
finbr cache info                         # onde está e quanto ocupa
finbr cache limpar                       # apaga tudo
FINBR_NO_CACHE=1 finbr macro cdi         # ignora o cache nesta chamada
```

- Diretório: `~/.cache/finbr` (ou `$XDG_CACHE_HOME/finbr`; `FINBR_CACHE_DIR` sobrescreve).
- Validade: SGS 1h; COTAHIST de pregões e anos encerrados não expira; ano corrente 6h, dia corrente 1h.
- Vale também para o uso como biblioteca (`sgs.get`, `cotahist.get`, `cotahist.get_ano`).

## Exemplos

### Ações

```bash
finbr acao PETR4                         # resumo rápido (preço, MV, segmento, etc.)
finbr acao PETR4 multiplos               # múltiplos históricos
finbr acao PETR4 dividendos              # histórico de dividendos
finbr acao PETR4 dividendos --fonte fundamentus
finbr acao PETR4 resultados --periodo anual --ano-inicio 2018
finbr acao PETR4 balanco                 # balanço patrimonial
finbr acao PETR4 fluxo                   # fluxo de caixa
finbr acao PETR4 precos --since -1y      # preços do último ano (Yahoo)
finbr acao PETR4,VALE3,ITUB4 precos      # fechamento de vários tickers, um por coluna
finbr acao PETR4,VALE3 precos --campo volume
finbr comparar PETR4 VALE3 ITUB4         # indicadores lado a lado
finbr comparar PETR4 VALE3 -c p_l,p_vp,dy,roe
```

Vários tickers vão separados por vírgula em `finbr acao` (o token seguinte é o verbo) e por espaço em `finbr comparar`.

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
finbr macro buscar inflacao              # buscar séries SGS
finbr macro info 433                     # metadados da série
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
finbr screener -w "roe > 15" -w 'sectorname == "Financeiro e Outros"' -c ticker,price,p_l,roe
```

- `-w, --where EXPR` — filtro sobre as colunas; pode repetir (combinados com AND).
- `-s, --sort COL` / `--desc` — ordenação.
- `-c, --colunas A,B,C` — colunas exibidas.

Percentuais vêm em pontos (`dy > 6` = 6%). Principais colunas: `ticker`, `price`, `p_l`, `p_vp`, `dy`, `roe`, `roic`, `margemliquida`, `dividaliquidaebit`, `liquidezmediadiaria`, `valormercado`, `sectorname`.

## Como biblioteca Python

`finbr` também funciona como biblioteca — os mesmos dados em Python:

```python
import finbr

finbr.cdi()                              # 0.144
finbr.selic()
finbr.ipca()                             # pd.DataFrame

from finbr import sgs, dias_uteis
from finbr.b3 import di1, indices, cotahist, plantao_noticias
from finbr.statusinvest import acao
from finbr import fundamentus

sgs.get(12, data_inicio='2024-01-01')
finbr.correcao.acumulado('ipca')         # IPCA 12 meses
finbr.correcao.corrigir(1000, 'ipca', '2020-01-01')
indices.preco_historico('IBOV', ano_inicio=2020)
acao.detalhes('PETR4')
di1.taxa('DI1F26', preco_unitario=95000)
dias_uteis.proximo()
```

Tudo o que a CLI faz está disponível como função Python — a CLI é só um wrapper fino sobre os módulos. Os módulos exportados são os mesmos da v0.2.x, sem mudanças que quebrem código existente.

## Licença

MIT

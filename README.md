# finbr

**CLI para dados do mercado financeiro brasileiro.** Ações da B3, fundos imobiliários (FIIs), fundos de investimento, BDRs, títulos públicos (Tesouro Direto), demonstrações da CVM, índices, qualquer série do Banco Central (SGS), DI1, COTAHIST e notícias da B3 — direto do terminal. Sem API key, sem cadastro, com saída JSON/CSV para scripts e agentes de IA (Grok Bot, Muse, Dots, Claude Duet e outros).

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
- **Saída estruturada:** `--json` (ou `-f json`) em todo subcomando; sem TTY a saída já sai em CSV.
- **Autoexplicativo:** `finbr --help` e `finbr <comando> --help` listam tudo.
- **Datas relativas:** `--since -1y`, `ontem`, `-5d`.

| Pergunta | Comando |
|---|---|
| Qual o CDI hoje? | `finbr macro cdi` |
| Quanto valem R$ 1000 de jan/2020 corrigidos pelo IPCA? | `finbr macro corrigir 1000 --de 2020-01 -f json` |
| IPCA acumulado em 12 meses | `finbr macro acumulado ipca -f json` |
| Ações com P/L < 10 e dividend yield > 6% | `finbr screener -w "p_l > 0 and p_l < 10 and dy > 6" --sort dy --desc -f json` |
| DRE anual da PETR4 (CVM) | `finbr acao PETR4 resultados -f json` |
| Resumo de várias ações de uma vez | `finbr acao CPFE3,BBDC4,VALE3 -f json` |
| Número de ações da SIMH3 por trimestre (CVM) | `finbr acao SIMH3 capital -f json` |
| Fatos relevantes da SIMH3 nos últimos 6 meses (CVM) | `finbr acao SIMH3 documentos --tipo "fato relevante" --since -6m -f json` |
| Fechamento de PETR4, VALE3 e ITUB4 no último ano | `finbr acao PETR4,VALE3,ITUB4 precos --since -1y -f csv` |
| Quanto o HGLG11 pagou de rendimento por mês? | `finbr fii HGLG11 proventos -f json` |
| O que diz o último relatório gerencial do HGLG11? | `finbr fii HGLG11 relatorio` |
| Quais CRIs o KNCR11 tem na carteira? (CVM) | `finbr fii KNCR11 ativos -f json` |
| Vacância e área dos imóveis do HGLG11 (CVM) | `finbr fii HGLG11 imoveis -f json` |
| Qual o patrimônio e o retorno do Dynamo Cougar? (CVM) | `finbr fundo 73232530000139 -f json` |
| O que o Dynamo Cougar tem na carteira? (CVM) | `finbr fundo 73232530000139 carteira --abrir -f json` |
| O BDR da SAP tem liquidez? (B3) | `finbr bdr SAPP34 -f json` |
| Quanto paga o Tesouro IPCA+ 2035? | `finbr tesouro titulos --titulo ipca --vencimento 2035 -f json` |
| Como a taxa do Tesouro Prefixado 2032 variou no último ano? | `finbr tesouro historico prefixado 2032 --since -1y -f csv` |
| Notícias da PETR4 na última semana | `finbr b3 noticias --since -7d --ticker PETR4 -f json` |
| Quantos dias úteis até o vencimento do DI1F27? | `finbr di1 DI1F27 dias` |

Para usar, mande o link deste repositório para o seu agente e peça para ele usar o `finbr`.

## Visão geral dos comandos

```
finbr acao <ticker> [verbo]   — info, dividendos, resultados, balanco, fluxo, capital, documentos, precos, ...
finbr fii <ticker> [verbo]    — info, indicadores, balanco, resultados, ativos, imoveis, inquilinos, proventos, documentos, relatorio, precos
finbr fundo <cnpj> [verbo]    — info, rentabilidade, cotas, carteira
finbr fundo buscar <nome>     — acha o CNPJ de um fundo de investimento
finbr bdr <ticker> [verbo]    — info (cadastro e liquidez), precos
finbr indice <nome> [verbo]   — precos, composicao
finbr macro <verbo>           — cdi, selic, ipca, acumulado, corrigir, serie, buscar, info
finbr tesouro <verbo>         — titulos, historico, negociacoes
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
- `--json` — o mesmo que `-f json`.
- `-o, --output FILE` — salva em arquivo (formato inferido da extensão).

Comandos que devolvem um valor só, como `macro cdi`, `dus proximo` e `di1 DI1F27 dias`, imprimem o valor puro. Com `-f json`, ele vem com nome: `{"cdi": 0.1365}`.

As tabelas de `finbr tesouro` escondem colunas quando o terminal é estreito e listam embaixo quais ficaram de fora. CSV, JSON e Parquet não mudam com a largura.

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

Downloads de COTAHIST, séries do SGS, arquivos da CVM, documentos de FIIs, dados de fundos de investimento, cadastro de BDRs e dados de títulos públicos ficam em cache em disco, então repetir um comando é instantâneo.

```bash
finbr cache info                         # onde está e quanto ocupa
finbr cache limpar                       # apaga tudo
FINBR_NO_CACHE=1 finbr macro cdi         # ignora o cache nesta chamada
```

- Diretório: `~/.cache/finbr` (ou `$XDG_CACHE_HOME/finbr`; `FINBR_CACHE_DIR` sobrescreve).
- Validade: SGS 1h; COTAHIST de pregões e anos encerrados não expira (o que foi baixado antes do fechamento é baixado de novo); ano corrente 6h, dia corrente 1h; CVM 1 dia (ano corrente e anterior) ou 30 dias (anos mais antigos); cadastro de companhias, FIIs e BDRs na B3 1 dia; documentos de FIIs já baixados não expiram; fundos de investimento 6h (mês corrente e anterior), 1 dia (cadastro e carteiras do último ano), 7 dias (cotas do último ano) ou 90 dias (meses mais antigos); títulos públicos 3h, e meses encerrados de `negociacoes` não expiram.
- Vale também para o uso como biblioteca (`sgs.get`, `cotahist.get`, `cotahist.get_ano`).

## Exemplos

### Ações

```bash
finbr acao PETR4                         # resumo: cotação, setor, múltiplos, balanço resumido (Fundamentus)
finbr acao PETR4,VALE3,ITUB4 -f json     # resumo de várias ações: uma lista, um item por ticker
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

Todos os verbos de `acao` aceitam vários tickers, separados por vírgula e sem espaço. `precos` traz um ticker por coluna; os demais empilham as linhas, com a coluna `ticker` na frente (em `info`, `papel`).

Se algum ticker falhar, a saída traz os que deram certo, o stderr diz quais faltaram e por quê, e o código de saída é `1` (`2` se nenhum ticker for válido). Se a fonte atingir o limite de requisições, a busca para e lista os que faltam, para repetir em lotes menores:

```
erro: 37 de 50 tickers obtidos; a saída está incompleta
busca interrompida em WEGE3: limite de requisições do Fundamentus: ...
faltam (13): WEGE3,ABEV3,...
espere cerca de 1 minuto e repita o comando só com os que faltam, em lotes menores
```

`info`, `dividendos`, `trimestrais` e `apresentacoes` fazem uma requisição por ticker. Para comparar múltiplos de muitas ações, `finbr screener` traz todas em uma requisição só.

`resultados`, `balanco` e `fluxo` vêm dos dados abertos da CVM (DFP anual e ITR trimestral), exatamente como a empresa entregou: valores em reais, formato longo (`ticker, data, conta, descricao, valor`), com o plano de contas padronizado da CVM (`3.01` receita, `3.11` lucro, `1` ativo total, `6.01` caixa operacional...). Consolidado por padrão, com fallback para o individual. No trimestral, os valores de DRE e fluxo são do próprio trimestre (o 4º é o ano menos os 9 meses). O primeiro uso baixa os arquivos da CVM (~13 MB por ano no anual, ~30 MB no trimestral); depois fica em cache.

A empresa é encontrada pelo ticker no cadastro da CVM (FCA). Algumas não informam o ticker ali (BPAC11, CSNA3, CMIN3...); nesses casos o `finbr` usa a lista de companhias da B3.

`capital` mostra as ações do capital integralizado (ON, PN e total) e as em tesouraria a cada trimestre, também da CVM. Cerca de um quarto das empresas informa em milhares sem indicar isso no arquivo; o `finbr` detecta a escala comparando com o formulário de referência (FRE) e devolve sempre em unidades (nesses casos, com precisão de mil ações). Algumas empresas informam o total já sem as ações em tesouraria. O primeiro uso baixa ~50 MB por ano pedido.

`documentos` lista o que a empresa entregou à CVM (fatos relevantes, releases, comunicados, atas...), do mais recente para o mais antigo, com o link direto do PDF. `--tipo` aceita o nome da categoria ou do tipo, ou um trecho dele, sem diferenciar acentos e maiúsculas; `--since` e `--until` filtram pela data de entrega. A CVM atualiza essa lista uma vez por semana, então os documentos dos últimos dias podem faltar. Histórico desde 2003 (~2 MB por ano).

### Fundos imobiliários

```bash
finbr fii HGLG11                         # cadastro, patrimônio, valor da cota, cotistas
finbr fii HGLG11 indicadores             # histórico mensal: patrimônio, cotistas, retornos
finbr fii HGLG11 balanco                 # ativos e passivos do último mês
finbr fii HGLG11 resultados              # resultado por trimestre: aluguéis, despesas, distribuição
finbr fii KNCR11 ativos                  # títulos na carteira: CRIs, cotas de FIIs, SPEs
finbr fii HGLG11 imoveis                 # área, vacância, inadimplência, parte na receita
finbr fii HGLG11 inquilinos              # setor dos inquilinos por imóvel
finbr fii HGLG11 proventos               # rendimentos e amortizações por cota
finbr fii HGLG11 documentos --since -3m  # tudo que o fundo entregou, com id e link
finbr fii HGLG11 documentos --tipo "fato relevante"
finbr fii HGLG11 relatorio               # texto do último relatório gerencial
finbr fii HGLG11 relatorio --id 1407904  # texto de qualquer documento da lista
finbr fii HGLG11 relatorio -o hglg11.md  # salva o texto
finbr fii HGLG11,KNCR11 precos --since -1y
```

`indicadores` e `balanco` vêm do informe mensal da CVM; `resultados`, `ativos`, `imoveis` e `inquilinos`, do informe trimestral. São os números que o administrador entregou, em reais, com percentuais em fração (`0.0071` = 0,71%). `balanco`, `ativos`, `imoveis` e `inquilinos` mostram só a última data; com `--ano-inicio` e `--ano-fim` trazem o histórico. `dy_patrimonial` é sobre o valor patrimonial da cota, não sobre o preço em bolsa. A CVM não divulga o nome dos inquilinos, só o setor, e imóveis que estão dentro de SPEs podem aparecer apenas em `ativos`.

Em `resultados`, `contabil` segue a competência e `financeiro` o caixa, que é a base da distribuição. As linhas a partir de "Resultado líquido acumulado no trimestre/semestre" acumulam o semestre no 2º e no 4º trimestre; as demais são só do trimestre.

`relatorio` baixa o documento do FNET (o sistema de documentos de fundos da B3 e da CVM) e devolve o texto, sem precisar abrir o PDF. Sem opções, traz o relatório gerencial mais recente; `--tipo` escolhe outro tipo (`"informe trimestral"`, `"demonstrações financeiras"`, assembleia...) e `--id` um documento específico da lista de `documentos`. Gráficos e imagens não viram texto, e PDFs escaneados saem vazios. Com `-f json`, o texto vem separado por página.

### Fundos de investimento

```bash
finbr fundo buscar dynamo cougar         # fundos com essas palavras no nome, com CNPJ e patrimônio
finbr fundo buscar itau --limite 50       # o padrão são os 20 maiores; 0 traz todos
finbr fundo 73232530000139               # patrimônio, cota, cotistas, gestor e retornos ao lado do CDI
finbr fundo 73232530000139 rentabilidade # mês a mês, últimos 12 meses
finbr fundo 73232530000139 rentabilidade --since 2024-01 --until 2025-12
finbr fundo 73232530000139 cotas         # cota, patrimônio, captação e resgate por dia (30 dias)
finbr fundo 73232530000139 carteira      # carteira mais recente já aberta
finbr fundo 73232530000139 carteira --abrir      # com as posições dos fundos em que ele investe
finbr fundo 73232530000139 carteira --mes 2025-12
```

São os dados abertos da CVM para fundos de ações, multimercado, renda fixa e cambiais. FIDCs e FIPs ainda não entram; fundos imobiliários ficam em `finbr fii`. No lugar do CNPJ vale um nome, entre aspas, desde que só um fundo o tenha; se vários servirem, o comando lista cada um com o CNPJ.

- **Atraso:** a cota sai um ou dois dias úteis depois. A coluna `data` diz de quando é o número.
- **Carteira oculta:** o gestor pode esconder posições por até 180 dias. Sem `--mes`, `carteira` traz o mês mais recente já aberto e avisa até quando o mais novo fica oculto; com `--mes`, as posições escondidas aparecem só somadas por tipo.
- **`--abrir`:** troca as cotas de outros fundos pelas posições deles, na proporção investida. Serve para fundos que aplicam tudo em um master. Passivos aparecem com valor negativo.
- **Retornos:** vêm da variação da cota, em fração (`0.0768` = 7,68%), sem somar amortizações nem rendimentos pagos.
- **Subclasses:** fundos com várias têm uma cota para cada; escolha com `--subclasse`, pelo ID ou por parte do nome.
- **Tamanho:** a CVM publica um arquivo por mês com todos os fundos, de cerca de 10 MB (cotas) ou 20 MB (carteiras). `rentabilidade` baixa 13 deles na primeira vez, uns 130 MB; depois ficam em cache e servem para qualquer fundo. As cotas começam em 2000 e as carteiras em 2005.

### BDRs

```bash
finbr bdr AAPL34                         # nome, tipo, ISIN, banco depositário e liquidez
finbr bdr AAPL34 -f json
finbr bdr AAPL34,MSFT34 precos --since -1y
```

O cadastro vem da lista de BDRs da B3 e a liquidez, dos arquivos diários do COTAHIST nos últimos 21 pregões. `volume_medio` (em reais) e `negocios_medio` são por pregão e contam também os dias sem negócio; `pregoes_com_negocio` mostra em quantos deles o BDR negociou. O primeiro uso do dia baixa os pregões que faltam (~400 KB cada).

`spread_fechamento_mediano` e `spread_fechamento_maximo` comparam as melhores ofertas de compra e venda **no fechamento** de cada pregão, em fração do preço (`0.004` = 0,4%). Não são a média do dia: durante o pregão, com a bolsa de origem aberta, o spread pode ser bem diferente.

A paridade com a ação no exterior não está incluída, porque a B3 não publica a proporção de cada BDR em uma fonte aberta confiável.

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
finbr macro cdi -f json                  # {"cdi": 0.1365}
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

### Títulos públicos

```bash
finbr tesouro titulos                    # taxas e preços de todos os títulos do Tesouro Direto
finbr tesouro titulos --titulo ipca --vencimento 2035
finbr tesouro titulos --titulo NTN-F     # também aceita a sigla
finbr tesouro historico "ipca+" 2035 --since -1y       # taxa e preço por dia
finbr tesouro historico prefixado 2008-07              # títulos vencidos, desde dez/2004
finbr tesouro negociacoes                # mercado secundário, último dia publicado
finbr tesouro negociacoes --titulo LTN --since -1m -f csv
finbr tesouro negociacoes --titulo "NTN-B Principal" --completo
```

`titulos` e `historico` vêm do Tesouro Transparente: são os preços da manhã, publicados no dia útil seguinte, e não a cotação do momento. `taxa_compra` e `pu_compra` são de quem investe; `taxa_venda` e `pu_venda`, de quem resgata antes do vencimento; `pu_base` é o preço de venda para liquidação no mesmo dia. As taxas são ao ano, em fração (`0.0737` = 7,37%): nominais no Prefixado, acima da inflação no IPCA+ e acima da Selic no Tesouro Selic. O primeiro uso baixa ~15 MB.

`vencimento` é a data do último pagamento. No Renda+ e no Educa+ ela não é o ano do nome: o Renda+ 2030 vence em 2049 e o Educa+ 2026, em 2030. A coluna `nome` traz o nome de venda.

`negociacoes` vem do Banco Central e cobre os negócios registrados no Selic desde 2003, com volume em reais. NTN-B e NTN-F também são negociadas em pedaços, e `parte` separa o título `inteiro`, só o `principal` e cada `cupom`. O Banco Central só informa taxa para LTN e LFT; nas demais, use o PU. `--completo` acrescenta ISIN, mínimos, máximos e corretagem.

Não estão incluídas as taxas indicativas, a curva de juros (ETTJ) e os índices IMA: são da ANBIMA, cujos termos não permitem acesso automatizado.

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
finbr b3 cotahist ano 2024 --ticker PETR4,AAPL34 -o 2024.csv   # só estes códigos
finbr b3 noticias                        # plantão de hoje
finbr b3 noticias --since -7d --ticker PETR4
```

Preços e volume do COTAHIST vêm em reais. `--ticker` aceita ações, FIIs e BDRs e compara o código exato: o fracionário (`PETR4F`) é outro código.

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
from finbr import bdr, cvm, fii, fundamentus, fundo, tesouro

sgs.get(12, data_inicio='2024-01-01')
finbr.correcao.acumulado('ipca')         # IPCA 12 meses
finbr.correcao.corrigir(1000, 'ipca', '2020-01-01')
indices.preco_historico('IBOV', ano_inicio=2020)
fundamentus.detalhes('PETR4')
cvm.demonstracao('PETR4', 'resultados', periodo='trimestral')
cvm.capital('SIMH3')                     # número de ações por trimestre
cvm.documentos('BBSE3', tipo='release')  # documentos com link do PDF
fii.indicadores('HGLG11')                # histórico mensal do FII
fii.ativos('KNCR11')                     # carteira do último trimestre
fii.relatorio('HGLG11')['paginas']       # texto do último relatório gerencial
fundo.buscar('dynamo cougar')            # CNPJ e patrimônio dos fundos com esse nome
fundo.info('73232530000139')             # patrimônio, cota, cotistas e retornos
fundo.rentabilidade('73232530000139')    # mês a mês, ao lado do CDI
fundo.carteira('73232530000139', abrir=True)
bdr.info('AAPL34')                      # cadastro e liquidez do BDR
bdr.liquidez('AAPL34', pregoes=63)       # liquidez em outro período
tesouro.titulos('ipca', 2035)            # taxas e preços do Tesouro Direto
tesouro.historico('ipca+', 2035)         # série diária de um título
tesouro.negociacoes('LTN')               # mercado secundário (Banco Central)
di1.taxa('DI1F26', preco_unitario=95000)
dias_uteis.proximo()
```

## Fontes de dados

O `finbr` não hospeda dados: cada comando busca na fonte pública e devolve o resultado. Os dados pertencem às suas fontes — B3, Banco Central do Brasil (SGS, dados abertos e negociações do Demab), Tesouro Nacional (Tesouro Transparente), CVM (dados abertos), FNET (documentos de fundos), Fundamentus e Yahoo Finance — e o projeto não tem vínculo com nenhuma delas. Use com moderação e respeite os termos de uso de cada fonte. Os dados de títulos públicos são distribuídos pelo Tesouro Nacional e pelo Banco Central sob a [ODbL](https://opendatacommons.org/licenses/odbl/). As requisições se identificam como `finbr/<versão>` no User-Agent. Nada aqui é recomendação de investimento.

## Licença

MIT

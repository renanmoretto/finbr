"""Helpers de output: format/print/save.

Princípios:
- Quando stdout é TTY e formato é 'auto', imprime tabela bonita (rich).
- Quando stdout não é TTY (pipe/redirect) e formato é 'auto', emite CSV (ou JSON para
  estruturas escalares) para ficar amigável a pipes.
- Se `--output/-o file` for passado, salva no arquivo (formato inferido da extensão).
"""

from __future__ import annotations

import json
import logging
import sys
from enum import Enum
from pathlib import Path
from typing import Any

import pandas as pd
from rich.cells import cell_len
from rich.console import Console
from rich.table import Table
from rich.text import Text

logger = logging.getLogger(__name__)

console = Console()
err_console = Console(stderr=True)


class Format(str, Enum):
    auto = 'auto'
    table = 'table'
    json = 'json'
    csv = 'csv'
    parquet = 'parquet'


def _resolve_format(fmt: Format, output: Path | None) -> Format:
    """Resolve 'auto' baseado em TTY/extensão de arquivo."""
    if output is not None:
        ext = output.suffix.lower().lstrip('.')
        if ext in {'csv', 'tsv'}:
            return Format.csv
        if ext == 'json':
            return Format.json
        if ext in {'parquet', 'pq'}:
            return Format.parquet
        # outras extensões -> csv por padrão
        return Format.csv

    if fmt != Format.auto:
        return fmt

    return Format.table if sys.stdout.isatty() else Format.csv


def _to_dataframe(data: Any) -> pd.DataFrame:
    """Normaliza payloads variados para DataFrame quando possível."""
    if isinstance(data, pd.DataFrame):
        return data
    if isinstance(data, pd.Series):
        return data.to_frame()
    if isinstance(data, list):
        if len(data) == 0:
            return pd.DataFrame()
        if all(isinstance(x, dict) for x in data):
            return pd.DataFrame(data)
        return pd.DataFrame({'valor': data})
    if isinstance(data, dict):
        # dict simples key->value vira duas colunas
        if data and not any(isinstance(v, (dict, list)) for v in data.values()):
            return pd.DataFrame(
                {'campo': list(data.keys()), 'valor': list(data.values())}
            )
        return pd.DataFrame([data])
    return pd.DataFrame({'valor': [data]})


def _largura(cabecalho: str, celulas: list[str | Text]) -> int:
    linhas = [*cabecalho.split('\n'), *(str(c) for c in celulas)]
    return max(cell_len(linha) for linha in linhas)


def _render_ajustada(df: pd.DataFrame, opcionais: list[str], title: str | None) -> None:
    """Em terminal estreito, quebra os cabeçalhos e esconde `opcionais`, na ordem, até caber."""
    celulas = {str(c): [_fmt_cell(v) for v in df[c].tolist()] for c in df.columns}
    cabecalhos = {c: c for c in celulas}

    def cabe() -> bool:
        larguras = [_largura(cabecalhos[c], celulas[c]) for c in celulas]
        return sum(larguras) + 3 * len(larguras) + 1 <= console.width

    if not cabe():
        cabecalhos = {c: c.replace('_', '_\n') for c in celulas}
    ocultas = []
    for col in opcionais:
        if cabe():
            break
        if col in celulas:
            del celulas[col]
            ocultas.append(col)

    legenda = None
    if ocultas:
        logger.debug('tabela: %d colunas de largura, ocultas %s', console.width, ocultas)
        legenda = f'Colunas ocultas: {", ".join(ocultas)}. Use -f csv ou -f json para ver todas.'

    table = Table(title=title, caption=legenda, header_style='bold cyan', show_lines=False)
    for col, valores in celulas.items():
        tem_texto = any(ch.isalpha() for v in valores for ch in str(v))
        table.add_column(cabecalhos[col], no_wrap=not tem_texto)
    for linha in zip(*celulas.values()):
        table.add_row(*linha)
    console.print(table)


def _render_table(
    df: pd.DataFrame, title: str | None = None, opcionais: list[str] | None = None
) -> None:
    if df.empty:
        console.print('[dim]sem resultados[/dim]')
        return

    vazias = (df.isna() | (df == '')).all().to_numpy()
    df = df.loc[:, ~vazias]

    if opcionais is not None:
        _render_ajustada(df, opcionais, title)
        return

    table = Table(title=title, header_style='bold cyan', show_lines=False)

    # se o index não é o default RangeIndex, mostre-o
    show_index = not (
        isinstance(df.index, pd.RangeIndex)
        and df.index.start == 0
        and df.index.step == 1
    )

    if show_index:
        idx_name = df.index.name or ''
        table.add_column(str(idx_name), style='dim')

    for col in df.columns:
        table.add_column(str(col))

    for idx, row in df.iterrows():
        cells = []
        if show_index:
            cells.append(_fmt_cell(idx))
        for v in row.tolist():
            cells.append(_fmt_cell(v))
        table.add_row(*cells)

    console.print(table)


def _fmt_cell(v: Any) -> str | Text:
    if v is None:
        return ''
    if isinstance(v, str) and v.startswith(('http://', 'https://')):
        return Text(v, style=f'link {v}')
    if isinstance(v, float):
        if pd.isna(v):
            return ''
        # heurística simples de formatação
        if abs(v) >= 1e9:
            return f'{v:,.0f}'
        if abs(v) >= 1:
            return f'{v:,.4f}'.rstrip('0').rstrip('.')
        return f'{v:.6f}'.rstrip('0').rstrip('.')
    return str(v)


def _registros(df: pd.DataFrame) -> list[dict]:
    return df.astype(object).where(df.notna(), None).to_dict(orient='records')


def _default_json(obj: Any) -> Any:
    import datetime as _dt

    if isinstance(obj, (_dt.date, _dt.datetime)):
        return obj.isoformat()
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    if hasattr(obj, 'item'):  # numpy scalars
        return obj.item()
    raise TypeError(f'não serializável: {type(obj)}')


def emit(
    data: Any,
    fmt: Format = Format.auto,
    output: Path | None = None,
    title: str | None = None,
    opcionais: list[str] | None = None,
) -> None:
    """Ponto único de saída — chama isto no fim de cada comando.

    `opcionais` são as colunas que a tabela pode esconder se o terminal for estreito.
    """
    resolved = _resolve_format(fmt, output)

    # JSON: serializa diretamente (preserva estrutura aninhada)
    if resolved == Format.json:
        if isinstance(data, pd.DataFrame):
            sem_indice = isinstance(data.index, pd.RangeIndex)
            payload = _registros(data.reset_index(drop=sem_indice))
        elif isinstance(data, pd.Series):
            payload = _registros(data.reset_index())
        else:
            payload = data
        text = json.dumps(payload, ensure_ascii=False, indent=2, default=_default_json)
        if output is not None:
            output.write_text(text, encoding='utf-8')
        else:
            print(text)
        return

    df = _to_dataframe(data)

    if resolved == Format.csv:
        if output is not None:
            df.to_csv(output, index=isinstance(df.index, pd.DatetimeIndex))
        else:
            print(df.to_csv(index=isinstance(df.index, pd.DatetimeIndex)), end='')
        return

    if resolved == Format.parquet:
        if output is None:
            err_console.print('[red]parquet precisa de --output[/red]')
            raise SystemExit(2)
        # polars escreve parquet sem precisar de pyarrow
        import polars as pl

        # preservar o index se for DatetimeIndex
        if isinstance(df.index, pd.DatetimeIndex):
            df_to_write = df.reset_index()
        else:
            df_to_write = df
        pl.from_pandas(df_to_write).write_parquet(output)
        return

    # table
    _render_table(df, title=title, opcionais=opcionais)


def emit_valor(
    nome: str,
    valor: Any,
    fmt: Format = Format.auto,
    output: Path | None = None,
    texto: str | None = None,
) -> None:
    """Saída dos comandos de um valor só: puro por padrão, com `nome` nos demais formatos."""
    if fmt == Format.auto and output is None:
        print(valor if texto is None else texto)
        return
    if _resolve_format(fmt, output) == Format.json:
        emit({nome: valor}, fmt=fmt, output=output)
        return
    emit([{nome: valor}], fmt=fmt, output=output)

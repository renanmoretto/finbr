"""Busca de vários tickers em sequência, com relato do que ficou de fora."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

import requests
import typer

from .._http import LimiteDeRequisicoes

logger = logging.getLogger(__name__)


@dataclass
class Coleta:
    """`erros` são tickers recusados; `faltam`, os que não foram buscados porque a fonte falhou."""

    dados: dict[str, Any] = field(default_factory=dict)
    erros: dict[str, str] = field(default_factory=dict)
    faltam: list[str] = field(default_factory=list)
    falha: requests.RequestException | None = None

    @property
    def total(self) -> int:
        return len(self.dados) + len(self.erros) + len(self.faltam)

    def encerrar(self) -> None:
        """Relata em stderr o que falhou e sai com código 1 (ou 2 se nenhum ticker é válido)."""
        if not self.erros and self.falha is None:
            return
        if self.total == 1 and self.erros:
            raise typer.BadParameter(next(iter(self.erros.values())))

        obtidos = len(self.dados)
        linhas = [f'erro: {obtidos} de {self.total} tickers obtidos']
        if obtidos:
            linhas[0] += '; a saída está incompleta'
        if self.erros:
            linhas.append(f'falharam ({len(self.erros)}): {",".join(self.erros)}')
            linhas += [f'  {motivo}' for motivo in dict.fromkeys(self.erros.values())]
        if self.falha is not None:
            linhas.append(f'busca interrompida em {self.faltam[0]}: {self.falha}')
            linhas.append(f'faltam ({len(self.faltam)}): {",".join(self.faltam)}')
            if isinstance(self.falha, LimiteDeRequisicoes):
                dica = 'espere cerca de 1 minuto e repita o comando'
                if self.total > 1:
                    dica += ' só com os que faltam, em lotes menores'
                linhas.append(dica)
        typer.echo('\n'.join(linhas), err=True)
        raise typer.Exit(1 if obtidos or self.falha is not None else 2)


def coletar(tickers: list[str], busca: Callable[[str], Any]) -> Coleta:
    """Um ticker recusado não derruba os demais; falha da fonte interrompe a busca."""
    coleta = Coleta()
    for i, ticker in enumerate(tickers):
        logger.info('buscando %s (%d de %d)', ticker, i + 1, len(tickers))
        try:
            coleta.dados[ticker] = busca(ticker)
        except requests.RequestException as e:
            logger.info('busca interrompida em %s', ticker, exc_info=True)
            coleta.falha = e
            coleta.faltam = tickers[i:]
            break
        except ValueError as e:
            logger.info('%s recusado: %s', ticker, e)
            coleta.erros[ticker] = str(e)
        except Exception as e:
            if len(tickers) == 1:
                raise
            logger.info('falha inesperada em %s', ticker, exc_info=True)
            coleta.erros[ticker] = f'{ticker}: {type(e).__name__}: {e}'
    logger.info(
        'coleta: %d obtidos, %d com erro, %d não buscados',
        len(coleta.dados),
        len(coleta.erros),
        len(coleta.faltam),
    )
    return coleta

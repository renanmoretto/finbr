"""Grupo Typer com verbo padrão: `finbr acao PETR4 -f json` equivale a `finbr acao PETR4 info -f json`."""

from __future__ import annotations

import logging

import click
from typer.core import TyperGroup

logger = logging.getLogger(__name__)


def grupo_com_verbo_padrao(verbo: str) -> type[TyperGroup]:
    class Grupo(TyperGroup):
        def resolve_command(self, ctx: click.Context, args: list[str]):
            if args[0].startswith('-'):
                logger.debug('%s: %s sem verbo, usando %r', ctx.info_name, args[0], verbo)
                args = [verbo, *args]
            return super().resolve_command(ctx, args)

    return Grupo

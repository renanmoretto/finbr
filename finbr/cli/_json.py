"""Atalho global: `--json`, em qualquer posição, equivale a `-f json` no fim do comando."""

from __future__ import annotations

import logging

import typer
from typer.core import TyperGroup

logger = logging.getLogger(__name__)


def expande_json(args: list[str]) -> list[str]:
    fim = args.index('--') if '--' in args else len(args)
    opcoes = [a for a in args[:fim] if a != '--json']
    if not opcoes or len(opcoes) == fim:
        return args
    logger.debug('cli: --json virou -f json')
    return [*opcoes, '-f', 'json', *args[fim:]]


class GrupoRaiz(TyperGroup):
    def parse_args(self, ctx: typer.Context, args: list[str]) -> list[str]:
        return super().parse_args(ctx, expande_json(args))

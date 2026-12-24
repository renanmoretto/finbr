from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import requests
import typer


@contextmanager
def erro_de_uso() -> Iterator[None]:
    """ValueError da biblioteca vira erro de uso (exit 2); falha de rede passa direto."""
    try:
        yield
    except requests.RequestException:
        raise
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e

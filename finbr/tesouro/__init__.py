"""Títulos públicos federais, a partir de dados abertos do Tesouro Nacional.

- `titulos`: taxas e preços mais recentes do Tesouro Direto.
- `historico`: taxas e preços diários de um título do Tesouro Direto.
"""

from ._direto import historico, titulos

__all__ = ['historico', 'titulos']

from importlib.metadata import PackageNotFoundError, version

import requests

try:
    _VERSAO = version('finbr')
except PackageNotFoundError:
    _VERSAO = 'dev'

USER_AGENT = f'finbr/{_VERSAO} (+https://github.com/renanmoretto/finbr)'


class LimiteDeRequisicoes(requests.RequestException):
    """A fonte parou de responder por excesso de requisições; vale esperar e pedir menos por vez."""

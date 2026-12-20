from importlib.metadata import PackageNotFoundError, version

try:
    _VERSAO = version('finbr')
except PackageNotFoundError:
    _VERSAO = 'dev'

USER_AGENT = f'finbr/{_VERSAO} (+https://github.com/renanmoretto/finbr)'

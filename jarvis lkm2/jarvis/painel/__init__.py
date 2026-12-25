"""Painel web local de configuração."""

from pkgutil import extend_path

__path__ = extend_path(__path__, __name__)      # as rotas e os trechos pagos da página moram em pago/jarvis

from jarvis.painel.servidor import iniciar, url  # noqa: E402

__all__ = ["iniciar", "url"]

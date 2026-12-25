"""Reconhecimento local do rosto."""

from pkgutil import extend_path

__path__ = extend_path(__path__, __name__)      # os módulos pagos deste pacote moram em pago/jarvis

from jarvis.identidade.rosto import cadastrado, cadastrar, liberado

__all__ = ["cadastrado", "cadastrar", "liberado"]

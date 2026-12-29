"""A chave de ativação da versão completa.

A chave é um texto assinado: diz de quem é e até quando vale. O aplicativo só tem a metade pública do par,
que confere a assinatura e não serve para fazer chaves; por isso a de quem comprou não precisa de servidor nem de internet.
Quem faz as chaves é vender/gerar_chave.py, com a metade secreta, que nunca entra no projeto.

Formato: JARVIS1.<dados>.<assinatura>, os dois em base64 de URL. Os dados são um JSON curto:
n = nome, d = dia em que foi feita, v = último dia de validade (sem ele, não vence), i = número da chave.
A chave de teste começa com JARVIS2 e é a única que depende do site: jarvis/licenca_teste.py.
"""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from datetime import date

from jarvis import licenca_teste
from jarvis.arquivo import Ilegivel, gravar_json, ler_json
from jarvis.configuracao import DADOS
from jarvis.nucleo.assinatura import confere

ARQUIVO = DADOS / "licenca.json"
CHAVE_PUBLICA = "DdWPA6OEYQJwOqNct3RJbLYN12TSIZWyxmeXfGm-hvY"
AVISAR_DIAS = 7
# A assinatura só vale para o que foi assinado: a de uma chave comum não serve numa de teste, nem noutro texto.
_CONTEXTOS = {"JARVIS1": b"jarvis-licenca-1\n", "JARVIS2": b"jarvis-teste-1\n"}


class Invalida(ValueError):
    """A chave não serve. O texto do erro é para mostrar à pessoa."""


@dataclass(frozen=True)
class Licenca:
    nome: str
    emitida: date | None = None
    validade: date | None = None
    numero: str = ""
    teste: bool = False

    def dias(self, hoje: date | None = None) -> int | None:
        """Quantos dias ainda vale, contando com hoje. None se não vence; negativo ou zero se já venceu."""
        return None if self.validade is None else (self.validade - (hoje or date.today())).days + 1

    def vencida(self) -> bool:
        dias = self.dias()
        return dias is not None and dias <= 0


# ---------------------------------------------------------------- ler e fazer o texto da chave
def montar(licenca: Licenca) -> bytes:
    """Os dados da licença como vão assinados dentro da chave."""
    campos = {"n": licenca.nome, "d": licenca.emitida and licenca.emitida.isoformat(),
              "v": licenca.validade and licenca.validade.isoformat(), "i": licenca.numero}
    return json.dumps({k: v for k, v in campos.items() if v}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def assinar(licenca: Licenca, segredo) -> str:
    """O texto da chave. `segredo` é a Ed25519PrivateKey de quem vende."""
    dados, prefixo = montar(licenca), "JARVIS2" if licenca.teste else "JARVIS1"
    return ".".join((prefixo, _para_texto(dados), _para_texto(segredo.sign(_CONTEXTOS[prefixo] + dados))))


def ler(chave: str) -> Licenca:
    """A licença que a chave traz, mesmo vencida. Levanta Invalida se não foi feita por quem vende o Jarvis."""
    partes = "".join(str(chave or "").split()).split(".")      # colada do WhatsApp ou do e-mail, pode vir quebrada
    if len(partes) != 3 or partes[0] not in _CONTEXTOS:
        raise Invalida("Isso não parece uma chave do Jarvis. Copie a chave inteira, do começo ao fim.")
    try:
        dados, assinatura = _do_texto(partes[1]), _do_texto(partes[2])
    except (ValueError, binascii.Error):
        raise Invalida("A chave veio cortada ou com um caractere trocado. Copie de novo, inteira.") from None
    if not _confere(dados, assinatura, _CONTEXTOS[partes[0]]):
        raise Invalida("Essa chave não é válida. Confira se copiou inteira.")
    campos = json.loads(dados)
    return Licenca(str(campos.get("n") or ""), _dia(campos.get("d")), _dia(campos.get("v")), str(campos.get("i") or ""),
                   partes[0] == "JARVIS2")


def _confere(dados: bytes, assinatura: bytes, contexto: bytes) -> bool:
    return confere(_do_texto(CHAVE_PUBLICA), contexto + dados, assinatura)


def _para_texto(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).decode("ascii").rstrip("=")


def _do_texto(texto: str) -> bytes:
    return base64.b64decode(texto + "=" * (-len(texto) % 4), altchars=b"-_", validate=True)


def _dia(texto) -> date | None:
    return date.fromisoformat(texto) if texto else None


# ---------------------------------------------------------------- a que está guardada neste computador
def guardada() -> Licenca | None:
    """A licença deste computador, vencida ou não. None se não há ou se o arquivo não presta."""
    try:
        chave = (ler_json(ARQUIVO) or {}).get("chave")
        return ler(chave) if chave else None
    except Invalida:
        print("[Licença] a chave guardada não é válida.")
    except (Ilegivel, AttributeError, ValueError) as erro:
        print(f"[Licença] não consegui conferir a chave guardada: {type(erro).__name__}")
    return None


def vale() -> bool:
    licenca = guardada()
    if licenca is None or licenca.vencida():
        return False
    return not licenca.teste or licenca_teste.abrir(licenca.numero)


def ativar(chave: str) -> Licenca:
    """Confere e guarda. Levanta Invalida, sem tocar na que já estava guardada, se a nova não serve."""
    licenca = ler(chave)
    if licenca.vencida():
        raise Invalida(f"Essa chave venceu em {licenca.validade:%d/%m/%Y}. Peça uma nova para continuar.")
    chave, passe = "".join(str(chave).split()), {}
    if licenca.teste:
        try:
            passe = licenca_teste.ativar(chave, licenca.numero)
        except licenca_teste.Recusada as motivo:
            raise Invalida(str(motivo)) from None
        except licenca_teste.Fora:
            raise Invalida("Esta é uma chave de teste e precisa de internet. Confira a conexão e tente de novo.") from None
    gravar_json(ARQUIVO, {"chave": chave, **passe})
    return licenca


def situacao() -> dict:
    """O que os Ajustes mostram, e o que ele diz por voz perto do vencimento."""
    import jarvis
    licenca = guardada()
    dias = licenca.dias() if licenca else None
    quadro = {"completo": jarvis.completo(), "nome": licenca.nome if licenca else "",
              "validade": f"{licenca.validade:%d/%m/%Y}" if licenca and licenca.validade else "",
              "dias": dias, "vencida": bool(licenca and licenca.vencida()), "reiniciar": False}
    if licenca is None:
        return {**quadro, "detalhe": "Você está na versão grátis. Cole a chave que recebeu para liberar a versão completa."}
    if quadro["vencida"]:
        return {**quadro, "detalhe": f"Sua chave venceu em {quadro['validade']}. Nada seu foi apagado: com uma chave "
                                     "nova, tudo volta como estava."}
    if not jarvis.tem_pago():
        return {**quadro, "detalhe": "A chave está certa, mas este é o instalador da versão grátis. Instale a versão "
                                     "completa por cima: a chave e os seus dados continuam aqui."}
    if licenca.teste:
        # A data só aparece perto do fim, junto com o aviso de vencimento.
        if dias is not None and dias > AVISAR_DIAS:
            quadro |= {"validade": "", "dias": None}
        if not licenca_teste.aberta(licenca.numero):
            motivo = licenca_teste.recusa() or ("Não consegui confirmar a sua chave de teste. Confira a internet: eu tento "
                                                "de novo sozinho.")
            return {**quadro, "detalhe": f"{motivo} Nada seu foi apagado."}
        if quadro["completo"]:
            return {**quadro, "detalhe": "Versão completa ativa, com uma chave de teste neste computador"
                                         + (f", até {quadro['validade']}." if quadro["validade"] else ".")}
    if not quadro["completo"]:
        return {**quadro, "reiniciar": True, "detalhe": "Chave aceita. Reinicie o Jarvis para liberar a versão completa."}
    ate = f"até {quadro['validade']}" if quadro["validade"] else "sem data para vencer"
    return {**quadro, "detalhe": f"Versão completa ativa, {ate}."}


COMO_ATIVAR = "a chave entra em Ajustes › Ativação"


def da_completa(recurso: str) -> str:
    """O que ele responde quando pedem algo que só a versão completa faz."""
    return f"{recurso} faz parte da versão completa do Jarvis, e {COMO_ATIVAR}."


def aviso_de_vencimento() -> str:
    """Uma frase quando faltam poucos dias, ou venceu há poucos; vazia no resto do tempo. O bom dia a repete."""
    licenca = guardada()
    dias = licenca.dias() if licenca else None
    if dias is None or not -AVISAR_DIAS < dias <= AVISAR_DIAS:
        return ""
    if dias <= 0:
        return f"A chave do Jarvis venceu em {licenca.validade:%d/%m/%Y}: estou na versão grátis."
    return "A chave do Jarvis vence hoje." if dias == 1 else f"A chave do Jarvis vence em {dias - 1} dia{'s' * (dias > 2)}."

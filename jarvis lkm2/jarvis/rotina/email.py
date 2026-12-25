"""Leitura IMAP. Não envia e não apaga."""

from __future__ import annotations

import email
import imaplib
from email.header import decode_header

from jarvis.ajustes import carregar

_MARCAS = (
    "cobrança", "cobranca", "venc", "fatura", "boleto", "urgente", "ação", "acao",
    "prazo", "pagamento", "segurança", "seguranca", "security", "senha", "password",
    "convite", "invite", "alerta", "verificação", "verificacao", "verify",
)


def consultar(limite: int = 5) -> dict:
    from jarvis.rotina.fontes import contas
    bloco = contas().get("email")
    if bloco:
        itens = [f"{c.get('assunto', 'Sem assunto')} — {c.get('de', '')}" for c in bloco.get("cartas", [])[:limite]]
        return {**bloco, "itens": itens}
    from jarvis.rotina.agenda import _conta_recusada
    if _conta_recusada("gmail"):
        return {"status": "reautorizar", "itens": []}
    cfg = carregar().get("imap") or {}
    host = str(cfg.get("host") or "").strip()
    user = str(cfg.get("user") or "").strip()
    senha = str(cfg.get("password") or "")
    if not host or not user or not senha:
        return {"status": "nao_configurada", "itens": []}
    caixa = None
    try:
        caixa = imaplib.IMAP4_SSL(host, int(cfg.get("port") or 993), timeout=8)
        caixa.login(user, senha)
        tipo, _ = caixa.select("INBOX", readonly=True)
        if tipo != "OK":
            raise RuntimeError("Caixa indisponível")
        _tipo, dados = caixa.search(None, "UNSEEN")
        if _tipo != "OK":
            raise RuntimeError("Consulta indisponível")
        ids = (dados[0] or b"").split()[-20:]
        achados = []
        for num in reversed(ids):
            _t, msg = caixa.fetch(num, "(BODY.PEEK[HEADER.FIELDS (SUBJECT FROM)])")
            bruto = msg[0][1] if msg and isinstance(msg[0], tuple) else b""
            assunto, de = _cabecalho(bruto)
            texto = f"{assunto} — {de}"
            baixo = texto.lower()
            if any(m in baixo for m in _MARCAS):
                achados.append("Ação: " + texto)
            elif len(achados) < limite:
                achados.append(texto)
            if len(achados) >= limite:
                break
        return {"status": "conectada", "itens": achados}
    except Exception:
        return {"status": "indisponivel", "itens": []}
    finally:
        if caixa is not None:
            try:
                caixa.logout()
            except Exception:
                pass


def prioritarios(limite: int = 5) -> list[str]:
    return consultar(limite)["itens"]


def _cabecalho(bruto: bytes) -> tuple[str, str]:
    msg = email.message_from_bytes(bruto or b"")
    return _dec(msg.get("Subject")), _dec(msg.get("From"))


def _dec(valor: str | None) -> str:
    if not valor:
        return ""
    partes = []
    for trecho, cod in decode_header(valor):
        if isinstance(trecho, bytes):
            partes.append(trecho.decode(cod or "utf-8", errors="replace"))
        else:
            partes.append(trecho)
    return " ".join(partes)

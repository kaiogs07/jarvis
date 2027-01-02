"""Uma foto de cada monitor, na hora do pedido, para o modelo ver a tela.

A foto não vai para o disco nem para o registro. Sem imagem nenhuma levanta `SemTela`: com uma
lista vazia o modelo receberia só a pergunta e responderia de imaginação.
"""

from __future__ import annotations

import io
import threading

from jarvis import janela_ativa_mac, janelas_linux, plataforma

LARGURA, ALTURA, QUALIDADE = 1280, 720, 82
MAX_TELAS = 4

_trava = threading.Lock()
_ja_pediu_permissao = False


class SemTela(RuntimeError):
    """Não há foto. O texto é o motivo, em português, pronto para a voz."""


def telas(qual: str = "all") -> list[tuple[bytes, str, str]]:
    """[(jpeg, mime, rótulo)]. qual: "all", "active" (o monitor do mouse) ou o número do monitor."""
    exigir_gravacao_de_tela()
    try:
        import mss
    except Exception as erro:
        raise SemTela("Não consigo ver a tela: falta o componente de captura (mss) neste computador.") from erro
    fotos, falha = [], None
    try:
        # A função mss.mss está de saída da biblioteca; as versões antigas só têm ela.
        with (getattr(mss, "MSS", None) or mss.mss)() as aparelho:
            # O primeiro da lista é a junção de todos; só serve quando não há monitor separado.
            monitores = aparelho.monitors[1:] or aparelho.monitors[:1]
            ativo = _monitor_do_mouse(monitores)
            for i in _escolher(str(qual or "all").strip().lower(), len(monitores), ativo):
                try:
                    fotos.append((_jpeg(aparelho.grab(monitores[i])), "image/jpeg", _rotulo(monitores, i, ativo)))
                except Exception as erro:
                    falha = erro
    except Exception as erro:
        falha = erro
    if not fotos:
        raise SemTela("O sistema não entregou a imagem da tela agora.") from falha
    return fotos


def exigir_gravacao_de_tela() -> None:
    """No Mac, sem a permissão o sistema entrega só o papel de parede, sem erro, e nenhum título de janela.

    No Linux com Wayland não há permissão que resolva: a imagem viria preta, também sem erro."""
    global _ja_pediu_permissao
    if plataforma.LINUX and janelas_linux.no_wayland():
        raise SemTela("Este Linux está usando o Wayland, que não deixa um programa ver a tela. Numa sessão X11 funciona.")
    if not plataforma.MAC or janela_ativa_mac.pode_gravar_tela():
        return
    with _trava:
        # A tela ao vivo passa aqui a cada poucos segundos: o pedido do sistema aparece uma vez só.
        pedir, _ja_pediu_permissao = not _ja_pediu_permissao, True
    if pedir:
        janela_ativa_mac.pedir_gravacao_de_tela()
    raise SemTela("Falta a permissão Gravação de Tela para o Jarvis. Libere em Ajustes do Sistema, Privacidade e "
                  "Segurança, Gravação de Tela, e abra o Jarvis de novo.")


def _escolher(qual: str, total: int, ativo: int | None) -> list[int]:
    if qual == "active" and ativo is not None:
        return [ativo]
    numeros = [str(n) for n in range(1, total + 1)]
    if qual in numeros:
        return [numeros.index(qual)]
    return list(range(min(total, MAX_TELAS)))


def _rotulo(monitores: list[dict], i: int, ativo: int | None) -> str:
    """Este texto vai para o modelo, entre colchetes, antes da imagem."""
    monitor = monitores[i]
    notas = []
    if monitor.get("is_primary", (monitor["left"], monitor["top"]) == (0, 0)):
        notas.append("primary")
    if i == ativo:
        notas.append("mouse cursor is here")
    return f"MONITOR {i + 1} of {len(monitores)}" + (f" ({', '.join(notas)})" if notas else "")


def _jpeg(tiro) -> bytes:
    from PIL import Image
    imagem = Image.frombytes("RGB", tiro.size, tiro.bgra, "raw", "BGRX")
    imagem.thumbnail((LARGURA, ALTURA))
    arquivo = io.BytesIO()
    imagem.save(arquivo, "JPEG", quality=QUALIDADE)
    return arquivo.getvalue()


# ---------------------------------------------------------------- mouse

def _monitor_do_mouse(monitores: list[dict]) -> int | None:
    ponto = _mouse()
    if ponto is None:
        return None
    x, y = ponto
    return next((i for i, m in enumerate(monitores) if m["left"] <= x < m["left"] + m["width"]
                 and m["top"] <= y < m["top"] + m["height"]), None)


def _mouse() -> tuple[float, float] | None:
    """Onde o mouse está, ou None quando o sistema não diz."""
    try:
        if plataforma.WINDOWS:
            import ctypes
            from ctypes import wintypes
            ponto = wintypes.POINT()
            return (ponto.x, ponto.y) if ctypes.windll.user32.GetCursorPos(ctypes.byref(ponto)) else None
        if plataforma.MAC:
            import Quartz
            lugar = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
            return lugar.x, lugar.y
        if janelas_linux.disponivel():
            return janelas_linux.cursor()
    except Exception:
        pass
    return None

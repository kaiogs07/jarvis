"""Câmera no Mac: a lista e a permissão pelo AVFoundation.

No Windows a lista vem do DirectShow (jarvis/camera.py). Aqui vem do
AVCaptureDevice, ordenada pelo uniqueID, que é a ordem em que o OpenCV numera as
câmeras no backend AVFoundation: assim o número e o nome continuam sendo da
mesma câmera.

O OpenCV tenta pedir a permissão sozinho, mas só consegue na thread principal, e
a câmera do Jarvis abre numa thread própria. Por isso OPENCV_AVFOUNDATION_SKIP_AUTH
fica ligado e o pedido sai daqui. O macOS mostra o pedido uma vez por app; negado,
só volta em Ajustes do Sistema › Privacidade e Segurança › Câmera.
"""

from __future__ import annotations

import os
import threading

os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")

_NAO_DECIDIDA, _RESTRITA, _NEGADA, _LIBERADA = 0, 1, 2, 3
NEGADA = ("O macOS não deixou o Jarvis usar a câmera. Ligue Jarvis em Ajustes do Sistema › "
          "Privacidade e Segurança › Câmera e abra o Jarvis de novo.")
RESTRITA = "O uso da câmera está bloqueado neste Mac por um perfil ou pelo Tempo de Uso."
SEM_RESPOSTA = "O macOS está pedindo a permissão da câmera: clique em Permitir e tente de novo."


def listar() -> list[str]:
    """Os nomes das câmeras, na ordem dos números do OpenCV."""
    import AVFoundation as AV
    aparelhos = AV.AVCaptureDevice.devicesWithMediaType_(AV.AVMediaTypeVideo) or []
    return [str(a.localizedName()) for a in sorted(aparelhos, key=lambda a: str(a.uniqueID()))]


def estado() -> int:
    import AVFoundation as AV
    return int(AV.AVCaptureDevice.authorizationStatusForMediaType_(AV.AVMediaTypeVideo))


def garantir(espera: float = 60.0) -> str:
    """"" com a câmera liberada; senão o motivo. Na primeira vez abre o pedido do macOS e espera a resposta."""
    import AVFoundation as AV
    atual = estado()
    if atual == _LIBERADA:
        return ""
    if atual == _NEGADA:
        return NEGADA
    if atual == _RESTRITA:
        return RESTRITA
    resposta: dict = {}
    pronto = threading.Event()

    def respondeu(liberou) -> None:
        resposta["liberou"] = bool(liberou)
        pronto.set()

    AV.AVCaptureDevice.requestAccessForMediaType_completionHandler_(AV.AVMediaTypeVideo, respondeu)
    # Na thread principal esperar travaria a janela (e o próprio pedido): a resposta vale na próxima.
    if threading.current_thread() is threading.main_thread() or not pronto.wait(espera):
        return SEM_RESPOSTA
    return "" if resposta.get("liberou") else NEGADA

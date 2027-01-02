"""As câmeras no Linux, pelo que o próprio sistema publica em /sys. Não abre nenhuma: a luz não acende à toa."""

from __future__ import annotations

from pathlib import Path

_PASTA = Path("/sys/class/video4linux")


def _cameras() -> list[tuple[int, str]]:
    """(número do /dev/video, nome). Cada câmera cria mais de um aparelho: só o primeiro manda imagem."""
    achadas = []
    for pasta in _PASTA.glob("video*"):
        try:
            if int((pasta / "index").read_text()) == 0:
                achadas.append((int(pasta.name.removeprefix("video")), (pasta / "name").read_text(encoding="utf-8").strip()))
        except (OSError, ValueError):
            continue
    return sorted(achadas)


def listar() -> list[str]:
    return [nome for _, nome in _cameras()]


def numero(posicao: int) -> int:
    """O número que o OpenCV usa para a câmera naquela posição da lista."""
    cameras = _cameras()
    return cameras[posicao][0] if 0 <= posicao < len(cameras) else posicao

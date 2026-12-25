"""Cadastro e comparação de rosto na webcam. O modelo fica nesta máquina."""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

from jarvis.ajustes import carregar
from jarvis.configuracao import DADOS

PASTA = DADOS / "rostos"
_AMOSTRAS = PASTA / "referencia.npy"
_trava = threading.Lock()
_ultimo_ok = False
_visto_em = 0.0


def cadastrado() -> bool:
    return _AMOSTRAS.is_file()


def liberado() -> bool:
    cfg = carregar()
    if not cfg.get("face_lock", True):
        return True
    if not cfg.get("privacidade", {}).get("camera", True):
        return True
    if not cadastrado():
        return True
    with _trava:
        return _ultimo_ok


def cadastrar() -> tuple[bool, str]:
    frame = _capturar()
    if frame is None:
        return False, "A câmera não abriu."
    rosto = _recorte(frame)
    if rosto is None:
        return False, "Nenhum rosto na câmera. Olhe para o centro e tente de novo."
    PASTA.mkdir(parents=True, exist_ok=True)
    np.save(_AMOSTRAS, rosto)
    with _trava:
        global _ultimo_ok
        _ultimo_ok = True
    return True, "Rosto cadastrado neste computador."


def confirmar_agora() -> bool:
    """Uma leitura da câmera. Não mexe no microfone."""
    if not cadastrado():
        return True
    frame = _capturar()
    rosto = _recorte(frame) if frame is not None else None
    if rosto is None or not _AMOSTRAS.is_file():
        return False
    ref = np.load(_AMOSTRAS)
    if ref.shape != rosto.shape:
        return False
    diff = float(np.mean(np.abs(ref.astype("float32") - rosto.astype("float32"))))
    return diff < 28.0


def observar() -> None:
    """Atualiza o desbloqueio de tempos em tempos."""
    import time
    global _ultimo_ok, _visto_em
    while True:
        time.sleep(2.5)
        cfg = carregar()
        if not cfg.get("face_lock", True) or not cadastrado():
            continue
        if not cfg.get("privacidade", {}).get("camera", True):
            continue
        frame = _capturar()
        rosto = _recorte(frame) if frame is not None else None
        ok = False
        if rosto is not None and _AMOSTRAS.is_file():
            ref = np.load(_AMOSTRAS)
            if ref.shape == rosto.shape:
                diff = float(np.mean(np.abs(ref.astype("float32") - rosto.astype("float32"))))
                ok = diff < 28.0
        with _trava:
            _ultimo_ok = ok
            _visto_em = time.time()


def _capturar():
    try:
        import cv2
        from jarvis import camera
        # Com a câmera já aberta para a voz, o aparelho não aceita uma segunda abertura: usa o quadro dela.
        if camera.ao_vivo.ativa():
            return camera.ao_vivo.quadro_bgr()
        if camera._sem_permissao():
            return None
        indice = max(0, camera.escolher()[0])
        cap = cv2.VideoCapture(indice, camera._backend(cv2))
        if not cap.isOpened():
            cap = cv2.VideoCapture(indice)
        ok, frame = cap.read()
        cap.release()
        if not ok:
            return None
        return frame
    except Exception:
        return None


def _recorte(frame):
    try:
        import cv2
        cinza = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        caminho = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        det = cv2.CascadeClassifier(caminho)
        faces = det.detectMultiScale(cinza, 1.2, 5, minSize=(80, 80))
        if len(faces) == 0:
            return None
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        rec = cinza[y:y + h, x:x + w]
        rec = cv2.resize(rec, (64, 64))
        return rec
    except Exception:
        return None

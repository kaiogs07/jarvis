"""Utilitários da leitura de notícias usados pelo HUD Vidro orbital (jarvis/interface/hud.py).

Os diálogos Qt antigos (PerfilDialog, LeituraNoticias) foram removidos com o HUD antigo.
"""
from __future__ import annotations

from datetime import datetime
from email.utils import parsedate_to_datetime

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImageReader, QPixmap


def data_legivel(valor: str) -> str:
    if not valor:
        return ""
    try:
        try:
            dt = datetime.fromisoformat(valor.replace("Z", "+00:00"))
        except ValueError:
            dt = parsedate_to_datetime(valor)
        return dt.astimezone().strftime("%d/%m/%Y · %H:%M")
    except (ValueError, TypeError, OverflowError):
        return str(valor)[:60]


def imagem_segura(bruto: bytes) -> QPixmap:
    buffer = QBuffer()
    buffer.setData(bruto)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    leitor = QImageReader(buffer)
    size = leitor.size()
    if not size.isValid() or size.width() * size.height() > 24_000_000:
        return QPixmap()
    leitor.setScaledSize(size.scaled(QSize(1200, 700), Qt.AspectRatioMode.KeepAspectRatio))
    return QPixmap.fromImage(leitor.read())

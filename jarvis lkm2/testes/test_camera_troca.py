"""Trocar a câmera nos ajustes com ela aberta: fecha a antiga, abre a nova, quem ouve continua."""

import sys
import threading
import time
import types
import unittest
from unittest import mock

import numpy as np

from jarvis import camera


class _CapFalsa:
    abertas: list[int] = []

    def __init__(self, indice, _api=None):
        self.indice = indice
        _CapFalsa.abertas.append(indice)
        self.solta = False

    def isOpened(self):
        return True

    def set(self, *_a):
        return True

    def read(self):
        time.sleep(0.01)
        # Cada câmera manda uma cor: dá para saber de qual veio o quadro.
        return True, np.full((4, 4, 3), 50 + 100 * self.indice, dtype=np.uint8)

    def release(self):
        self.solta = True


class TrocaDeCamera(unittest.TestCase):
    def test_troca_com_a_camera_aberta(self):
        cv2 = types.SimpleNamespace(VideoCapture=_CapFalsa, CAP_DSHOW=700, CAP_AVFOUNDATION=1200, CAP_PROP_FRAME_WIDTH=3, CAP_PROP_FRAME_HEIGHT=4)
        escolha = {"atual": (0, "Iriun Webcam")}
        _CapFalsa.abertas = []
        quadros = []
        with mock.patch.dict(sys.modules, {"cv2": cv2}), \
                mock.patch.object(camera, "escolher", lambda: escolha["atual"]), \
                mock.patch.object(camera, "_config", lambda: {"permitida": True}), \
                mock.patch.object(camera, "_sem_permissao", lambda: ""), \
                mock.patch.object(camera, "_abrir_iriun", lambda: True):
            vivo = camera.AoVivo()
            vivo.ouvir(lambda q: quadros.append(int(q[0, 0, 0])))
            vivo.iniciar(para_voz=False)
            time.sleep(0.2)
            self.assertEqual(vivo.nome, "Iriun Webcam")
            escolha["atual"] = (1, "USB Camera")
            self.assertTrue(vivo.trocar())
            time.sleep(0.3)
            self.assertTrue(vivo.ativa())
            self.assertEqual(vivo.nome, "USB Camera")
            self.assertEqual(_CapFalsa.abertas, [0, 1])
            self.assertIn(50, quadros)
            self.assertIn(150, quadros)       # o mesmo ouvinte recebeu da câmera nova
            vivo.parar()
            time.sleep(0.1)
            self.assertFalse(vivo.ativa())

    def test_trocar_fechada_nao_abre(self):
        self.assertFalse(camera.AoVivo().trocar())

    def test_escolher_nos_ajustes_automatica(self):
        salvos = []
        from jarvis import ajustes
        with mock.patch.object(ajustes, "salvar", salvos.append), \
                mock.patch.object(camera, "escolher", lambda: (0, "Integrated Camera")):
            r = camera.escolher_nos_ajustes("")
        self.assertEqual(salvos, [{"camera": {"nome": ""}}])
        self.assertEqual(r["em_uso"], "Integrated Camera")


if __name__ == "__main__":
    unittest.main()

"""As músicas que tocam sozinhas são as da pessoa, em Música/Jarvis. Sem a pasta, nada toca."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis.voz import trilha


class Trilha(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.musica = Path(pasta.name)
        troca = mock.patch.multiple(trilha, PASTAS_MUSICA=[self.musica], _DELE=self.musica / "Jarvis")
        troca.start()
        self.addCleanup(troca.stop)

    def por(self, *nomes: str) -> None:
        for nome in nomes:
            (self.musica / nome).parent.mkdir(exist_ok=True)
            (self.musica / nome).touch()

    def test_sem_a_pasta(self):
        self.assertEqual((trilha.do_briefing(), trilha.do_pensar(), trilha.faixas()), (None, [], []))

    def test_separa_a_do_bom_dia(self):
        self.por("Jarvis/Briefing.mp3", "Jarvis/chuva.m4a", "Jarvis/._chuva.m4a", "Jarvis/capa.jpg", "Outra Música.flac")
        self.assertEqual(trilha.do_briefing().name, "Briefing.mp3")
        self.assertEqual([p.name for p in trilha.do_pensar()], ["chuva.m4a"])

    def test_a_pedido_vale_a_pasta_musica_toda_sem_repetir(self):
        self.por("Jarvis/chuva.m4a", "Outra Música.flac", "._Outra Música.flac")
        self.assertEqual(sorted(p.name for p in trilha.faixas()), ["Outra Música.flac", "chuva.m4a"])
        self.assertEqual(trilha.achar("toca outra musica").name, "Outra Música.flac")
        self.assertIsNone(trilha.achar("nada parecido"))


if __name__ == "__main__":
    unittest.main()

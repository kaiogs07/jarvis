"""O que o Jarvis vê: janela, monitores, câmera e tela acompanhada (specs 13, seção 9.6)."""

import unittest

from jarvis import aplicativo, camera, janela_ativa
from testes import so_com
from testes.voz_de_mentira import Caso, SemTela, chama, chamada, no_laco


class Olhar(Caso):
    async def pedir(self, nome, **parametros):
        await self.dizer(chama(chamada("x", nome, **parametros)))
        await self.passar(0.2)
        return self.conexao.resultado()

    @no_laco
    async def test_sem_angulo_fotografa_a_janela_de_trabalho(self):
        conexao = await self.ligar()
        resultado = await self.pedir("screen_process", text="o que é esse erro?")
        self.assertTrue(resultado["ok"])
        self.assertEqual(self.capturas, [])
        self.assertEqual(conexao.ordem, ["resposta", "texto"])          # a imagem vem depois da resposta
        partes = conexao.partes[0]
        self.assertEqual(partes[0], {"text": "[Janela: Figma]"})
        self.assertEqual(partes[1]["inline_data"], {"data": b"jan", "mime_type": "image/jpeg"})
        self.assertIn("computador", partes[2]["text"])
        self.assertIn("o que é esse erro?", partes[2]["text"])

    @no_laco
    async def test_sem_janela_de_trabalho_usa_o_monitor_do_mouse(self):
        janela_ativa.fotografar.return_value = None
        await self.ligar()
        await self.pedir("screen_process", text="o que é isso?")
        self.assertEqual(self.capturas, ["active"])

    @no_laco
    async def test_segunda_foto_seguida_e_recusada(self):
        conexao = await self.ligar()
        self.assertTrue((await self.pedir("screen_process", text="a"))["ok"])
        self.assertFalse((await self.pedir("screen_process", text="a"))["ok"])
        self.assertEqual(len(conexao.partes), 1)
        await self.passar(5)
        self.assertTrue((await self.pedir("screen_process", text="b"))["ok"])

    @no_laco
    async def test_captura_que_falha_nao_trava_a_visao(self):
        await self.ligar()
        boas, self.imagens = self.imagens, SemTela("Falta a permissão.")
        resultado = await self.pedir("screen_process", angle="screen", text="a")
        self.assertFalse(resultado["ok"])
        self.assertIn("Falta a permissão.", resultado["detalhe"])
        self.imagens = boas
        self.assertTrue((await self.pedir("screen_process", angle="screen", text="a"))["ok"])

    @no_laco
    async def test_dois_monitores_vao_numa_mensagem_so(self):
        self.imagens = [(b"1", "image/png", "Monitor 1 de 2"), (b"2", "image/png", "Monitor 2 de 2")]
        conexao = await self.ligar()
        self.assertEqual((await self.pedir("screen_process", angle="screen", text="leia"))["imagens"], 2)
        self.assertEqual(self.capturas, ["all"])
        partes = conexao.partes[0]
        self.assertEqual([p.get("text", "")[:15] for p in partes[::2]][:2], ["[Monitor 1 de 2", "[Monitor 2 de 2"])
        self.assertIn("2 monitores", partes[-1]["text"])

    @no_laco
    async def test_sem_favorita_pergunta_e_nao_abre(self):
        camera.pendencia.return_value = ("sem_favorita", ["FaceTime HD", "Iriun Webcam"])
        await self.ligar()
        resultado = await self.pedir("screen_process", angle="camera", text="o que é isso?")
        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["cameras"][0], "1. FaceTime HD")
        self.assertIn("Iriun", resultado["cameras"][1])
        self.assertIn("celular", resultado["cameras"][1])
        self.assertEqual(self.tela.vezes("start_camera_stream"), 0)

    @no_laco
    async def test_cada_motivo_da_camera_tem_a_sua_frase(self):
        await self.ligar()
        frases = set()
        for motivo in ("sem_camera", "sem_favorita", "favorita_sumiu", "desligada"):
            camera.pendencia.return_value = (motivo, [] if motivo == "sem_camera" else ["FaceTime HD"])
            resultado = await self.pedir("screen_process", angle="camera", text="a")
            self.assertFalse(resultado["ok"])
            self.assertIn("não descreva", resultado["detalhe"])
            frases.add(resultado["detalhe"])
        self.assertEqual(len(frases), 4)

    @so_com("tela_ao_vivo")
    @no_laco
    async def test_camera_fica_aberta_e_a_tela_para(self):
        conexao = await self.ligar()
        self.tela_viva.iniciar()
        self.assertEqual((await self.pedir("screen_process", angle="camera", text="e isso?"))["camera"], "FaceTime HD")
        self.assertEqual((self.tela.vezes("start_camera_stream"), self.tela_viva.ativa()), (1, False))
        self.assertIn("da câmera", conexao.partes[0][-1]["text"])

    @no_laco
    async def test_escolher_camera_grava_abre_e_responde(self):
        camera.pendencia.return_value = ("sem_favorita", ["FaceTime HD", "Iriun Webcam"])
        conexao = await self.ligar()
        await self.pedir("screen_process", angle="camera", text="o que é isso?")

        def definir(escolha):
            self.assertEqual(escolha, "2")
            camera.pendencia.return_value = ("", ["FaceTime HD", "Iriun Webcam"])
            return "Iriun Webcam"
        self.trocar(camera, "definir", definir)
        self.assertTrue((await self.pedir("choose_camera", action="set", camera="2", text="o que é isso?"))["ok"])
        self.assertEqual(self.tela.vezes("start_camera_stream"), 1)
        self.assertIn("o que é isso?", conexao.partes[0][-1]["text"])

    @no_laco
    async def test_quadros_da_camera_param_no_prazo(self):
        conexao = await self.ligar()
        self.trocar(camera, "ritmo", lambda: (1.0, 0.5))
        self.camera.iniciar()
        await self.passar(20)
        self.assertGreater(len(conexao.videos), 10)
        await self.passar(15)
        self.assertGreaterEqual(self.tela.vezes("stop_camera_stream"), 1)

    @no_laco
    async def test_camera_do_holograma_e_so_local(self):
        conexao = await self.ligar()
        self.camera.iniciar()
        self.camera.para_voz = False
        await self.passar(20)
        self.assertEqual(conexao.videos, [])

    @so_com("tela_ao_vivo")
    @no_laco
    async def test_acompanhar_a_tela(self):
        conexao = await self.ligar()
        self.camera.iniciar()
        self.assertTrue((await self.pedir("watch_screen", action="start"))["ok"])
        self.assertEqual((self.tela.vezes("stop_camera_stream"), self.tela_viva.modo), (1, "janela"))
        aplicativo.notificar.assert_called_once()
        self.assertEqual(conexao.partes[0][0], {"text": "[Janela: Figma]"})
        self.camera.parar()
        await self.passar(10)
        self.assertGreater(len(conexao.videos), 3)
        self.assertIn("Parei", (await self.pedir("watch_screen", action="stop"))["detalhe"])
        self.assertIn("não estava", (await self.pedir("watch_screen", action="stop"))["detalhe"])

    @so_com("tela_ao_vivo")
    @no_laco
    async def test_acompanhar_sem_primeira_imagem(self):
        self.tela_viva.imagem = None
        conexao = await self.ligar()
        resultado = await self.pedir("watch_screen", action="start", target="monitor")
        self.assertTrue(resultado["ok"] and "só quando a tela muda" in resultado["detalhe"])
        self.assertEqual((conexao.partes, self.tela_viva.modo), ([], "monitor"))

    @no_laco
    async def test_acompanhar_sem_permissao_diz_por_que(self):
        self.permissao.side_effect = SemTela("Falta a permissão Gravação de Tela.")
        await self.ligar()
        resultado = await self.pedir("watch_screen", action="start")
        self.assertFalse(resultado["ok"])
        self.assertIn("Gravação de Tela", resultado["detalhe"])
        self.assertFalse(self.tela_viva.ativa())
        aplicativo.notificar.assert_not_called()

    @no_laco
    async def test_dormindo_nenhum_quadro_sobe(self):
        conexao = await self.ligar()
        self.camera.iniciar()
        self.tela_viva.iniciar()
        self.motor.dormir()
        await self.passar(20)
        self.assertEqual(conexao.videos, [])


if __name__ == "__main__":
    unittest.main()

"""Sobe o Jarvis: uma janela, uma mente, um processo."""

from __future__ import annotations

import os
import threading

from jarvis import parte
from jarvis.configuracao import NOSSO, preparar_ambiente


def _ao_sair(ui, encerrar) -> None:
    if getattr(ui, "_app", None) is not None:
        ui._app.aboutToQuit.connect(encerrar)


def rodar() -> None:
    from jarvis.aplicativo import unico
    if not unico():
        from jarvis.atualizacao import abriu_bem
        abriu_bem()        # já há um aberto: este clique não é uma versão que falhou
        return
    from jarvis.registro import ligar as ligar_registro
    ligar_registro()   # sem console (pythonw), mensagens e erros vão para dados/jarvis.log
    # Estação da rede Jarvis: chaves, voz e preferências vêm da central antes de tudo ler os ajustes.
    rede = parte("rede")
    if rede and rede.e_estacao():
        rede.sincronizar_ajustes()
        # Fica ouvindo pedidos da central ("abre o Figma no Mac" dito no Windows).
        parte("rede.pedidos").ligar_estacao()
    preparar_ambiente()
    os.chdir(NOSSO)

    from jarvis.aplicativo import bandeja, encerrar, identidade, vestir, vigiar_pedidos
    # Antes da primeira janela: o navegador dos painéis precisa existir quando o Qt sobe.
    from jarvis.paineis import janelas as janelas_paineis
    # A interface é web (QtWebEngine) desde o redesign Vidro orbital: o navegador embutido
    # sobe sempre, mesmo com os painéis desligados.
    janelas_paineis.preparar_qt()
    from jarvis.interface.camada import instalar
    from jarvis.interface.hud import JarvisUI
    from jarvis.voz.sessao import Sessao

    from jarvis.identidade.rosto import observar
    from jarvis.painel.servidor import definir_ui, iniciar as iniciar_painel
    from jarvis.painel.servidor import url as url_painel

    identidade()
    from jarvis.tokens import ligar_gemini
    ligar_gemini()

    endereco = iniciar_painel()
    threading.Thread(target=observar, name="rosto", daemon=True).start()
    print("[Jarvis] aplicativo unificado")
    print("[Jarvis] voz + mente + ferramentas")
    print(f"[Jarvis] painel {endereco or url_painel()}")

    ui = JarvisUI()
    definir_ui(ui)     # o que se escreve no painel chega à voz por ela
    janela = getattr(ui, "_win", None)
    if janela is not None:
        vestir(getattr(ui, "_app", None), janela)
        ui._camada_lkm2 = instalar(janela)
        if paineis := parte("paineis.servico"):
            # Sempre sem painéis ao abrir: eles voltam por pedido, com a composição do cache.
            paineis.iniciar(janela.windowIcon())
            _ao_sair(ui, paineis.encerrar)
        bandeja(getattr(ui, "_app", None), janela, ui)
        # Calado, o Jarvis vira uma ilha no entalhe do Mac; "Jarvis" traz a janela de volta.
        from jarvis.interface.ilha import instalar as instalar_ilha
        instalar_ilha(janela)
        acervo = parte("acervo")
        if acervo and acervo.ligado():
            acervo.iniciar()
            _ao_sair(ui, acervo.encerrar)
        if videos := parte("videos"):
            videos.definir_tocador(
                lambda caminho, titulo, segundos, som: ui.show_video(caminho, titulo, muted=not som,
                                                                     start_ms=int(segundos * 1000)),
                ui.video_source, ui.video_position_ms)
            videos.definir_tela(ui)
            if videos.ligado():
                videos.iniciar()
                _ao_sair(ui, videos.encerrar)
        from jarvis import lembretes
        from jarvis.aplicativo import notificar
        lembretes.definir_saidas(avisar=notificar)
        lembretes.iniciar()
        _ao_sair(ui, lembretes.encerrar)
        if avisos_financas := parte("financas.avisos"):
            avisos_financas.iniciar()
            _ao_sair(ui, avisos_financas.encerrar)
        from jarvis import licenca_teste
        licenca_teste.iniciar()
        _ao_sair(ui, licenca_teste.encerrar)
        from jarvis import atualizacao
        atualizacao.iniciar()
        _ao_sair(ui, atualizacao.encerrar)
        if aulas := parte("aulas"):
            aulas.iniciar()
            _ao_sair(ui, aulas.encerrar)
        from jarvis.memoria.servico import fechar as fechar_memoria
        _ao_sair(ui, fechar_memoria)
        # Maximizada, não em tela cheia: o HUD tem três colunas e um orbe, e
        # numa janela pequena tudo isso empilha no topo. A barra de título
        # fica, então restaurar e fechar continuam à mão.
        janela.showMaximized()
    vigiar_pedidos(ui)
    from jarvis.aplicativo import preparar_ponte_qt
    preparar_ponte_qt()

    def _sessao() -> None:
        ui.wait_for_api_key()
        try:
            import asyncio
            asyncio.run(Sessao(ui).run())
        except KeyboardInterrupt:
            print("[Jarvis] encerrado")

    threading.Thread(target=_sessao, daemon=True).start()
    ui.root.mainloop()
    encerrar()

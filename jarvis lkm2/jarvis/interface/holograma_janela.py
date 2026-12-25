"""Janela do holograma (holograma.html numa JanelaVidro).

A câmera continua com um dono só (jarvis.camera.ao_vivo). Enquanto a janela está
aberta, cada quadro vira um JPEG pequeno guardado em jarvis://app/midia/holo; a
página busca o mais recente, acha a mão (MediaPipe) e move o modelo. Abrir só para
o holograma não manda quadros para a voz: a mão não custa tokens.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, Qt, Signal

from jarvis import parte

_janela = None
_ganchos = None
_hud = None
_voz_antes: tuple = ("", -1.0)
_gravacao = None
_cena_atual: dict | None = None
_abriu_camera = False
_ultimo_quadro = 0.0
FUNDO = "#06040a"


class _Ganchos(QObject):
    """Pedidos da voz (qualquer thread) que precisam da thread do Qt."""

    mostrar = Signal(object)
    fechar = Signal()

    def __init__(self, hud) -> None:
        super().__init__()
        self._hud = hud
        self.mostrar.connect(lambda cena: _mostrar(cena, self._hud))
        self.fechar.connect(_fechar)


def ligar(hud) -> None:
    """Uma vez, na thread do Qt."""
    global _ganchos, _hud
    _hud = hud
    if _ganchos is not None:
        return
    from jarvis import holograma
    _ganchos = _Ganchos(hud)
    holograma.ao_mostrar(lambda cena: _ganchos.mostrar.emit(dict(cena)))
    holograma.ao_fechar(lambda: _ganchos.fechar.emit())
    if scanner := parte("interface.scanner_janela"):
        scanner.ligar(hud)


def _mostrar(cena: dict, hud) -> None:
    global _cena_atual
    tipo = cena.get("tipo")
    if tipo in ("aviso", "aviso_camera", "trabalho", "galeria", "tema", "gravar", "casa_estado", "construcao_resultado"):
        if _janela is None:
            return
        if tipo == "galeria":
            _mandar_galeria()
        else:
            nomes = {"aviso": "holo_aviso", "aviso_camera": "holo_estado_camera", "trabalho": "holo_trabalho",
                     "tema": "holo_tema", "gravar": "holo_gravar", "casa_estado": "holo_casa_estado",
                     "construcao_resultado": "holo_construcao_resultado"}
            _janela.mandar({**cena, "tipo": nomes[tipo]})
        return
    _cena_atual = cena
    if _janela is None:
        _abrir(hud)
    _janela.mandar({**cena, "tipo": "holo_cena", "cena": tipo})
    _mandar_galeria()
    _janela.show()
    _janela.raise_()


def _mandar_galeria() -> None:
    from jarvis import holograma
    if _janela is not None:
        _janela.mandar({"tipo": "holo_galeria", "itens": holograma.galeria()})


def _abrir(hud) -> None:
    global _janela
    from PySide6.QtWidgets import QApplication

    from jarvis.interface.janela_vidro import JanelaVidro

    icone = hud.windowIcon() if hud is not None and hasattr(hud, "windowIcon") else None
    janela = JanelaVidro("Holograma", "holograma.html", None, minimo=(640, 480), icone=icone, fundo=FUNDO)
    janela._ao_receber = _da_pagina
    janela.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    janela.destroyed.connect(_esquecer)
    app = QApplication.instance()
    tela = (hud.screen() if hud is not None and hasattr(hud, "screen") else None) or (app.primaryScreen() if app else None)
    if tela is not None:
        area = tela.availableGeometry()
        largura = min(1400, max(900, int(area.width() * 0.7)))
        altura = min(940, max(640, int(area.height() * 0.82)))
        janela.setGeometry(area.left() + (area.width() - largura) // 2,
                           area.top() + (area.height() - altura) // 2, largura, altura)
    janela.carregar()
    # Tela cheia: o holograma é para ser usado com a mão, de longe (F ou o botão alternam).
    janela.showFullScreen()
    janela.activateWindow()
    # Teclado (M, T, F...) direto na página, sem precisar clicar nela antes.
    janela.vista.setFocus()
    _janela = janela
    _pausar_maos_pc(True)
    _ligar_camera()
    from PySide6.QtCore import QTimer
    relogio = QTimer(janela)
    relogio.timeout.connect(_tick_voz)
    relogio.start(40)


def _fechar() -> None:
    if _janela is not None:
        _janela.close()


def _esquecer(*_a) -> None:
    global _janela
    _janela = None
    _fim_gravacao()  # fechou gravando: o que já chegou vira vídeo
    _desligar_camera()
    _pausar_maos_pc(False)
    from jarvis import holograma
    holograma.marcar(False)


def _da_pagina(mensagem: dict) -> None:
    tipo = mensagem.get("tipo")
    if tipo == "pronto":
        if _cena_atual is not None:  # página recarregada: a fila da janela já foi entregue antes
            _janela.mandar({**_cena_atual, "tipo": "holo_cena", "cena": _cena_atual.get("tipo")})
        _avisar_camera()
    elif tipo == "holo_fechar":
        _fechar()
    elif tipo == "holo_gravacao_inicio":
        _inicio_gravacao(int(mensagem.get("fps") or 30))
    elif tipo == "holo_gravacao":
        if _gravacao is not None:
            _gravacao.escrever(str(mensagem.get("dados") or ""))
    elif tipo == "holo_gravacao_fim":
        _fim_gravacao()
    elif tipo == "holo_mudo":
        if _hud is not None and hasattr(_hud, "_toggle_mute"):
            _hud._toggle_mute()
        print(f"[Holograma] microfone pela página → mudo={getattr(_hud, '_muted', '?')} ({type(_hud).__name__})", flush=True)
    elif tipo == "holo_interromper" and _hud is not None and hasattr(_hud, "_do_interrupt"):
        _hud._do_interrupt()
    elif tipo == "holo_foco":
        from jarvis import holograma
        holograma.apontou(str(mensagem.get("parte") or ""), list(mensagem.get("caminho") or []), str(mensagem.get("id") or ""))
    elif tipo == "holo_miniatura":
        from jarvis import holograma
        if holograma.salvar_miniatura(str(mensagem.get("id") or ""), str(mensagem.get("png") or "")):
            _mandar_galeria()
    elif tipo == "holo_abrir":
        import threading
        from jarvis import holograma
        # Pode chamar a Sexta (modelo pronto que vira gerado): fora da thread da tela.
        threading.Thread(target=holograma.abrir_id, args=(str(mensagem.get("id") or ""),), daemon=True).start()
    elif tipo == "holo_diag":
        print(f"[Holograma] mão: {str(mensagem.get('texto') or '')[:200]}", flush=True)
    elif tipo == "holo_casa":
        # Infravermelho e Home Assistant demoram: fora da thread da tela.
        _para_a_parte("casa_holo", mensagem)
    elif tipo == "holo_construcao":
        _para_a_parte("construcao", mensagem)
    elif tipo == "holo_camera":
        # Botão da página: liga de novo uma câmera que caiu.
        _ligar_camera()
        _avisar_camera()


def _para_a_parte(nome: str, mensagem: dict) -> None:
    """Um toque na página que quem resolve é um módulo da versão completa."""
    import threading
    if modulo := parte(nome):
        threading.Thread(target=modulo.da_pagina, args=(dict(mensagem),), daemon=True).start()


# ------------------------------------------------------------------ gravação (vídeo da cena)
def _inicio_gravacao(fps: int) -> None:
    global _gravacao
    from jarvis import holograma
    _fim_gravacao()
    holograma_video = parte("holograma_video")
    if holograma_video is None:
        return
    try:
        _gravacao = holograma_video.Gravacao(holograma._estado.get("titulo") or "holograma", fps)
    except OSError as exc:
        print(f"[Holograma] gravação: {exc}")
        _gravacao = None
        return
    holograma.marcar_gravacao(True)
    print(f"[Holograma] gravando em {_gravacao.webm}", flush=True)


def _fim_gravacao() -> None:
    global _gravacao
    if _gravacao is None:
        return
    from jarvis import holograma
    gravacao, _gravacao = _gravacao, None
    holograma.marcar_gravacao(False)

    def pronto(caminho, segundos: float) -> None:
        holograma.marcar_gravacao(False, str(caminho))
        print(f"[Holograma] vídeo salvo: {caminho} ({segundos:.0f} s)", flush=True)
        if _ganchos is not None:
            _ganchos.mostrar.emit({"tipo": "aviso", "texto": f"Vídeo salvo em Vídeos\\Jarvis\\{Path(caminho).name}"})

    from pathlib import Path
    gravacao.fechar(pronto)


# ------------------------------------------------------------------ voz (mesmo estado do HUD do Jarvis)
def _tick_voz() -> None:
    """Thread do Qt, 25 vezes por segundo: estado da voz e nível do áudio para o indicador da página."""
    global _voz_antes
    if _janela is None or _hud is None or not getattr(_janela, "_pronta", False):
        return
    nucleo = getattr(_hud, "hud", None)
    if nucleo is None:
        return
    from jarvis.interface.hud import estado_visual
    estado = estado_visual(str(getattr(nucleo, "state", "")), bool(getattr(_hud, "_muted", False)))
    nivel = 0.0 if estado == "desligado" else float(getattr(nucleo, "_amp_disp", 0.0) or 0.0)
    if estado == _voz_antes[0] and abs(nivel - _voz_antes[1]) < 0.01:
        return
    _voz_antes = (estado, nivel)
    _janela.ponte.enviar.emit('{"tipo":"holo_voz","estado":"%s","n":%.3f}' % (estado, min(1.0, nivel)))


# ------------------------------------------------------------------ câmera
def _quadro(bgr) -> None:
    """Thread da câmera: no máximo 30 por segundo, 640 px, guardado para a página buscar."""
    global _ultimo_quadro
    agora = time.monotonic()
    if agora - _ultimo_quadro < 0.032:
        return
    _ultimo_quadro = agora
    import cv2
    altura, largura = bgr.shape[:2]
    if largura > 640:
        bgr = cv2.resize(bgr, (640, int(altura * 640 / largura)), interpolation=cv2.INTER_AREA)
    ok, jpeg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 72])
    if ok:
        from jarvis.interface import midia
        midia.guardar(jpeg.tobytes(), "holo")


def _pausar_maos_pc(sim: bool) -> None:
    """Mãos no PC ligadas: param enquanto o holograma está aberto (um controle só para a mão)."""
    try:
        if maos_pc := parte("maos_pc"):
            maos_pc.pausar(sim)
    except Exception as exc:
        print(f"[Holograma] mãos no PC: {exc}", flush=True)


def _ligar_camera() -> None:
    global _abriu_camera
    from jarvis import camera
    camera.ao_vivo.ouvir(_quadro)
    if not camera.ao_vivo.ativa():
        camera.ao_vivo.iniciar(para_voz=False)
        _abriu_camera = True


def _desligar_camera() -> None:
    global _abriu_camera
    from jarvis import camera
    camera.ao_vivo.soltar(_quadro)
    # Fecha só se foi o holograma que abriu e ninguém mais (a voz, o HUD) está usando.
    if camera.ao_vivo.ativa() and not camera.ao_vivo.para_voz and camera.ao_vivo.ouvintes() == 0:
        camera.ao_vivo.parar()
    _abriu_camera = False


def _avisar_camera() -> None:
    """Diz à página o nome da câmera ou por que ela não abriu (espera a câmera acordar fora da tela)."""
    import threading

    def trabalho() -> None:
        from jarvis import camera
        fim = time.monotonic() + 8
        while time.monotonic() < fim and camera.ao_vivo.ativa() and camera.ao_vivo.quadro_bgr() is None:
            time.sleep(0.2)
        estado = {"ativa": camera.ao_vivo.ativa() and camera.ao_vivo.quadro_bgr() is not None,
                  "nome": camera.ao_vivo.nome, "erro": camera.ao_vivo.erro}
        if _ganchos is not None:
            _ganchos.mostrar.emit({"tipo": "aviso_camera", **estado})

    threading.Thread(target=trabalho, daemon=True, name="holograma-camera").start()

"""Forma do Jarvis na tela: o orbe de sempre ou o busto humanoide de partículas.

"Jarvis, revele sua identidade" troca o orbe pelo humanoide; "volta a ser orbe" desfaz.
O cenário do humanoide pode ter montanhas de partículas dos lados ou ficar limpo.
A escolha fica em dados/forma.json, então o app reabre na mesma forma.

Com o humanoide na tela, a câmera pode ser ligada só para ele: cada quadro vira um JPEG
pequeno em jarvis://app/midia/humano e a página acha a mão ali mesmo (MediaPipe). A voz não
recebe esses quadros (para_voz=False), então a mão não custa tokens. A câmera não fica
guardada: o app sempre reabre com ela desligada.

Este módulo não toca em widget: o HUD se registra por ao_mudar (chamado de qualquer
thread) e manda {"tipo": "forma", ...} para a página. O desenho fica em
interface-web/hud/busto.ts e Humanoide.tsx.
"""

from __future__ import annotations

import json
import threading
import time

from jarvis import parte
from jarvis.texto import sim

from jarvis.arquivo import Ilegivel, gravar_json, ler_json
from jarvis.configuracao import DADOS

ARQUIVO = DADOS / "forma.json"
FORMAS = ("orbe", "humanoide")
CENARIOS = ("montanhas", "limpo")

_avisar = None   # fn(estado: dict) — registrada pelo HUD, segura de qualquer thread
_estado: dict | None = None
_trava = threading.Lock()
_camera = {"camera": False, "camera_nome": "", "camera_erro": ""}
_ultimo_quadro = 0.0


def ao_mudar(fn) -> None:
    global _avisar
    _avisar = fn


def atual() -> dict:
    global _estado
    with _trava:
        if _estado is None:
            try:
                dados = ler_json(ARQUIVO)
            except (Ilegivel, OSError):
                dados = None
            dados = dados if isinstance(dados, dict) else {}
            _estado = {
                "forma": dados.get("forma") if dados.get("forma") in FORMAS else "orbe",
                "cenario": dados.get("cenario") if dados.get("cenario") in CENARIOS else "montanhas",
            }
        return {**_estado, **_camera}


def _notificar() -> None:
    if _avisar is not None:
        try:
            _avisar(atual())
        except Exception as exc:
            print(f"[Forma] HUD: {exc}")


def mudar(forma: str | None = None, cenario: str | None = None) -> dict:
    global _estado
    novo = atual()
    if forma in FORMAS:
        novo["forma"] = forma
    if cenario in CENARIOS:
        novo["cenario"] = cenario
    guardar = {"forma": novo["forma"], "cenario": novo["cenario"]}
    with _trava:
        _estado = dict(guardar)
    try:
        gravar_json(ARQUIVO, guardar)
    except OSError as exc:
        print(f"[Forma] não salvou: {exc}")
    if novo["forma"] == "orbe" and _camera["camera"]:
        camera(False, avisar=False)  # sem o humanoide, a câmera dele não tem para quem servir
    _notificar()
    return atual()


# ------------------------------------------------------------------ câmera só para o humanoide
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
        midia.guardar(jpeg.tobytes(), "humano")


def _esperar_primeiro_quadro() -> None:
    """Diz à página o nome da câmera ou por que ela não abriu (a Iriun pode levar uns segundos)."""
    from jarvis import camera as cam
    fim = time.monotonic() + 8
    while time.monotonic() < fim and cam.ao_vivo.ativa() and cam.ao_vivo.quadro_bgr() is None:
        time.sleep(0.2)
    if not _camera["camera"]:
        return
    if cam.ao_vivo.ativa() and cam.ao_vivo.quadro_bgr() is not None:
        _camera.update(camera_nome=cam.ao_vivo.nome or "câmera", camera_erro="")
    else:
        erro = cam.ao_vivo.erro or "A câmera não mandou imagem."
        camera(False, avisar=False)  # fecha de verdade se fomos nós que abrimos
        _camera.update(camera_erro=erro)
    _notificar()


def camera(ligar: bool, avisar: bool = True) -> dict:
    from jarvis import camera as cam
    if ligar:
        cam.ao_vivo.ouvir(_quadro)
        if not cam.ao_vivo.ativa():
            cam.ao_vivo.iniciar(para_voz=False)
        _camera.update(camera=True, camera_nome="", camera_erro="")
        threading.Thread(target=_esperar_primeiro_quadro, daemon=True, name="humanoide-camera").start()
    else:
        cam.ao_vivo.soltar(_quadro)
        # Fecha só se ninguém mais (a voz, o holograma) está usando.
        if cam.ao_vivo.ativa() and not cam.ao_vivo.para_voz and cam.ao_vivo.ouvintes() == 0:
            cam.ao_vivo.parar()
        _camera.update(camera=False, camera_nome="", camera_erro="")
    if avisar:
        _notificar()
    return atual()


# ------------------------------------------------------------------ ferramenta de voz
DESCRICAO = (
    "Changes how the Jarvis appears on screen: the usual orb, or a humanoid bust made of light particles "
    "(cyan outline, glowing amber face) that assembles itself from a point of light and reacts to the voice. "
    "acao=humanoide when the user says 'revele sua identidade', 'mostra sua forma humana', 'assume sua forma', "
    "'quero te ver', 'mostra seu rosto', 'vira humanoide'. acao=orbe when he says 'volta a ser orbe', 'volta ao "
    "normal', 'esconde sua identidade', 'pode voltar', 'some com o rosto'. acao=cenario with cenario=limpo removes "
    "the particle mountains on the sides ('tira as montanhas', 'fundo limpo'), cenario=montanhas brings them back. "
    "acao=camera with ligar=true turns on the camera for the humanoid only, so the user interacts with it by hand "
    "('quero interagir pela câmera', 'liga a câmera pra eu te tocar', 'conecta a câmera no humanoide'): the head "
    "follows his hand, an open palm near the bust pushes the particles, and a pinch is his signal to talk (it "
    "interrupts you and you listen). It does not send you images; to look at something he shows, use the vision "
    "camera tool instead. ligar=false turns it off. acao=estado tells which form is on and whether the camera is "
    "on. After humanoide, say one short line, in character, as someone revealing himself (no explanation of how "
    "it works)."
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "acao": {"type": "STRING", "enum": ["humanoide", "orbe", "cenario", "camera", "estado"]},
        "cenario": {"type": "STRING", "enum": list(CENARIOS),
                    "description": "humanoide/cenario: montanhas = particle mountains on the sides, limpo = black background."},
        "ligar": {"type": "BOOLEAN", "description": "camera: true turns the hand camera on, false turns it off."},
    },
    "required": ["acao"],
}


def executar(p: dict) -> dict:
    acao = str(p.get("acao") or "estado").strip().lower()
    cenario = str(p.get("cenario") or "").strip().lower() or None
    if acao == "estado":
        return {"ok": True, **atual()}
    if acao == "humanoide":
        try:
            sexta = parte("sexta")
            if sexta and sexta.ativa():
                return {"ok": False, "detalhe": "A forma humanoide é do Jarvis; a Sexta está no comando agora."}
        except Exception:
            pass
        estado = mudar("humanoide", cenario)
        return {"ok": True, **estado, "detalhe": "Forma humanoide na tela. Fale uma frase curta, como quem se revela."}
    if acao == "orbe":
        return {"ok": True, **mudar("orbe"), "detalhe": "De volta ao orbe."}
    if acao == "cenario":
        if cenario not in CENARIOS:
            return {"ok": False, "detalhe": "O cenário é montanhas ou limpo."}
        return {"ok": True, **mudar(cenario=cenario)}
    if acao == "camera":
        ligar = sim(p.get("ligar")) if p.get("ligar") is not None else True
        if ligar and atual()["forma"] != "humanoide":
            return {"ok": False, "detalhe": "A câmera de interação é da forma humanoide; revele a identidade primeiro."}
        estado = camera(ligar)
        detalhe = ("Câmera ligada para a mão: a cabeça segue a mão, a palma mexe nas partículas e a pinça é o sinal "
                   "para ele falar." if ligar else "Câmera da forma humanoide desligada.")
        return {"ok": True, **estado, "detalhe": detalhe}
    return {"ok": False, "detalhe": f"ação desconhecida: {acao}"}


def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    try:
        corpo = executar(parameters or {})
    except Exception as exc:
        corpo = {"ok": False, "detalhe": str(exc)}
    return json.dumps(corpo, ensure_ascii=False)

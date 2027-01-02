"""Qual câmera o Jarvis usa, pelo nome, e um quadro dela.

O OpenCV só conhece a câmera pelo número, e o número muda quando um programa
instala uma câmera virtual (OBS, Iriun, NVIDIA Broadcast). Aqui a lista vem do
DirectShow (no Mac, do AVFoundation: jarvis/camera_mac.py), na mesma ordem dos
números do OpenCV, e a escolha é pelo nome:
o que estiver em ajustes "camera.nome" ou, sem isso, a primeira que não seja a
câmera virtual do OBS, que só mostra o que o OBS estiver transmitindo.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from jarvis.plataforma import NOME as _SISTEMA

_EVITAR = ("obs virtual", "obs-camera", "virtual camera")
_IRIUN = [Path(os.environ.get(v, "")) / "Iriun Webcam" / "IriunWebcam.exe" for v in ("ProgramFiles", "ProgramFiles(x86)")]


def _backend(cv2) -> int:
    """Como o OpenCV abre a câmera neste sistema."""
    return cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_V4L2


def _numero(posicao: int) -> int:
    """O número da câmera para o OpenCV. Só no Linux ele não é a posição na lista."""
    if sys.platform in ("darwin", "win32"):
        return posicao
    from jarvis import camera_linux
    return camera_linux.numero(posicao)


def _sem_permissao() -> str:
    """No Mac, o motivo se o macOS não liberou a câmera (e o pedido, na primeira vez). "" no Windows."""
    if sys.platform != "darwin":
        return ""
    from jarvis import camera_mac
    return camera_mac.garantir()


def _enumerar() -> list[str]:
    if sys.platform == "darwin":
        from jarvis import camera_mac
        return camera_mac.listar()
    if sys.platform != "win32":
        from jarvis import camera_linux
        return camera_linux.listar()
    from ctypes import POINTER, c_ulong, c_void_p, cast, HRESULT
    import comtypes
    from comtypes import COMMETHOD, GUID, IUnknown
    from comtypes.automation import VARIANT
    from comtypes.persist import IPropertyBag

    class IMoniker(IUnknown):
        _iid_ = GUID("{0000000f-0000-0000-C000-000000000046}")
        # Só a ordem importa até BindToStorage; os métodos antes dele não são chamados.
        _methods_ = [COMMETHOD([], HRESULT, "GetClassID", (["in"], c_void_p, "a")),
                     COMMETHOD([], HRESULT, "IsDirty"),
                     COMMETHOD([], HRESULT, "Load", (["in"], c_void_p, "a")),
                     COMMETHOD([], HRESULT, "Save", (["in"], c_void_p, "a"), (["in"], c_ulong, "b")),
                     COMMETHOD([], HRESULT, "GetSizeMax", (["in"], c_void_p, "a")),
                     COMMETHOD([], HRESULT, "BindToObject", (["in"], c_void_p, "a"), (["in"], c_void_p, "b"),
                               (["in"], c_void_p, "c"), (["in"], c_void_p, "d")),
                     COMMETHOD([], HRESULT, "BindToStorage", (["in"], c_void_p, "pbc"), (["in"], c_void_p, "esquerda"),
                               (["in"], POINTER(GUID), "riid"), (["out"], POINTER(c_void_p), "ppv"))]

    class IEnumMoniker(IUnknown):
        _iid_ = GUID("{00000102-0000-0000-C000-000000000046}")
        _methods_ = [COMMETHOD([], HRESULT, "Next", (["in"], c_ulong, "celt"), (["out"], POINTER(POINTER(IMoniker)), "item"),
                               (["out"], POINTER(c_ulong), "pegos"))]

    class ICreateDevEnum(IUnknown):
        _iid_ = GUID("{29840822-5B84-11D0-BD3B-00A0C911CE86}")
        _methods_ = [COMMETHOD([], HRESULT, "CreateClassEnumerator", (["in"], POINTER(GUID), "categoria"),
                               (["out"], POINTER(POINTER(IEnumMoniker)), "lista"), (["in"], c_ulong, "flags"))]

    nomes: list[str] = []
    comtypes.CoInitialize()
    try:
        fabrica = comtypes.CoCreateInstance(GUID("{62BE5D10-60EB-11d0-BD3B-00A0C911CE86}"), interface=ICreateDevEnum)
        lista = fabrica.CreateClassEnumerator(GUID("{860BB310-5D01-11d0-BD3B-00A0C911CE86}"), 0)
        if not lista:
            return nomes
        while True:
            item, pegos = lista.Next(1)
            if not pegos or not item:
                break
            bolsa = cast(item.BindToStorage(None, None, IPropertyBag._iid_), POINTER(IPropertyBag))
            try:
                nomes.append(str(bolsa.Read("FriendlyName", VARIANT(), None)))
            except Exception:
                nomes.append(f"Câmera {len(nomes)}")
        del lista, fabrica
    finally:
        comtypes.CoUninitialize()
    return nomes


def listar() -> list[str]:
    """Os nomes das câmeras, na ordem em que o sistema as numera. Roda numa thread própria: o COM é por thread."""
    saida: list[list[str]] = [[]]

    def rodar():
        try:
            saida[0] = _enumerar()
        except Exception as exc:
            print(f"[Câmera] não consegui listar as câmeras: {exc}")

    t = threading.Thread(target=rodar, daemon=True, name="camera-lista")
    t.start()
    t.join(10)
    return saida[0]


def preferida() -> str:
    return str(_config().get("nome") or "").strip()


def _config() -> dict:
    from jarvis import ajustes
    cfg = ajustes.carregar()
    camera = cfg.get("camera") if isinstance(cfg.get("camera"), dict) else {}
    return {**camera, "permitida": bool((cfg.get("privacidade") or {}).get("camera", True))}


def ritmo() -> tuple[float, float]:
    """(segundos entre quadros mandados à voz, minutos até a câmera fechar sozinha)."""
    cfg = _config()
    try:
        segundos = min(10.0, max(0.5, float(cfg.get("segundos_por_quadro") or 1)))
        minutos = min(60.0, max(0.5, float(cfg.get("minutos") or 5)))
    except (TypeError, ValueError):
        segundos, minutos = 1.0, 5.0
    return segundos, minutos


def escolher() -> tuple[int, str]:
    """(número, nome) da câmera a usar. (-1, "") quando não há câmera."""
    nomes = listar()
    if not nomes:
        return -1, ""
    alvo = preferida().lower()
    if alvo:
        for i, nome in enumerate(nomes):
            if alvo in nome.lower():
                return _numero(i), nome
    for i, nome in enumerate(nomes):
        if not any(e in nome.lower() for e in _EVITAR):
            return _numero(i), nome
    return _numero(0), nomes[0]


def virtual(nome: str) -> bool:
    return any(e in nome.lower() for e in _EVITAR)


def pendencia() -> tuple[str, list[str]]:
    """Por que a voz precisa perguntar antes de abrir, e as câmeras do Windows.

    "" quando dá para abrir direto: há favorita, ela está ligada no computador e
    a câmera está liberada nos ajustes. Os outros motivos: "sem_camera",
    "sem_favorita", "favorita_sumiu", "desligada".
    """
    nomes = listar()
    if not nomes:
        return "sem_camera", nomes
    alvo = preferida().lower()
    if not alvo:
        return "sem_favorita", nomes
    if not any(alvo in n.lower() for n in nomes):
        return "favorita_sumiu", nomes
    if not _config()["permitida"]:
        return "desligada", nomes
    return "", nomes


def _simples(texto: str) -> str:
    import unicodedata
    texto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in texto if c.isalnum())


def definir(escolha: str) -> str:
    """Grava a câmera favorita (nome ou posição na lista, começando em 1) e libera a câmera.

    Escolher a câmera em voz alta é o pedido para usá-la, por isso o ajuste
    "Usar a câmera" volta a ligar. Devolve o nome completo; levanta SemCamera.
    """
    nomes = listar()
    if not nomes:
        raise SemCamera(f"Nenhuma câmera encontrada no {_SISTEMA}.")
    pedido = str(escolha or "").strip()
    achada = ""
    if pedido.isdigit() and 1 <= int(pedido) <= len(nomes):
        achada = nomes[int(pedido) - 1]
    elif _simples(pedido):
        p = _simples(pedido)
        achada = next((n for n in nomes if _simples(n) == p), "") \
            or next((n for n in nomes if p in _simples(n) or _simples(n) in p), "")
    if not achada:
        raise SemCamera(f"Não achei a câmera \"{pedido}\". As câmeras do {_SISTEMA} são: {', '.join(nomes)}.")
    from jarvis import ajustes
    ajustes.salvar({"camera": {"nome": achada}, "privacidade": {"camera": True}})
    print(f"[Câmera] favorita: {achada}")
    return achada


def _iriun_aberto() -> bool:
    import psutil
    return any((p.info["name"] or "").lower().startswith("iriunwebcam") for p in psutil.process_iter(["name"]))


def _abrir_iriun() -> bool:
    """O programa da Iriun no computador precisa estar aberto para a imagem do celular chegar."""
    if _iriun_aberto():
        return True
    for exe in _IRIUN:
        if exe.is_file():
            subprocess.Popen([str(exe)], cwd=str(exe.parent), creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
            for _ in range(20):
                time.sleep(0.5)
                if _iriun_aberto():
                    time.sleep(2.0)       # o celular leva um instante para reconectar
                    return True
    return False


class SemCamera(RuntimeError):
    pass


def _jpeg(quadro, largura: int, qualidade: int) -> bytes:
    import cv2
    alto, largo = quadro.shape[:2]
    if largo > largura:
        quadro = cv2.resize(quadro, (largura, int(alto * largura / largo)), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", quadro, [cv2.IMWRITE_JPEG_QUALITY, qualidade])[1].tobytes()


class AoVivo:
    """A câmera aberta: um só dono do aparelho. A tela recebe a prévia, a voz pega o quadro mais recente.

    A Iriun e as câmeras de notebook não aceitam dois programas (nem duas aberturas
    do mesmo programa) ao mesmo tempo; por isso a foto sai daqui e não de uma
    segunda abertura.
    """

    def __init__(self):
        self._parar = threading.Event()
        self._pronto = threading.Event()
        self._trocar = threading.Event()
        self._trava = threading.Lock()
        self._quadro = None
        self._thread: threading.Thread | None = None
        self._previa = None
        self._fim = None
        self._ouvintes: list = []
        self.nome = ""
        self.erro = ""
        self.aberta_em = 0.0
        # Com a câmera aberta para a voz, ela recebe um quadro a cada instante (custa tokens) e fecha
        # sozinha em minutos. O holograma abre a câmera só para a mão: aí a voz não recebe quadros.
        self.para_voz = True

    def ativa(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._parar.is_set())

    def iniciar(self, previa=None, fim=None, para_voz: bool = True) -> None:
        """previa(jpeg) recebe uns 30 quadros por segundo para a tela; fim() quando a câmera fecha.

        Já aberta (pelo holograma, por exemplo), só passa a servir também a quem pediu agora.
        """
        if self.ativa():
            if previa is not None:
                self._previa, self._fim = previa, fim
            if para_voz and not self.para_voz:
                self.para_voz, self.aberta_em = True, time.monotonic()
            return
        self._parar.clear()
        self._pronto.clear()
        self.erro, self.aberta_em = "", time.monotonic()
        self._previa, self._fim, self.para_voz = previa, fim, bool(para_voz)
        with self._trava:
            self._quadro = None
        self._thread = threading.Thread(target=self._rodar, daemon=True, name="camera-ao-vivo")
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()

    def trocar(self) -> bool:
        """A câmera escolhida mudou nos ajustes: aberta, ela fecha a antiga e abre a nova sem avisar
        quem está ouvindo (holograma, mãos, voz continuam). Devolve True se estava aberta."""
        if not self.ativa():
            return False
        self._trocar.set()
        return True

    def liberar_voz(self) -> bool:
        """'Fecha a câmera' com o holograma usando: a voz e a prévia do HUD param, a câmera segue.

        Devolve True quando a câmera continuou aberta para outro ouvinte.
        """
        if not self._ouvintes or not self.ativa():
            self.parar()
            return False
        fim, self._previa, self._fim, self.para_voz = self._fim, None, None, False
        if fim:
            try:
                fim()
            except Exception:
                pass
        return True

    def ouvir(self, fn) -> None:
        """fn(quadro_bgr) a cada quadro lido, na thread da câmera. Rápido, sem tocar em widget."""
        if fn not in self._ouvintes:
            self._ouvintes.append(fn)

    def soltar(self, fn) -> None:
        if fn in self._ouvintes:
            self._ouvintes.remove(fn)

    def ouvintes(self) -> int:
        return len(self._ouvintes)

    def _rodar(self) -> None:
        import cv2
        import numpy as np
        cap = None
        try:
            while True:
                self._trocar.clear()
                if not self._abrir_e_ler(cv2, np):
                    break
                # Troca de câmera pedida nos ajustes: solta a antiga e abre a nova.
                print(f"[Câmera] trocando de {self.nome} para {escolher()[1]}", flush=True)
                self._pronto.clear()
                with self._trava:
                    self._quadro = None
        except Exception as exc:
            self.erro = f"A câmera falhou: {exc}"
            print(f"[Câmera] {exc}")
        finally:
            self._parar.set()
            fim, self._fim, self._previa = self._fim, None, None
            if fim:
                try:
                    fim()
                except Exception:
                    pass

    def _abrir_e_ler(self, cv2, np) -> bool:
        """Abre a câmera escolhida e lê até parar. True quando saiu para trocar de câmera."""
        cap = None
        try:
            if not _config()["permitida"]:
                self.erro = "A câmera está desligada nos ajustes de privacidade do Jarvis."
                return False
            indice, self.nome = escolher()
            if indice < 0:
                self.erro = f"Nenhuma câmera encontrada no {_SISTEMA}."
                return False
            motivo = _sem_permissao()
            if motivo:
                self.erro = motivo
                return False
            iriun = "iriun" in self.nome.lower()
            if iriun and not _abrir_iriun():
                self.erro = "A Iriun Webcam não está instalada neste computador."
                return False
            cap = cv2.VideoCapture(indice, _backend(cv2))
            if not cap.isOpened():
                self.erro = f"A câmera {self.nome} não abriu. Outro programa pode estar usando."
                return False
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            lidos, ultima_previa = 0, 0.0
            while not self._parar.is_set():
                if self._trocar.is_set():
                    return True
                ok, quadro = cap.read()
                if not ok or quadro is None:
                    if self._parar.wait(0.05):
                        break
                    continue
                lidos += 1
                with self._trava:
                    self._quadro = quadro
                # A Iriun sem o celular conectado manda imagem preta: não é imagem para mostrar à voz.
                if lidos >= 5 and float(np.mean(quadro)) > 12:
                    self._pronto.set()
                    self.erro = ""
                elif lidos >= 5 and not self._pronto.is_set():
                    self.erro = (f"A imagem da câmera {self.nome} está preta."
                                 + (" Abra o aplicativo Iriun no celular, na mesma rede do computador." if iriun else ""))
                for ouvinte in list(self._ouvintes):
                    try:
                        ouvinte(quadro)
                    except Exception:
                        pass
                agora = time.monotonic()
                previa = self._previa
                if previa and agora - ultima_previa >= 0.033:
                    ultima_previa = agora
                    try:
                        previa(_jpeg(quadro, 960, 65))
                    except Exception:
                        pass
            return False
        finally:
            if cap is not None:
                cap.release()

    def foto(self, espera: float = 8.0, largura: int = 1280, qualidade: int = 82) -> tuple[bytes, str, str]:
        """O quadro mais recente, em JPEG. Espera a câmera acordar; levanta SemCamera com o motivo."""
        fim = time.monotonic() + espera
        while time.monotonic() < fim:
            if self._pronto.wait(0.1):
                break
            if not self.ativa():
                break
        with self._trava:
            quadro = self._quadro
        if not self._pronto.is_set() or quadro is None:
            raise SemCamera(self.erro or "A câmera não mandou imagem a tempo.")
        return _jpeg(quadro, largura, qualidade), "image/jpeg", self.nome

    def quadro_bgr(self):
        """O quadro mais recente como o OpenCV entrega, ou None."""
        if not self._pronto.is_set():
            return None
        with self._trava:
            return None if self._quadro is None else self._quadro.copy()

    def recente(self, largura: int = 768, qualidade: int = 70) -> bytes | None:
        """Quadro pequeno para mandar à voz sem esperar; None se a câmera ainda não tem imagem boa."""
        if not self._pronto.is_set():
            return None
        with self._trava:
            quadro = self._quadro
        return None if quadro is None else _jpeg(quadro, largura, qualidade)


ao_vivo = AoVivo()


def escolher_nos_ajustes(nome: str) -> dict:
    """Tela de ajustes: grava a câmera escolhida ("" = automática) e troca a que está aberta."""
    from jarvis import ajustes
    nome = str(nome or "").strip()
    if nome:
        nome = definir(nome)   # confere que existe e libera o uso da câmera
    else:
        ajustes.salvar({"camera": {"nome": ""}})
    trocou = ao_vivo.trocar()
    return {"ok": True, "favorita": nome, "trocou_ao_vivo": trocou, "em_uso": escolher()[1]}


def foto_de_teste() -> tuple[bytes, str]:
    """(jpeg, nome) da câmera escolhida, para conferir nos ajustes. Aberta, usa o quadro dela."""
    if ao_vivo.ativa():
        jpeg, _mime, nome = ao_vivo.foto(espera=6.0, largura=640, qualidade=75)
        return jpeg, nome
    jpeg, _mime, nome = capturar(640, 360, 75)
    return jpeg, nome


def capturar(largura: int = 1280, altura: int = 720, qualidade: int = 82) -> tuple[bytes, str, str]:
    """(jpeg, mime, nome da câmera). Levanta SemCamera com o motivo em português."""
    import cv2
    import numpy as np
    indice, nome = escolher()
    if indice < 0:
        raise SemCamera(f"Nenhuma câmera encontrada no {_SISTEMA}.")
    if "iriun" in nome.lower() and not _abrir_iriun():
        raise SemCamera("A Iriun Webcam não está instalada neste computador.")
    motivo = _sem_permissao()
    if motivo:
        raise SemCamera(motivo)
    cap = cv2.VideoCapture(indice, _backend(cv2))
    try:
        if not cap.isOpened():
            raise SemCamera(f"A câmera {nome} não abriu. Outro programa pode estar usando.")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, largura)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, altura)
        quadro = None
        fim = time.monotonic() + 4.0
        # As primeiras imagens chegam escuras ou repetidas enquanto a câmera ajusta a exposição.
        lidos = 0
        while time.monotonic() < fim:
            ok, q = cap.read()
            if ok and q is not None:
                quadro, lidos = q, lidos + 1
                if lidos >= 8 and float(np.mean(q)) > 12:
                    break
    finally:
        cap.release()
    if quadro is None:
        raise SemCamera(f"A câmera {nome} não mandou imagem."
                        + (" Abra o aplicativo Iriun no celular, na mesma rede do computador." if "iriun" in nome.lower() else ""))
    if float(np.mean(quadro)) <= 12:
        raise SemCamera(f"A imagem da câmera {nome} está preta."
                        + (" Abra o aplicativo Iriun no celular, na mesma rede do computador." if "iriun" in nome.lower() else ""))
    from PIL import Image
    img = Image.fromarray(cv2.cvtColor(quadro, cv2.COLOR_BGR2RGB))
    img.thumbnail((largura, altura))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=qualidade)
    return buf.getvalue(), "image/jpeg", nome

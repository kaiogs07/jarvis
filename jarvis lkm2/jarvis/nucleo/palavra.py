"""A palavra "Jarvis" ouvida neste computador, sem nuvem, enquanto ele está em espera ou mudo.

O som vira um espectro (32 faixas a cada 10 ms); o voz_base.onnx, do Google (speech_embedding, Apache 2.0), resume
cada 775 ms dele em 96 números; e o jarvis.onnx, treinado para este aplicativo, olha os últimos 16 resumos e dá a
nota. Os três passos vêm no aplicativo: nada é instalado nem baixado. Quem treinou o seu próprio jarvis.onnx por cima
da mesma base pode apontar o arquivo em dados/ajustes.json ("palavra": {"modelo": "/pasta/arquivo.onnx"}).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

_PASTA = Path(__file__).resolve().parents[1] / "recursos" / "palavra"
_BASE = _PASTA / "voz_base.onnx"
_PADRAO = _PASTA / "jarvis.onnx"
_MARCA = "jarvis-voz-1"   # o que um modelo próprio traz nos metadados para dizer que nasceu desta base

LIMIAR = 0.5
_NOTA_QUE_INTERESSA = 0.1
_TAXA = 16_000
_FATIA = 1280             # o modelo só dá nota nova a cada 80 ms
_FILA = 32                # blocos do microfone, cerca de 2 s
_ATRASO_MAXIMO = 2.0      # a palavra dura cerca de 1 s: cortar antes disso a deixaria pela metade
_INTERVALO = 0.4          # depois de uma parada, o que o modelo guardava é de outra conversa

# Há microfones que entregam a fala a uns 3% da escala, baixo demais para o modelo.
_PICO_ALVO = 9000.0
_GANHO_MAXIMO = 20.0
_PICO_SILENCIO = 150.0
_QUEDA_DO_PICO = 0.97     # por fatia

_ERRO_REPETIDO = 10.0     # segundos entre duas linhas do mesmo erro


# ── o que há no disco ────────────────────────────────────────────────────────────

def _escolhido() -> str:
    from jarvis.ajustes import carregar
    return str((carregar().get("palavra") or {}).get("modelo") or "").strip()


def _arquivo(escolha: str) -> Path | None:
    """O modelo da palavra. Um nome qualquer é o que vem no aplicativo; um .onnx é o da pessoa, se estiver neste computador."""
    if not escolha.lower().endswith(".onnx"):
        return _PADRAO
    if "://" in escolha or escolha.startswith(("\\\\", "//")):
        return None
    caminho = Path(escolha).expanduser()
    return caminho if caminho.is_file() else None


def pronto() -> bool:
    """Dá para ouvir a palavra já? Só olha o disco."""
    try:
        arquivo = _arquivo(_escolhido())
        return arquivo is not None and arquivo.is_file() and _BASE.is_file()
    except Exception:
        return False


def instalar(log=print, avisar=None) -> tuple[bool, str]:
    """Confere se está tudo no lugar. Devolve (deu certo, frase para o usuário). Nada vem da internet."""
    if pronto():
        log("Palavra de ativação pronta.")
        return True, "Palavra de ativação pronta."
    try:
        proprio = _arquivo(_escolhido()) is None
    except Exception as exc:
        print(f"[Palavra] ajustes: {type(exc).__name__}: {exc}")
        return False, "não consegui ler os ajustes da palavra de ativação."
    if proprio:
        return False, "o arquivo .onnx indicado nos ajustes não existe neste computador."
    return False, "faltam arquivos do Jarvis. Instale de novo, por cima; o que é seu continua guardado."


# ── a conta ──────────────────────────────────────────────────────────────────────

class _Modelo:
    """Recebe 80 ms de som por vez e devolve a nota da palavra, lembrando dos últimos 2 segundos."""

    _JANELA, _PULO, _FFT, _FAIXAS = 400, 160, 512, 32      # 25 ms de som a cada 10 ms
    _QUADROS, _VETORES = 76, 16

    def __init__(self, palavra: Path, base: Path = _BASE):
        import onnxruntime
        opcoes = onnxruntime.SessionOptions()
        opcoes.intra_op_num_threads = opcoes.inter_op_num_threads = 1
        abrir = lambda arquivo: onnxruntime.InferenceSession(  # noqa: E731
            str(arquivo), opcoes, providers=["CPUExecutionProvider"])
        self._cabeca = abrir(palavra)
        if self._cabeca.get_modelmeta().custom_metadata_map.get("base") != _MARCA:
            raise RuntimeError("esse modelo foi treinado sobre outra base e não serve aqui")
        self._base = abrir(base)
        self._pesos = self._faixas()
        self._curva = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(self._JANELA) / self._JANELA)).astype(np.float32)
        self.reset()

    @classmethod
    def _faixas(cls) -> np.ndarray:
        """Os triângulos que juntam as frequências de 60 a 3800 Hz em 32 faixas, na escala mel."""
        def mel(hertz):
            return 1127.0 * np.log1p(np.asarray(hertz, np.float64) / 700.0)

        frequencias = mel(np.arange(1, cls._FFT // 2 + 1) * _TAXA / cls._FFT)[:, None]
        bordas = np.linspace(mel(60.0), mel(3800.0), cls._FAIXAS + 2)
        esquerda, centro, direita = bordas[:-2], bordas[1:-1], bordas[2:]
        pesos = np.maximum(0, np.minimum((frequencias - esquerda) / (centro - esquerda),
                                         (direita - frequencias) / (direita - centro)))
        return np.vstack([np.zeros((1, cls._FAIXAS)), pesos]).astype(np.float32)

    def reset(self) -> None:
        self._som = np.zeros(self._JANELA - self._PULO, np.float32)
        self._espectro = np.full((self._QUADROS, self._FAIXAS), np.log(1e-3), np.float32)
        self._vetores = np.repeat(self._resumo(), self._VETORES, axis=0)

    def _resumo(self) -> np.ndarray:
        return self._base.run(None, {"x": self._espectro[None, :, :, None]})[0].reshape(1, 96)

    def predict(self, fatia: np.ndarray) -> dict[str, float]:
        """`fatia` são 1280 amostras int16."""
        som = np.concatenate((self._som, fatia.astype(np.float32) / 32768))
        self._som = som[-self._som.size:]
        quadros = np.lib.stride_tricks.sliding_window_view(som, self._JANELA)[::self._PULO] * self._curva
        novo = np.log(np.abs(np.fft.rfft(quadros, self._FFT)).astype(np.float32) @ self._pesos + 1e-3)
        self._espectro = np.concatenate((self._espectro, novo))[-self._QUADROS:].astype(np.float32)
        self._vetores = np.concatenate((self._vetores, self._resumo()))[-self._VETORES:]
        return {"jarvis": float(self._cabeca.run(None, {"x": self._vetores[None]})[0].reshape(-1)[0])}


# ── escuta ───────────────────────────────────────────────────────────────────────

class Detector:
    """Chama `ao_ouvir()` na thread própria quando a palavra é dita."""

    def __init__(self, ao_ouvir, limiar: float = LIMIAR, log=print, avisar=None, modelo: str | None = None):
        self._ao_ouvir = ao_ouvir
        self._limiar = limiar
        self._log = log
        self._avisar = avisar
        self._modelo = modelo
        self._partida = threading.Lock()     # quem chega com o modelo carregando espera este mesmo
        self._escuta: _Escuta | None = None

    @property
    def pronto(self) -> bool:
        escuta = self._escuta
        return escuta is not None and escuta.ouvindo

    def iniciar(self) -> bool:
        """Carrega o modelo e começa a ouvir. Bloqueia por alguns segundos na primeira vez."""
        with self._partida:
            if self.pronto:
                return True
            if self._escuta and not self._escuta.encerrar():
                self._log("a escuta anterior ainda não terminou; tente de novo em instantes")
                return False
            try:
                modelo = _carregar(self._modelo or _escolhido())
            except Exception as exc:
                self._log(f"a palavra de ativação não carregou: {exc}")
                if self._avisar:
                    self._avisar("A palavra de ativação não está disponível. Dá para me acordar pelo botão.")
                return False
            self._escuta = _Escuta(modelo, self._limiar, self._ao_ouvir, self._log)
            self._escuta.start()
            return True

    def parar(self) -> None:
        with self._partida:
            if self._escuta:
                self._escuta.encerrar()

    def alimentar(self, quadro) -> None:
        """Recebe um bloco int16 do microfone, na thread de áudio. Copia e volta."""
        escuta = self._escuta
        if escuta is None or not escuta.ouvindo:
            return
        try:
            escuta.guardar(np.array(quadro, dtype=np.int16).reshape(-1))
        except (TypeError, ValueError):
            pass


def _carregar(escolha: str) -> _Modelo:
    arquivo = _arquivo(escolha)
    if arquivo is None or not arquivo.is_file() or not _BASE.is_file():
        raise RuntimeError(f"faltam arquivos do modelo {escolha or 'da palavra'}")
    return _Modelo(arquivo)


class _Escuta(threading.Thread):
    """Uma sessão de escuta: junta os blocos em fatias de 80 ms, nivela o volume e pergunta ao modelo."""

    def __init__(self, modelo, limiar: float, ao_ouvir, log):
        super().__init__(name="palavra", daemon=True)
        self._modelo = modelo
        self._limiar = limiar
        self._ao_ouvir = ao_ouvir
        self._log = log
        self._fila: deque[tuple[float, np.ndarray]] = deque(maxlen=_FILA)
        self._chegou = threading.Event()
        self._fim = False
        self._resto = np.zeros(0, dtype=np.int16)
        self._pico = 0.0
        self._ultimo: float | None = None    # quando chegou o bloco anterior
        self._ouviu = False                  # uma palavra dita dá nota alta em várias fatias seguidas
        self._erros: dict[str, float] = {}

    def guardar(self, som: np.ndarray) -> None:
        self._fila.append((time.monotonic(), som))
        self._chegou.set()

    @property
    def ouvindo(self) -> bool:
        return self.is_alive() and not self._fim

    def encerrar(self) -> bool:
        """True se a thread acabou. Chamado de dentro de ao_ouvir, ela acaba assim que ele voltar."""
        self._fim = True
        self._chegou.set()
        if threading.current_thread() is self:
            return True
        self.join(5)
        return not self.is_alive()

    def run(self) -> None:
        while not self._fim:
            self._chegou.wait()
            self._chegou.clear()
            while self._fila and not self._fim:
                try:
                    self._receber(*self._fila.popleft())
                except Exception as exc:
                    self._falhou(exc)
        self._modelo = None

    def _receber(self, quando: float, som: np.ndarray) -> None:
        if self._resto.size + som.size * (len(self._fila) + 1) > _ATRASO_MAXIMO * _TAXA:
            blocos = [som]
            while self._fila:
                quando, som = self._fila.popleft()
                blocos.append(som)
            som = np.concatenate(blocos)[-_FATIA:]
            self._recomecar()
        elif self._ultimo is not None and quando - self._ultimo > _INTERVALO:
            self._recomecar()
        self._ultimo = quando
        self._resto = np.concatenate((self._resto, som))
        while self._resto.size >= _FATIA and not self._fim:
            fatia, self._resto = self._resto[:_FATIA], self._resto[_FATIA:]
            ouviu, antes = self._nota(fatia) >= self._limiar, self._ouviu
            self._ouviu = ouviu
            if ouviu and not antes:
                self._fila.clear()
                self._resto = self._resto[:0]
                self._ao_ouvir()

    def _recomecar(self) -> None:
        self._resto = self._resto[:0]
        self._ouviu = False
        self._modelo.reset()

    def _nota(self, fatia: np.ndarray) -> float:
        amostras = fatia.astype(np.float32)
        self._pico = max(float(np.abs(amostras).max()), self._pico * _QUEDA_DO_PICO)
        if self._pico > _PICO_SILENCIO:
            amostras *= min(_GANHO_MAXIMO, max(1.0, _PICO_ALVO / self._pico))
        notas = self._modelo.predict(np.clip(np.rint(amostras), -32768, 32767).astype(np.int16))
        nota = max(notas.values(), default=0.0)
        if nota >= _NOTA_QUE_INTERESSA:
            # A voz reconhece a linha pelo começo "score" e a grava no diagnóstico.
            self._log(f"score {nota:.2f} pico {self._pico:.0f}")
        return nota

    def _falhou(self, exc: Exception) -> None:
        tipo, agora = type(exc).__name__, time.monotonic()
        if agora - self._erros.get(tipo, -_ERRO_REPETIDO) >= _ERRO_REPETIDO:
            self._erros[tipo] = agora
            try:
                self._log(f"erro ao ouvir a palavra: {tipo}: {exc}")
            except Exception:
                pass          # um registro que falha não pode calar a escuta

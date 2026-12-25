"""Microfones e alto-falantes que funcionam de verdade, e o índice de cada um para o sounddevice.

A lista crua repete o mesmo aparelho em cada sistema de som do computador, com apelidos do padrão
no meio, e no Windows há sistema que abre e não toca. Aqui sai uma lista curta, de um sistema só por
direção, já provado. O que se guarda nos ajustes é o nome; o índice muda a cada partida.
"""

from __future__ import annotations

import gc
import re
import threading
import time
from collections.abc import Iterator
from typing import NamedTuple

from jarvis import plataforma

PADRAO_DO_SISTEMA = "Padrão do sistema"
_SEM_ESCOLHA = {"", PADRAO_DO_SISTEMA.casefold(), "system default"}   # o último é o rótulo que já foi gravado em inglês

_TIPOS = ("input", "output")
_BLOCO = 1024
_CORTE_DO_MME = 30        # o MME corta os nomes em 31 letras; daí para cima o nome pode estar incompleto

_PROVA_SAIDA = 0.6        # segundos de silêncio escritos
_PROVA_ENTRADA = 0.35     # segundos ouvidos
_SAIDA_MUDA = 0.5         # a escrita que volta antes desta fração do tempo não tocou
_ENTRADA_MUDA = 0.3       # fração das amostras esperadas

# Apelidos do padrão no Windows. O MME põe " - Input" no mapeador em qualquer idioma.
_APELIDO_WINDOWS = re.compile(
    r"microsoft.* - (input|output)$|sound ?mapper|mapeador de so|asignador de sonido"
    r"|^primary sound|^(driver|controlador) (de som )?prim[áa]rio", re.I)
_ROTA_ALSA = re.compile(r"(default|sysdefault|dmix|dsnoop|null|samplerate|speexrate|lavrate|upmix|vdownmix|surround\d+)"
                        r"([:,].*)?", re.I)


class _Aparelho(NamedTuple):
    indice: int
    nome: str
    canais: dict[str, int]
    sistema: str          # nome do sistema de som em minúsculas; vazio se não deu para ler
    padrao: bool          # é o que o próprio sistema de som dá como padrão


class _Foto(NamedTuple):
    aparelhos: list[_Aparelho]
    listas: dict[str, list[str]]
    usados: dict[str, str | None]     # o sistema de som de cada direção; None = todos juntos


def _preferencia() -> tuple[str, ...]:
    if plataforma.WINDOWS:
        return "directsound", "mme", "wasapi"
    if plataforma.MAC:
        return ("core audio",)
    return "pulse", "pipewire", "jack", "alsa"


# ── leitura da placa ─────────────────────────────────────────────────────────────

def _ler_aparelhos(sd) -> list[_Aparelho]:
    try:
        sistemas = [dict(s) for s in sd.query_hostapis()]
    except Exception as exc:
        print(f"[Som] não li os sistemas de som, sigo com todos juntos: {exc}")
        sistemas = []
    aparelhos = []
    for indice, bruto in enumerate(sd.query_devices()):
        numero = bruto.get("hostapi", -1)
        dono = sistemas[numero] if 0 <= numero < len(sistemas) else {}
        aparelhos.append(_Aparelho(
            indice, str(bruto.get("name") or "").strip(),
            {t: int(bruto.get(f"max_{t}_channels") or 0) for t in _TIPOS},
            str(dono.get("name") or "").lower(),
            indice in (dono.get("default_input_device"), dono.get("default_output_device"))))
    return aparelhos


def _apelido(aparelho: _Aparelho) -> bool:
    """O item é só outro nome para o padrão do sistema, ou uma rota interna."""
    if plataforma.WINDOWS:
        # Em outros idiomas: o padrão do DirectSound é o apelido, e só ele não tem a placa entre parênteses.
        sem_placa = "directsound" in aparelho.sistema and aparelho.padrao and "(" not in aparelho.nome
        return sem_placa or bool(_APELIDO_WINDOWS.search(aparelho.nome))
    return plataforma.LINUX and "alsa" in aparelho.sistema and bool(_ROTA_ALSA.fullmatch(aparelho.nome))


def _utilizaveis(aparelhos: list[_Aparelho], tipo: str, sistema: str | None = None) -> list[_Aparelho]:
    return [a for a in aparelhos if a.nome and a.canais[tipo] > 0 and not _apelido(a)
            and (sistema is None or sistema in a.sistema)]


def _nome_inteiro(nome: str, aparelhos: list[_Aparelho]) -> str:
    if len(nome) < _CORTE_DO_MME:
        return nome
    return max((a.nome for a in aparelhos if a.nome.startswith(nome)), key=len)


def _mesmo_nome_cortado(a: str, b: str) -> bool:
    curto, longo = sorted((a, b), key=len)
    return len(curto) >= _CORTE_DO_MME and longo.startswith(curto)


# ── provas ───────────────────────────────────────────────────────────────────────

def _abrir(sd, indice: int, tipo: str, taxa: int, ao_ouvir=lambda *_: None):
    """Abre do mesmo jeito que a voz: microfone por callback, alto-falante por escrita que bloqueia."""
    comum = {"device": indice, "samplerate": taxa, "channels": 1, "dtype": "int16", "blocksize": _BLOCO}
    if tipo == "input":
        return sd.InputStream(callback=ao_ouvir, **comum)
    return sd.RawOutputStream(**comum)


def _abre(sd, aparelho: _Aparelho, tipo: str, taxa: int) -> bool:
    if plataforma.MAC:
        # Abrir para conferir acende o aviso de microfone e joga os AirPods no modo de chamada.
        # O Core Audio converte a taxa sozinho.
        return True
    try:
        _abrir(sd, aparelho.indice, tipo, taxa).close()
        return True
    except Exception:
        return False


def _transporta(sd, aparelho: _Aparelho, tipo: str, taxa: int) -> bool:
    """O som passa de verdade? Erro sobe para quem chamou: aparelho ocupado agora não é aparelho mudo."""
    ouvidas = 0

    def contar(_dados, quadros, *_):
        nonlocal ouvidas
        ouvidas += quadros

    fluxo = _abrir(sd, aparelho.indice, tipo, taxa, contar)
    try:
        fluxo.start()
        if tipo == "input":
            time.sleep(_PROVA_ENTRADA)
            return ouvidas > _ENTRADA_MUDA * _PROVA_ENTRADA * taxa
        antes = time.monotonic()
        fluxo.write(bytes(2 * round(_PROVA_SAIDA * taxa)))
        return time.monotonic() - antes > _SAIDA_MUDA * _PROVA_SAIDA
    finally:
        fluxo.close()


def _ha_fluxo_aberto(sd) -> bool:
    """Reiniciar o PortAudio derruba todo fluxo do aplicativo, e a voz e a reunião abrem os seus por conta própria."""
    classes = (sd.InputStream, sd.RawInputStream, sd.OutputStream, sd.RawOutputStream)
    # Sem `closed` é um fluxo que outra thread está abrindo neste instante.
    return any(isinstance(o, classes) and not getattr(o, "closed", False) for o in gc.get_objects())


# ── a lista guardada ─────────────────────────────────────────────────────────────

class _Catalogo:
    def __init__(self):
        self._dados = threading.Lock()       # curta: taxas, foto e provas
        self._vez = threading.Lock()         # longa: uma enumeração por vez
        self._taxas = {"input": 16_000, "output": 24_000}
        self._foto: _Foto | None = None
        self._provas: dict[tuple[str, str], bool] = {}
        self._feitas = 0
        self._aquecendo: threading.Thread | None = None

    def configurar(self, taxa_entrada: int, taxa_saida: int) -> None:
        with self._dados:
            # Objetos novos: a enumeração em curso percebe a troca e não guarda o que mediu na taxa antiga.
            self._taxas = {"input": int(taxa_entrada), "output": int(taxa_saida)}
            self._provas = {}
            self._foto = None

    def aquecer(self) -> None:
        with self._dados:
            if self._foto or (self._aquecendo and self._aquecendo.is_alive()):
                return
            self._aquecendo = threading.Thread(target=self.foto, name="som-aquecer", daemon=True)
            self._aquecendo.start()

    def foto(self, tipo: str = "input", atualizar: bool = False) -> _Foto | None:
        """A lista guardada, montada se ainda não existe. None se a placa não respondeu."""
        chegada = self._feitas
        if not atualizar and self._serve(tipo):
            return self._foto
        with self._vez:
            if (self._foto and self._feitas != chegada) or (not atualizar and self._serve(tipo)):
                return self._foto            # alguém acabou de montar enquanto esta chamada esperava
            try:
                self._montar(atualizar)
            except Exception as exc:
                print(f"[Som] não consegui listar os aparelhos: {exc}")
                self._foto = None
            self._feitas += 1
            return self._foto

    def _serve(self, tipo: str) -> bool:
        """Lista vazia não vale como resposta guardada: pode ter sido uma falha de momento."""
        foto = self._foto
        return foto is not None and bool(foto.listas[tipo])

    def _montar(self, reler: bool) -> None:
        import sounddevice as sd
        if reler and _ha_fluxo_aberto(sd):
            if self._foto:
                return
        elif reler or not getattr(sd, "_initialized", True):
            # O PortAudio só enxerga o fone plugado depois da partida quando recomeça.
            if sd._initialized:
                sd._terminate()
            sd._initialize()
        while True:
            taxas, provas = self._taxas, self._provas
            foto = self._fotografar(sd, taxas, provas)
            with self._dados:
                if taxas is self._taxas:
                    self._foto = foto
                    return

    def _fotografar(self, sd, taxas: dict, provas: dict) -> _Foto:
        aparelhos = _ler_aparelhos(sd)
        listas, usados = {}, {}
        for tipo in _TIPOS:
            for sistema in (*_preferencia(), None):
                bons = [a for a in _utilizaveis(aparelhos, tipo, sistema)
                        if provas.get((a.sistema, tipo)) is not False and _abre(sd, a, tipo, taxas[tipo])]
                if bons and (sistema is None or self._provado(sd, bons[0], tipo, taxas[tipo], provas)):
                    break
            listas[tipo] = list(dict.fromkeys(_nome_inteiro(a.nome, aparelhos) for a in bons))
            usados[tipo] = sistema
        return _Foto(aparelhos, listas, usados)

    def _provado(self, sd, aparelho: _Aparelho, tipo: str, taxa: int, provas: dict) -> bool:
        if plataforma.MAC:
            return True
        chave = (aparelho.sistema, tipo)
        if chave not in provas:
            try:
                provas[chave] = _transporta(sd, aparelho, tipo, taxa)
            except Exception as exc:
                print(f"[Som] prova de {aparelho.nome} falhou, tento de novo na próxima lista: {exc}")
                return False
        return provas[chave]

    def indice(self, nome: str, tipo: str) -> int | None:
        foto = self.foto(tipo)
        if foto is None:
            return None
        import sounddevice as sd
        with self._vez:                      # ninguém recomeça o PortAudio no meio da abertura
            for aparelho in self._candidatos(self._foto or foto, nome, tipo):
                if _abre(sd, aparelho, tipo, self._taxas[tipo]):
                    return aparelho.indice
        return None

    def _candidatos(self, foto: _Foto, nome: str, tipo: str) -> Iterator[_Aparelho]:
        """Do sistema de som da lista para os outros; em cada um, o nome igual antes do nome cortado."""
        usado = foto.usados[tipo]
        for sistema in dict.fromkeys(([usado] if usado else []) + [*_preferencia(), None]):
            aparelhos = [a for a in _utilizaveis(foto.aparelhos, tipo, sistema)
                         if self._provas.get((a.sistema, tipo)) is not False]
            yield from (a for a in aparelhos if a.nome == nome)
            yield from (a for a in aparelhos if a.nome != nome and _mesmo_nome_cortado(a.nome, nome))


_catalogo = _Catalogo()


def configurar(taxa_entrada: int, taxa_saida: int) -> None:
    """Taxas em que o microfone e o alto-falante vão abrir. O que serve depende delas."""
    _catalogo.configurar(taxa_entrada, taxa_saida)


def aquecer() -> None:
    """Monta a lista em segundo plano, para a tela de áudio abrir sem espera."""
    _catalogo.aquecer()


def listar(tipo: str, atualizar: bool = False) -> list[str]:
    """Nomes dos aparelhos, sem o padrão do sistema. `atualizar` relê a placa, se nenhum fluxo estiver aberto."""
    if tipo not in _TIPOS:
        return []
    foto = _catalogo.foto(tipo, atualizar)
    return list(foto.listas[tipo]) if foto else []


def resolver(nome: str, tipo: str) -> int | None:
    """Índice do aparelho salvo; None = usar o padrão do sistema. No Windows pode demorar."""
    nome = str(nome or "").strip()
    if nome.casefold() in _SEM_ESCOLHA or tipo not in _TIPOS:
        return None
    try:
        indice = _catalogo.indice(nome, tipo)
    except Exception as exc:
        print(f"[Som] erro ao procurar {nome}: {exc}")
        return None
    if indice is None:
        print(f"[Som] {'microfone' if tipo == 'input' else 'alto-falante'} salvo não encontrado ou não abriu: {nome}")
    return indice

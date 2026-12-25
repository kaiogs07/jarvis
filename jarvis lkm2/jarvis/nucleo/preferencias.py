"""Chave do Gemini e preferências da voz: o único lugar que abre dados/chaves.json.

HUD, voz, reunião, painel e rede mudam valores com o programa aberto. Por isso toda
consulta olha o disco de novo, nunca falha e responde o padrão quando o valor falta
ou veio com o tipo errado. Gravar soma ao que existe e preserva o que não conhece.
"""

from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager, suppress
from pathlib import Path

from jarvis import configuracao
from jarvis.arquivo import Ilegivel, gravar_json, ler_json

# Nomes do campo de voz do Gemini Live, na ordem em que aparecem na tela.
VOZES = ("Charon", "Puck", "Kore", "Fenrir", "Aoede")
VOZ_PADRAO = "Charon"

_TRAVA = threading.RLock()
# Assinatura de cada arquivo que não abriu. Enquanto ela não muda, não se insiste nem se avisa de novo.
_quebrados: dict[Path, tuple] = {}
# Destinos que o disco recusou criar na importação: o arquivo antigo responde por eles nesta sessão.
_sem_importar: set[Path] = set()


# ---------------------------------------------------------------- disco
def _assinatura(caminho: Path) -> tuple | None:
    try:
        s = caminho.stat()
    except OSError:
        return None
    # A data de mudança (ctime) entra para notar também quem só teve a permissão consertada.
    return s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _abrir(caminho: Path) -> dict | None:
    """O objeto guardado em `caminho`; None se não há arquivo. Ilegivel se há e não serve."""
    while True:
        assinatura = _assinatura(caminho)
        if assinatura is None:
            return None
        dados = None
        with suppress(Exception):
            if _quebrados.get(caminho) == assinatura:
                # Uma olhada só, sem as esperas de ler_json: a janela faz várias consultas seguidas.
                dados = json.loads(caminho.read_text(encoding="utf-8"))
            else:
                dados = ler_json(caminho)
        if isinstance(dados, dict):
            return dados
        if _assinatura(caminho) == assinatura:
            break   # senão, alguém trocou o arquivo durante a leitura: vale o novo
    with _TRAVA:
        if _quebrados.get(caminho) != assinatura:
            _quebrados[caminho] = assinatura
            print(f"[Preferências] {caminho.name} não abriu; por enquanto valem os padrões.")
    raise Ilegivel(f"{caminho.name} não abriu.")


def _primeira_abertura() -> dict:
    """Sem chaves.json, traz tudo do arquivo antigo, que fica como está."""
    with _TRAVA:
        novo = configuracao.CHAVES
        guardado = _abrir(novo)   # outra thread pode ter criado enquanto esta esperava a vez
        if guardado is not None:
            return guardado
        antigo = _abrir(configuracao.CHAVES_LEGADAS)
        if antigo is None:
            return {}
        if novo not in _sem_importar:
            try:
                gravar_json(novo, antigo, indent=4)
            except (OSError, ValueError) as exc:
                _sem_importar.add(novo)
                print(f"[Preferências] {novo.name} não pôde ser criado ({type(exc).__name__}); "
                      "nesta sessão valem os ajustes antigos.")
        return antigo


def _ponto_de_partida() -> dict:
    """De onde nasce um chaves.json novo: do arquivo antigo inteiro, se ele abrir."""
    try:
        return _abrir(configuracao.CHAVES_LEGADAS) or {}
    except Ilegivel:
        print(f"[Preferências] os ajustes antigos não entraram; o arquivo continua em {configuracao.CHAVES_LEGADAS}")
        return {}


def _guardar_ao_lado(quebrado: Path) -> None:
    """Tira do caminho o arquivo que não abre sem perdê-lo: é nele que a chave estava."""
    guardado = quebrado.with_name(quebrado.name + ".corrompido")
    try:
        os.replace(quebrado, guardado)
    except OSError as exc:
        raise Ilegivel("As preferências estão num arquivo que não abre e não consegui guardá-lo ao lado. "
                       "Nada foi gravado.") from exc
    with suppress(OSError):
        os.chmod(guardado, 0o600)
    print(f"[Preferências] o arquivo que não abria foi guardado como {guardado.name}")


@contextmanager
def _mudando():
    """Entrega o que está guardado para mudar no lugar e, na saída, grava uma vez só, se algo mudou.

    Erro no meio, inclusive valor que o JSON não representa, deixa o disco como estava.
    """
    with _TRAVA:
        destino, quebrado = configuracao.CHAVES, False
        try:
            dados = _abrir(destino)
        except Ilegivel:
            dados, quebrado = None, True
        antes = None
        if dados is None:
            dados = _ponto_de_partida()
        else:
            antes = json.dumps(dados)
        yield dados
        # Comparar o texto, não os dicionários: para o Python, True e 1 são iguais.
        if json.dumps(dados) == antes:
            return
        if quebrado:
            _guardar_ao_lado(destino)
        gravar_json(destino, dados, indent=4)


def ler() -> dict:
    """Cópia de tudo o que está guardado; vazio se não há arquivo ou ele não abre. Leva segredos junto."""
    try:
        guardado = _abrir(configuracao.CHAVES)
        return _primeira_abertura() if guardado is None else guardado
    except Ilegivel:
        return {}


def obter(campo: str, padrao=None):
    """O valor como está no disco, sem conferir o tipo."""
    valor = ler().get(campo)
    return padrao if valor is None else valor


def gravar(**campos) -> None:
    if campos:
        with _mudando() as dados:
            dados.update(campos)


# ---------------------------------------------------------------- valores editados à mão
def _texto(valor) -> str:
    return valor.strip() if isinstance(valor, str) else ""


def _objeto(valor) -> dict:
    return valor if isinstance(valor, dict) else {}


def _sim_ou_nao(valor, padrao: bool = False) -> bool:
    if isinstance(valor, (bool, int, float)):
        return bool(valor)
    if isinstance(valor, str):
        palavra = valor.strip().lower()
        if palavra in ("true", "1", "sim", "on", "yes"):
            return True
        if palavra in ("false", "0", "nao", "não", "off", "no", ""):
            return False
    return padrao


def _entre(valor, minimo: int, maximo: int, padrao: int) -> int:
    if isinstance(valor, bool):
        return padrao
    try:
        return min(maximo, max(minimo, int(float(valor))))
    except (TypeError, ValueError, OverflowError):
        return padrao


def _uma_de(valor, opcoes: tuple[str, ...], padrao: str) -> str:
    escolha = _texto(valor).lower()
    return escolha if escolha in opcoes else padrao


# ---------------------------------------------------------------- chave e identidade
def chave_gemini() -> str:
    return _texto(obter("gemini_api_key"))


def configurado() -> bool:
    return len(chave_gemini()) > 15


def salvar_chave(chave: str) -> None:
    limpa = _texto(chave)
    if not limpa:
        raise ValueError("Cole a chave do Gemini antes de salvar.")
    gravar(gemini_api_key=limpa)


def nome_assistente() -> str:
    return _texto(obter("assistant_name")) or "JARVIS"


def nome_usuario() -> str:
    return _texto(obter("user_name"))


def _voz_valida(nome) -> str:
    nome = _texto(nome)
    return nome if nome in VOZES else VOZ_PADRAO


def voz() -> str:
    return _voz_valida(obter("voice_name"))


def definir_voz(nome: str) -> None:
    gravar(voice_name=_voz_valida(nome))


# ---------------------------------------------------------------- interruptores do HUD
def palavra_ligada() -> bool:
    """Espelho do "wake" de ajustes.json, que é quem manda; vale quando aquele não puder ser lido."""
    return _sim_ou_nao(obter("wake_word_enabled"))


def definir_palavra(ligada: bool) -> None:
    gravar(wake_word_enabled=_sim_ou_nao(ligada))


def segurar_para_falar() -> bool:
    return _sim_ou_nao(obter("push_to_talk_enabled"))


def definir_segurar_para_falar(ligado: bool) -> None:
    gravar(push_to_talk_enabled=_sim_ou_nao(ligado))


def briefing_ligado() -> bool:
    return _sim_ou_nao(obter("morning_brief_enabled"), padrao=True)


def definir_briefing(ligado: bool) -> None:
    gravar(morning_brief_enabled=_sim_ou_nao(ligado))


# ---------------------------------------------------------------- ajustes finos da sessão ao vivo
_RESOLUCOES = ("default", "low", "medium", "high")
_SENSIBILIDADES = ("high", "low", "default")
# Como cada campo do ritmo é arrumado; None (campo ausente) dá o padrão. `enabled` nasce desligado
# porque ligar troca os tempos do servidor pelos daqui e muda o momento das respostas.
_RITMO = {
    "enabled": _sim_ou_nao,
    "silence_ms": lambda valor: _entre(valor, 200, 3000, padrao=550),
    "prefix_ms": lambda valor: _entre(valor, 0, 1000, padrao=150),
    "end_sensitivity": lambda valor: _uma_de(valor, _SENSIBILIDADES, "high"),
    "start_sensitivity": lambda valor: _uma_de(valor, _SENSIBILIDADES, "default"),
}


def pensamento_ligado() -> bool:
    return _sim_ou_nao(obter("thinking_enabled"))


def definir_pensamento(ligado: bool) -> None:
    gravar(thinking_enabled=_sim_ou_nao(ligado))


def audio_proativo() -> bool:
    return _sim_ou_nao(obter("proactive_audio"), padrao=True)


def definir_audio_proativo(ligado: bool) -> None:
    gravar(proactive_audio=_sim_ou_nao(ligado))


def resolucao_midia() -> str:
    return _uma_de(obter("media_resolution"), _RESOLUCOES, "medium")


def definir_resolucao_midia(valor: str) -> None:
    gravar(media_resolution=_uma_de(valor, _RESOLUCOES, "medium"))


def ritmo_da_conversa() -> dict:
    """Tempos e sensibilidades que decidem quando a pessoa terminou de falar. Sempre os cinco campos."""
    guardado = _objeto(obter("turn_tuning"))
    return {campo: arrumar(guardado.get(campo)) for campo, arrumar in _RITMO.items()}


def definir_ritmo_da_conversa(valores: dict) -> None:
    """Troca só os campos enviados."""
    novos = {campo: _RITMO[campo](valor) for campo, valor in _objeto(valores).items() if campo in _RITMO}
    if novos:
        with _mudando() as dados:
            dados["turn_tuning"] = {**_objeto(dados.get("turn_tuning")), **novos}


# ---------------------------------------------------------------- aparelhos de som, pelo nome ("" = o do sistema)
def microfone() -> str:
    return _texto(obter("input_device"))


def definir_microfone(nome: str) -> None:
    gravar(input_device=_texto(nome))


def alto_falante() -> str:
    return _texto(obter("output_device"))


def definir_alto_falante(nome: str) -> None:
    gravar(output_device=_texto(nome))


# ---------------------------------------------------------------- extensões do usuário
def extensao_ligada(nome: str) -> bool:
    """Extensão que nunca passou por aqui está ligada: não precisa de cadastro."""
    return _sim_ou_nao(_objeto(obter("plugins_enabled")).get(nome), padrao=True)


def ligar_extensao(nome: str, ligada: bool) -> None:
    if not _texto(nome):
        raise ValueError("Faltou dizer qual extensão ligar ou desligar.")
    with _mudando() as dados:
        dados["plugins_enabled"] = {**_objeto(dados.get("plugins_enabled")), nome: _sim_ou_nao(ligada)}


def ajustes_extensao(espaco: str) -> dict:
    """O que foi guardado naquele espaço; extensões que declaram o mesmo espaço dividem os valores."""
    return _objeto(_objeto(obter("plugin_config")).get(espaco))


def gravar_ajustes_extensao(espaco: str, valores: dict) -> None:
    """Soma ao que já havia no espaço. Os valores podem ser senhas: nada daqui vai para o console."""
    if not _texto(espaco):
        raise ValueError("Faltou dizer de qual extensão são os ajustes.")
    if not isinstance(valores, dict):
        raise ValueError("Os ajustes da extensão vieram num formato que não reconheço. Nada foi gravado.")
    with _mudando() as dados:
        espacos = _objeto(dados.get("plugin_config"))
        dados["plugin_config"] = {**espacos, espaco: {**_objeto(espacos.get(espaco)), **valores}}

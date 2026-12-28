"""Holograma 3D controlado pela mão, na câmera.

A voz pede "faz um holograma de X". Se X é um dos modelos prontos, a janela abre na hora.
Arquivos .glb, .gltf, .obj e .stl também abrem. A página conta qual peça o dedo está
apontando; "o que é isso?" chega aqui pela ação estado.

Modelar um objeto novo, refinar, gravar em vídeo, a bancada e o scanner são da versão
completa: moram em holograma_oficina.py, na pasta paga, e aqui só se pergunta por ela.

Este módulo não toca em widget: a janela fica em jarvis/interface/holograma_janela.py,
que se registra aqui por ao_mostrar/ao_fechar (chamados de qualquer thread).
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import threading
import time
import unicodedata
from pathlib import Path

from jarvis import parte
from jarvis.configuracao import DADOS
from jarvis.licenca import da_completa
from jarvis.texto import sim

# Modelos prontos: chave → (título, palavras que chamam). Desenhados em interface-web/holograma/modelos.ts.
PRONTOS: dict[str, tuple[str, tuple[str, ...]]] = {
    "solar": ("Sistema solar", ("sistema solar", "planetas", "sol e os planetas")),
    "terra": ("Planeta Terra", ("terra", "planeta", "mundo", "globo", "planeta terra")),
    "dna": ("DNA", ("dna", "helice", "dupla helice", "genetica")),
    "atomo": ("Átomo", ("atomo", "eletron", "eletrons", "nucleo atomico")),
    "tesseract": ("Tesseract", ("tesseract", "hipercubo", "cubo 4d", "cubo")),
    "coracao": ("Coração", ("coracao",)),
    "galaxia": ("Galáxia", ("galaxia", "via lactea", "estrelas", "espiral")),
    "cidade": ("Cidade", ("cidade", "predios", "metropole", "arranha ceus")),
    "no": ("Nó toroidal", ("no", "toro", "rosquinha", "no toroidal")),
    "nucleo": ("Núcleo", ("esfera", "nucleo", "particulas", "jarvis", "sexta")),
}
EXTENSOES = (".glb", ".gltf", ".obj", ".stl")
_VAZIAS = {"um", "uma", "de", "do", "da", "dos", "das", "o", "a", "os", "as", "holograma", "hologramas",
           "3d", "modelo", "em", "me", "mostra", "faz", "faca", "cria", "abre", "aquele", "aquela", "esse", "essa"}

_mostrar = None      # fn(cena: dict) — registrada pela janela, segura de qualquer thread
_fechar = None
_estado: dict = {"aberto": False, "titulo": "", "gerando": "", "atual": None, "foco": None,
                 "gravando": False, "ultimo_video": ""}
_trava = threading.Lock()


def pasta() -> Path:
    sexta = parte("sexta")
    destino = (sexta.pasta() if sexta else DADOS / "sexta") / "hologramas"
    destino.mkdir(parents=True, exist_ok=True)
    return destino


def ao_mostrar(fn) -> None:
    global _mostrar
    _mostrar = fn


def ao_fechar(fn) -> None:
    global _fechar
    _fechar = fn


def marcar(aberto: bool, titulo: str = "") -> None:
    """A janela avisa quando abre e fecha (o usuário pode fechar pelo botão)."""
    with _trava:
        _estado["aberto"] = bool(aberto)
        if titulo or not aberto:
            _estado["titulo"] = titulo
        if not aberto:
            _estado["foco"] = None


def _enviar(cena: dict) -> None:
    """Manda para a janela e lembra o que está aberto (refinar e "o que é isso" precisam saber)."""
    if _mostrar is None:
        return
    if cena.get("tipo") in ("pronto", "gerado", "arquivo", "mapa", "casa", "construcao", "cerebro"):
        with _trava:
            _estado["atual"] = {k: cena.get(k) for k in ("tipo", "id", "titulo", "chave", "slug", "objeto")}
            _estado["foco"] = None
        marcar(True, str(cena.get("titulo") or ""))
    _mostrar(cena)


def _chave(texto: str) -> str:
    sem = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem).split())


def escolher(texto: str) -> str | None:
    """O modelo pronto que o pedido chama, ou None. "planeta terra" → terra; "motor v8" → None."""
    palavras = [p for p in _chave(texto).split() if p not in _VAZIAS]
    frase = " ".join(palavras)
    if not frase:
        return None
    for chave, (_titulo, chamadas) in PRONTOS.items():
        for chamada in chamadas:
            alvo = chamada.split()
            # Palavra solta só vale sozinha ("cubo" sim, "cubo mágico" vai para o agente); chamada
            # de duas palavras ou mais aceita uma a mais ("sistema solar animado").
            sobra = 1 if len(alvo) > 1 else 0
            if f" {chamada} " in f" {frase} " and len(palavras) <= len(alvo) + sobra:
                return chave
    return None


_CEREBRO = ("cerebro", "mente", "memoria", "conexoes", "neuronios", "como voce funciona", "por dentro", "arquitetura")
_DONO = ("seu", "sua", "teu", "tua", "jarvis", "voce", "dele")


def e_cerebro(texto: str) -> bool:
    """"seu cérebro", "o cérebro do Jarvis", "sua mente": o próprio Jarvis por dentro (jarvis/cerebro.py).
    "cérebro" sozinho também, porque um cérebro anatômico qualquer o agente não faria melhor que este."""
    frase = _chave(texto)
    palavras = frase.split()
    if "cerebro" in palavras or "cerebros" in palavras:
        return "humano" not in palavras and "anatomico" not in palavras
    return any(f" {c} " in f" {frase} " for c in _CEREBRO) and any(d in palavras for d in _DONO)


def _slug(texto: str) -> str:
    return (_chave(texto).replace(" ", "-") or "holograma")[:48]


# ------------------------------------------------------------------ modelos gerados (arquivo + ficha)
def _arquivo(slug: str) -> Path:
    return pasta() / f"{slug}.js"


def _ficha(slug: str) -> dict:
    try:
        dados = json.loads((pasta() / f"{slug}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dados = {}
    return dados if isinstance(dados, dict) else {}


def _gravar_ficha(slug: str, dados: dict) -> None:
    (pasta() / f"{slug}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")


def _cena_gerado(slug: str, titulo: str, **extra) -> dict:
    arquivo = _arquivo(slug)
    url = f"jarvis://app/holo/{arquivo.name}?v={int(arquivo.stat().st_mtime * 1000)}"
    return {"tipo": "gerado", "id": f"gerado:{slug}", "slug": slug, "url": url, "titulo": titulo, "objeto": titulo, **extra}


def _achar_gerado(pedido: str) -> str | None:
    """Um modelo já feito pelo pedido: o mesmo nome, ou todas as palavras do pedido no nome dele ("o motor" → motor V8)."""
    slug = _slug(pedido)
    if _arquivo(slug).is_file():
        return slug
    palavras = [p for p in _chave(pedido).split() if p not in _VAZIAS and len(p) > 1]
    if not palavras:
        return None
    candidatos = []
    for arquivo in pasta().glob("*.js"):
        nome = set(arquivo.stem.split("-")) | set(_chave(_ficha(arquivo.stem).get("objeto", "")).split())
        if all(p in nome for p in palavras):
            candidatos.append(arquivo)
    candidatos.sort(key=lambda a: a.stat().st_mtime, reverse=True)
    return candidatos[0].stem if candidatos else None


def mostrar(objeto: str = "", arquivo: str = "", refazer: bool = False, agente: str = "", modelo: str = "") -> dict:
    """Abre o holograma. Devolve na hora; quando precisa gerar, a janela troca de modelo quando o agente termina."""
    if _mostrar is None:
        return {"ok": False, "detalhe": "A janela do holograma não está disponível nesta sessão."}
    if str(arquivo or "").strip():
        return _mostrar_arquivo(str(arquivo).strip().strip('"'))
    pedido = " ".join(str(objeto or "").split())
    oficina, casa = parte("holograma_oficina"), parte("casa_holo")
    da_bancada = oficina.abrir_pelo_nome(pedido) if oficina else None
    if da_bancada is not None:
        return da_bancada
    if pedido and casa and casa.e_casa(pedido):
        return casa.abrir()
    if pedido and e_cerebro(pedido):
        from jarvis import cerebro
        return cerebro.abrir()
    chave = escolher(pedido) if pedido else "nucleo"
    if chave and not refazer:
        titulo = PRONTOS[chave][0]
        _enviar({"tipo": "pronto", "id": f"pronto:{chave}", "chave": chave, "titulo": titulo})
        return {"ok": True, "titulo": titulo, "detalhe": f"Holograma aberto: {titulo}. Mão na câmera para girar."}
    feito = None if refazer else _achar_gerado(pedido)
    if feito and _valido(_arquivo(feito)):
        titulo = _ficha(feito).get("objeto") or pedido
        _enviar(_cena_gerado(feito, titulo))
        return {"ok": True, "titulo": titulo, "detalhe": f"Holograma aberto: {titulo} (já modelado antes)."}
    if oficina is None:
        prontos = ", ".join(titulo for titulo, _ in PRONTOS.values())
        return {"ok": False, "detalhe": f"{da_completa('Modelar um holograma novo')} Prontos para abrir agora: {prontos}."}
    return oficina.gerar(pedido, _slug(pedido), agente, modelo)


def abrir_id(ident: str) -> dict:
    """Clique na galeria: 'pronto:solar' ou 'gerado:um-motor-v8'."""
    tipo, _, nome = str(ident or "").partition(":")
    if tipo == "pronto" and nome in PRONTOS:
        return mostrar(PRONTOS[nome][0])
    if tipo == "casa" and (casa := parte("casa_holo")):
        return casa.abrir()
    if tipo == "cerebro":
        from jarvis import cerebro
        return cerebro.abrir()
    if tipo == "gerado" and _arquivo(nome).is_file():
        titulo = _ficha(nome).get("objeto") or nome.replace("-", " ")
        _enviar(_cena_gerado(nome, titulo))
        return {"ok": True, "titulo": titulo}
    oficina = parte("holograma_oficina")
    aberto = oficina.abrir_id(tipo, nome) if oficina else None
    return aberto if aberto is not None else {"ok": False, "detalhe": "Esse holograma não existe mais."}


def _mostrar_arquivo(caminho: str) -> dict:
    origem = Path(caminho).expanduser()
    if not origem.is_file():
        return {"ok": False, "detalhe": f"Não achei o arquivo {caminho}."}
    if origem.suffix.lower() not in EXTENSOES:
        return {"ok": False, "detalhe": "O holograma abre arquivos .glb, .gltf, .obj e .stl."}
    copia = pasta() / "arquivos" / f"{_slug(origem.stem)}{origem.suffix.lower()}"
    copia.parent.mkdir(parents=True, exist_ok=True)
    if origem.resolve() != copia.resolve():
        shutil.copyfile(origem, copia)
    url = f"jarvis://app/holo/arquivos/{copia.name}?v={int(time.time())}"
    _enviar({"tipo": "arquivo", "id": f"arquivo:{copia.name}", "url": url, "formato": copia.suffix[1:],
             "titulo": origem.stem, "objeto": origem.stem})
    return {"ok": True, "titulo": origem.stem, "detalhe": f"Holograma aberto: {origem.name}."}


def _valido(arquivo: Path) -> bool:
    try:
        texto = arquivo.read_text(encoding="utf-8")
    except OSError:
        return False
    return "export default" in texto and len(texto) < 400_000


def fechar() -> dict:
    if _fechar is not None:
        _fechar()
    marcar(False)
    return {"ok": True, "detalhe": "Holograma fechado."}


def gerados() -> list[str]:
    return sorted(p.stem for p in pasta().glob("*.js"))


# ------------------------------------------------------------------ galeria e miniaturas
def _miniatura(ident: str) -> Path:
    return pasta() / "miniaturas" / f"{_slug(ident.replace(':', '-'))}.jpg"


def galeria() -> list[dict]:
    oficina = parte("holograma_oficina")
    itens = [{"id": "cerebro", "tipo": "cerebro", "titulo": "Cérebro do Jarvis", "miniatura": _url_miniatura("cerebro")}]
    if parte("casa_holo"):
        itens.append({"id": "casa", "tipo": "casa", "titulo": "Minha casa", "miniatura": _url_miniatura("casa")})
    itens.extend(oficina.projetos() if oficina else [])
    for arquivo in sorted(pasta().glob("*.js"), key=lambda a: a.stat().st_mtime, reverse=True):
        ident = f"gerado:{arquivo.stem}"
        itens.append({"id": ident, "tipo": "gerado", "titulo": _ficha(arquivo.stem).get("objeto") or arquivo.stem.replace("-", " "),
                      "miniatura": _url_miniatura(ident)})
    itens.extend(oficina.mapas() if oficina else [])
    for chave, (titulo, _c) in PRONTOS.items():
        ident = f"pronto:{chave}"
        itens.append({"id": ident, "tipo": "pronto", "titulo": titulo, "miniatura": _url_miniatura(ident)})
    return itens


def _url_miniatura(ident: str) -> str:
    arquivo = _miniatura(ident)
    if not arquivo.is_file():
        return ""
    return f"jarvis://app/holo/miniaturas/{arquivo.name}?v={int(arquivo.stat().st_mtime)}"


def salvar_miniatura(ident: str, dados_url: str) -> bool:
    """A página manda um JPEG (data URL) do modelo já montado, uma vez por modelo."""
    cabeca, _, corpo = str(dados_url or "").partition(",")
    if not cabeca.startswith("data:image/") or not ident or len(corpo) > 2_000_000:
        return False
    try:
        dados = base64.b64decode(corpo, validate=True)
    except ValueError:
        return False
    destino = _miniatura(ident)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(dados)
    return True


# ------------------------------------------------------------------ peça apontada
def apontou(parte: str, caminho: list, ident: str) -> None:
    with _trava:
        _estado["foco"] = {"parte": str(parte)[:120], "caminho": [str(c)[:120] for c in (caminho or [])][:8],
                           "id": ident, "quando": time.monotonic()}


def _foco_recente(segundos: float = 90.0) -> dict | None:
    with _trava:
        foco = dict(_estado["foco"] or {})
    if not foco or time.monotonic() - foco.get("quando", 0) > segundos:
        return None
    return {"parte": foco["parte"], "caminho": " › ".join(foco["caminho"]),
            "ha_segundos": int(time.monotonic() - foco["quando"])}


def marcar_gravacao(gravando: bool, video: str = "") -> None:
    with _trava:
        _estado["gravando"] = bool(gravando)
        if video:
            _estado["ultimo_video"] = video


# ------------------------------------------------------------------ ferramenta de voz
_DA_OFICINA = {"refinar": "Mudar um holograma", "gravar": "Gravar o holograma em vídeo",
               "parar_gravacao": "Gravar o holograma em vídeo", "construir": "A bancada de construção",
               "escanear": "O scanner 3D", "scanner_estado": "O scanner 3D", "cancelar_scanner": "O scanner 3D"}

DESCRICAO = (
    "3D hologram on screen that the user controls with the hand in front of the camera (pinch ON the hologram "
    "and drag to rotate, two hands pinching to zoom, closed fist on it to move, point with the index finger to "
    "light up a part and see its name, two open palms moving apart for the exploded view, open palm held still "
    "to reset). acao=abrir with objeto = which model to show: sistema solar, terra, dna, atomo, tesseract, coracao, "
    "galaxia, cidade, no (torus knot), nucleo, or cerebro (YOUR OWN brain, Jarvis: when the user says 'me mostra o seu "
    "cérebro', 'abre sua mente', 'como você funciona por dentro', call acao=abrir objeto=cerebro; it returns your real "
    "numbers (code lines, memory, tools) to present yourself in first person; pointing at a lobe + 'o que é isso?' → "
    "acao=estado, apontando names the region and cerebro.regioes has what to say). Only these models exist: for any "
    "other object call it anyway and tell the user what the result says. arquivo = path of a .glb/.gltf/.obj/.stl to "
    "show. acao=cor with tema changes the colors ('deixa azul' → ciano, 'dourado' → ambar, 'colorido' → espectro, "
    "'rosa' → rosa). acao=fechar closes it. acao=estado tells what is open and apontando = the part the user is "
    "pointing at: when the hologram is open and the user asks 'o que é isso?', 'pra que serve isso?', 'como funciona "
    "essa peça?', call acao=estado and explain that part (caminho shows where it sits in the object) in two or three "
    "short sentences. Use this tool when the user says holograma, 3D na tela or quero girar com a mão."
)

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "acao": {"type": "STRING", "enum": ["abrir", "cor", "fechar", "estado"]},
        "tema": {"type": "STRING", "enum": ["espectro", "rosa", "ciano", "ambar"],
                 "description": "cor: color theme (espectro = many colors, rosa = pink and lilac, ciano = classic blue, ambar = gold)."},
        "objeto": {"type": "STRING", "description": "abrir: which ready model to show, in the user's words."},
        "arquivo": {"type": "STRING", "description": "abrir: full path of a 3D file (.glb, .gltf, .obj, .stl)."},
    },
    "required": ["acao"],
}

if _completo := parte("holograma_texto"):
    DESCRICAO, SCHEMA = _completo.DESCRICAO, _completo.SCHEMA


def executar(p: dict) -> dict:
    acao = str(p.get("acao") or "abrir").strip().lower()
    oficina = parte("holograma_oficina")
    if acao in _DA_OFICINA:
        return oficina.executar(acao, p) if oficina else {"ok": False, "detalhe": da_completa(_DA_OFICINA[acao])}
    if acao == "fechar":
        return fechar()
    if acao == "estado":
        with _trava:
            atual = dict(_estado["atual"] or {})
            corpo = {"ok": True, "aberto": _estado["aberto"], "titulo": _estado["titulo"],
                     "trabalhando": bool(_estado["gerando"])}
        corpo["apontando"] = _foco_recente() if corpo["aberto"] else None
        corpo["gravando"] = _estado["gravando"]
        corpo["ultimo_video"] = _estado["ultimo_video"]
        corpo["refinos"] = _ficha(str(atual.get("slug") or "")).get("refinos", []) if atual.get("slug") else []
        corpo["prontos"] = [v[0] for v in PRONTOS.values()]
        corpo["modelados"] = [_ficha(s).get("objeto") or s for s in gerados()]
        corpo.update(oficina.estado(atual) if oficina else {})
        if atual.get("tipo") == "cerebro":
            from jarvis import cerebro
            corpo["cerebro"] = cerebro.resumo()
        return corpo
    if acao == "cor":
        tema = str(p.get("tema") or "").strip().lower()
        if tema not in ("espectro", "rosa", "ciano", "ambar"):
            return {"ok": False, "detalhe": "As cores são: espectro, rosa, ciano ou âmbar."}
        if not _estado["aberto"] or _mostrar is None:
            return {"ok": False, "detalhe": "Não há holograma aberto."}
        _mostrar({"tipo": "tema", "tema": "sexta" if tema == "rosa" else tema})     # o nome que a página usa
        return {"ok": True, "detalhe": f"Cores do holograma: {tema}."}
    if _chave(p.get("objeto") or "") in ("sexta", "sexta feira", "a sexta", "a sexta feira"):
        # Ela é a agente de programação, não um modelo 3D.
        sexta = parte("sexta")
        return sexta.abrir() if sexta else {"ok": False, "detalhe": da_completa("A Sexta-feira, a agente de programação,")}
    return mostrar(str(p.get("objeto") or ""), str(p.get("arquivo") or ""), sim(p.get("refazer")),
                   str(p.get("agente") or ""), str(p.get("modelo") or ""))


def ferramenta(parameters: dict, player=None, session_memory=None, **_kw) -> str:
    try:
        corpo = executar(parameters or {})
    except Exception as exc:
        corpo = {"ok": False, "detalhe": str(exc)}
    return json.dumps(corpo, ensure_ascii=False)

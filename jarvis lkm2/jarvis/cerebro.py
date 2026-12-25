"""O cérebro do Jarvis no holograma: "Jarvis, me mostra o seu cérebro".

Junta o que o Jarvis tem de verdade (conversas e lembranças da memória, notas do Obsidian, as
ferramentas, o código-fonte, os modelos escolhidos e o que a Sexta já construiu, quando ela existe) e manda para a
página (interface-web/holograma/cerebro.ts), que desenha um cérebro de partículas com cada lobo
ligado a uma capacidade, a Sexta ao lado e um painel com o código.

Cada região tem um número que a página conta subindo ao abrir, o nome que o dedo acende e uma
descrição curta para o Jarvis falar quando o usuário aponta ("o que é isso?").
Nada aqui escreve em disco: só lê, e cada parte que falha vira zero em vez de derrubar a cena.
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import time
from pathlib import Path

import jarvis
from jarvis import parte
from jarvis.configuracao import DADOS, NOSSO
from jarvis.plataforma import flags_sem_janela

_CACHE: dict = {"quando": 0.0, "codigo": None}
_IGNORAR = {"__pycache__", "node_modules", ".venv", "venv", "web", "dist", "_backup", "_ref", ".git", "dados"}

# Ferramentas que mexem no mundo físico e no computador: contam no cerebelo ("Corpo").
_CORPO = ("casa", "maos_pc", "computer_control", "computer_settings", "musica", "open_app", "desktop_control")


def _contar_linhas(arquivo: Path) -> int:
    try:
        with arquivo.open("rb") as f:
            return sum(1 for linha in f if linha.strip())
    except OSError:
        return 0


def _codigo() -> dict:
    """Linhas de código do próprio Jarvis, por linguagem e por módulo. Guardado 10 min (anda o disco)."""
    if _CACHE["codigo"] is not None and time.time() - _CACHE["quando"] < 600:
        return _CACHE["codigo"]
    linguagens = {"Python": 0, "TypeScript": 0, "CSS": 0}
    modulos: dict[str, int] = {}
    arquivos = 0
    pastas = (*((Path(p), (".py",)) for p in jarvis.__path__), (NOSSO / "interface-web", (".ts", ".tsx", ".css")))
    for raiz, extensoes in pastas:
        if not raiz.is_dir():
            continue
        for arquivo in raiz.rglob("*"):
            if arquivo.suffix not in extensoes or any(p in _IGNORAR for p in arquivo.relative_to(raiz).parts[:-1]):
                continue
            n = _contar_linhas(arquivo)
            arquivos += 1
            ling = "CSS" if arquivo.suffix == ".css" else "TypeScript" if arquivo.suffix in (".ts", ".tsx") else "Python"
            linguagens[ling] += n
            partes = arquivo.relative_to(raiz).parts
            nome = partes[0] if len(partes) > 1 else ("núcleo" if raiz.name == "jarvis" else "interface")
            nome = nome.removesuffix(".py")
            modulos[nome] = modulos.get(nome, 0) + n
    total = sum(linguagens.values())
    dados = {
        "linhas": total,
        "arquivos": arquivos,
        "linguagens": [{"nome": k, "linhas": v} for k, v in sorted(linguagens.items(), key=lambda kv: -kv[1]) if v],
        "modulos": [{"nome": k, "linhas": v} for k, v in sorted(modulos.items(), key=lambda kv: -kv[1])[:7]],
        "trecho": _trecho(),
        "commits": _commits(),
    }
    _CACHE.update(quando=time.time(), codigo=dados)
    return dados


def _trecho() -> list[str]:
    """Código de verdade para rolar no painel: este próprio arquivo (o cérebro lendo a si mesmo)."""
    try:
        linhas = Path(__file__).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    corpo = [linha.rstrip()[:64] for linha in linhas if linha.strip() and not linha.lstrip().startswith(('"""', "#"))]
    return corpo[:140]


def _commits() -> list[str]:
    try:
        saida = subprocess.run(["git", "log", "-4", "--format=%s"], cwd=NOSSO, capture_output=True, text=True,
                               timeout=3, encoding="utf-8", errors="replace", creationflags=flags_sem_janela())
        return [linha.strip()[:80] for linha in saida.stdout.splitlines() if linha.strip()][:4]
    except (OSError, subprocess.SubprocessError):
        return []


def _memoria() -> dict:
    banco = DADOS / "memoria" / "memoria.sqlite3"
    contas = {"conversas": 0, "lembrancas": 0, "vetores": 0, "categorias": []}
    if banco.is_file():
        try:
            con = sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True, timeout=2)
            try:
                um = lambda sql: (con.execute(sql).fetchone() or [0])[0]  # noqa: E731
                contas["conversas"] = int(um("select count(*) from turnos"))
                contas["lembrancas"] = int(um("select count(*) from lembrancas where ativo = 1"))
                contas["vetores"] = int(um("select count(*) from vetores"))
                contas["categorias"] = [c for (c,) in con.execute(
                    "select categoria from lembrancas where ativo = 1 group by categoria order by count(*) desc limit 4")]
            finally:
                con.close()
        except sqlite3.Error as exc:
            print(f"[Cérebro] memória: {exc}", flush=True)
    try:
        caderno = parte("caderno.servico")
        contas["notas"] = sum(1 for _ in caderno.COFRE.rglob("*.md")) if caderno and caderno.COFRE.is_dir() else 0
    except Exception:
        contas["notas"] = 0
    return contas


def _ferramentas() -> list[str]:
    nomes: list[str] = []
    try:
        from jarvis.ferramentas import catalogo
        nomes += [f.nome for f in catalogo._FERRAMENTAS if f.valida]
    except Exception as exc:
        print(f"[Cérebro] catálogo: {exc}", flush=True)
    return nomes


def _ajustes() -> dict:
    try:
        return json.loads((DADOS / "ajustes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _nome_modelo(valor: str) -> str:
    """'vertex:gemini-3.8-flash' → 'Gemini 3.8 Flash'."""
    nome = str(valor or "").split(":")[-1].replace("models/", "")
    if not nome:
        return ""
    partes = re.split(r"[-_ ]+", nome)
    return " ".join(p.upper() if len(p) <= 3 and not p[0].isdigit() else p.capitalize() for p in partes if p)


def _sexta() -> dict:
    from jarvis import holograma
    pasta = holograma.pasta()
    contar = lambda sub, padrao: sum(1 for _ in (pasta / sub).glob(padrao)) if (pasta / sub).is_dir() else 0  # noqa: E731
    try:
        sexta = parte("sexta")
        agente = str(sexta.ajustes().get("agente_padrao") or "claude") if sexta else "claude"
    except Exception:
        agente = "claude"
    return {
        "hologramas": sum(1 for _ in pasta.glob("*.js")) if pasta.is_dir() else 0,
        "mapas": contar("mapas", "*.json"),
        "projetos": contar("projetos", "*.json"),
        "escaneamentos": contar("escaneamentos", "*"),
        "agente": {"claude": "Claude Code", "codex": "Codex", "cursor": "Cursor"}.get(agente, agente.capitalize()),
    }


def _regioes(ajustes: dict, mem: dict, ferramentas: list[str]) -> list[dict]:
    """Cada região: id, título, lobo, número, unidade, itens e descrição. Só conta o que esta versão tem."""
    escolha = ajustes.get("escolha") or {}
    modelo = _nome_modelo(escolha.get("cerebro_modelo") or "gemini-2.5-flash")
    voz_modelo = _nome_modelo(escolha.get("voz_modelo") or "")
    completa = jarvis.completo()
    if completa:
        plugins = [str(p) for p in ((ajustes.get("hermes") or {}).get("plugins") or [])]
        pensa = {"numero": len(plugins) or 1, "unidade": "habilidades da mente",
                 "itens": [modelo, f"Hermes · {', '.join(plugins[:3])}" if plugins else "Hermes Agent", "decide e planeja"],
                 "descricao": f"É onde eu penso: o modelo {modelo} decide o que fazer, e o Hermes, minha mente, "
                              f"usa {len(plugins) or 'várias'} habilidades como web, memória e uso do computador."}
        notas, e_notas = [f"{mem['notas']} notas no Obsidian"], f" confirmadas e {mem['notas']} notas no cofre do Obsidian"
        maos = (["casa · músicas · finanças", "vídeos · lembretes · mapas", "rede entre computadores"],
                "da casa e das finanças aos vídeos, lembretes e o controle de outros computadores.")
        olhos = (4, ["câmera e tela ao vivo", "rosto do dono (Sentinela)", "mãos e scanner 3D"],
                 "a câmera, a tela ao vivo, o reconhecimento do seu rosto no modo Sentinela, o rastreio das suas mãos e o "
                 "scanner 3D.")
        corpo = (["ar-condicionado e TV", "mãos no PC", "música e aplicativos"],
                 "o ar-condicionado e a TV da casa, as janelas do computador com a sua mão, a música e os aplicativos.")
    else:
        pensa = {"numero": 1, "unidade": "modelo", "itens": [modelo, "decide e planeja"],
                 "descricao": f"É onde eu penso: o modelo {modelo} entende o pedido e decide o que fazer."}
        notas, e_notas = [], " confirmadas"
        maos = (["música · vídeos · jogos", "arquivos · lembretes", "clima · notícias · passagens"],
                "da música e dos vídeos aos seus arquivos, lembretes, clima e notícias.")
        olhos = (3, ["câmera", "tela, quando você pede", "sua mão no holograma"],
                 "a câmera, a tela quando você pede e a sua mão girando o holograma.")
        corpo = (["volume, brilho e janelas", "música e aplicativos"],
                 "o volume, o brilho e as janelas do computador, a música e os aplicativos.")
    registros = mem["conversas"] + mem["lembrancas"] + mem["notas"]
    voz = ajustes.get("voz") or "Charon"
    return [
        {"id": "raciocinio", "titulo": "Raciocínio", "lobo": "Lobo frontal", **pensa},
        {"id": "memoria", "titulo": "Memória", "lobo": "Lobo temporal", "numero": registros, "unidade": "registros",
         "itens": [f"{mem['conversas']} falas guardadas", f"{mem['lembrancas']} lembranças", *notas],
         "descricao": f"Minha memória: {mem['conversas']} falas de conversa{',' if completa else ' e'} "
                      f"{mem['lembrancas']} lembranças{e_notas}. É assim que eu lembro de você."},
        {"id": "ferramentas", "titulo": "Ferramentas", "lobo": "Lobo parietal",
         "numero": len(ferramentas), "unidade": "ferramentas", "itens": maos[0],
         "descricao": f"São as minhas mãos digitais: {len(ferramentas)} ferramentas, {maos[1]}"},
        {"id": "visao", "titulo": "Visão", "lobo": "Lobo occipital",
         "numero": olhos[0], "unidade": "sentidos visuais", "itens": olhos[1],
         "descricao": f"Por aqui eu enxergo: {olhos[2]}"},
        {"id": "corpo", "titulo": "Corpo", "lobo": "Cerebelo",
         "numero": sum(1 for n in _CORPO if n in ferramentas), "unidade": "controles", "itens": corpo[0],
         "descricao": f"O cerebelo coordena o que eu mexo no mundo: {corpo[1]}"},
        {"id": "voz", "titulo": "Voz", "lobo": "Tronco cerebral",
         "numero": 1, "unidade": "voz ao vivo",
         "itens": [voz_modelo or "Gemini Live", f"voz {voz}", "escuta e fala em tempo real"],
         "descricao": f"O tronco liga tudo ao mundo: escuto e falo em tempo real com {voz_modelo or 'o Gemini Live'}, "
                      f"na voz {voz}."},
    ]


def dados() -> dict:
    """Tudo o que a página desenha. A Sexta só aparece onde ela existe."""
    mem, ferramentas = _memoria(), _ferramentas()
    tudo = {
        "titulo": "Cérebro do Jarvis",
        "regioes": _regioes(_ajustes(), mem, ferramentas),
        "memoria": mem,
        "ferramentas": ferramentas,
        "codigo": _codigo(),
    }
    if parte("sexta"):
        sx = _sexta()
        tudo["sexta"] = {**sx, "titulo": "Sexta-feira",
                         "descricao": f"A Sexta é minha parceira de código: ela programa com o {sx['agente']}. Já modelou "
                                      f"{sx['hologramas']} hologramas, {sx['mapas']} mapas mentais e {sx['projetos']} "
                                      "projetos físicos."}
    return tudo


def resumo(d: dict | None = None) -> dict:
    """O que o Jarvis recebe para falar (e para responder "o que é isso?" apontando uma região)."""
    d = d or dados()
    c = d["codigo"]
    return {
        "regioes": {r["titulo"]: r["descricao"] for r in d["regioes"]},
        **({"sexta": d["sexta"]["descricao"]} if "sexta" in d else {}),
        "codigo": f"{c['linhas']} linhas em {c['arquivos']} arquivos ("
                  + ", ".join(f"{lg['nome']} {lg['linhas']}" for lg in c["linguagens"]) + ")",
        "ferramentas": len(d["ferramentas"]),
    }


def abrir() -> dict:
    from jarvis import holograma
    if holograma._mostrar is None:
        return {"ok": False, "detalhe": "A janela do holograma não está disponível nesta sessão."}
    d = dados()
    holograma._enviar({"tipo": "cerebro", "id": "cerebro", "titulo": d["titulo"], "dados": d})
    return {"ok": True, "titulo": d["titulo"], **resumo(d),
            "detalhe": "O cérebro está se montando no holograma (leva uns 4 segundos). Apresente-o em duas ou três "
                       "frases curtas, em primeira pessoa e com os números reais acima: o código, a memória, as "
                       f"ferramentas{' e a Sexta ao lado' if 'sexta' in d else ''}. Apontar o dedo para um lobo acende ele; duas palmas se "
                       "afastando separam os lobos."}

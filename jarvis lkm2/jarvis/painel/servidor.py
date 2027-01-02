"""Servidor de configuração. Só escuta em 127.0.0.1."""

from __future__ import annotations

import json
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from jarvis import parte
from jarvis.ajustes import carregar, salvar
from jarvis.configuracao import NOSSO
from jarvis.nucleo import servico

PORTA = 8765


def url() -> str:
    return f"http://127.0.0.1:{PORTA}/"


def _mascara(chave: str) -> str:
    chave = (chave or "").strip()
    if not chave:
        return ""
    return "termina em " + chave[-4:]


_TESTES: dict[tuple[str, str], tuple[float, dict]] = {}
_TRAVA_TESTES = threading.Lock()


def _testado(tipo: str, chave: str, testar) -> dict:
    """Testar uma chave é uma chamada paga ao provedor. O resultado vale dez minutos quando a
    chave respondeu e um minuto quando falhou, para um conserto aparecer logo."""
    with _TRAVA_TESTES:
        guardado = _TESTES.get((tipo, chave))
        if guardado and time.monotonic() < guardado[0]:
            return guardado[1]
        resultado = testar(chave)
        _TESTES[(tipo, chave)] = (time.monotonic() + (600 if resultado.get("ok") else 60), resultado)
        return resultado


def _reconhecer(chaves) -> bool:
    """Pergunta ao Google de qual serviço é cada chave AQ. ainda desconhecida. Verdadeiro se descobriu alguma."""
    achou = False
    for campo in ("google", "vertex"):
        chave = str((chaves if isinstance(chaves, dict) else {}).get(campo) or "").strip()
        if chave and not servico.conhecido(chave):
            achou = bool(servico.descobrir(chave)) or achou
    return achou


def estado() -> dict:
    cfg = carregar()
    if _reconhecer(cfg.get("chaves")):
        cfg = carregar()                     # agora cada chave aparece no campo do serviço dela
    google = str(cfg.get("chaves", {}).get("google") or "").strip()
    escolha = cfg.get("escolha") or {}
    teste = _testado("google", google, _testar_google) if google else {"ok": False, "detalhe": "Chave Google vazia."}
    return {
        "google_salva": bool(google),
        "google_mascara": _mascara(google),
        "google_teste": teste,
        "vertex_salva": bool(str(cfg.get("chaves", {}).get("vertex") or "").strip()),
        "openrouter_salva": bool(str(cfg.get("chaves", {}).get("openrouter") or "").strip()),
        "vertex_teste": _testado("vertex", str(cfg.get("chaves", {}).get("vertex") or "").strip(), _testar_vertex) if str(cfg.get("chaves", {}).get("vertex") or "").strip() else None,
        "openrouter_teste": _testado("openrouter", str(cfg.get("chaves", {}).get("openrouter") or "").strip(), _testar_openrouter) if str(cfg.get("chaves", {}).get("openrouter") or "").strip() else None,
        "openai_salva": bool(str(cfg.get("chaves", {}).get("openai") or "").strip()),
        "anthropic_salva": bool(str(cfg.get("chaves", {}).get("anthropic") or "").strip()),
        "eleven_salva": bool(str(cfg.get("chaves", {}).get("elevenlabs") or "").strip()),
        "jev_salva": bool(str(cfg.get("chaves", {}).get("jev") or "").strip()),
        "voz": escolha.get("voz_modelo") or "models/gemini-3.8-live",
        "cerebro": escolha.get("cerebro_modelo") or "gemini-3.8-flash",
        "nivel": escolha.get("nivel") or "equilibrado",
        "idioma": cfg.get("idioma") or "Portuguese",
    }


def _mensagem_curta(exc: Exception) -> str:
    texto = " ".join(str(exc).split())
    if "<html" in texto.lower() or texto.startswith("<!DOCTYPE"):
        return "o endereço não existe para essa chave."
    if "ListModels" in texto and "blocked" in texto.lower():
        return "a listagem de modelos está bloqueada, mas a chave pode funcionar na conversa."
    return texto[:180]


def _ping(chave: str, vertex: bool) -> dict:
    try:
        from jarvis.nucleo import ia
        client = ia.novo_cliente(chave, prazo_ms=15_000)
    except Exception:
        from google import genai
        client = genai.Client(vertexai=vertex, api_key=chave) if vertex else genai.Client(api_key=chave)
    ultimo = ""
    for modelo in ("gemini-2.5-flash", "gemini-3.5-flash-lite"):
        try:
            resp = client.models.generate_content(model=modelo, contents="ok")
            if getattr(resp, "text", None) or resp:
                return {"ok": True, "detalhe": "A conta respondeu."}
        except Exception as exc:
            ultimo = _mensagem_curta(exc)
    return {"ok": False, "detalhe": ultimo or "A conta não respondeu."}


def _testar_google(chave: str) -> dict:
    if servico.e_vertex(chave):
        return {"ok": False, "detalhe": "Essa chave é Vertex. Cole no campo Vertex, não no Google."}
    try:
        resultado = _ping(chave, vertex=False)
    except Exception as exc:
        return {"ok": False, "detalhe": _mensagem_curta(exc)}
    if resultado["ok"]:
        return {"ok": True, "detalhe": "A conta Google respondeu."}
    return {"ok": False, "detalhe": "A conta Google recusou a chave: " + resultado["detalhe"]}


def _testar_vertex(chave: str) -> dict:
    if not str(chave).startswith("AQ."):
        return {"ok": False, "detalhe": "A chave Vertex precisa começar com AQ."}
    try:
        resultado = _ping(chave, vertex=True)
    except Exception as exc:
        return {"ok": False, "detalhe": _mensagem_curta(exc)}
    if resultado["ok"]:
        return {"ok": True, "detalhe": "A conta Vertex respondeu."}
    if not servico.conhecido(chave):
        return {"ok": False, "detalhe": "O Google ainda não aceitou esta chave, nem no Gemini nem na Vertex. Se ela é "
                                        "nova, espere um minuto e salve de novo. Se continuar, crie outra."}
    return {"ok": False, "detalhe": "A conta Vertex recusou a chave: " + resultado["detalhe"]}


def _tem_agenda() -> bool:
    """A agenda e o e-mail só aparecem quando a parte que liga a conta existe."""
    return parte("paineis.google") is not None


def visao() -> dict:
    """Peças do briefing: clima, notícias e, com a conta ligada, agenda e e-mail."""
    from jarvis.radar.noticias import por_tema
    from jarvis.rotina.clima import agora

    def ou_nada(ler, nada):
        try:
            return ler() or nada
        except Exception:
            return nada

    quadro = {"clima": ou_nada(agora, {}),
              "noticias": [{k: n.get(k) or "" for k in ("titulo", "fonte", "tema")}
                           for n in ou_nada(lambda: por_tema(limite=2), [])[:2]]}
    if _tem_agenda():
        from jarvis.rotina import agenda, email
        for nome, fonte in (("agenda", agenda), ("email", email)):
            dados = ou_nada(fonte.consultar, {"itens": [], "status": "indisponivel"})
            quadro |= {nome: dados["itens"][:4], f"{nome}_status": dados["status"]}
    return quadro


def passos() -> list[dict]:
    cfg = carregar()
    mic = _tem_microfone()
    cam = _tem_camera()
    chaves = cfg.get("chaves", {})
    chave = bool(str(cfg.get("gemini_api_key") or chaves.get("google") or chaves.get("vertex") or "").strip())
    rosto = _rosto_cadastrado()
    return [
        {"id": "passos_mic", "ok": mic},
        {"id": "passos_cam", "ok": cam},
        {"id": "passos_chave", "ok": chave},
        {"id": "passos_rosto", "ok": rosto},
        {"id": "passos_cfg", "ok": bool(cfg.get("onboarding_ok"))},
    ]


def _testar_openrouter(chave: str) -> dict:
    try:
        from urllib.request import Request, urlopen
        req = Request("https://openrouter.ai/api/v1/models", headers={"Authorization": f"Bearer {chave}"})
        with urlopen(req, timeout=8) as resp:
            dados = json.loads(resp.read().decode("utf-8"))
        if dados.get("data"):
            return {"ok": True, "detalhe": "O OpenRouter respondeu."}
        return {"ok": False, "detalhe": "O OpenRouter não devolveu modelos."}
    except Exception as exc:
        return {"ok": False, "detalhe": f"O OpenRouter recusou a chave: {exc}"[:220]}


def _tem_microfone() -> bool:
    try:
        import sounddevice as sd
        return any(d.get("max_input_channels", 0) > 0 for d in sd.query_devices())
    except Exception:
        return False


def _tem_camera() -> bool:
    try:
        if sys.platform == "darwin":        # no Mac só lista: abrir aqui acenderia a luz da câmera à toa
            from jarvis import camera_mac
            return bool(camera_mac.listar())
        if sys.platform != "win32":
            from jarvis import camera_linux
            return bool(camera_linux.listar())
        import cv2
        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        ok = cap.isOpened()
        cap.release()
        return bool(ok)
    except Exception:
        return False


def _rosto_cadastrado() -> bool:
    from jarvis.identidade.rosto import cadastrado
    return cadastrado()


def pagina() -> str:
    """A página de ajustes. <!--parte:nome|texto grátis--> dá lugar a pagina/nome.html da pasta paga que estiver
    aberta; sem ela, ao texto grátis, ou a nada."""
    from jarvis.painel import __path__ as pastas

    def trecho(achado) -> str:
        antes, nome, gratis, depois = achado.groups()
        arquivo = next((a for p in pastas if (a := Path(p) / "pagina" / f"{nome}.html").is_file()), None)
        if arquivo is None:
            return f"{antes}{gratis}{depois}" if gratis else ""
        texto = arquivo.read_text(encoding="utf-8")
        return montar(texto) if texto.endswith("\n") else f"{antes}{texto}{depois}"

    def montar(texto: str) -> str:
        return re.sub(r"([ \t]*)<!--parte:([\w-]+)(?:\|(.*?))?-->(\n?)", trecho, texto)
    return montar((NOSSO / "jarvis/painel/pagina.html").read_text(encoding="utf-8"))


def definir_ui(ui) -> None:
    """A janela, para o que se escreve aqui chegar à voz."""
    global _ui
    _ui = ui


_pagas = parte("painel.rotas_pagas")
_ui = None


class _Handler(*([_pagas.RotasPagas] if _pagas else []), BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    _TIPOS_ESTILO = {".css": "text/css; charset=utf-8", ".woff2": "font/woff2", ".svg": "image/svg+xml",
                     ".json": "application/json; charset=utf-8", ".txt": "text/plain; charset=utf-8"}

    def _estilo(self, relativo: str) -> None:
        """Design system (tokens, fontes, ícones, comandos). Só o que está em painel/estilo sai por aqui."""
        raiz = (NOSSO / "jarvis" / "painel" / "estilo").resolve()
        alvo = (raiz / relativo).resolve()
        tipo = self._TIPOS_ESTILO.get(alvo.suffix.lower())
        try:
            alvo.relative_to(raiz)
            raw = alvo.read_bytes() if tipo else None
        except (ValueError, OSError):
            raw = None
        if raw is None:
            self._json(404, {"erro": "não encontrado"})
            return
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "max-age=3600")
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, codigo: int, corpo) -> None:
        raw = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _daqui(self, escrita: bool) -> bool:
        """Só o painel aberto nesta máquina conversa com o servidor.

        O endereço pedido tem de ser o local: sem isso, um site que aponte o próprio nome para
        127.0.0.1 leria as chaves. Na escrita, o pedido não pode vir de outra página: sem isso,
        qualquer site aberto no navegador trocaria ajustes ou ligaria um servidor MCP."""
        porta = self.server.server_port
        if (self.headers.get("Host") or "").strip().lower() not in (f"127.0.0.1:{porta}", f"localhost:{porta}"):
            return False
        if not escrita:
            return True
        origem = self.headers.get("Origin")
        if origem and origem not in (f"http://127.0.0.1:{porta}", f"http://localhost:{porta}"):
            return False
        return (self.headers.get("Sec-Fetch-Site") or "same-origin") in ("same-origin", "none")

    def do_GET(self) -> None:
        caminho = urlparse(self.path).path
        if not self._daqui(False):
            self._json(403, {"ok": False, "erro": "Use o painel local do Jarvis."})
            return
        if caminho in ("/", "/index.html"):
            raw = pagina().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if caminho.startswith("/estilo/"):
            self._estilo(caminho[len("/estilo/"):])
            return
        if caminho == "/api/ajustes":
            _reconhecer(carregar().get("chaves"))      # antes de preencher os campos: a chave pode mudar de um para o outro
            self._json(200, carregar())
            return
        if caminho == "/api/cameras":
            from jarvis import camera
            self._json(200, {"cameras": camera.listar(), "favorita": camera.preferida(),
                             "em_uso": camera.ao_vivo.nome if camera.ao_vivo.ativa() else ""})
            return
        if caminho == "/api/camera/foto":
            from jarvis import camera
            try:
                jpeg, nome = camera.foto_de_teste()
            except Exception as exc:
                self._json(200, {"ok": False, "detalhe": str(exc)})
                return
            import base64
            self._json(200, {"ok": True, "nome": nome, "foto": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()})
            return
        if caminho == "/api/passos":
            self._json(200, passos())
            return
        if caminho == "/api/estado":
            self._json(200, estado())
            return
        if caminho == "/api/modelos":
            from jarvis.provedores.descobrir import listar
            self._json(200, listar())
            return
        if caminho == "/api/textos":
            from jarvis.texto import todos
            self._json(200, todos())
            return
        if caminho == "/api/diario":
            from jarvis.diario import listar
            self._json(200, listar())
            return
        if caminho == "/api/briefing":
            from jarvis.rotina.bomdia import montar
            try:
                texto = montar()
            except Exception as exc:
                texto = str(exc)
            self._json(200, {"texto": texto})
            return
        if caminho == "/api/visao":
            self._json(200, visao())
            return
        if caminho == "/api/perfil":
            from jarvis.radar.perfil import carregar as ler_perfil, assuntos
            dados = ler_perfil()
            self._json(200, {"respostas": dados["respostas"], "assuntos": assuntos(),
                             "feedback_registrado": len(dados["feedback"])})
            return
        if caminho == '/api/memoria':
            from urllib.parse import parse_qs
            from jarvis.memoria.ferramenta import executar
            from jarvis.memoria.servico import instancia as memoria
            query = parse_qs(urlparse(self.path).query)
            try:
                acao = query.get('acao', ['estado'])[0]
                dados = executar({'acao': acao, 'query': query.get('query', [''])[0],
                                  'limite': int(query.get('limite', ['8'])[0]), 'id': int(query.get('id', ['0'])[0])})
                if acao == 'estado':
                    dados['registros'] = memoria().listar(100)
                self._json(200, dados)
            except (ValueError, TypeError):
                self._json(400, {'ok': False, 'erro': 'Consulta de memória inválida.'})
            return
        if caminho == "/api/tokens":
            from jarvis.tokens import resumo
            self._json(200, resumo())
            return
        if caminho == "/api/monitor":
            from jarvis.hud.hardware import ler
            self._json(200, ler())
            return
        if caminho == "/api/fontes":
            cfg = carregar()
            imap = cfg.get("imap") or {}
            fontes = {"feeds": len(cfg.get("feeds") or [])}
            if _tem_agenda():
                fontes |= {"agenda": bool(str(cfg.get("agenda_ics") or "").strip()),
                           "email": bool(str(imap.get("host") or "").strip() and str(imap.get("user") or "").strip())}
            if parte("saude.coletar"):
                fontes |= {nome: bool(str(cfg.get(f"{nome}_token") or "").strip()) for nome in ("oura", "strava")}
            self._json(200, fontes)
            return
        if caminho == "/api/licenca":
            from jarvis.licenca import situacao
            self._json(200, situacao())
            return
        if caminho == "/api/atualizacao":
            from jarvis.atualizacao import situacao as da_atualizacao
            self._json(200, da_atualizacao())
            return
        if _pagas and self.ler_da_paga(caminho):
            return
        self._json(404, {"erro": "não encontrado"})

    def do_POST(self) -> None:
        caminho = urlparse(self.path).path
        if not self._daqui(True):
            self._json(403, {"ok": False, "erro": "Use o painel local do Jarvis."})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > 2 * 1024 * 1024:
            self._json(413, {"ok": False, "erro": "Pedido maior que 2 MB."})
            return
        if caminho == '/api/memoria' and n > 65536:
            self._json(413, {'ok': False, 'erro': 'Pedido maior que 64 KB.'})
            return
        bruto = self.rfile.read(n) if n else b""
        if caminho == '/api/memoria':
            from jarvis.memoria.ferramenta import executar
            origin = self.headers.get('Origin')
            if (origin and origin not in (f'http://127.0.0.1:{self.server.server_port}', f'http://localhost:{self.server.server_port}')) or self.headers.get('X-Jarvis-Local') != '1':
                self._json(403, {'ok': False, 'erro': 'Use o painel local do Jarvis.'})
                return
            try:
                dados = json.loads(bruto.decode('utf-8'))
                if not isinstance(dados, dict):
                    raise ValueError('Pedido inválido')
                self._json(200, executar(dados, 'usuario_painel'))
            except (ValueError, TypeError) as exc:
                self._json(409 if 'conflito:' in str(exc) else 400, {'ok': False, 'erro': str(exc)[:180]})
            return
        if caminho == "/api/perfil":
            from jarvis.radar.perfil import responder
            try:
                dados = json.loads(bruto.decode("utf-8"))
                if not isinstance(dados, dict):
                    raise ValueError()
                for chave in ("assuntos", "evitar", "apresentacao"):
                    if chave in dados:
                        responder(chave, str(dados[chave]), "onboarding", permitir_vazio=True)
                self._json(200, {"ok": True})
            except (ValueError, OSError, TypeError):
                self._json(400, {"erro": "Não foi possível salvar o perfil."})
            return
        if caminho == "/api/camera":
            from jarvis import camera
            try:
                dados = json.loads(bruto.decode("utf-8") or "{}")
                self._json(200, camera.escolher_nos_ajustes(str(dados.get("nome") or "")))
            except Exception as exc:
                self._json(200, {"ok": False, "detalhe": str(exc)})
            return
        if caminho == "/api/licenca":
            from jarvis.licenca import Invalida, ativar, situacao
            try:
                ativar(str(json.loads(bruto.decode("utf-8") or "{}").get("chave") or ""))
                self._json(200, {"ok": True, **situacao()})
            except Invalida as motivo:
                self._json(200, {"ok": False, "detalhe": str(motivo)})
            except (ValueError, AttributeError, OSError):
                self._json(400, {"ok": False, "detalhe": "Não consegui guardar a chave. Tente de novo."})
            return
        if caminho in ("/api/atualizacao/procurar", "/api/atualizacao/atualizar"):
            from jarvis import atualizacao
            self._json(200, atualizacao.olhar() if caminho.endswith("procurar") else atualizacao.atualizar())
            return
        if caminho == "/api/ajustes":
            try:
                dados = json.loads(bruto.decode("utf-8") or "{}")
            except Exception:
                self._json(400, {"erro": "json inválido"})
                return
            _reconhecer(dados.get("chaves") if isinstance(dados, dict) else None)
            salvo = salvar(dados)
            avisar = getattr(_ui, "chaves_mudaram", None)
            if callable(avisar):
                avisar()
            resumo = estado()
            self._json(200, {"ok": True, "estado": resumo, "ajustes": {"idioma": salvo.get("idioma")}})
            return
        if caminho == "/api/tokens/zerar":
            from jarvis.tokens import zerar
            zerar()
            self._json(200, {"ok": True})
            return
        if caminho == "/api/estacoes":
            from jarvis.hud.camada import pedir_estacoes
            pedir_estacoes()
            self._json(200, {"ok": True})
            return
        if caminho == "/api/rosto":
            from jarvis.identidade.rosto import cadastrar
            ok, msg = cadastrar()
            self._json(200 if ok else 400, {"ok": ok, "mensagem": msg})
            return
        if caminho == "/api/lkm2/reiniciar":
            self._json(200, {"ok": True, "detalhe": "Vou fechar e abrir de novo."})
            threading.Thread(target=_reiniciar_depois, daemon=False).start()
            return
        if caminho == "/api/comando":
            self._post_comando(bruto)
            return
        if _pagas and self.escrever_na_paga(caminho, bruto):
            return
        self._json(404, {"erro": "não encontrado"})

    def _post_comando(self, bruto: bytes) -> None:
        """Um texto para a sessão de voz, como se o usuário tivesse falado (sem a transcrição).

        Serve para testar o comportamento do modelo de voz sem microfone. Só desta máquina."""
        if self.headers.get("X-Jarvis-Local") != "1":
            self._json(403, {"ok": False, "erro": "Use o painel local do Jarvis."})
            return
        try:
            dados = json.loads(bruto.decode("utf-8") or "{}")
            texto = " ".join(str(dados.get("texto") or "").split())[:4000]
        except (ValueError, UnicodeDecodeError, AttributeError):
            self._json(400, {"ok": False, "erro": "Pedido inválido."})
            return
        if not texto:
            self._json(400, {"ok": False, "erro": "Faltou o texto."})
            return
        ui = _ui
        enviar = getattr(ui, "on_text_command", None)
        if not callable(enviar):
            self._json(409, {"ok": False, "erro": "A sessão de voz ainda não está pronta."})
            return
        try:
            ui.write_log(f"You: {texto}")
        except Exception:
            pass
        threading.Thread(target=enviar, args=(texto,), daemon=True, name="comando-texto").start()
        self._json(200, {"ok": True})

class _Servidor(ThreadingHTTPServer):
    """Uma porta, um Jarvis. Sem isto cada abertura soma outro ouvinte e o
    navegador cai no processo antigo."""

    # No Mac a conexão recém-fechada segura a porta por ~30 s e reabrir o app deixava o painel fora do
    # ar. Lá o SO_REUSEADDR só libera essa espera: com outro Jarvis ouvindo, a porta continua recusada.
    allow_reuse_address = sys.platform == "darwin"

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _reiniciar_depois() -> None:
    time.sleep(0.4)
    from jarvis.aplicativo import reiniciar
    reiniciar()


def iniciar() -> str:
    def _servir() -> None:
        try:
            httpd = _Servidor(("127.0.0.1", PORTA), _Handler)
        except OSError as exc:
            print(f"[Painel] porta {PORTA} ocupada: {exc}")
            return
        print(f"[Painel] {url()}")
        httpd.serve_forever()

    threading.Thread(target=_servir, name="painel-lkm2", daemon=True).start()
    return url()

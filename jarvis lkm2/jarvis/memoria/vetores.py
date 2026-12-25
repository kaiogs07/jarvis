"""RPC local com tempo limitado; o modelo nunca é importado pelo processo do Qt."""
from __future__ import annotations
import json
import os
import queue
import subprocess
import threading
import time
import atexit
from pathlib import Path

MODELO = 'google/embeddinggemma-2'
DIM = 256

class Vetores:
    def __init__(self, config):
        self.config = config
        self.lock = threading.Lock()
        self.proc = None
        self.fila = queue.Queue()
        self.estado = 'nao_carregado'
        self.device = ''
        self.revision = ''
        self.ultima = time.monotonic()
        self.config_carregada = None
        self.finalizado = False
        atexit.register(self.encerrar)
        def liberar_ocioso():
            while True:
                time.sleep(30)
                if self.proc and time.monotonic() - self.ultima > 300 and self.lock.acquire(blocking=False):
                    try:
                        self.encerrar()
                    finally:
                        self.lock.release()
        threading.Thread(target=liberar_ocioso, daemon=True, name='memoria-embeddings-ociosidade').start()

    def status(self):
        python = Path(self.config().get('python_embedding', ''))
        return {'modelo': MODELO, 'dimensoes': DIM, 'estado': self.estado,
                'ambiente_disponivel': python.is_file(), 'device': self.device,
                'revision': self.revision}

    def encerrar(self):
        if self.proc:
            try:
                self.proc.kill()
                self.proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                pass
            self.proc = None
        self.estado = 'nao_carregado'

    def _abrir(self):
        cfg = self.config()
        self.config_carregada = (cfg.get('python_embedding'), cfg.get('device'), cfg.get('semantica'))
        python = Path(cfg.get('python_embedding', ''))
        if not cfg.get('semantica', True) or not python.is_file():
            self.estado = 'indisponivel'
            return False
        env = os.environ.copy()
        env['PYTHONIOENCODING'] = 'utf-8'
        env['HF_HUB_OFFLINE'] = '1'
        env['TRANSFORMERS_OFFLINE'] = '1'
        env['HF_HUB_DISABLE_TELEMETRY'] = '1'
        self.fila = queue.Queue()
        self.proc = subprocess.Popen([str(python), str(Path(__file__).with_name('vetores_worker.py'))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding='utf-8', env=env, cwd=str(python.parent),
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        proc, fila = self.proc, self.fila
        def ler():
            try:
                for linha in proc.stdout:
                    if linha.startswith('__VETORES__'):
                        fila.put(json.loads(linha[len('__VETORES__'):]))
            finally:
                fila.put({'ok': False, 'erro': 'processo_encerrado'})
        threading.Thread(target=ler, daemon=True, name='memoria-embeddings-rpc').start()
        return True

    def codificar(self, textos, consulta=False, timeout=45, carregar=False):
        """carregar=True: consulta que pode esperar o modelo subir (a busca de documentos pedida pelo usuário)."""
        if self.finalizado:
            return None
        if not self.lock.acquire(timeout=10 if carregar else .15 if consulta else 2):
            return None
        try:
            cfg = self.config()
            if self.proc and self.config_carregada != (cfg.get('python_embedding'), cfg.get('device'), cfg.get('semantica')):
                self.encerrar()
            if not self.proc or self.proc.poll() is not None:
                # A primeira carga só acontece na indexação em segundo plano.
                if consulta and not carregar:
                    return None
                self.estado = 'carregando'
                if not self._abrir():
                    return None
            cfg = self.config()
            self.proc.stdin.write(json.dumps({'textos': textos, 'consulta': consulta, 'dim': DIM,
                                             'modelo': MODELO, 'device': cfg.get('device', 'auto')}, ensure_ascii=True) + '\n')
            self.proc.stdin.flush()
            resposta = self.fila.get(timeout=timeout)
            if not resposta.get('ok'):
                self.encerrar()
                self.estado = 'indisponivel:' + str(resposta.get('erro', 'modelo'))
                return None
            self.estado, self.device, self.revision = 'pronto', resposta.get('device', ''), resposta.get('revision', '')
            self.ultima = time.monotonic()
            return resposta['vetores']
        except (OSError, queue.Empty, ValueError):
            self.encerrar()
            self.estado = 'indisponivel:timeout_ou_modelo'
            return None
        finally:
            self.lock.release()

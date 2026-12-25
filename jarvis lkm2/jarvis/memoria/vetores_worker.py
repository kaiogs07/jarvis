"""Executado no ambiente já instalado do EmbeddingGemma, separado da voz."""
from __future__ import annotations
import json
import sys
import traceback
from pathlib import Path

def emitir(dados):
    print('__VETORES__' + json.dumps(dados, ensure_ascii=True), flush=True)

def main():
    modelo = None
    dispositivo = ''
    for linha in sys.stdin:
        try:
            pedido = json.loads(linha)
            if pedido.get('acao') == 'encerrar':
                return
            import torch
            if modelo is None:
                from sentence_transformers import SentenceTransformer
                torch.set_num_threads(4)
                dispositivo = pedido.get('device', 'auto')
                if dispositivo == 'auto':
                    # Mac com chip Apple: 'mps' (a placa integrada), em float32.
                    mps = getattr(torch.backends, 'mps', None)
                    dispositivo = ('cuda' if torch.cuda.is_available()
                                   else 'mps' if mps is not None and mps.is_available() else 'cpu')
                def abrir(device):
                    dtype = torch.bfloat16 if device == 'cuda' and torch.cuda.is_bf16_supported() else torch.float32
                    return SentenceTransformer(
                        pedido.get('modelo', 'google/embeddinggemma-2'), device=device,
                        local_files_only=True, model_kwargs={'dtype': dtype},
                        config_kwargs={'vision_config': None, 'audio_config': None})
                try:
                    modelo = abrir(dispositivo)
                except (RuntimeError, torch.OutOfMemoryError):
                    if dispositivo not in ('cuda', 'mps'):
                        raise
                    if dispositivo == 'cuda':
                        torch.cuda.empty_cache()
                    dispositivo = 'cpu'
                    modelo = abrir(dispositivo)
            textos = pedido.get('textos', [])
            if not isinstance(textos, list) or len(textos) > 16 or any(not isinstance(t, str) or len(t) > 16000 for t in textos):
                raise ValueError('Lote de embeddings inválido')
            dim = int(pedido.get('dim', 256))
            if dim not in (128, 256, 512, 768):
                raise ValueError('Dimensão inválida')
            def codificar():
                return modelo.encode(textos or ['memória'], prompt_name='SearchQuery' if pedido.get('consulta') else 'Document',
                                     truncate_dim=dim, normalize_embeddings=True, show_progress_bar=False)
            try:
                embeddings = codificar()
            except (RuntimeError, torch.OutOfMemoryError):
                if dispositivo not in ('cuda', 'mps'):
                    raise
                modelo = modelo.to('cpu').float()
                if dispositivo == 'cuda':
                    torch.cuda.empty_cache()
                dispositivo = 'cpu'
                embeddings = codificar()
            if not torch.isfinite(torch.as_tensor(embeddings)).all():
                raise ValueError('Embedding não finito')
            from transformers.utils.hub import cached_file
            config_file = cached_file(pedido.get('modelo', 'google/embeddinggemma-2'), 'config.json', local_files_only=True)
            revision = Path(config_file).parent.name
            emitir({'ok': True, 'device': dispositivo, 'dim': dim,
                    'revision': revision,
                    'vetores': embeddings.tolist() if textos else []})
        except Exception as exc:
            # Sem texto do documento ou credenciais na saída de diagnóstico.
            emitir({'ok': False, 'erro': type(exc).__name__, 'device': dispositivo})
            traceback.print_exc(file=sys.stderr)

if __name__ == '__main__':
    main()

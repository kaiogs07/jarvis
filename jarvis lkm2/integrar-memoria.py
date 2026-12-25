"""Conecta a instalação existente do Gemma e a ferramenta compartilhada do Hermes."""
import argparse
import json
from pathlib import Path
from jarvis.configuracao import NOSSO, HERMES_HOME
from jarvis.memoria.servico import Memoria, PASTA

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--python-embedding', default=r'C:\EmbeddingGemma 2\.venv\Scripts\python.exe')
    args = parser.parse_args()
    python = Path(args.python_embedding).resolve()
    if not python.is_file():
        raise SystemExit('Interpretador do EmbeddingGemma não encontrado.')
    mem = Memoria(automatico=False)
    cfg = mem.config()
    cfg['python_embedding'] = str(python)
    from jarvis.arquivo import gravar_json
    gravar_json(mem.config_path, cfg)
    mem.importar_legado()
    plugin = HERMES_HOME / 'plugins/lkm2-memoria'
    plugin.mkdir(parents=True, exist_ok=True)
    (plugin / 'plugin.yaml').write_text('name: lkm2-memoria\nversion: 1.0.0\ndescription: Contexto e memória compartilhados do Jarvis.\nauthor: LKM2\nprovides_tools:\n  - memoria_jarvis\n', encoding='utf-8')
    (plugin / '__init__.py').write_text(
        'import sys\n' + f'sys.path.insert(0, {str(NOSSO)!r})\n'
        'from jarvis.memoria.ferramenta import SCHEMA, DESCRICAO, ferramenta\n'
        'def _run(parameters, **kwargs):\n    return ferramenta(parameters, hermes=True)\n'
        'def register(ctx):\n    ctx.register_tool(name="memoria_jarvis",toolset="memoria_jarvis",'
        'schema={"name":"memoria_jarvis","description":DESCRICAO,"parameters":SCHEMA},handler=_run)\n', encoding='utf-8')
    import yaml
    config = HERMES_HOME / 'config.yaml'
    dados = yaml.safe_load(config.read_text(encoding='utf-8')) if config.exists() else {}
    enabled = dados.setdefault('plugins', {}).setdefault('enabled', [])
    if 'lkm2-memoria' not in enabled:
        enabled.append('lkm2-memoria')
    gravar_json(config, dados)
    manifest = HERMES_HOME / 'capacidades.json'
    dados = json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else {}
    for campo, valor in (('plugins', 'lkm2-memoria'), ('toolsets', 'memoria_jarvis')):
        if valor not in dados.setdefault(campo, []):
            dados[campo].append(valor)
    gravar_json(manifest, dados)
    print(json.dumps({'ok': True, 'banco': str(mem.db_path), 'python_embedding': str(python),
                      'registros_importados': mem.estado()['longo']['registros']}, ensure_ascii=True))

if __name__ == '__main__':
    main()

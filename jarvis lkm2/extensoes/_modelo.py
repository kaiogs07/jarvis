"""Modelo de extensão do Jarvis: divide a conta do restaurante.

Copie este arquivo com outro nome, sem o _ do começo (conta.py, por exemplo), mude o que
precisar e abra o Jarvis de novo. As extensões são lidas uma vez, na abertura.

Uma extensão faz tudo que você pode fazer neste computador, e abrir o Jarvis já executa o
arquivo, mesmo que ela esteja desligada em Plugins. Só use as de quem você confia.

Um arquivo de apoio, com _ no começo do nome, não vira ferramenta:
    from extensoes._apoio import minha_funcao
Biblioteca pesada se importa dentro da função que a usa, para não atrasar a abertura.
"""

from __future__ import annotations

import json

# O nome que o Jarvis usa por dentro: letras sem acento, números e _. Sem NOME, vale o nome do arquivo.
NOME = "dividir_conta"

# É por este texto que o Jarvis decide quando chamar. Diga para que serve, quando usar e quando não usar.
DESCRICAO = (
    "Divide o valor de uma conta entre várias pessoas, com ou sem gorjeta. Use quando o usuário pedir para rachar "
    "ou dividir uma conta. Se ele não disse o valor ou quantas pessoas são, pergunte antes de chamar."
)

# Tipos: STRING (aceita "enum"), NUMBER, INTEGER, BOOLEAN, ARRAY (com "items") e OBJECT (com "properties").
SCHEMA = {"type": "OBJECT", "required": ["valor", "pessoas"], "properties": {
    "valor": {"type": "NUMBER", "description": "Total da conta, em reais."},
    "pessoas": {"type": "INTEGER", "minimum": 1, "maximum": 100},
    "gorjeta": {"type": "NUMBER", "minimum": 0, "description": "Em porcentagem. Sem ela, não soma nada."},
}}

# Opcional: uma seção na folha "Ajustes dos plugins". Tire os comentários para usar.
# AJUSTES = {
#     "namespace": "dividir_conta",          # onde os valores ficam guardados
#     "title": "Dividir a conta",
#     "fields": [
#         # type: "text", "password", "toggle" ou "choice" (com "options": [...])
#         {"key": "gorjeta", "type": "text", "label": "Gorjeta de costume (%)", "default": "10"},
#     ],
#     # Botão de teste. Recebe os valores da folha e devolve (deu_certo, mensagem).
#     "action": {"label": "Testar", "run": lambda valores: (True, f"Gorjeta: {valores.get('gorjeta')}%")},
# }
# Para ler o que foi gravado, dentro da função:
#     from jarvis.nucleo import preferencias
#     gorjeta = preferencias.ajustes_extensao("dividir_conta").get("gorjeta")


def ferramenta(parameters: dict, player=None, session_memory=None) -> str:
    """Recebe o que o modelo preencheu e devolve um texto. O Jarvis conta o resultado com as palavras dele."""
    # O modelo pode mandar número como texto ou deixar um campo de fora: confira antes de usar.
    try:
        valor = float(parameters.get("valor"))
        pessoas = int(float(parameters.get("pessoas")))
        gorjeta = float(parameters.get("gorjeta") or 0)
    except (TypeError, ValueError, OverflowError):
        return json.dumps({"ok": False, "detalhe": "Preciso do valor da conta e de quantas pessoas são, em números."},
                          ensure_ascii=False)
    if valor <= 0 or pessoas < 1 or gorjeta < 0:
        return json.dumps({"ok": False, "detalhe": "O valor e o número de pessoas precisam ser maiores que zero."},
                          ensure_ascii=False)

    total = valor * (1 + gorjeta / 100)
    cada = f"{total / pessoas:.2f}".replace(".", ",")

    if player is not None:      # a janela do Jarvis; pode não haver uma
        player.write_log(f"SYS: Conta dividida por {pessoas}.")
    return json.dumps({"ok": True, "detalhe": f"Dá R$ {cada} para cada pessoa.", "total": round(total, 2)},
                      ensure_ascii=False)

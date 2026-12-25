# Vidro orbital: a linguagem visual do Jarvis

Redesign de 14/10/2026. Junta duas referências:

- **Interfaces do macOS e do visionOS:** vidro fosco com desfoque real, cantos contínuos, tipografia refinada e muito respiro.
- **Instrumentos de *Oblivion* (2013):** linhas finas, telemetria discreta e um núcleo orbital no centro.

O núcleo é uma imagem abstrata do estado do assistente, sem alegar retratar a arquitetura de um modelo.

## Princípios

- **Silêncio visual:** grafite profundo, poucas linhas, hierarquia por tipografia e profundidade (camadas de vidro), não por molduras.
- **Um acento só:** o gelo `#9fdcff`, configurável em Identidade e aparência. A cor escolhida define o **matiz**; saturação e brilho ficam com o tema (`hud.normalizar_acento`). Um azul puro vira um lavanda legível.
- **Cor só para estado.** Mantém a convenção antiga:

  | Estado | Cor | Movimento |
  |---|---|---|
  | Escutando | ciano `#7fd6ff` | ondas que convergem |
  | Falando | âmbar `#ffb35c` | ondas que saem, puxadas pela voz |
  | Pensando | âmbar claro `#ffc27a` | giro rápido e órbitas em precessão |
  | Desligado ou em espera | vermelho `#ff5a5f` | rotação parada, só um pulso lento |

- **Movimento físico:** curvas de mola em vez de piscadas, transições de cor curtas e rotação integrada no tempo (trocar de estado não dá saltos). Respeita `prefers-reduced-motion`.

## Onde a linguagem mora

Uma única fonte, `interface-web/design/`:

| Arquivo | Conteúdo |
|---|---|
| `tokens.css` | cores, vidro em três níveis, raios, espaços, tipografia, sombras e molas. É a fonte da verdade. |
| `fontes.css` + `fontes/` | Inter variável, com eixo óptico, e Geist Mono, ambas SIL OFL e empacotadas. Nada é baixado em tempo de execução. |
| `base.css` | primitivos com prefixo `v-`: vidro, widget, botões, campos, alternador, segmentado, pílulas, lista agrupada, folha, alerta, avisos, anel e medidor. Funcionam em React e em HTML puro. |
| `icones.ts` | 82 ícones próprios: grade 24, traço 1,5, pontas arredondadas. |
| `primitivos.tsx` | camada React fina sobre as classes `v-`. |
| `comandos.ts` | exemplos de pedidos, usados pela busca Ctrl+K. |
| `vivo.tsx` → `design.html` | catálogo vivo com todos os primitivos, para revisão. |

`npm run build`, em `interface-web`, compila tudo e roda `scripts/copiar-estilo.mjs`, que distribui o design system para quem não passa pelo Vite:

- `jarvis/painel/estilo/` (ajustes 8765, rota `/estilo/*`)
- `jarvis/remoto/static/estilo/` (celular, rota `/static/estilo/*`)
- `jarvis/interface/tema.py` (cores para o lado Qt; arquivo gerado, não editar)

## Superfícies

| Superfície | Implementação |
|---|---|
| HUD principal | `interface-web/hud` (React) dentro de `jarvis/interface/hud.py` (JanelaVidro). Barra no estilo da barra de menus, núcleo WebGL2 (`hud/nucleo.ts`), widgets de vidro, dock com campo de comando, Central de Controles, busca Ctrl+K, folhas, alerta de confirmação, leitura de notícias, legendas da conversa, briefing, quiz, vídeo e câmera. |
| Estação lateral | `interface-web/estacao`, numa JanelaVidro (`jarvis/interface/camada.py`). |
| Painéis OpenUI | `interface-web/src`, só a parte visual. Nomes, props, `TONS` e `REGRAS` intactos: a `versao` do catálogo não muda. Janelas sem moldura com `MolduraVidro`. |
| Ajustes (8765) | `jarvis/painel/pagina.html` no estilo dos Ajustes do Sistema: barra lateral com ícones e busca, cabeçalho de página, interruptores. Abre numa janela do Jarvis (`jarvis/interface/ajustes_janela.py`) e continua no navegador. |
| Acesso remoto | `jarvis/remoto/static/{login,app}.html` no estilo do iOS. A cifra, o áudio e os WebSockets não mudaram. |
| Ícone | `jarvis/interface/sistema.gerar_icone`: planeta de vidro com órbita e oclusão real. |

## Janela sem moldura

`jarvis/interface/janela_vidro.py`:

- **Desenho da moldura:** a página desenha a barra de título.
- **O que o Windows mantém:**
  - arrastar (`startSystemMove`)
  - bordas de redimensionar (`WM_NCHITTEST`)
  - encaixe e animação de maximizar (`WS_CAPTION | WS_THICKFRAME` com `WM_NCCALCSIZE`)
  - sombra e cantos do Windows 11 (DWM)

**Armadilha da moldura no Windows:** não chamar `super().nativeEvent`; com o PyQt6, antes da troca para o PySide6, isso derrubava o processo. Devolva `(False, 0)`.

## Ponte Python ↔ página

A ponte é JSON pelo QWebChannel, no mesmo protocolo dos painéis:

- **Python → página:** `estado`, `audio` (~30 por segundo), `log`, `pacote`, `telas`, `config`, `controles`, `folha`, `alerta`, `conteudo`, `revisao`, `quiz`, `briefing`, `noticias`, `video`, `camera_quadro`…
- **Página → Python:** `{tipo: "chamar", ferramenta, args}`, que vira o método `_acao_<ferramenta>` em `hud.py`.

Imagens (capas, quadros da câmera, QR) vão por `jarvis://app/midia/…` (`jarvis/interface/midia.py`), não em base64.

O vídeo continua nativo (`QGraphicsVideoItem`), sobreposto ao retângulo que a página reserva, porque o QtWebEngine do PyPI não tem H.264.

## Verificação

- `python -m testes.paineis.unidade` e `python -m testes.paineis.janela`
- `npm run build`, com a `versao` do catálogo inalterada (`0fa71730bd19`)

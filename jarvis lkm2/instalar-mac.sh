#!/bin/bash
# Instala o Jarvis no Mac. Na versão completa (pasta pago/), instala também a mente e liga ele ao
# Jarvis do Windows (rede Jarvis).
#
#   cd "jarvis lkm2" && ./instalar-mac.sh
#
# Opções:
#   --memoria-local   instala também o EmbeddingGemma 2 neste Mac (PyTorch + modelo, ~3 GB).
#                     Não precisa quando o Mac é estação: a memória e a busca rodam na central.
#   --sem-parear      não pergunta pela central no final.
#
# Pode rodar de novo quando quiser: refaz só o que falta.

set -euo pipefail

AQUI="$(cd "$(dirname "$0")" && pwd)"
RAIZ="$(dirname "$AQUI")"
BIBLIOTECA="$RAIZ/biblioteca"
HERMES_COMMIT="3f62bc534296ece8d89b94bd20ddad0fc34791d3"
MEMORIA_LOCAL=0
PAREAR=1
COMPLETA=0
[ -d "$AQUI/pago" ] && COMPLETA=1
for arg in "$@"; do
  case "$arg" in
    --memoria-local) MEMORIA_LOCAL=1 ;;
    --sem-parear) PAREAR=0 ;;
    *) echo "Opção desconhecida: $arg"; exit 2 ;;
  esac
done

passo() { printf '\n\033[1;36m▸ %s\033[0m\n' "$*"; }
aviso() { printf '\033[1;33m! %s\033[0m\n' "$*"; }
falha() { printf '\033[1;31m✗ %s\033[0m\n' "$*"; exit 1; }

[ "$(uname -s)" = "Darwin" ] || falha "Este instalador é para macOS."

# ── 1. Ferramentas do sistema ────────────────────────────────────────────────
passo "Ferramentas do sistema"
if ! xcode-select -p >/dev/null 2>&1; then
  aviso "Instalando as ferramentas de linha de comando da Apple (vai abrir uma janela)."
  xcode-select --install || true
  falha "Termine a instalação que abriu e rode ./instalar-mac.sh de novo."
fi

if ! command -v brew >/dev/null 2>&1; then
  for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do
    [ -x "$b" ] && eval "$("$b" shellenv)"
  done
fi
command -v brew >/dev/null 2>&1 || falha "Falta o Homebrew. Instale com:
  /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\"
e rode ./instalar-mac.sh de novo."

PACOTES=(python@3.12 git ffmpeg portaudio node)
# O Hermes só instala o que precisa no Python 3.14; no 3.12 ele fica sem as peças básicas e não abre.
[ "$COMPLETA" = 1 ] && PACOTES+=(python@3.14)
FALTAM=()
for p in "${PACOTES[@]}"; do brew list --formula "$p" >/dev/null 2>&1 || FALTAM+=("$p"); done
if [ ${#FALTAM[@]} -gt 0 ]; then
  echo "Instalando: ${FALTAM[*]}"
  brew install "${FALTAM[@]}"
fi
PY312="$(brew --prefix python@3.12)/bin/python3.12"
[ -x "$PY312" ] || falha "Python 3.12 não apareceu em $PY312."

# ── 2. Ambiente do aplicativo (.venv) ────────────────────────────────────────
passo "Ambiente do aplicativo (.venv)"
cd "$AQUI"
if [ ! -x .venv/bin/python3 ]; then
  "$PY312" -m venv .venv
fi
VPY="$AQUI/.venv/bin/python3"
"$VPY" -m pip install --upgrade pip wheel >/dev/null
if ! "$VPY" -m pip install -r requirements-mac.txt; then
  aviso "Alguma versão fixa não existe para o Mac; instalando pelas listas sem versão fixa."
  "$VPY" -m pip install -r requirements.txt \
    -r requirements-paineis.txt -r requirements-capacidades.txt -r requirements-radar.txt \
    pyobjc-framework-Quartz pyobjc-framework-ApplicationServices pyobjc-framework-AVFoundation pyobjc-framework-Cocoa pyobjc-framework-Vision pyobjc-framework-LocalAuthentication
  if [ "$COMPLETA" = 1 ]; then "$VPY" -m pip install -r pago/requirements-scanner.txt; fi
fi

# ── 3. Mente: Hermes (mesma versão do Windows) e OpenJarvis ──────────────────
if [ "$COMPLETA" = 1 ]; then
  passo "Mente (Hermes)"
  mkdir -p "$BIBLIOTECA"
  if [ ! -d "$BIBLIOTECA/hermes-agent/.git" ]; then
    git clone https://github.com/NousResearch/hermes-agent.git "$BIBLIOTECA/hermes-agent"
  fi
  ( cd "$BIBLIOTECA/hermes-agent"
    git fetch --quiet origin "$HERMES_COMMIT" 2>/dev/null || git fetch --quiet origin
    git checkout --quiet "$HERMES_COMMIT" 2>/dev/null || aviso "Não achei o commit do Windows; ficando na versão baixada."
    # Um ambiente antigo, feito com outro Python, sai do caminho sem ser apagado.
    if [ -x .venv/bin/python3 ] && ! .venv/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 14))'; then
      mv .venv ".venv-antiga-$(date +%Y%m%d%H%M%S)"
    fi
    [ -x .venv/bin/python3 ] || "$(brew --prefix python@3.14)/bin/python3.14" -m venv .venv
    .venv/bin/python3 -m pip install --upgrade pip wheel >/dev/null
    .venv/bin/python3 -m pip install -e ".[anthropic,ddgs,edge-tts]" )

  if [ ! -d "$BIBLIOTECA/OpenJarvis/.git" ]; then
    git clone --depth 1 https://github.com/open-jarvis/OpenJarvis.git "$BIBLIOTECA/OpenJarvis" \
      || aviso "OpenJarvis não baixou (é só a mente reserva; o Hermes é a principal)."
  fi
fi

# ── 4. Navegador do Playwright ─────────────────────────────────────────────
passo "Navegador"
if [ ! -d "/Applications/Google Chrome.app" ]; then
  "$VPY" -m playwright install chromium || aviso "Chromium do Playwright não instalou; o controle do navegador fica limitado."
fi

if [ "$COMPLETA" = 1 ]; then
  "$VPY" -m jarvis.identidade.dono || aviso "Os modelos de rosto do Sentinela não baixaram; rode depois: .venv/bin/python3 -m jarvis.identidade.dono"
fi

# ── 5. Memória local (opcional) ──────────────────────────────────────────────
if [ "$MEMORIA_LOCAL" = 1 ]; then
  passo "Memória local: EmbeddingGemma 2 com a placa do Mac (MPS)"
  [ -x .venv-memoria/bin/python3 ] || "$PY312" -m venv .venv-memoria
  .venv-memoria/bin/python3 -m pip install --upgrade pip wheel >/dev/null
  .venv-memoria/bin/python3 -m pip install torch -r requirements-memoria.txt
  if ! .venv-memoria/bin/python3 -c 'from huggingface_hub import snapshot_download; snapshot_download("google/embeddinggemma-2")'; then
    aviso "O modelo é restrito no Hugging Face: aceite a licença em huggingface.co/google/embeddinggemma-2,"
    aviso "rode '.venv-memoria/bin/hf auth login' e depois ./instalar-mac.sh --memoria-local de novo."
  fi
fi

# ── 6. Jarvis.app ────────────────────────────────────────────────────────────
passo "Jarvis.app em ~/Applications"
"$VPY" -c 'import sys; sys.path.insert(0, "."); from jarvis.mac import instalar_app; print(instalar_app()[0])'
"$VPY" -m compileall -q jarvis
if [ "$COMPLETA" = 1 ]; then "$VPY" -m compileall -q pago/jarvis; fi

# ── 7. Ligar ao Jarvis do Windows ────────────────────────────────────────────
# A rede só existe com a completa ativada: sem a chave, não há o que parear.
papel_na_rede() {
  "$VPY" -c 'import sys; sys.path.insert(0,"."); from jarvis import parte; r = parte("rede"); print(r.papel() if r else "sem-rede")'
}
PAPEL="$(papel_na_rede)"
if [ "$PAREAR" = 1 ] && [ "$PAPEL" != "estacao" ] && [ "$PAPEL" != "sem-rede" ]; then
  passo "Ligar este Mac ao Jarvis do Windows"
  "$VPY" -m jarvis.rede descobrir || true
  echo
  echo "No Windows, abra Controles › Controle remoto e veja a chave de 6 letras."
  read -r -p "Endereço da central (Enter = o achado acima): " ENDERECO || true
  read -r -p "Chave de 6 letras (Enter = pular): " CHAVE || true
  if [ -n "${CHAVE:-}" ]; then
    if [ -n "${ENDERECO:-}" ]; then
      "$VPY" -m jarvis.rede parear "$ENDERECO" "$CHAVE"
    else
      "$VPY" -m jarvis.rede parear "$CHAVE"
    fi
  else
    aviso "Pareamento pulado. Depois: .venv/bin/python3 -m jarvis.rede parear CHAVE"
  fi
fi

passo "Pronto"
cat <<'FIM'
Abra o Jarvis pelo Launchpad (ou: open ~/Applications/Jarvis.app).
Na primeira vez o macOS pede, uma por uma:
  • Microfone e Câmera: permita.
  • Acessibilidade e Gravação de Tela (Ajustes do Sistema › Privacidade e Segurança):
    ligue para o Jarvis se quiser que ele clique, digite e veja a tela.
Logs: jarvis lkm2/dados/jarvis.log
FIM

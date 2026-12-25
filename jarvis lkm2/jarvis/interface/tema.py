"""Cores do Vidro orbital para o lado Qt. GERADO por interface-web/scripts/copiar-estilo.mjs a partir de
design/tokens.css — não edite à mão."""

FUNDO_0 = "#05070a"
FUNDO_1 = "#080b0f"
FUNDO_2 = "#0d1117"
FUNDO_3 = "#131922"
VIDRO_1 = "rgba(255, 255, 255, 0.035)"
VIDRO_2 = "rgba(255, 255, 255, 0.06)"
VIDRO_3 = "rgba(255, 255, 255, 0.095)"
VIDRO_DENSO = "rgba(16, 20, 27, 0.78)"
VIDRO_FOLHA = "rgba(18, 23, 31, 0.86)"
BORDA = "rgba(255, 255, 255, 0.075)"
BORDA_FORTE = "rgba(255, 255, 255, 0.14)"
DIVISOR = "rgba(255, 255, 255, 0.06)"
REALCE = "rgba(255, 255, 255, 0.09)"
TEXTO = "#f3f6f9"
TEXTO_2 = "#9aa5b3"
TEXTO_3 = "#5e6876"
TEXTO_INVERSO = "#061018"
ACENTO = "#9fdcff"
ESCUTANDO = "#7fd6ff"
FALANDO = "#ffb35c"
PENSANDO = "#ffc27a"
DESLIGADO = "#ff5a5f"
OK = "#6be3a8"
ALERTA = "#ffcf6b"
ERRO = "#ff6b6b"

# Cor de cada estado do motor (mesma convenção do HUD: ciano escuta, âmbar fala/pensa, vermelho desliga).
ESTADOS = {
    "desligado": DESLIGADO,
    "escutando": ESCUTANDO,
    "falando": FALANDO,
    "pensando": PENSANDO,
    "ocioso": ESCUTANDO,
}

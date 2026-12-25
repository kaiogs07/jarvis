# Música a pedido (`jarvis/musica.py`)

| Você diz | O que acontece |
|---|---|
| "toca uma música", "coloca uma música de fundo" | Toca uma faixa ao acaso. |
| "toca Skyfall", "toca The Clash" | Toca a faixa com esse nome. |
| "próxima", "pula essa" | Passa para outra. |
| "mais baixo", "volume 30" | Muda o volume. |
| "para a música" | Para. |
| "que músicas você tem?" | Lista. |

- As faixas são as da pasta **Música** do seu computador (mp3, m4a, wav, flac, ogg).
- O que estiver em **Música/Jarvis** também toca baixinho enquanto ele trabalha; a faixa chamada `briefing` é a do bom dia.
  O Jarvis não traz nenhuma música.
- Enquanto o Jarvis fala, a música abaixa e volta depois. Ao acabar uma faixa,
  entra outra, sem repetir até passar por todas.
- Pensar ou reconectar não troca nem para a música. Ela para quando você pede
  ou quando a janela do Jarvis é fechada (com a janela fechada ele só ouve palmas).
- Spotify e YouTube continuam por `open_app` e `youtube_video`, só quando você
  pede por eles.

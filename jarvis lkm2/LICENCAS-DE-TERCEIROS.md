# Licenças de terceiros

O que o Jarvis usa e não foi escrito por nós. Levantado em 24/12/2026 pelos arquivos de licença e pelos dados dos
pacotes instalados. Não é parecer jurídico.

Os textos gerais estão em `licencas/`. O de cada pacote do Python vai junto com ele, na pasta `*.dist-info` dentro de
`.venv`.

## O que vai dentro do aplicativo

| Peça | Licença | Onde está |
|---|---|---|
| Qt 6 e PySide6 (as janelas e o navegador embutido) | LGPL 3 | pacotes PySide6 e shiboken6. São bibliotecas separadas, que você pode trocar por outra versão compatível na pasta delas |
| Chromium e ffmpeg, dentro do Qt | BSD, LGPL 2.1 e outras | a lista completa está em [doc.qt.io](https://doc.qt.io/qt-6/licenses-used-in-qt.html) |
| pynput | LGPL 3 | pacote do Python, também trocável |
| python-xlib | LGPL 2.1 | pacote do Python, só no Linux, também trocável |
| chardet | LGPL 2.1 ou mais nova | pacote do Python, também trocável |
| certifi, tqdm | MPL 2.0 | pacotes do Python |
| Modelo de voz do Google (speech_embedding) | Apache 2.0 | `jarvis/recursos/palavra/voz_base.onnx`, convertido do original para ONNX, sem mudar os pesos |
| Inter, Geist Mono, JetBrains Mono, Sora, Unbounded | SIL OFL 1.1 | `jarvis/`, com o texto de cada uma em `licencas/fontes/` |
| React, React DOM, three.js, zod, @openuidev | MIT | compilados em `jarvis/paineis/web/` e, na completa, em `pago/jarvis/paineis/web/` |
| MediaPipe Tasks Vision e o modelo `hand_landmarker.task` | Apache 2.0 | `jarvis/paineis/web/holograma/` |
| Python | PSF | `.venv` |
| Os outros pacotes do Python | MIT, BSD ou Apache | `.venv` |

O OpenCV para Mac publicado no PyPI traz o ffmpeg do Homebrew, com partes sob a GPL. O do instalador é compilado sem ele.

### Só na versão completa

| Peça | Licença | Onde está |
|---|---|---|
| Hermes Agent (Nous Research) | MIT | `biblioteca/hermes-agent/` |
| CryptoJS 4.2.0 | MIT | `pago/jarvis/remoto/static/`, texto em `crypto-js.LICENSE.txt` |
| YuNet | MIT | `pago/jarvis/identidade/modelos/` |
| SFace | Apache 2.0 | `pago/jarvis/identidade/modelos/` |
| Capacitor (app do celular) | MIT | `pago/app-celular/` |
| Leitor de QR (Capacitor ML Kit) | o plugin tem licença livre; o ML Kit segue os termos do Google | `pago/app-celular/` |

## A palavra de ativação

`jarvis/recursos/palavra/jarvis.onnx` foi treinado por nós, só com material que permite uso comercial:

- falas sintéticas feitas com o Kokoro (Apache 2.0);
- [FLEURS](https://huggingface.co/datasets/google/fleurs), do Google, em português (CC BY 4.0);
- [LibriSpeech](https://www.openslr.org/12), de Vassil Panayotov e outros (CC BY 4.0).

Nenhuma gravação de quem usa o Jarvis entrou no treino.

## O que só vem se a pessoa quiser

| Peça | Uso | Licença |
|---|---|---|
| ffmpeg | mexer em áudio e vídeo | LGPL ou GPL, conforme quem o compilou; é um programa separado, que o Jarvis só chama |
| BiRefNet lite, pelo rembg | recorte do scanner (completa) | conferir na página do modelo |
| Whisper, pelo faster-whisper | transcrever vídeos (completa) | conferir na página do modelo |
| SigLIP 2 | busca visual em vídeos (completa) | conferir na página do modelo |
| EmbeddingGemma 2 | busca por sentido na memória | termos do Gemma, que cada pessoa aceita no Hugging Face |

## Serviços

Gemini, Vertex, Claude, OpenAI, YouTube, Google Notícias e os outros têm termos próprios. Cada pessoa usa a própria
chave; o Jarvis não traz nenhuma.

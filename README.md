# Jarvis

Um assistente para o seu computador, em português, que você chama pela voz. Ele conversa, vê a tela quando você pede,
abre programas, mexe em arquivos, toca música, lê documentos e avisa o que você precisa lembrar.

Esta é a versão gratuita, de código aberto. Ela funciona sozinha e não tem prazo.

## Instalar

| Sistema | Como |
|---|---|
| Windows 10 ou 11 (64 bits) | baixe o `Jarvis-…-Instalar.exe` em Releases e abra |
| Mac com chip da Apple, macOS 14 ou mais novo | baixe o `Jarvis-….dmg` em Releases e arraste o Jarvis para Aplicativos |
| Ubuntu 22.04, 24.04 ou 26.04, em computador Intel ou AMD | baixe o `Jarvis-….deb` em Releases e, na pasta dele, rode `sudo apt install ./Jarvis-….deb` |

No Linux, ver a tela, digitar e mexer nas janelas dependem da sessão X11 (Xorg). No Ubuntu 22.04 e no 24.04, escolha *Ubuntu on Xorg* na tela de senha. O
Ubuntu 26.04 padrão só tem a Wayland, que não deixa um programa fazer isso; o resto funciona.

Ele abre sem chave nenhuma, mas para conversar precisa de uma **chave do Gemini**, que é a inteligência por trás dele. Você cria a sua, de graça, em
[aistudio.google.com/apikey](https://aistudio.google.com/apikey). O uso segue os limites e os preços do Google.

## O que ele faz

- **Conversa por voz**, e acorda quando você diz "Jarvis", com um reconhecimento que roda no seu computador.
- **Computador:** abre e fecha programas, organiza janelas e monitores, muda volume e brilho, tira foto da tela.
- **Arquivos:** encontra, organiza e lê PDF, Word, Excel, PowerPoint, imagens, código, áudio e vídeo.
- **Internet:** pesquisa, abre e lê páginas, busca vídeos, voos, clima e as notícias do dia.
- **Dia a dia:** lembretes, música, memória do que você contou, um resumo ao começar o dia.
- **Extensões:** um arquivo em Python vira uma habilidade nova. O modelo está em `jarvis lkm2/extensoes/_modelo.py`.

Para mexer em áudio e vídeo ele usa o [ffmpeg](https://ffmpeg.org), se estiver instalado no computador.

## O que sai do seu computador

A sua voz, o que você escreve e o que você pede para ele ver vão para o Gemini, com a sua chave. Conversas, memória e
ajustes ficam no seu computador. O Jarvis não tem servidor próprio no meio do caminho e não coleta uso.

O Jarvis instalado olha de tempos em tempos, na página de versões daqui, se há uma mais nova. Ele só baixa quando você
clica em Ajustes › Atualização › Atualizar, e nada seu vai junto.

## Rodar pelo código

Precisa do Python 3.12.

```bash
cd "jarvis lkm2"
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-paineis.txt -r requirements-capacidades.txt -r requirements-radar.txt
.venv/bin/python iniciar.py
```

No Windows, o Python da `.venv` é `.venv\Scripts\python.exe`. No Mac, `./instalar-mac.sh` faz tudo isso e cria o
aplicativo com as permissões de microfone e câmera.

A tela é feita em React, em `jarvis lkm2/interface-web`; `npm ci && npm run build` a compila de novo.

Testes: `cd "jarvis lkm2" && .venv/bin/python -m unittest discover -s testes`.

## Licença

Código sob a [GPL 3](LICENSE): você pode usar, estudar, mudar e distribuir, e o que distribuir mudado também precisa
ser aberto sob a GPL. O que foi feito por outras pessoas está em
[LICENCAS-DE-TERCEIROS.md](jarvis%20lkm2/LICENCAS-DE-TERCEIROS.md).

Existe uma versão completa, paga, feita sobre esta. O código dela não está aqui.

"""O que a interface faz no sistema operacional, sem desenhar nada.

O ícone do aplicativo, o atalho na área de trabalho e o "iniciar com o sistema". Quem usa é a janela
(interface/hud.py), pelos botões da folha de ajustes.
"""

from __future__ import annotations

import math
import re
import subprocess
import sys
import tempfile
from contextlib import suppress
from pathlib import Path

from jarvis import configuracao, plataforma

_CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
_NOME_RUN = "JARVIS_AI"


def _script() -> Path:
    return configuracao.PROGRAMA / "iniciar.py"


def _python() -> Path:
    """O Python em uso, na versão que não abre console."""
    return plataforma.sem_console(sys.executable)


def caminho_icone() -> Path:
    return configuracao.ICONE


# ---------------------------------------------------------------------------- ícone
def gerar_icone(destino: Path | None = None) -> bool:
    """Marca orbital: um squircle grafite com uma esfera de vidro e duas órbitas.

    Desenhada em 4× e reduzida, para ficar nítida de 16 a 256 px.
    """
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        return False
    destino = destino or caminho_icone()
    gelo = (159, 220, 255)

    def _orbita(s: int, rx: float, ry: float, angulo: float, alfa: int, larg: int, de: int, ate: int) -> "Image.Image":
        """Arco de uma elipse inclinada. 0→180 é a metade da frente; 180→360, a de trás."""
        cx = cy = s / 2
        camada = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ImageDraw.Draw(camada).arc([cx - rx, cy - ry, cx + rx, cy + ry], de, ate, fill=(*gelo, alfa), width=larg)
        return camada.rotate(angulo, resample=Image.BICUBIC, center=(cx, cy))

    def _quadro(tam: int) -> "Image.Image":
        s = tam * 4
        cx = cy = s / 2
        img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        # Fundo: squircle grafite com leve gradiente vertical.
        mascara = Image.new("L", (s, s), 0)
        ImageDraw.Draw(mascara).rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.23), fill=255)
        fundo = Image.new("RGBA", (s, s))
        fd = ImageDraw.Draw(fundo)
        for y in range(s):
            t = y / s
            fd.line([(0, y), (s, y)], fill=(int(24 - 14 * t), int(30 - 17 * t), int(40 - 22 * t), 255))
        img.paste(fundo, (0, 0), mascara)
        # Brilho ambiente atrás da esfera.
        halo = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        r = s * 0.27
        ImageDraw.Draw(halo).ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*gelo, 70))
        img = Image.alpha_composite(img, halo.filter(ImageFilter.GaussianBlur(s * 0.07)))
        larg = max(2, int(s * 0.024))
        rx, ry, inclinacao = s * 0.38, s * 0.13, 18
        # Atrás da esfera: a metade de trás da órbita principal e uma órbita secundária tênue.
        img = Image.alpha_composite(img, _orbita(s, s * 0.31, s * 0.1, -38, 70, max(1, larg // 2), 0, 360))
        img = Image.alpha_composite(img, _orbita(s, rx, ry, inclinacao, 120, larg, 180, 360))
        # Esfera de vidro: gradiente radial com a luz vindo de cima à esquerda.
        r = s * 0.17
        esfera = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ed = ImageDraw.Draw(esfera)
        luz_x, luz_y = cx - r * 0.38, cy - r * 0.42
        for i in range(int(r), 0, -1):
            t = i / r
            cor = (int(232 - 120 * t), int(246 - 70 * t), 255, 255)
            ox, oy = (luz_x - cx) * (1 - t), (luz_y - cy) * (1 - t)
            ed.ellipse([cx + ox - i, cy + oy - i, cx + ox + i, cy + oy + i], fill=cor)
        recorte = Image.new("L", (s, s), 0)
        ImageDraw.Draw(recorte).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
        img.paste(esfera, (0, 0), recorte)
        # Na frente: a metade da frente da órbita e o satélite sobre ela.
        img = Image.alpha_composite(img, _orbita(s, rx, ry, inclinacao, 245, larg, 0, 180))
        ang = math.radians(-inclinacao)
        t = math.radians(38)  # posição do satélite na metade da frente
        px = cx + rx * math.cos(t) * math.cos(ang) - ry * math.sin(t) * math.sin(ang)
        py = cy + rx * math.cos(t) * math.sin(ang) + ry * math.sin(t) * math.cos(ang)
        brilho = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        rs = s * 0.045
        ImageDraw.Draw(brilho).ellipse([px - rs * 2, py - rs * 2, px + rs * 2, py + rs * 2], fill=(*gelo, 120))
        img = Image.alpha_composite(img, brilho.filter(ImageFilter.GaussianBlur(s * 0.02)))
        ImageDraw.Draw(img).ellipse([px - rs, py - rs, px + rs, py + rs], fill=(255, 255, 255, 255))
        return img.resize((tam, tam), Image.LANCZOS)

    try:
        tamanhos = [256, 128, 64, 48, 32, 24, 16]
        quadros = [_quadro(t) for t in tamanhos]
        destino.parent.mkdir(parents=True, exist_ok=True)
        quadros[0].save(destino, format="ICO", append_images=quadros[1:], sizes=[(t, t) for t in tamanhos])
        quadros[0].save(destino.with_suffix(".png"), format="PNG")
        return True
    except Exception as exc:
        print(f"[Interface] ícone não gerado: {exc}")
        return False


# ---------------------------------------------------------------------------- área de trabalho
def pasta_desktop() -> Path:
    """A área de trabalho que a pessoa vê. Pode não existir."""
    return plataforma.pasta_mesa()


def criar_atalho() -> str:
    """Cria o atalho (ou refaz o que já havia). Devolve onde ele ficou."""
    if plataforma.MAC:
        # O app de verdade (com permissões de microfone e câmera) mora em ~/Applications.
        from jarvis.mac import instalar_app
        return instalar_app()[0]
    mesa = pasta_desktop()
    if not mesa.is_dir():
        raise RuntimeError(f"Não encontrei a área de trabalho em {mesa}.")
    if not caminho_icone().exists():
        gerar_icone()
    if plataforma.WINDOWS:
        atalho = mesa / "Jarvis.lnk"
        _gravar_lnk(atalho)
    else:
        atalho = mesa / "Jarvis.desktop"
        atalho.write_text(_entrada_desktop("Jarvis"), encoding="utf-8")
        atalho.chmod(0o755)                     # sem isto, o Linux mostra o texto em vez de abrir
    return str(atalho)


def _gravar_lnk(atalho: Path) -> None:
    """Grava o .lnk pelo Windows Script Host: direto pelo pywin32 ou, sem ele, por um script curto."""
    script, python, icone = _script(), _python(), caminho_icone()
    campos = {"TargetPath": str(python), "Arguments": f'"{script}"', "WorkingDirectory": str(script.parent),
              "Description": "Jarvis", "IconLocation": str(icone) if icone.exists() else f"{python},0"}
    try:
        from win32com.client import Dispatch  # type: ignore
    except ImportError:
        _gravar_lnk_por_script(atalho, campos)
        return
    sc = Dispatch("WScript.Shell").CreateShortcut(str(atalho))
    for campo, valor in campos.items():
        setattr(sc, campo, valor)
    sc.Save()


def _gravar_lnk_por_script(atalho: Path, campos: dict[str, str]) -> None:
    def texto(valor) -> str:
        return '"' + str(valor).replace('"', '""') + '"'

    # Nasce com outro nome: assim um atalho antigo não passa por novo quando o script falha.
    novo = atalho.with_name("Jarvis (novo).lnk")
    linhas = [f'Set sc = CreateObject("WScript.Shell").CreateShortcut({texto(novo)})',
              *(f"sc.{campo} = {texto(valor)}" for campo, valor in campos.items()),
              "sc.Save", ""]
    fd, roteiro = tempfile.mkstemp(suffix=".vbs")
    try:
        # Em UTF-8 o wscript erraria os acentos do caminho.
        with open(fd, "w", encoding="utf-16", newline="\r\n") as arquivo:
            arquivo.write("\n".join(linhas))
        subprocess.run(["wscript.exe", "//B", "//Nologo", roteiro], timeout=15,
                       creationflags=plataforma.flags_sem_janela())
        novo.replace(atalho)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"O Windows não deixou criar o atalho em {atalho.parent}.") from exc
    finally:
        for sobra in (novo, Path(roteiro)):
            with suppress(OSError):
                sobra.unlink()


def _entrada_desktop(nome: str, *extras: str) -> str:
    """O arquivo .desktop do Linux, igual para a área de trabalho e para o início da sessão."""
    script = _script()
    return "\n".join(["[Desktop Entry]", "Type=Application", f"Name={_valor(nome)}",
                      f"Exec={_no_exec(_python())} {_no_exec(script)}", f"Path={_valor(script.parent)}",
                      f"Icon={_valor(configuracao.ICONE_PNG)}", "Terminal=false", *extras, ""])


def _valor(texto) -> str:
    return str(texto).replace("\\", "\\\\").replace("\n", " ")


def _no_exec(caminho) -> str:
    """Um caminho dentro de `Exec=`: entre aspas, com o que a linha de comando interpretaria anulado."""
    anulado = re.sub(r'(["`$\\])', r"\\\1", str(caminho))
    return f'"{_valor(anulado)}"'.replace("%", "%%")


# ---------------------------------------------------------------------------- iniciar com o sistema
def _chave_run(acesso: str):
    import winreg
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CHAVE_RUN, 0, getattr(winreg, acesso))


def _entrada_da_sessao() -> Path:
    return Path.home() / ".config" / "autostart" / "jarvis.desktop"


def autostart_ligado() -> bool:
    try:
        if plataforma.MAC:
            from jarvis.mac import entra_ao_ligar
            return entra_ao_ligar()
        if not plataforma.WINDOWS:
            return _entrada_da_sessao().is_file()
        import winreg
        with _chave_run("KEY_READ") as chave:
            winreg.QueryValueEx(chave, _NOME_RUN)
        return True
    except Exception:
        return False


def alternar_autostart(nome: str = "Jarvis") -> bool:
    """Liga ou desliga. Devolve o estado novo; erro sobe para quem chamou."""
    ligar = not autostart_ligado()
    if plataforma.MAC:
        from jarvis.mac import entrar_ao_ligar
        entrar_ao_ligar(ligar)
    elif plataforma.WINDOWS:
        import winreg
        with _chave_run("KEY_SET_VALUE") as chave:
            if ligar:
                winreg.SetValueEx(chave, _NOME_RUN, 0, winreg.REG_SZ, f'"{_python()}" "{_script()}"')
            else:
                winreg.DeleteValue(chave, _NOME_RUN)
    elif ligar:
        entrada = _entrada_da_sessao()
        entrada.parent.mkdir(parents=True, exist_ok=True)
        entrada.write_text(_entrada_desktop(nome, "X-GNOME-Autostart-enabled=true"), encoding="utf-8")
    else:
        _entrada_da_sessao().unlink(missing_ok=True)
    return ligar

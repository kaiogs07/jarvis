"""Bom dia: o que ele fala, o que aparece na tela e o que ele faz."""

from __future__ import annotations

import threading
from datetime import date, datetime, timedelta

from jarvis import parte

_trava = threading.Lock()
_cena: dict | None = None


def ja_foi_hoje() -> bool:
    from jarvis.ajustes import carregar
    return str(carregar().get("ultimo_briefing") or "").strip() == date.today().isoformat()


def marcar_hoje() -> None:
    from jarvis.ajustes import salvar
    salvar({"ultimo_briefing": date.today().isoformat()})


def montar() -> str:
    return apresentar()["fala"]


def saudacao_da_hora() -> str:
    hora = datetime.now().hour
    return "Bom dia" if hora < 12 else "Boa tarde" if hora < 18 else "Boa noite"


def apresentar(*, abrir_obsidian: bool = False, saudacao: str = "") -> dict:
    """Monta uma vez. Abrir o Obsidian fica com quem chamou, via agir(), para
    ele aparecer no fim da fala e não por cima dela."""
    global _cena
    with _trava:
        if _cena is None:
            _cena = _montar(saudacao or saudacao_da_hora(), abrir_obsidian)
        return _cena


def agir(cena: dict) -> None:
    try:
        if caderno := parte("caderno.servico"):
            caderno.abrir(str(cena.get("abrir_nota") or ""))
    except Exception as exc:
        print(f"[Jarvis] Obsidian: {exc}")


def _montar(saudacao: str, abrir_obsidian: bool) -> dict:
    from jarvis.licenca import aviso_de_vencimento
    from jarvis.rotina.agenda import consultar as consultar_agenda
    from jarvis.rotina.clima import agora
    from jarvis.rotina.email import consultar as consultar_email

    # Cada fonte por conta própria: a que falhar some da fala, sem derrubar o resto.
    clima = _seguro(agora, {})
    agenda = _seguro(consultar_agenda, {})
    email = _seguro(consultar_email, {})
    noticias = _noticias()
    notas = _seguro(_notas_novas, [])
    contas = _seguro(_contas, {})
    rotinas = _seguro(_rotinas_sexta, {})
    aula = _seguro(_aula_nova, "")
    hoje, proximo = _compromissos(agenda)
    acoes = _acoes_email(email)
    cartas = [str(i) for i in (email.get("itens") or [])][:2]
    tarefas = _tarefas_do_dia(hoje, acoes)
    hora = datetime.now().strftime("%H:%M")
    _clima_fala, clima_linha = _clima(clima)
    prioridade, detalhe = _prioridade(hoje, proximo, acoes, notas)

    chave = _seguro(aviso_de_vencimento, "")
    linhas = [chave] if chave else []
    if clima_linha:
        linhas.append(clima_linha)
    if hoje:
        linhas.append(hoje[0])
    elif proximo:
        linhas.append("Próximo · " + proximo)
    if contas.get("linha"):
        linhas.append(contas["linha"])
    if rotinas.get("linha"):
        linhas.append(rotinas["linha"])
    if cartas:
        linhas.append(cartas[0])
    linhas.extend(noticias[:2])
    if tarefas.get("nota"):
        linhas.append("Tarefas do dia no caderno")

    partes = [f"{saudacao}, senhor. {_hora_falada()}.", _frase_do_dia(), chave]
    if clima.get("ok"):
        partes.append(_fala_clima(clima))
    if len(noticias) == 1:
        partes.append(f"Notícia relevante para você: {noticias[0]}.")
    elif noticias:
        partes.append(f"Notícias relevantes para você. Primeira: {noticias[0]}. Segunda: {noticias[1]}.")
    if cartas:
        partes.append("No seu e-mail, " + ("os principais são " if len(cartas) > 1 else "o principal é ")
                      + " e ".join(_carta_falada(c) for c in cartas) + ".")
    if hoje:
        partes.append("Na sua agenda, " + " e ".join(_compromisso_falado(c) for c in hoje[:2]) + ".")
    elif proximo:
        partes.append(f"Na sua agenda, nada hoje. O próximo é {proximo}.")
    if contas.get("fala"):
        partes.append(contas["fala"])
    if rotinas.get("fala"):
        partes.append(rotinas["fala"])
    if aula:
        partes.append(aula)
    if tarefas.get("nota"):
        meu = tarefas.get("meus", 0)
        minha_parte = ("Da minha parte, nada novo." if not meu
                       else "Da minha parte, coloquei um item." if meu == 1
                       else f"Da minha parte, coloquei {meu} itens.")
        abertura = ("Vou abrir o Obsidian para ver suas anotações." if abrir_obsidian
                    else "Suas anotações estão no caderno.")
        partes.append(f"{abertura} {minha_parte} Vamos conferir as suas tarefas do dia? Deseja que eu coloque algo?")
    return {
        "hora": hora,
        "prioridade": prioridade,
        "detalhe": detalhe,
        "linhas": linhas[:6],
        "fala": " ".join(p for p in partes if p),
        "abrir_nota": tarefas.get("nota") or (notas[0]["nota"] if notas else ""),
        "nota_tarefas": tarefas.get("nota") or "",
    }


def _contas() -> dict:
    """Contas que vencem hoje, amanhã e atrasadas. Quem nunca usou as finanças não ouve nada."""
    avisos = parte("financas.avisos")
    if avisos is None or not avisos.config()["ativo"]:
        return {}
    v = avisos.para_o_dia()
    if not v:
        return {}
    avisos.marcar_avisado()          # o aviso das 9h não repete o que o bom-dia já disse
    primeira = (v["hoje"] or v["proximas"] or v["atrasadas"])[0]
    resto = len(v["hoje"]) + len(v["proximas"]) + len(v["atrasadas"]) - 1
    linha = f"Contas · {primeira['nome']} {primeira['valor_texto']}" + (f" e mais {resto}" if resto else "")
    return {"fala": "Nas suas contas: " + v["detalhe"], "linha": linha}


def _rotinas_sexta() -> dict:
    """O que as rotinas da Sexta encontraram desde ontem à tarde. Quem não tem rotina não ouve nada."""
    rotinas = parte("sexta_rotinas")
    return rotinas.resumo_desde(18) if rotinas else {}


def _aula_nova() -> str:
    """A aula que saiu e ainda não foi dita em voz alta. Quem não tem a versão completa não ouve nada."""
    aulas = parte("aulas")
    return aulas.para_o_dia() if aulas else ""


def _seguro(coleta, padrao):
    try:
        valor = coleta()
    except Exception as exc:
        print(f"[Jarvis] briefing: {coleta.__name__} falhou: {exc}")
        return padrao
    return valor if isinstance(valor, type(padrao)) else padrao


def _hora_falada() -> str:
    agora = datetime.now()
    hora, minuto = agora.hour, agora.minute
    periodo = "da madrugada" if hora < 6 else "da manhã" if hora < 12 else "da tarde" if hora < 18 else "da noite"
    if hora == 0 and minuto == 0:
        return "É meia-noite"
    if hora == 12 and minuto == 0:
        return "É meio-dia"
    h12 = hora % 12 or 12
    numero = f"{h12} e {minuto}" if minuto else f"{h12}"
    return f"{'É' if h12 == 1 else 'São'} {numero} {periodo}"


_FRASES = (
    "Um dia bem começado já está meio resolvido.",
    "O que é feito com calma costuma precisar ser feito uma vez só.",
    "Constância vence talento que não aparece.",
    "Primeiro o que importa, depois o que grita.",
    "Pequenos avanços, todos os dias, viram distância.",
    "Clareza antes de velocidade.",
    "Feito hoje vale mais que perfeito na semana que vem.",
    "Quem decide cedo trabalha em paz.",
    "Uma coisa de cada vez, e cada uma até o fim.",
    "O plano simples que sai do papel ganha do brilhante que fica nele.",
    "Disciplina é lembrar do que você quer de verdade.",
    "Descanso também é parte do trabalho.",
    "Começar é a parte que mais rende.",
    "Menos frentes abertas, mais coisas entregues.",
)


def _frase_do_dia() -> str:
    return _FRASES[date.today().toordinal() % len(_FRASES)]


def _fala_clima(clima: dict) -> str:
    cidade = str(clima.get("cidade") or "").strip()
    onde = f" em {cidade}" if cidade else ""
    partes = []
    atual = clima.get("atual")
    if atual is not None:
        partes.append(f"Hoje o clima está em {float(atual):.0f} graus{onde}")
    else:
        partes.append(f"Hoje o clima{onde}")
    try:
        partes.append(f"com máxima de {float(clima['maxima']):.0f} e mínima de {float(clima['minima']):.0f}")
    except Exception:
        pass
    chuva = float(clima.get("chuva") or 0)
    if chuva >= 40:
        partes.append(f"e {chuva:.0f} por cento de chance de chuva")
    elif chuva < 15:
        partes.append("sem previsão de chuva")
    return ", ".join(partes) + "."


def _noticias() -> list[str]:
    """Até duas manchetes. A rede tem prazo: notícia lenta não segura o briefing."""
    achadas: list[str] = []

    def _buscar() -> None:
        try:
            from jarvis.radar.noticias import por_tema
            for item in por_tema(limite=1):
                titulo = str(item.get("titulo") or "").strip()
                fonte = str(item.get("fonte") or "").strip()
                if fonte and titulo.endswith(" - " + fonte):
                    titulo = titulo[: -len(fonte) - 3].strip()
                if titulo and titulo not in achadas:
                    achadas.append(titulo.rstrip("."))
        except Exception as exc:
            print(f"[Jarvis] briefing: notícias falharam: {exc}")

    fio = threading.Thread(target=_buscar, daemon=True)
    fio.start()
    fio.join(8)
    return list(achadas[:2])


def _carta_falada(carta: str) -> str:
    texto = carta.removeprefix("Ação: ").strip()
    if " — " in texto:
        assunto, de = texto.rsplit(" — ", 1)
        de = de.split("<")[0].strip().strip('"')
        return f"{assunto.strip()}, de {de}" if de else assunto.strip()
    return texto


def _compromisso_falado(item: str) -> str:
    if "  " in item:
        hora, titulo = item.split("  ", 1)
        return f"{titulo.strip()} às {hora.strip()}"
    return item.strip()


def _tarefas_do_dia(hoje: list[str], acoes: list[str]) -> dict:
    """Cria a nota de tarefas de hoje se ainda não existe. Nota que já existe
    é do usuário: não é regravada."""
    try:
        caderno = parte("caderno.servico")
        if caderno is None:
            return {}
        if not caderno.COFRE.is_dir():
            caderno.preparar()
        dia = date.today()
        nome = f"Diario/Tarefas do dia {dia.isoformat()}.md"
        if caderno._nota(nome).exists():
            return {"nota": nome, "meus": 0}
        meus = [f"- [ ] {_compromisso_falado(c)}" for c in hoje[:6]]
        meus += [f"- [ ] {a.removeprefix('Ação: ').strip()}" for a in acoes[:3]]
        texto = "\n".join([
            f"# Tarefas do dia — {dia.strftime('%d/%m/%Y')}",
            "",
            "## Suas tarefas",
            "",
            "- [ ] ",
            "",
            "## Do Jarvis",
            "",
            *(meus or ["Nada novo da agenda nem do e-mail."]),
            "",
        ])
        caderno.gravar(nome, texto, criar=True, origem="briefing")
        return {"nota": nome, "meus": len(meus)}
    except Exception as exc:
        print(f"[Jarvis] briefing: tarefas do dia falharam: {exc}")
        return {}


def _prioridade(hoje, proximo, acoes, notas) -> tuple[str, str]:
    if hoje:
        texto = hoje[0]
        if "  " in texto:
            hora, titulo = texto.split("  ", 1)
            return titulo.strip(), "às " + hora.strip()
        return texto, ""
    if proximo:
        return proximo, ""
    if acoes:
        return acoes[0].removeprefix("Ação: ").strip(), "no e-mail"
    if notas:
        titulo = next((n["titulo"] for n in notas if not _so_data(n["titulo"])), "")
        if titulo:
            return titulo, "no caderno"
        return "rever o caderno", ""
    return "o dia está livre", ""


def _compromissos(agenda: dict) -> tuple[list[str], str]:
    hoje = str(agenda.get("hoje") or datetime.now().date().isoformat())
    eventos = agenda.get("eventos") or []
    do_dia = []
    proximo = ""
    for evento in eventos:
        quando = str(evento.get("quando") or "")
        titulo = str(evento.get("titulo") or "Compromisso")
        if quando.startswith(hoje):
            hora = quando[11:16] if "T" in quando else "o dia inteiro"
            do_dia.append(f"{hora}  {titulo}" if hora != "o dia inteiro" else titulo)
        elif not proximo:
            hora = quando[11:16] if "T" in quando else ""
            dia = quando[8:10] + "/" + quando[5:7] if len(quando) >= 10 else ""
            proximo = f"{titulo} às {hora}, em {dia}" if hora else f"{titulo}, em {dia}"
    if not eventos and agenda.get("itens"):
        do_dia = list(agenda["itens"])
    return do_dia, proximo


def _acoes_email(email: dict) -> list[str]:
    marcas = ("cobran", "venc", "fatura", "boleto", "urgente", "prazo", "pagamento", "senha", "convite", "invite", "alerta", "verify", "verific")
    saida = []
    for item in email.get("itens") or []:
        texto = str(item)
        if texto.lower().startswith("ação:") or any(m in texto.lower() for m in marcas):
            saida.append(texto if texto.lower().startswith("ação:") else "Ação: " + texto)
    return saida[:3]


def _so_data(titulo: str) -> bool:
    texto = str(titulo or "")
    return len(texto) == 10 and texto[4] == "-" and texto[7] == "-"


def _clima(clima: dict) -> tuple[str, str]:
    if not clima.get("ok"):
        return "", ""
    chuva = float(clima.get("chuva") or 0)
    vento = float(clima.get("vento") or 0)
    cidade = str(clima.get("cidade") or "aqui")
    if chuva >= 40:
        linha = f"Chuva {chuva:.0f}% em {cidade}"
        return linha + ".", linha
    if vento >= 35:
        linha = f"Vento forte em {cidade}"
        return linha + ".", linha
    atual = clima.get("atual")
    if atual is None:
        return "", ""
    linha = f"{float(atual):.0f}° em {cidade}"
    return "", linha


def _notas_novas() -> list[dict]:
    caderno = parte("caderno.servico")
    if caderno is None or not caderno.COFRE.is_dir():
        return []
    corte = (datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1))
    achadas = []
    for item in caderno.listar("", 40).get("notas") or []:
        try:
            quando = datetime.fromisoformat(str(item.get("modificada") or ""))
            if quando.tzinfo is None:
                quando = quando.astimezone()
        except Exception:
            continue
        if quando >= corte:
            achadas.append({"nota": item.get("nota") or "", "titulo": item.get("titulo") or "Nota"})
    return achadas[:5]

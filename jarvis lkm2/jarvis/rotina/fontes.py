"""Uma leitura de contas para voz, HUD, briefing e painel."""
from datetime import datetime
from jarvis import parte
from jarvis.rotina.cache import obter

def contas():
    salvas = parte("mente.contas")
    if salvas is None:
        return {}
    ligadas_atual = salvas.ligadas()
    tipos = [tipo for tipo, slug in (("agenda", "googlecalendar"), ("email", "gmail")) if slug in ligadas_atual]
    if not tipos:
        return {}
    def ler():
        bruto = salvas._rapido(tipos)
        resultado = {}
        for tipo in tipos:
            bloco = bruto.get(tipo) or {"status": "indisponivel", "detalhe": "A consulta não respondeu. Tente novamente."}
            resultado[tipo] = {**bloco, "fonte": "Google Agenda" if tipo == "agenda" else "Gmail",
                               "consultado_em": datetime.now().astimezone().isoformat()}
        return resultado
    return obter("contas:" + ",".join(tipos), ler, ttl=20)

def mensagem(status, nome):
    return {"nao_configurada": f"{nome}: conecte sua conta no painel.",
            "reautorizar": f"{nome}: a autorização salva não foi aceita. Reconecte a conta no painel de Plugins.",
            "indisponivel": f"{nome}: consulta temporariamente indisponível. Tente novamente."}.get(status, "")

def quadro():
    from concurrent.futures import ThreadPoolExecutor
    from jarvis.rotina.clima import agora
    from jarvis.rotina.agenda import consultar as agenda
    from jarvis.rotina.email import consultar as email
    from jarvis.radar.noticias import por_tema
    def coleta():
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="fontes") as pool:
            tarefas = {"clima": pool.submit(agora), "agenda": pool.submit(agenda),
                       "email": pool.submit(email), "noticias": pool.submit(por_tema, 2)}
            saida = {}
            for tipo, futuro in tarefas.items():
                try:
                    saida[tipo] = futuro.result(timeout=30)
                except Exception:
                    saida[tipo] = {"status": "indisponivel", "itens": []} if tipo in ("agenda", "email") else ([] if tipo == "noticias" else {})
        saida["gerado_em"] = datetime.now().astimezone().isoformat()
        return saida
    return obter("quadro", coleta, ttl=60)

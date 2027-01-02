"""
Grupos esperando resposta: aqueles em que o aluno ou a família escreveu e ninguém da escola respondeu depois.

Um disparo para vários grupos não conta como resposta: quem perguntou algo antes dele continua esperando.
"""
from datetime import datetime, timedelta, timezone

from telethon import utils
from telethon.extensions import markdown

from telegram.mensagens import _com_espera, _comparavel, _nome_pessoa
from utils.group_manager import GroupManager

LIMITE_MENSAGENS = 50  # quantas mensagens olhar em cada grupo


class Disparos:
    """Reconhece, nos grupos, as mensagens de disparos para mais de um grupo feitos por este app"""

    def __init__(self, historico):
        self._ids, self._textos = {}, {}
        for d in historico:
            if len(d["grupos"]) < 2:  # para um grupo só, é uma resposta como outra qualquer
                continue
            for g in d["grupos"]:
                for envio in g["envios"]:
                    self._ids.setdefault(g["grupo_id"], set()).update(envio["ids"])
                    # As agendadas mudam de id ao serem enviadas: só o texto as identifica
                    texto, _ = markdown.parse(GroupManager.personalizar_mensagem_grupo(
                        envio.get("texto", d["mensagem"]), g["aluno"], datetime.fromisoformat(envio["data"])))
                    if texto.strip():
                        self._textos.setdefault(g["grupo_id"], set()).add(_comparavel(texto))

    def contem(self, grupo_id, mensagem):
        return (mensagem.id in self._ids.get(grupo_id, ())
                or _comparavel(mensagem.message) in self._textos.get(grupo_id, ()))


async def _autor(mensagem, entity, grupo_id, da_equipe, disparos):
    """"familia", "escola" ou None (não conta: aviso do grupo, bot ou disparo), e a pessoa"""
    if getattr(mensagem, "action", None):
        return None, None
    if mensagem.out:
        return (None if disparos.contem(grupo_id, mensagem) else "escola"), None
    if mensagem.sender_id is None or mensagem.sender_id == utils.get_peer_id(entity):
        return "escola", None  # administrador anônimo, que escreve em nome do grupo
    pessoa = await mensagem.get_sender()
    if getattr(pessoa, "bot", False):
        return None, None
    if da_equipe(pessoa):
        # Um disparo feito por outra conta da escola neste computador também está no histórico
        return (None if disparos.contem(grupo_id, mensagem) else "escola"), pessoa
    return "familia", pessoa


async def candidatos(client, grupos, dias, da_equipe, disparos, ignorados):
    """Dos grupos do app, os que talvez estejam esperando: descarta, sem consultar um por um, os que têm
    uma resposta da escola como última mensagem e os parados há mais de "dias" dias"""
    desde = datetime.now(timezone.utc) - timedelta(days=dias)
    por_id = {g["id"]: g for g in grupos}
    achados = []
    for d in await _com_espera(lambda: client.get_dialogs(limit=500)):
        g = por_id.get(d.id)
        if g is None or d.message is None or d.message.date < desde or d.message.id <= ignorados.get(d.id, 0):
            continue
        autor, _ = await _autor(d.message, d.entity, d.id, da_equipe, disparos)
        if autor != "escola":
            achados.append({"grupo_id": g["id"], "nome": g["nome"]})
    return achados


async def consultar(client, entity, grupo_id, dias, da_equipe, disparos, ignorado=0):
    """
    O que a família escreveu desde a última resposta da escola ("ignorado" é o id da última mensagem que o
    usuário dispensou).

    Returns:
        dict: {"desde", "ultima" (datas), "ultimo_id", "quem": [nomes], "texto"} ou None se ninguém espera
    """
    recentes = await _com_espera(lambda: client.get_messages(entity, limit=LIMITE_MENSAGENS))
    esperando, quem = [], []
    for m in recentes:  # da mais nova para a mais antiga
        if m.id <= ignorado:
            break
        autor, pessoa = await _autor(m, entity, grupo_id, da_equipe, disparos)
        if autor == "escola":
            break
        if autor == "familia":
            esperando.append(m)
            nome = _nome_pessoa(pessoa) if pessoa else "Alguém que saiu do grupo"
            if nome not in quem:
                quem.append(nome)
    if not esperando or esperando[0].date < datetime.now(timezone.utc) - timedelta(days=dias):
        return None
    textos = [" ".join((m.message or "").split()) or "(arquivo, áudio ou figurinha)" for m in reversed(esperando)]
    texto = " / ".join(textos)
    return {"desde": esperando[-1].date.astimezone(), "ultima": esperando[0].date.astimezone(),
            "ultimo_id": esperando[0].id, "quem": quem[::-1],
            "texto": texto if len(texto) <= 300 else texto[:300].rstrip() + "…"}


def ha_quanto_tempo(data, agora=None):
    """Como "há 3 dias", "há 2 horas" ou "agora há pouco" """
    segundos = ((agora or datetime.now(timezone.utc)) - data).total_seconds()
    for tamanho, um, varios in ((86400, "dia", "dias"), (3600, "hora", "horas"), (60, "minuto", "minutos")):
        n = int(segundos // tamanho)
        if n >= 1:
            return f"há {n} {um if n == 1 else varios}"
    return "agora há pouco"

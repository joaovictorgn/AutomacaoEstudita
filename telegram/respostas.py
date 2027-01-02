"""
Grupos esperando resposta: aqueles em que o aluno ou a família escreveu e ninguém da escola respondeu depois.

Um disparo para vários grupos não conta como resposta: quem perguntou algo antes dele continua esperando.
"""
import asyncio
from datetime import datetime, timedelta, timezone

from telethon import errors, utils
from telethon.extensions import markdown

from telegram.mensagens import SESSAO_ENCERRADA, _com_espera, _comparavel, _nome_pessoa, eh_supergrupo
from utils.group_manager import GroupManager

LIMITE_MENSAGENS = 50  # quantas mensagens olhar em cada grupo


class Disparos:
    """Reconhece, nos grupos, as mensagens de disparos para mais de um grupo feitos por este app"""

    def __init__(self, historico):
        self._ids, self._envios = {}, {}
        self._textos = {}  # montados só para os grupos em que forem precisos: num histórico grande, demora
        for d in historico:
            if len(d["grupos"]) < 2:  # para um grupo só, é uma resposta como outra qualquer
                continue
            for g in d["grupos"]:
                for envio in g["envios"]:
                    self._ids.setdefault(g["grupo_id"], set()).update(envio["ids"])
                    self._envios.setdefault(g["grupo_id"], []).append(
                        (envio.get("texto", d["mensagem"]), g["aluno"], envio["data"]))

    def _textos_do_grupo(self, grupo_id):
        """As agendadas mudam de id ao serem enviadas: só o texto as identifica"""
        if grupo_id not in self._textos:
            textos = (markdown.parse(GroupManager.personalizar_mensagem_grupo(
                texto, aluno, datetime.fromisoformat(data)))[0] for texto, aluno, data in self._envios.get(grupo_id, ()))
            self._textos[grupo_id] = {_comparavel(t) for t in textos if t.strip()}
        return self._textos[grupo_id]

    def contem(self, grupo_id, mensagem):
        return (mensagem.id in self._ids.get(grupo_id, ())
                or _comparavel(mensagem.message) in self._textos_do_grupo(grupo_id))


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
            achados.append({"grupo_id": g["id"], "nome": g["nome"], "ultimo_id": d.message.id})
    return achados


async def consultar(client, entity, grupo_id, dias, da_equipe, disparos, ignorado=0):
    """
    O que a família escreveu desde a última resposta da escola ("ignorado" é o id da última mensagem que o
    usuário dispensou).

    Returns:
        dict: {"desde", "ultima" (datas), "primeiro_id", "ultimo_id", "quem": [nomes], "texto"} ou None se ninguém espera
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
            "primeiro_id": esperando[-1].id, "ultimo_id": esperando[0].id, "quem": quem[::-1],
            "texto": texto if len(texto) <= 300 else texto[:300].rstrip() + "…"}


async def procurar(client, grupos, dias, da_equipe, disparos, ignorados, lidos, pausa=0.3):
    """
    Todos os grupos esperando resposta: {grupo_id: resultado de "consultar", com "supergrupo"}.

    "lidos" guarda o que já foi lido de cada grupo, de uma chamada para a outra: só os grupos com mensagem nova
    são consultados de novo. Se um grupo falhar, vale o que se sabia dele.
    """
    entidades = {g["id"]: g["entity"] for g in grupos}
    lista = await candidatos(client, grupos, dias, da_equipe, disparos, ignorados)
    atuais = {c["grupo_id"] for c in lista}
    for gid in [g for g in lidos if g not in atuais]:
        del lidos[gid]
    for c in lista:
        gid = c["grupo_id"]
        chave = (c["ultimo_id"], ignorados.get(gid, 0))
        if gid in lidos and lidos[gid][0] == chave:
            continue
        try:
            achado = await consultar(client, entidades[gid], gid, dias, da_equipe, disparos, ignorados.get(gid, 0))
        except SESSAO_ENCERRADA:
            raise
        except errors.RPCError as e:
            print(f"✗ Esperando resposta, {c['nome']}: {e!r}")
        else:
            lidos[gid] = (chave, achado and {**achado, "supergrupo": eh_supergrupo(entidades[gid])})
        await asyncio.sleep(pausa)
    desde = datetime.now(timezone.utc) - timedelta(days=dias)
    return {gid: achado for gid, (_, achado) in lidos.items() if achado and achado["ultima"] >= desde}


def atrasados(achados, horas, agora=None):
    """Ids dos grupos que esperam há "horas" ou mais, de quem espera há mais tempo para o mais recente"""
    limite = (agora or datetime.now(timezone.utc)) - timedelta(hours=horas)
    return sorted((gid for gid, a in achados.items() if a["desde"] <= limite), key=lambda gid: achados[gid]["desde"])


def sem_aviso(ids, achados, avisadas):
    """Dos grupos atrasados, os que ainda não geraram aviso nesta espera. "avisadas" é {id do grupo (texto): id da
    última mensagem na hora do aviso}: se a escola respondeu e a família escreveu de novo, é outra espera."""
    return [gid for gid in ids if achados[gid]["primeiro_id"] > avisadas.get(str(gid), 0)]


def texto_prazo(horas):
    """Como "1 hora", "24 horas" ou "3 dias" """
    if horas > 24 and horas % 24 == 0:
        return f"{horas // 24} dias"
    return f"{horas} hora{'' if horas == 1 else 's'}"


def ha_quanto_tempo(data, agora=None):
    """Como "há 3 dias", "há 2 horas" ou "agora há pouco" """
    segundos = ((agora or datetime.now(timezone.utc)) - data).total_seconds()
    for tamanho, um, varios in ((86400, "dia", "dias"), (3600, "hora", "horas"), (60, "minuto", "minutos")):
        n = int(segundos // tamanho)
        if n >= 1:
            return f"há {n} {um if n == 1 else varios}"
    return "agora há pouco"

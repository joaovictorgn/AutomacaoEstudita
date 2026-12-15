"""
Envio de mensagens com anexos e operações sobre o que já foi enviado ou agendado:
apagar, editar, e ver quem leu. Nada aqui depende da interface.

Um "envio" (ver utils/historico.py) é uma mensagem num grupo, que pode ocupar várias mensagens
do Telegram quando há anexos:
    {"data": "2026-12-14T18:20:00",  # horário local do envio (ou do agendamento)
     "agendado": false,              # true: os ids são os da fila de agendadas do Telegram
     "ids": [4501, 4502],
     "edicao": 4501}                 # a que leva o texto
"""
import asyncio
import os
import sqlite3
from datetime import datetime, timedelta

from telethon import errors, functions
from telethon.extensions import markdown
from telethon.tl.types import Channel

ITENS_POR_ALBUM = 10                     # limite do Telegram
TAMANHO_MAX_FOTO = 10 * 1024 * 1024      # acima disso o Telegram só aceita como arquivo
TAMANHO_MAX_ARQUIVO = 2000 * 1024 * 1024  # limite das contas comuns

EXTENSOES_FOTO = (".jpg", ".jpeg", ".png")
EXTENSOES_AVULSAS = (".gif", ".mp3", ".m4a", ".ogg", ".wav", ".flac")  # não se misturam em álbuns


# =============================================================================
# ENVIO
# =============================================================================

class Parte:
    """Arquivos que saem juntos numa chamada (uma mensagem ou um álbum)"""

    def __init__(self, arquivos, documento):
        self.arquivos = arquivos
        self.documento = documento   # True: vai como arquivo, sem virar foto
        self.legenda_em = None       # posição do arquivo que leva o texto, se for nesta parte


def eh_foto(caminho):
    """Se o arquivo vai como foto (os demais vão como arquivo)"""
    if os.path.splitext(caminho)[1].lower() not in EXTENSOES_FOTO:
        return False
    try:
        return os.path.getsize(caminho) <= TAMANHO_MAX_FOTO
    except OSError:
        return True


def separar_partes(anexos):
    """
    Divide os anexos como o Telegram exige: fotos e arquivos não podem ir no mesmo álbum.
    O texto acompanha a primeira foto; sem fotos, fica embaixo do último arquivo.
    """
    def extensao(caminho):
        return os.path.splitext(caminho)[1].lower()

    fotos = [a for a in anexos if eh_foto(a)]
    avulsos = [a for a in anexos if extensao(a) in EXTENSOES_AVULSAS]
    arquivos = [a for a in anexos if a not in fotos and a not in avulsos]

    partes = []
    for lista, documento in ((fotos, False), (arquivos, True)):
        partes += [Parte(lista[i:i + ITENS_POR_ALBUM], documento)
                   for i in range(0, len(lista), ITENS_POR_ALBUM)]
    partes += [Parte([a], False) for a in avulsos]

    if fotos:
        partes[0].legenda_em = 0
    elif partes:
        partes[-1].legenda_em = len(partes[-1].arquivos) - 1
    return partes


def problema_nos_anexos(anexos):
    """Texto com o que impede o envio dos anexos, ou None se estiver tudo certo"""
    for caminho in anexos:
        nome = os.path.basename(caminho)
        try:
            tamanho = os.path.getsize(caminho)
        except OSError:
            return f"O anexo \"{nome}\" não foi encontrado. Ele pode ter sido movido ou apagado."
        if tamanho == 0:
            return f"O anexo \"{nome}\" está vazio."
        if tamanho > TAMANHO_MAX_ARQUIVO:
            return f"O anexo \"{nome}\" passa do limite de 2 GB do Telegram."
    return None


async def enviar_parte(client, entity, texto, parte=None, midias=None, data=None, previa=True):
    """
    Envia (ou agenda) o texto sozinho (parte=None) ou uma parte dos anexos.
    "midias" são os mesmos arquivos já guardados no Telegram, para não subir tudo de novo.
    previa=False: sem o quadro com imagem e título que o Telegram põe embaixo de um link.
    Retorna a lista de mensagens criadas.
    """
    if parte is None:
        resultado = await client.send_message(entity, texto, schedule=data, link_preview=previa)
    else:
        arquivos = midias or parte.arquivos
        legenda = texto if parte.legenda_em is not None else None
        if len(arquivos) == 1:
            arquivos = arquivos[0]
        elif legenda:
            legenda = [""] * parte.legenda_em + [legenda]
        resultado = await client.send_file(entity, arquivos, caption=legenda or None,
                                           force_document=parte.documento, schedule=data)

    mensagens = resultado if isinstance(resultado, (list, tuple)) else [resultado]
    return [m for m in mensagens if getattr(m, "id", None) is not None]


# =============================================================================
# O QUE JÁ FOI ENVIADO OU AGENDADO
# =============================================================================

class MensagemNaoEncontrada(Exception):
    pass


# A conta saiu deste app (encerrada em "Dispositivos", por exemplo): nada mais funciona sem novo login
SESSAO_ENCERRADA = (errors.UnauthorizedError, errors.AuthKeyDuplicatedError, errors.AuthKeyNotFound)


def explicar_erro(erro):
    """Motivo, em português, dos erros mais comuns"""
    conhecidos = (
        (errors.MessageEditTimeExpiredError, "passou o prazo do Telegram para editar a mensagem"),
        (errors.MessageDeleteForbiddenError, "o Telegram não permite mais apagar esta mensagem"),
        (errors.MsgTooOldError, "mensagem antiga demais para o Telegram informar quem viu"),
        (errors.ChatTooBigError, "grupo grande demais para o Telegram informar quem viu"),
        (errors.ChatWriteForbiddenError, "sem permissão para escrever no grupo"),
        (errors.ChannelPrivateError, "você não participa mais do grupo"),
        (errors.UserNotParticipantError, "você não participa mais do grupo"),
        (errors.MessageIdInvalidError, "mensagem não encontrada (pode ter sido apagada)"),
        (errors.UserBannedInChannelError, "o Telegram limitou esta conta em grupos; tente mais tarde"),
        (errors.ChatAdminRequiredError, "só administradores podem fazer isso no grupo"),
        (errors.ChatRestrictedError, "o grupo está restrito pelo Telegram"),
        (errors.ChatSendMediaForbiddenError, "o grupo não permite enviar arquivos"),
        (errors.SlowModeWaitError, "o grupo está no modo lento; tente mais tarde"),
        (errors.MediaCaptionTooLongError, "texto longo demais para acompanhar um anexo"),
        (errors.MessageTooLongError, "mensagem longa demais"),
        (errors.ScheduleTooMuchError, "o grupo já tem 100 mensagens agendadas, o máximo do Telegram"),
        (errors.ScheduleDateTooLateError, "data de agendamento distante demais"),
        ((errors.PhotoInvalidDimensionsError, errors.ImageProcessFailedError),
         "o Telegram não aceitou a imagem; tente salvá-la de novo em outro formato"),
        (SESSAO_ENCERRADA, "sua sessão foi encerrada no Telegram; clique em Sair e entre de novo"),
        ((errors.ServerError, errors.TimedOutError), "o Telegram está com problemas; tente mais tarde"),
        (FileNotFoundError, "arquivo não encontrado (pode ter sido movido ou apagado)"),
        (PermissionError, "sem permissão para abrir o arquivo (ele pode estar aberto em outro programa)"),
        (TimeoutError, "o Telegram demorou a responder"),
        (ConnectionError, "sem conexão com a internet"),
        (sqlite3.OperationalError, "os dados do app estão em uso; feche outras janelas do app"),
    )
    if isinstance(erro, errors.FloodWaitError):
        return f"o Telegram pediu para esperar {-(-erro.seconds // 60)} min"
    for tipo, texto in conhecidos:
        if isinstance(erro, tipo):
            return texto
    if isinstance(erro, errors.RPCError):
        return f"erro do Telegram: {erro}"
    return str(erro) or type(erro).__name__


def esta_pendente(envio):
    """Se o envio ainda está na fila de agendadas do Telegram"""
    return envio["agendado"] and datetime.fromisoformat(envio["data"]) > datetime.now()


async def _com_espera(chamada):
    """Executa a chamada; se o Telegram pedir para esperar, espera e tenta mais uma vez"""
    try:
        return await chamada()
    except errors.FloodWaitError as e:
        await asyncio.sleep(e.seconds + 1)
        return await chamada()


def eh_supergrupo(entity):
    """Só os supergrupos têm link para abrir a conversa no aplicativo do Telegram"""
    return isinstance(entity, Channel)


def _comparavel(texto):
    return " ".join((texto or "").split())


async def localizar_enviada(client, entity, envio, texto):
    """
    Quando o Telegram envia uma mensagem agendada, ela ganha ids novos. Procura no grupo a que
    saiu naquele horário, com aquele texto, e atualiza o envio com os ids de agora.
    """
    if not envio["agendado"]:
        return
    quando = datetime.fromisoformat(envio["data"]).astimezone()
    candidatas = []
    async for m in client.iter_messages(entity, offset_date=quando + timedelta(minutes=10), limit=500):
        if m.date < quando - timedelta(minutes=1):
            break
        if getattr(m, "out", False) and getattr(m, "from_scheduled", False):
            candidatas.append(m)
    candidatas.sort(key=lambda m: m.id)

    quantidade = len(envio["ids"])
    posicao = envio["ids"].index(envio["edicao"]) if envio["edicao"] in envio["ids"] else 0
    esperado = [""] * quantidade
    esperado[posicao] = _comparavel(markdown.parse(texto)[0]) if texto else ""

    blocos = [candidatas[i:i + quantidade] for i in range(len(candidatas) - quantidade + 1)]
    blocos = [b for b in blocos if [_comparavel(m.message) for m in b] == esperado]
    # Sem texto para comparar, só aceita se não houver dúvida sobre quais são
    if not blocos or (not esperado[posicao] and len(blocos) > 1):
        raise MensagemNaoEncontrada("mensagem não encontrada no grupo (pode ter sido apagada ou "
                                    "alterada direto no Telegram)")
    bloco = min(blocos, key=lambda b: abs(b[0].date - quando))
    envio["ids"] = [m.id for m in bloco]
    envio["edicao"] = envio["ids"][posicao]
    envio["agendado"] = False


async def apagar_agendadas(client, entity, ids):
    # Mensagens agendadas têm ids próprios e outra chamada de exclusão
    await _com_espera(lambda: client(
        functions.messages.DeleteScheduledMessagesRequest(peer=entity, id=ids)))


async def apagar_envio(client, entity, envio, texto):
    """Apaga a mensagem para todos (ou cancela o agendamento)"""
    if esta_pendente(envio):
        await apagar_agendadas(client, entity, envio["ids"])
        return
    await localizar_enviada(client, entity, envio, texto)
    await _com_espera(lambda: client.delete_messages(entity, envio["ids"], revoke=True))


async def editar_envio(client, entity, envio, texto, novo_texto, previa=True):
    """Troca o texto (ou a legenda). "texto" é o atual, usado para achar a mensagem.
    previa=False mantém a mensagem sem a prévia de links (o Telegram a poria de volta)."""
    extras = {"link_preview": previa}
    if esta_pendente(envio):
        # Mensagem agendada só é editada informando a data em que está agendada
        res = await _com_espera(lambda: client(
            functions.messages.GetScheduledMessagesRequest(peer=entity, id=[envio["edicao"]])))
        datas = [m.date for m in res.messages if m.id == envio["edicao"] and hasattr(m, "date")]
        if not datas:
            raise MensagemNaoEncontrada("mensagem agendada não encontrada (já foi enviada ou cancelada?)")
        extras["schedule"] = datas[0]
    else:
        await localizar_enviada(client, entity, envio, texto)
    try:
        await _com_espera(lambda: client.edit_message(entity, envio["edicao"], novo_texto, **extras))
    except errors.MessageNotModifiedError:
        pass  # já está com esse texto


def pode_fixar(entity):
    """Diz, pelos dados do grupo que já estão no app (sem consultar o Telegram), se a sua conta pode
    fixar mensagens nele. True ou False; None quando não dá para saber."""
    if entity is None:
        return None
    if getattr(entity, "creator", False):
        return True
    direitos = getattr(entity, "admin_rights", None)
    if direitos is not None and getattr(direitos, "pin_messages", False):
        return True
    if not hasattr(entity, "default_banned_rights"):  # conversa com uma pessoa: os dois podem fixar
        return True
    if getattr(entity, "broadcast", False):  # canal: só administradores com essa permissão
        return False
    proibicoes = [getattr(entity, "banned_rights", None), getattr(entity, "default_banned_rights", None)]
    if any(r is not None and getattr(r, "pin_messages", False) for r in proibicoes):
        return False
    return True if proibicoes[1] is not None else None


async def fixar(client, entity, id_mensagem):
    """Fixa a mensagem no topo do grupo, sem notificar os participantes"""
    await _com_espera(lambda: client.pin_message(entity, id_mensagem, notify=False))


async def desafixar(client, entity, id_mensagem):
    """Tira a mensagem do topo do grupo (ela continua no grupo)"""
    await _com_espera(lambda: client.unpin_message(entity, id_mensagem, notify=False))


def _nome_pessoa(pessoa):
    nome = f"{getattr(pessoa, 'first_name', '') or ''} {getattr(pessoa, 'last_name', '') or ''}".strip()
    return nome or (f"@{pessoa.username}" if getattr(pessoa, "username", None) else "Conta excluída")


async def quem_respondeu(client, entity, envio, texto, da_equipe=lambda pessoa: False, limite=300):
    """
    Quem escreveu no grupo depois da mensagem (sem contar você e os bots). Olha até "limite"
    mensagens seguintes.

    Returns:
        tuple: (respostas da família, respostas da equipe da escola), cada uma como
               [(nome, data, começo da primeira mensagem da pessoa)], na ordem em que escreveram
    """
    await localizar_enviada(client, entity, envio, texto)
    respostas, equipe, vistos = [], [], set()
    async for m in client.iter_messages(entity, min_id=max(envio["ids"]), reverse=True, limit=limite):
        if getattr(m, "out", False) or getattr(m, "action", None) or m.sender_id in vistos:
            continue  # suas mensagens, avisos do grupo ("fulano entrou") e quem já foi contado
        pessoa = await m.get_sender()
        if getattr(pessoa, "bot", False):
            continue
        trecho = " ".join((m.message or "").split()) or "(arquivo ou figurinha)"
        vistos.add(m.sender_id)
        (equipe if da_equipe(pessoa) else respostas).append((
            _nome_pessoa(pessoa) if pessoa else "Alguém que saiu do grupo",
            m.date.astimezone(), trecho if len(trecho) <= 60 else trecho[:60] + "…"))
    return respostas, equipe


async def quem_viu(client, entity, envio, texto, da_equipe=lambda pessoa: False):
    """
    Quem já viu a mensagem no grupo. O Telegram só informa isso em grupos pequenos e por alguns
    dias depois do envio.

    Returns:
        tuple: ([(nome, data ou None)], [nomes de quem não viu] ou None se a lista de
               participantes não puder ser consultada, [(nome, data ou None)] da equipe da escola).
               As duas primeiras listas não incluem a equipe.
    """
    await localizar_enviada(client, entity, envio, texto)
    leituras = await _com_espera(lambda: client(
        functions.messages.GetMessageReadParticipantsRequest(peer=entity, msg_id=envio["edicao"])))
    datas = {leitura.user_id: leitura.date for leitura in leituras}

    try:
        participantes = await _com_espera(lambda: client.get_participants(entity))
    except errors.RPCError:
        participantes = None
    pessoas = {p.id: p for p in participantes or []}

    viram, equipe = [], []
    for user_id, data in datas.items():
        pessoa = pessoas.get(user_id)
        if pessoa is None:
            try:
                pessoa = await client.get_entity(user_id)
            except (ValueError, errors.RPCError):
                pass
        (equipe if da_equipe(pessoa) else viram).append((
            _nome_pessoa(pessoa) if pessoa else "Alguém que saiu do grupo", data.astimezone() if data else None))
    if participantes is None:
        return viram, None, equipe
    nao_viram = [_nome_pessoa(p) for p in participantes
                 if p.id not in datas and not getattr(p, "is_self", False) and not getattr(p, "bot", False)
                 and not da_equipe(p)]
    return viram, nao_viram, equipe

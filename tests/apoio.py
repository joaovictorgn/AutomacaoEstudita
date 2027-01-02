"""Telegram de mentira e dados fictícios usados pelos testes"""
import asyncio
import os
import shutil
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from telethon.tl.types import Channel, Chat, ChatPhotoEmpty

from config import DATA_DIR
from utils.group_manager import GroupManager

EQUIPE = [{"tag": "secretaria", "usuario": "secretaria_teste"}]
MAE = SimpleNamespace(id=50, first_name="Ana", last_name="Lima", username="ana_mae", bot=False)
SECRETARIA = SimpleNamespace(id=60, first_name="Bia", last_name="", username="secretaria_teste", bot=False)
ROBO = SimpleNamespace(id=70, first_name="Robo", last_name="", username="robo_bot", bot=True)


def limpar_dados():
    for nome in os.listdir(DATA_DIR):
        caminho = os.path.join(DATA_DIR, nome)
        shutil.rmtree(caminho) if os.path.isdir(caminho) else os.remove(caminho)


def canal(id_, nome, **opcoes):
    return Channel(id=id_, title=nome, photo=ChatPhotoEmpty(), date=None, megagroup=True, access_hash=1, **opcoes)


def grupo_basico(id_, nome, **opcoes):
    return Chat(id=id_, title=nome, photo=ChatPhotoEmpty(), participants_count=3, date=None, version=1, **opcoes)


def mensagem(id_, pessoa, texto="oi", horas=1, acao=None):
    """pessoa=None: enviada por esta conta"""
    async def get_sender():
        return pessoa

    return SimpleNamespace(id=id_, out=pessoa is None, sender_id=pessoa.id if pessoa else 1, message=texto,
                           action=acao, date=datetime.now(timezone.utc) - timedelta(hours=horas),
                           get_sender=get_sender)


class ClienteFalso:
    """Responde às consultas com as mensagens de "conversas": {entity: [mensagens, da mais nova para a mais antiga]}"""

    def __init__(self, conversas):
        self.conversas = conversas
        self.lidas = []      # grupos consultados um a um
        self.erros = {}      # {nome do grupo: erro a levantar}
        self.demora = 0
        self.enviadas = []
        self._proximo = 9000

    async def get_dialogs(self, limit=None):
        return [SimpleNamespace(id=self._id(e), entity=e, name=e.title, message=ms[0] if ms else None,
                                date=ms[0].date if ms else None, is_group=True, is_channel=isinstance(e, Channel))
                for e, ms in self.conversas.items()]

    async def get_messages(self, entity, limit=None):
        self.lidas.append(entity.title)
        await asyncio.sleep(self.demora)
        if entity.title in self.erros:
            raise self.erros[entity.title]
        return self.conversas[entity][:limit]

    async def send_message(self, entity, texto, **_):
        self._proximo += 1
        m = mensagem(self._proximo, None, texto, horas=0)
        self.conversas[entity].insert(0, m)
        self.enviadas.append((entity.title, texto))
        return m

    @staticmethod
    def _id(entity):
        from telethon import utils
        return utils.get_peer_id(entity)


class Conversas(dict):
    """dict que aceita os grupos do Telethon como chave (eles não têm hash)"""

    def __init__(self, pares):
        super().__init__()
        self._pares = list(pares)

    def items(self):
        return self._pares

    def __getitem__(self, entity):
        return next(ms for e, ms in self._pares if e is entity)


def cliente(*pares):
    return ClienteFalso(Conversas(pares))


def grupos_de(cliente_falso):
    """Os grupos como a tela principal os guarda"""
    dialogos = asyncio.run(cliente_falso.get_dialogs())
    return [{**GroupManager.processar_grupo(d), "ultima_msg_ts": 0} for d in dialogos]


class LoopEmThread:
    """O loop do Telegram, que no app roda fora da interface"""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self._thread.start()

    def fechar(self):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(5)
        self.loop.close()


def esperar(condicao, segundos=10):
    """Deixa a interface trabalhar até a condição valer"""
    from PyQt6.QtWidgets import QApplication
    fim = time.monotonic() + segundos
    while not condicao():
        if time.monotonic() > fim:
            raise AssertionError("o que o teste esperava não aconteceu a tempo")
        QApplication.processEvents()
        time.sleep(0.005)

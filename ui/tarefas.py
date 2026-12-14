"""
Tarefas do Telegram em segundo plano: uma operação só, ou uma ação repetida em vários grupos
"""
import asyncio
import random

from PyQt6.QtCore import QThread, pyqtSignal

from telegram import conexao
from telegram.mensagens import SESSAO_ENCERRADA, explicar_erro
from utils.erros import registrar as registrar_erro


class TarefaThread(QThread):
    """Executa uma operação do Telegram ("criar" é uma função async sem argumentos)"""

    concluida = pyqtSignal(object, object)  # resultado, erro (None se deu certo)

    _vivas = set()

    def __init__(self, telegram_client_manager, loop, criar, limite_sem_rede=conexao.LIMITE_SEM_REDE):
        super().__init__()
        self.telegram_client_manager = telegram_client_manager
        self.loop = loop
        self.criar = criar
        self.limite_sem_rede = limite_sem_rede
        self._vivas.add(self)
        self.finished.connect(lambda: self._vivas.discard(self))

    def run(self):
        resultado = erro = None
        try:
            resultado = asyncio.run_coroutine_threadsafe(
                conexao.acompanhar(self.telegram_client_manager, self.criar(), self.limite_sem_rede),
                self.loop).result()
        except Exception as e:
            registrar_erro("Erro numa operação do Telegram", e)
            erro = e
        self.concluida.emit(resultado, erro)


class PorGrupoThread(QThread):
    """Executa "acao" (função async que recebe client, entity e grupo) em cada grupo.
    "grupos" são dicts com pelo menos "grupo_id" e "nome". Um erro num grupo não para os demais."""

    progresso = pyqtSignal(int, int)     # grupos processados, total de grupos
    concluido = pyqtSignal(list, list)   # ids dos grupos concluídos, erros ("grupo: motivo")

    _vivas = set()  # evita que o Python destrua a thread em execução se a janela for fechada

    def __init__(self, telegram_client_manager, loop, grupos, entidades, acao, intervalo=(0.5, 0.5)):
        super().__init__()
        self.telegram_client_manager = telegram_client_manager
        self.loop = loop
        self.grupos = grupos
        self.entidades = entidades  # {grupo_id: entity} dos grupos carregados
        self.acao = acao
        self.intervalo = intervalo  # segundos entre um grupo e outro (mínimo, máximo)
        self.cancelado = False
        self.motivos = {}  # {grupo_id: motivo do erro}
        self._vivas.add(self)
        self.finished.connect(lambda: self._vivas.discard(self))

    def run(self):
        feitos, erros = [], []
        try:
            asyncio.run_coroutine_threadsafe(self._executar(feitos, erros), self.loop).result()
        except Exception as e:
            registrar_erro("Erro inesperado numa tarefa por grupo", e)
            erros.append(f"Erro inesperado: {explicar_erro(e)}")
        self.concluido.emit(feitos, erros)

    async def _executar(self, feitos, erros):
        client = self.telegram_client_manager.client
        for i, grupo in enumerate(self.grupos, 1):
            if self.cancelado:
                return
            try:
                await conexao.acompanhar(self.telegram_client_manager, self._executar_um(client, grupo))
                feitos.append(grupo["grupo_id"])
            except Exception as e:
                print(f"✗ {grupo['nome']}: {e!r}")
                # Sem internet ou sem sessão, os próximos falhariam do mesmo jeito
                parar = isinstance(e, (conexao.SemConexao, *SESSAO_ENCERRADA))
                for g in self.grupos[i - 1:] if parar else [grupo]:
                    self.motivos[g["grupo_id"]] = explicar_erro(e)
                    erros.append(f"{g['nome']}: {explicar_erro(e)}")
                if parar:
                    return
            self.progresso.emit(i, len(self.grupos))
            if i < len(self.grupos):
                await asyncio.sleep(random.uniform(*self.intervalo))

    async def _executar_um(self, client, grupo):
        entity = self.entidades.get(grupo["grupo_id"])
        if entity is None:
            entity = await client.get_entity(grupo["grupo_id"])
        await self.acao(client, entity, grupo)

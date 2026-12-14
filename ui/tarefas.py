"""
Tarefa em segundo plano que repete uma ação do Telegram em vários grupos
"""
import asyncio
import random

from PyQt6.QtCore import QThread, pyqtSignal

from telegram.mensagens import explicar_erro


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
            print(f"Erro na tarefa: {e!r}")
            erros.append(f"Erro inesperado: {e}")
        self.concluido.emit(feitos, erros)

    async def _executar(self, feitos, erros):
        client = self.telegram_client_manager.client
        for i, grupo in enumerate(self.grupos, 1):
            if self.cancelado:
                return
            try:
                entity = self.entidades.get(grupo["grupo_id"])
                if entity is None:
                    entity = await client.get_entity(grupo["grupo_id"])
                await self.acao(client, entity, grupo)
                feitos.append(grupo["grupo_id"])
            except Exception as e:
                print(f"✗ {grupo['nome']}: {e!r}")
                self.motivos[grupo["grupo_id"]] = explicar_erro(e)
                erros.append(f"{grupo['nome']}: {explicar_erro(e)}")
            self.progresso.emit(i, len(self.grupos))
            if i < len(self.grupos):
                await asyncio.sleep(random.uniform(*self.intervalo))

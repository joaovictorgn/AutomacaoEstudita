"""
Confere de tempos em tempos, com o app aberto, quem está esperando resposta: é de onde saem o contador do
botão "Respostas" e o aviso do Windows. Só lê; nada é marcado como visto no Telegram.
"""
import asyncio
import functools

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from telegram import respostas
from ui.tarefas import TarefaThread
from utils import equipe, historico


class VigiaRespostas(QObject):
    conferido = pyqtSignal(dict)  # {id do grupo: resultado de respostas.consultar}

    INTERVALO = 15 * 60_000  # entre uma conferência e outra (ms)
    NOVA_TENTATIVA = 60_000  # quando não dava para conferir (sem internet, disparo em andamento...)
    LIMITE = 10 * 60         # segundos até desistir de uma conferência; a seguinte continua de onde ela parou
    DIAS = 30                # o período com que o painel abre

    def __init__(self, parent, telegram_client, loop, obter_dados):
        """obter_dados() retorna (grupos, pessoas da equipe, dispensadas), ou None se não der para conferir agora"""
        super().__init__(parent)
        self.telegram_client = telegram_client
        self.loop = loop
        self.obter_dados = obter_dados
        self._lidos = {}       # o que já foi lido de cada grupo (ver respostas.procurar)
        self._equipe = None    # a equipe com que os grupos foram lidos
        self._rodada = 0       # descarta o resultado de uma conferência interrompida
        self._tarefa = None    # a tarefa no loop do Telegram
        self._thread = None
        self._parado = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._conferir)

    def agendar(self, ms):
        if not self._parado:
            self._timer.start(ms)

    def interromper(self):
        """Abandona a conferência em andamento, se houver, e tenta de novo mais tarde"""
        self._rodada += 1
        self._thread = None
        tarefa = self._tarefa  # outra thread a apaga quando termina
        if tarefa is not None:
            self.loop.call_soon_threadsafe(tarefa.cancel)
        self.agendar(self.NOVA_TENTATIVA)

    def parar(self):
        """Para de vez (o app vai fechar ou sair da conta)"""
        thread = self._thread
        self._parado = True
        self.interromper()
        self._timer.stop()
        if thread is not None:
            thread.wait(3000)

    def _conferir(self):
        if self._thread is not None:
            return  # ao terminar, ela mesma marca a próxima
        dados = self.obter_dados()
        if dados is None:
            self.agendar(self.NOVA_TENTATIVA)
            return
        grupos, pessoas, dispensadas = dados
        if pessoas != self._equipe:  # quem era família pode ser da escola agora, e vice-versa
            self._equipe = [dict(p) for p in pessoas]
            self._lidos = {}
        rodada, lidos = self._rodada, self._lidos
        disparos = respostas.Disparos(historico.carregar())
        ignorados = {g["id"]: dispensadas.get(str(g["id"]), 0) for g in grupos}

        procurar = functools.partial(
            respostas.procurar, self.telegram_client.client, grupos, self.DIAS,
            lambda p: equipe.eh_da_equipe(p, pessoas), disparos, ignorados, lidos)

        async def criar():
            if rodada != self._rodada:
                return None
            self._tarefa = tarefa = asyncio.ensure_future(asyncio.wait_for(procurar(), self.LIMITE))
            try:
                return await tarefa
            except asyncio.CancelledError:
                tarefa.cancel()
                if rodada == self._rodada:  # foi a conexão que caiu, e não "interromper"
                    raise
                return None
            finally:
                if self._tarefa is tarefa:
                    self._tarefa = None

        def ao_terminar(achados, erro):
            if rodada != self._rodada:
                return
            self._thread = None
            self.agendar(self.INTERVALO)
            if erro is None:  # com erro, continua valendo a conferência anterior
                self.conferido.emit(achados)

        self._thread = TarefaThread(self.telegram_client, self.loop, criar)
        self._thread.concluida.connect(ao_terminar)
        self._thread.start()

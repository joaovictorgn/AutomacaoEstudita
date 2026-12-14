"""
Acompanha a conexão com a internet e com o Telegram. Nada aqui depende da interface.

O cliente do Telegram reconecta sozinho, sem limite de tentativas (ver TelegramClientManager), e
guarda os pedidos feitos sem internet para entregar depois. Por isso, sem cuidado, um pedido
feito numa queda espera para sempre: use "acompanhar" em tudo que a interface fica esperando.
"""
import asyncio

from telethon import functions

# Estados da conexão
CONECTANDO = "conectando"
CONECTADO = "conectado"
SEM_INTERNET = "sem_internet"
SEM_TELEGRAM = "sem_telegram"     # há internet, mas o Telegram não responde (fora do ar ou bloqueado)

SERVIDOR_TELEGRAM = ("149.154.167.51", 443)                  # usado antes de haver uma sessão
SERVIDORES_INTERNET = (("1.1.1.1", 443), ("8.8.8.8", 443))   # só para saber se há internet

INTERVALO_CONECTADO = 6    # segundos entre uma verificação e outra
INTERVALO_SEM_REDE = 2
LIMITE_RESPOSTA = 6        # segundos de espera pela resposta do Telegram
LIMITE_SEM_REDE = 15       # segundos sem rede até desistir de uma operação que a tela espera
MAX_SEM_RESPOSTA = 4       # verificações sem resposta, com rede, até refazer a conexão


class SemConexao(ConnectionError):
    """A operação foi abandonada por falta de conexão"""

    def __init__(self, texto="sem conexão com a internet", talvez_entregue=False):
        super().__init__(texto)
        self.talvez_entregue = talvez_entregue  # o pedido já tinha saído, mas a resposta não chegou


# =============================================================================
# DIAGNÓSTICO
# =============================================================================

async def _alcanca(endereco, limite=4):
    """Se dá para abrir uma conexão com o endereço"""
    try:
        _, escrita = await asyncio.wait_for(asyncio.open_connection(*endereco), limite)
    except (OSError, asyncio.TimeoutError):
        return False
    escrita.close()
    return True


async def diagnosticar(client=None):
    """CONECTADO (o Telegram está acessível), SEM_TELEGRAM ou SEM_INTERNET"""
    sessao = getattr(client, "session", None)
    servidor = (getattr(sessao, "server_address", None), getattr(sessao, "port", None))
    telegram, *internet = await asyncio.gather(
        *(_alcanca(e) for e in (servidor if all(servidor) else SERVIDOR_TELEGRAM, *SERVIDORES_INTERNET)))
    if telegram:
        return CONECTADO
    return SEM_TELEGRAM if any(internet) else SEM_INTERNET


def explicar_estado(estado):
    if estado == SEM_TELEGRAM:
        return ("Há internet, mas o Telegram não responde. Ele pode estar fora do ar ou bloqueado "
                "nesta rede.")
    return "Sem conexão com a internet. Confira o Wi-Fi ou o cabo de rede."


async def exigir_conexao(client=None):
    """Para as operações do login: falha logo, com o motivo, em vez de esperar a conexão voltar"""
    estado = await diagnosticar(client)
    if estado != CONECTADO:
        raise SemConexao(explicar_estado(estado))


# =============================================================================
# MONITOR
# =============================================================================

class MonitorConexao:
    """Verifica a conexão de tempos em tempos, no loop do Telegram, e avisa quando ela muda.
    "ao_mudar" recebe o estado novo, fora da thread da interface."""

    def __init__(self, telegram_client_manager, ao_mudar):
        self.manager = telegram_client_manager
        self.ao_mudar = ao_mudar
        self.estado = CONECTANDO
        self._sem_resposta = 0
        self._tarefa = None

    @property
    def sem_rede(self):
        return self.estado in (SEM_INTERNET, SEM_TELEGRAM)

    def iniciar(self, loop):
        self._tarefa = asyncio.run_coroutine_threadsafe(self._vigiar(), loop)

    def parar(self):
        if self._tarefa:
            self._tarefa.cancel()

    async def _vigiar(self):
        while True:
            try:
                estado = await self._conferir()
            except Exception as e:  # o monitor não pode parar por um erro inesperado
                print(f"⚠️ Erro ao verificar a conexão: {e!r}")
                estado = CONECTANDO
            if estado != self.estado:
                self.estado = estado
                self.ao_mudar(estado)
            await asyncio.sleep(INTERVALO_CONECTADO if estado == CONECTADO else INTERVALO_SEM_REDE)

    async def _conferir(self):
        client = self.manager.client
        if client.is_connected() and _transporte_ativo(client) and await self._responde(client):
            self._sem_resposta = 0
            return CONECTADO

        rede = await diagnosticar(client)
        if rede != CONECTADO:
            self._sem_resposta = 0
            _reconectar(client)  # a conexão atual morreu: não espera o cliente perceber sozinho
            return rede

        if not client.is_connected():
            try:
                await asyncio.wait_for(client.connect(), 15)
            except (OSError, asyncio.TimeoutError):
                return SEM_TELEGRAM
            return CONECTADO

        # A rede funciona, mas a resposta não veio: pode ser só o envio de um arquivo grande
        self._sem_resposta += 1
        if self._sem_resposta >= MAX_SEM_RESPOSTA:
            self._sem_resposta = 0
            _reconectar(client)
            return CONECTANDO
        return CONECTADO if self.estado == CONECTADO and _transporte_ativo(client) else CONECTANDO

    @staticmethod
    async def _responde(client):
        try:
            await asyncio.wait_for(client(functions.PingRequest(ping_id=0)), LIMITE_RESPOSTA)
            return True
        except (OSError, asyncio.TimeoutError):
            _descartar_cancelados(client)
            return False


def sem_rede(telegram_client_manager):
    """Se o monitor sabe que não há conexão agora"""
    monitor = getattr(telegram_client_manager, "monitor", None)
    return monitor is not None and monitor.sem_rede


# =============================================================================
# OPERAÇÕES QUE A INTERFACE ESPERA
# =============================================================================

async def acompanhar(telegram_client_manager, operacao, limite=LIMITE_SEM_REDE, cancelado=None):
    """
    Espera a operação (uma corrotina). Se a conexão cair, ela continua quando voltar; depois de
    "limite" segundos sem rede (None = sem limite), ou se "cancelado" retornar True durante a
    queda, desiste e levanta SemConexao.
    """
    tarefa = asyncio.ensure_future(operacao)
    relogio = asyncio.get_running_loop()
    caiu_em = None
    try:
        while True:
            await asyncio.wait({tarefa}, timeout=0.5)
            if tarefa.done():
                break
            if not sem_rede(telegram_client_manager):
                caiu_em = None
                continue
            caiu_em = caiu_em if caiu_em is not None else relogio.time()
            passou_do_limite = limite is not None and relogio.time() - caiu_em >= limite
            if passou_do_limite or (cancelado is not None and cancelado()):
                tarefa.cancel()
                await asyncio.wait({tarefa})
                break
    finally:
        tarefa.cancel()  # não faz nada se já terminou

    if tarefa.cancelled():
        raise SemConexao(talvez_entregue=_descartar_cancelados(telegram_client_manager.client))
    return tarefa.result()


# =============================================================================
# DETALHES INTERNOS DO TELETHON (versão fixada em requirements.txt)
# =============================================================================

def _transporte_ativo(client):
    """is_connected() continua True enquanto o cliente tenta reconectar; isto, não"""
    return client._sender._transport_connected()


def _reconectar(client):
    if client.is_connected() and _transporte_ativo(client):
        client._sender._start_reconnect(None)  # mantém os pedidos pendentes, sem duplicar mensagens


def _descartar_cancelados(client):
    """Tira da fila os pedidos abandonados. Sem isso, uma mensagem cancelada durante a queda
    seria enviada quando a internet voltasse. Retorna True se algum já tinha saído do app."""
    sender = getattr(client, "_sender", None)
    if sender is None:
        return False
    fila = sender._send_queue._deque
    vivos = [s for s in fila if not s.future.cancelled()]
    fila.clear()
    fila.extend(vivos)
    enviados = [i for i, s in sender._pending_state.items() if s.future.cancelled()]
    for i in enviados:
        del sender._pending_state[i]
    return bool(enviados)

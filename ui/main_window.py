"""
Janela principal - Disparo de mensagens em grupos
"""
import os
import re
import html
import asyncio
import random
import unicodedata

from PyQt6.QtWidgets import (QWidget, QPushButton, QLabel, QVBoxLayout, QHBoxLayout,
                              QTextEdit, QLineEdit, QListWidget, QProgressBar,
                              QTabWidget, QFileDialog, QMessageBox, QComboBox,
                              QListWidgetItem, QCheckBox, QGroupBox, QApplication,
                              QDateTimeEdit, QRadioButton, QButtonGroup, QSizePolicy,
                              QSpinBox, QDateEdit, QInputDialog,
                              QScrollArea, QFrame, QTabBar, QDialog)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer, QDateTime, QDate, QSize, QUrl
from PyQt6.QtGui import (QDesktopServices, QFont, QImageReader, QPixmap, QTextCursor, QShortcut,
                         QKeySequence)

from config import (WINDOW_WIDTH, WINDOW_HEIGHT, INTERVALO_MIN, INTERVALO_MAX, INTERVALO_MEDIO,
                    VERSAO)
from controllers.message_controller import MessageController
from utils.group_manager import GroupManager
from utils.icone import identificar_janela
from utils import atualizacao, historico, preferencias

try:
    from ui import styles as estilo
except ImportError:  # styles.py na raiz do projeto
    import styles as estilo


def chave_ordenacao_texto(texto):
    """Chave para ordem alfabética sem diferenciar maiúsculas nem acentos (Álvaro junto do A)"""
    sem_acento = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in sem_acento if not unicodedata.combining(c)).casefold().strip()


def telegram_para_html(texto):
    """
    Converte a formatação que o Telegram aplica ao enviar (Markdown do Telethon) em HTML,
    para o preview mostrar o resultado formatado em vez dos marcadores:
    **negrito**  __itálico__  ~~tachado~~  `mono`  ```mono```
    O conteúdo de código não recebe outras formatações, como no Telegram.
    """
    texto = html.escape(texto, quote=False)  # o texto digitado nunca vira HTML

    # Trechos de código viram marcadores provisórios, para não serem formatados por dentro
    protegidos = []

    def guardar_codigo(m):
        interno = m.group(2).replace("\n", "<br>")
        protegidos.append(
            f'<span style="font-family: Consolas, \'Courier New\', monospace; '
            f'background-color: {estilo.BORDA};">{interno}</span>'
        )
        return f"{len(protegidos) - 1}"

    texto = re.sub(r"(```|`)(.+?)\1", guardar_codigo, texto, flags=re.DOTALL)

    texto = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", texto, flags=re.DOTALL)
    texto = re.sub(r"__(.+?)__", r"<i>\1</i>", texto, flags=re.DOTALL)
    texto = re.sub(r"~~(.+?)~~", r"<s>\1</s>", texto, flags=re.DOTALL)

    texto = texto.replace("\n", "<br>")
    return re.sub(r"(\d+)", lambda m: protegidos[int(m.group(1))], texto)


def estilo_lista():
    """Folha de estilo da lista de grupos (tokens da plataforma)"""
    return f"""
        QListWidget {{
            background-color: {estilo.CARD};
            border: 1px solid {estilo.BORDA};
            border-radius: 12px;
            outline: none;
        }}
        QListWidget::item {{
            background-color: transparent;
            border-bottom: 1px solid {estilo.BORDA};
            padding: 0px;
        }}
        QListWidget::item:hover {{
            background-color: {estilo.CARD_DESTAQUE};
        }}
        QListWidget::item:selected {{
            background-color: {estilo.AMARELO_SUAVE};
        }}
    """


class CarregarGruposThread(QThread):
    """Thread para carregar grupos em background"""

    concluido = pyqtSignal(list)
    erro = pyqtSignal(str)

    def __init__(self, telegram_client_manager):
        super().__init__()
        self.telegram_client_manager = telegram_client_manager

    def run(self):
        """Executa carregamento"""
        print("CarregarGruposThread iniciada!")

        try:
            # Verificar se o cliente tem loop
            if not hasattr(self.telegram_client_manager.client, '_loop'):
                print("ERRO: Cliente não tem _loop!")
                self.erro.emit("Cliente não tem event loop configurado")
                return

            client_loop = self.telegram_client_manager.client._loop
            print(f"Loop do cliente: {client_loop}")
            print(f"Loop está rodando: {client_loop.is_running()}")

            if not client_loop.is_running():
                print("AVISO: Loop não está rodando!")

            print("Executando _carregar com run_coroutine_threadsafe...")

            # Usar run_coroutine_threadsafe para executar no loop correto
            future = asyncio.run_coroutine_threadsafe(
                self._carregar(),
                client_loop
            )

            print("Aguardando resultado...")
            # Aguardar conclusão com timeout
            result = future.result(timeout=30)
            print(f"Resultado: {result}")

        except TimeoutError:
            print("TIMEOUT: Operação demorou mais de 30 segundos!")
            self.erro.emit("Timeout ao carregar grupos")
        except Exception as e:
            print(f"ERRO no run(): {e}")
            import traceback
            traceback.print_exc()
            self.erro.emit(str(e))

        print("Thread finalizada!")

    async def _carregar(self):
        """Carrega grupos"""
        print("_carregar() iniciado!")
        try:
            print("Usando cliente principal diretamente...")
            # Usar o cliente PRINCIPAL (já autenticado)
            client = self.telegram_client_manager.client

            print(f"Cliente: {client}")
            print(f"Cliente conectado: {client.is_connected()}")

            if not client.is_connected():
                print("Cliente não conectado, conectando...")
                await client.connect()

            print("Verificando autorização...")
            if not await client.is_user_authorized():
                raise Exception("Cliente não está autorizado. Faça login novamente.")

            print("Cliente autorizado! Buscando diálogos...")

            # Buscar grupos
            dialogs = await client.get_dialogs(limit=500)
            print(f"Total de diálogos: {len(dialogs)}")

            # Filtrar apenas grupos
            grupos = [d for d in dialogs if d.is_group]
            print(f"Total de grupos: {len(grupos)}")

            # Ignorar grupos dos quais o usuário saiu (ou foi removido) mas que ficaram no histórico
            grupos_ativos = [d for d in grupos if GroupManager.ainda_participa(d)]
            for d in grupos:
                if d not in grupos_ativos:
                    print(f"Grupo ignorado (não participa mais): {d.name}")
            print(f"Grupos que ainda participa: {len(grupos_ativos)} (ignorados: {len(grupos) - len(grupos_ativos)})")
            grupos = grupos_ativos

            # FILTRO FIXO: Apenas grupos com "Administrativo", "Estratégia" ou "Pedagógico" no nome
            grupos_filtrados = []
            for grupo in grupos:
                nome = grupo.name or ""
                # Verificar se contém as palavras-chave (case-insensitive)
                if ("administrativo" in nome.lower()
                    or "pedagógico" in nome.lower()
                    or "pedagogico" in nome.lower()
                    or "estrategia" in nome.lower()
                    or "estratégia" in nome.lower()
                    or "redação" in nome.lower()
                    or "redacao" in nome.lower()
                    or "português" in nome.lower()
                    or "portugues" in nome.lower()):
                    grupos_filtrados.append(grupo)

            print(f"Grupos após filtro base (Administrativo/Pedagógico/Estratégia): {len(grupos_filtrados)}")

            # Processar apenas os grupos filtrados
            print("Processando grupos...")
            grupos_processados = [GroupManager.processar_grupo(d) for d in grupos_filtrados]

            grupos_processados, removidos = GroupManager.remover_duplicados(grupos_processados)
            for r in removidos:
                print(f"Grupo duplicado ignorado: {r['nome']} (ID: {r['id']})")

            # Data da última mensagem de cada grupo (usada para ordenar a lista)
            datas = {}
            for d in grupos_filtrados:
                ts = d.date.timestamp() if getattr(d, 'date', None) else 0
                datas[d.id] = ts
                id_entidade = getattr(d.entity, 'id', None)
                if id_entidade is not None:
                    datas.setdefault(id_entidade, ts)
            for g in grupos_processados:
                id_entidade = getattr(g.get('entity'), 'id', None)
                g['ultima_msg_ts'] = datas.get(g.get('id'), datas.get(id_entidade, 0))

            print(f"Total de grupos processados: {len(grupos_processados)}")
            print("Emitindo sinal concluido...")
            self.concluido.emit(grupos_processados)
            print("Sinal emitido com sucesso!")

        except Exception as e:
            print(f"ERRO em _carregar: {e}")
            import traceback
            traceback.print_exc()
            self.erro.emit(str(e))


async def enviar_mensagem(client, entity, mensagem, imagens, data_agendada=None):
    """
    Envia (ou agenda) uma mensagem, com ou sem imagens. Usada pelo disparo e pelo teste.
    "imagens" são caminhos de arquivos ou mídias que já estão no Telegram.
    Retorna a lista de mensagens criadas (álbum gera várias).
    """
    if imagens:
        # Uma imagem: mensagem vira legenda. Várias: álbum, legenda na primeira mídia
        arquivos = imagens[0] if len(imagens) == 1 else imagens
        resultado = await client.send_file(
            entity,
            arquivos,
            caption=mensagem if mensagem else None,
            schedule=data_agendada
        )
    else:
        resultado = await client.send_message(entity, mensagem, schedule=data_agendada)

    mensagens = resultado if isinstance(resultado, (list, tuple)) else [resultado]
    return [m for m in mensagens if getattr(m, 'id', None) is not None]


class EnvioCancelado(Exception):
    """O usuário cancelou enquanto o envio esperava o prazo pedido pelo Telegram"""


class EnviarTesteThread(QThread):
    """Envia a mensagem para as "Mensagens Salvas" do próprio usuário (teste antes do disparo)"""

    concluido = pyqtSignal(bool, str)  # sucesso, erro

    def __init__(self, telegram_client_manager, loop, mensagem, imagens):
        super().__init__()
        self.telegram_client_manager = telegram_client_manager
        self.loop = loop
        self.mensagem = mensagem
        self.imagens = imagens

    def run(self):
        try:
            future = asyncio.run_coroutine_threadsafe(self._enviar(), self.loop)
            future.result(timeout=120)
            self.concluido.emit(True, "")
        except Exception as e:
            print(f"Erro ao enviar teste: {e}")
            self.concluido.emit(False, str(e) or type(e).__name__)

    async def _enviar(self):
        # 'me' = conversa do usuário consigo mesmo (Mensagens Salvas)
        await enviar_mensagem(self.telegram_client_manager.client, 'me', self.mensagem, self.imagens)


class DisparoGruposThread(QThread):
    """Thread para disparo de mensagens com controles de pausa/cancelamento"""

    # OS SINAIS DEVEM FICAR AQUI (Escopo da classe)
    progresso = pyqtSignal(int, int)
    mensagem_enviada = pyqtSignal(str, str, bool, str)  # grupo, aluno, sucesso, erro
    aguardando = pyqtSignal(int)  # o Telegram pediu para esperar (segundos)
    finalizado = pyqtSignal()

    MAX_ESPERAS = 3  # vezes que espera o Telegram numa mesma mensagem antes de desistir do grupo

    def __init__(self, telegram_client_manager, grupos_selecionados, mensagem_template,
                 loop_compartilhado, schedule_dates=None, imagens=None, datas_por_grupo=None):
        super().__init__()
        self.telegram_client_manager = telegram_client_manager
        self.grupos = grupos_selecionados
        self.mensagem_template = mensagem_template
        self.loop_compartilhado = loop_compartilhado
        # Datas (UTC) para agendar no Telegram. [None] = envio imediato.
        # Mais de uma data = mensagem repetida (uma mensagem agendada por data)
        self.schedule_dates = list(schedule_dates) if schedule_dates else [None]
        # Datas específicas de alguns grupos {grupo_id: [datas]}; usado no reenvio, para mandar
        # só as datas que faltaram num grupo que falhou no meio
        self.datas_por_grupo = datas_por_grupo or {}
        self.imagens = imagens or []  # lista de caminhos de imagens a anexar
        self.pausado = False
        self.cancelado = False
        # IDs das mensagens enviadas/agendadas, por grupo (usado para apagar o disparo depois)
        # Cada item: {"grupo_id", "grupo_nome", "ids": [...]}
        self.registro = []
        # Grupos em que o envio deu erro (usado para reenviar só neles)
        # Cada item: {"grupo": dict do grupo, "datas": [datas que faltaram], "erro": texto}
        self.falhas = []
        # Grupos (e datas) que o cancelamento deixou sem enviar; também podem ser reenviados
        # Cada item: {"grupo": dict do grupo, "datas": [datas que faltaram], "erro": texto}
        self.pendentes = []
        self.motivo_parada = "cancelado antes do envio"
        self._ids_processados = set()
        # Imagens já enviadas uma vez: os próximos grupos reaproveitam, sem novo upload
        self._midias_prontas = None

    def run(self):
        """Executa o disparo de mensagens"""
        print(f"Iniciando thread de disparo com loop: {self.loop_compartilhado}")

        # Usar run_coroutine_threadsafe para rodar no loop que veio da LoginWindow
        future = asyncio.run_coroutine_threadsafe(
            self._enviar_mensagens(),
            self.loop_compartilhado
        )

        try:
            future.result()  # Aguarda a conclusão das mensagens
        except Exception as e:
            print(f"Erro ao processar fila de mensagens: {e}")
            import traceback
            traceback.print_exc()
            for grupo in self.grupos:
                if grupo['id'] not in self._ids_processados:
                    self.pendentes.append({"grupo": grupo, "datas": self._datas_do_grupo(grupo),
                                           "erro": f"erro inesperado: {e}"})

        self.finalizado.emit()

    async def _enviar_um(self, client, entity, mensagem, data_agendada):
        """Envia (ou agenda) uma mensagem, com ou sem imagens anexadas. Se o Telegram pedir para
        esperar, espera e tenta de novo.
        Retorna a lista de IDs das mensagens criadas (álbum gera vários)."""
        from telethon import errors

        esperas = 0
        while True:
            try:
                mensagens = await enviar_mensagem(client, entity, mensagem,
                                                  self._midias_prontas or self.imagens, data_agendada)
                break
            except errors.FloodWaitError as e:
                esperas += 1
                if esperas > self.MAX_ESPERAS:
                    raise
                print(f"⏳ O Telegram pediu para esperar {e.seconds}s")
                self.aguardando.emit(e.seconds)
                await self._esperar(e.seconds + 1)
                await self._aguardar_retomada()
                if self.cancelado:
                    raise EnvioCancelado()
            except (errors.FileReferenceExpiredError, errors.FileReferenceInvalidError,
                    errors.FileReferenceEmptyError, errors.MediaEmptyError):
                if self._midias_prontas is None:
                    raise
                self._midias_prontas = None  # a referência venceu: envia os arquivos de novo

        if self.imagens and self._midias_prontas is None:
            midias = [getattr(m, 'media', None) for m in mensagens]
            if len(midias) == len(self.imagens) and all(midias):
                self._midias_prontas = midias
        return [m.id for m in mensagens]

    async def _esperar(self, segundos):
        """Espera que termina na hora se o disparo for cancelado"""
        relogio = asyncio.get_running_loop()
        fim = relogio.time() + segundos
        while not self.cancelado and relogio.time() < fim:
            await asyncio.sleep(min(0.5, max(0, fim - relogio.time())))

    async def _aguardar_retomada(self):
        while self.pausado and not self.cancelado:
            await asyncio.sleep(0.5)

    def _datas_do_grupo(self, grupo):
        """Datas de envio de um grupo (as do disparo, ou as específicas de um reenvio)"""
        return self.datas_por_grupo.get(grupo['id'], self.schedule_dates)

    async def _enviar_mensagens(self):
        """Envia mensagens para todos os grupos selecionados (uma por data agendada)"""
        from telethon.errors import PeerFloodError

        client = self.telegram_client_manager.client
        total = sum(len(self._datas_do_grupo(g)) for g in self.grupos)  # progresso conta mensagens
        feitos = 0

        for indice, grupo in enumerate(self.grupos):
            if self.cancelado:
                print("Disparo cancelado pelo usuário")
                for restante in self.grupos[indice:]:
                    self.pendentes.append({"grupo": restante, "datas": self._datas_do_grupo(restante),
                                           "erro": self.motivo_parada})
                    self._ids_processados.add(restante['id'])
                break

            datas = self._datas_do_grupo(grupo)
            por_grupo = len(datas)

            nome_aluno = grupo.get('nome_aluno', '')
            mensagem = GroupManager.personalizar_mensagem_grupo(self.mensagem_template, nome_aluno)

            erro = None
            datas_faltantes = []
            enviados = 0
            ids_grupo = []
            ids_edicao = []  # 1ª mensagem de cada envio (num álbum, só ela leva a legenda)

            for k, data in enumerate(datas, 1):
                # A pausa vem antes da checagem: cancelar durante a pausa não pode enviar mais nada
                await self._aguardar_retomada()
                if self.cancelado:
                    break

                try:
                    ids_envio = await self._enviar_um(client, grupo['entity'], mensagem, data)
                    ids_grupo.extend(ids_envio)
                    if ids_envio:
                        ids_edicao.append(ids_envio[0])
                except EnvioCancelado:
                    break
                except Exception as e:
                    if isinstance(e, PeerFloodError):
                        # Conta limitada por excesso de envios: insistir só piora
                        self.motivo_parada = "o Telegram limitou os envios desta conta; tente mais tarde"
                        self.cancelado = True
                        e = self.motivo_parada
                    texto_erro = str(e) or type(e).__name__
                    erro = f"envio {k}/{por_grupo}: {texto_erro}" if por_grupo > 1 else texto_erro
                    datas_faltantes = datas[k - 1:]  # a que falhou e as seguintes
                    print(f"✗ Erro ao enviar para {grupo['nome']} ({erro})")
                    feitos += por_grupo - k + 1  # as datas restantes deste grupo são puladas
                    self.progresso.emit(feitos, total)
                    break

                enviados += 1
                feitos += 1
                self.progresso.emit(feitos, total)

                # Aguardar um intervalo variável entre mensagens (exceto na última)
                if feitos < total:
                    await self._esperar(random.uniform(INTERVALO_MIN, INTERVALO_MAX))

            # Depois de um erro, respeita o intervalo antes do próximo grupo (o erro pode ser limite do Telegram)
            if erro and feitos < total:
                await self._esperar(random.uniform(INTERVALO_MIN, INTERVALO_MAX))

            # Cancelado no meio das datas deste grupo: o que faltou fica pendente
            if self.cancelado and not erro and enviados < por_grupo:
                self.pendentes.append({"grupo": grupo, "datas": datas[enviados:],
                                       "erro": self.motivo_parada})
            self._ids_processados.add(grupo['id'])

            # Guarda os IDs (mesmo de envio parcial ou cancelado) para poder apagar depois
            if ids_grupo:
                self.registro.append({
                    "grupo_id": grupo['id'],
                    "grupo_nome": grupo['nome'],
                    "nome_aluno": nome_aluno,
                    "ids": ids_grupo,
                    "ids_edicao": ids_edicao,
                })

            if erro:
                self.falhas.append({"grupo": grupo, "datas": datas_faltantes, "erro": erro})
                self.mensagem_enviada.emit(grupo['nome'], nome_aluno, False, erro)
            elif enviados == por_grupo:
                self.mensagem_enviada.emit(grupo['nome'], nome_aluno, True, "")
                print(f"✓ Mensagem enviada para: {grupo['nome']}")

    def resultado(self):
        """Situação final de cada grupo, no formato do histórico (ver utils/historico.py)"""
        faltas = {f["grupo"]["id"]: f for f in self.falhas + self.pendentes}
        ids = {r["grupo_id"]: r["ids"] for r in self.registro}
        grupos = []
        for g in self.grupos:
            total = len(self._datas_do_grupo(g))
            falta = faltas.get(g["id"])
            grupos.append({
                "grupo_id": g["id"], "nome": g["nome"], "aluno": g.get("nome_aluno", ""),
                "enviados": total - (len(falta["datas"]) if falta else 0), "total": total,
                "erro": falta["erro"] if falta else "", "ids": list(ids.get(g["id"], [])),
            })
        return grupos

    def pausar(self):
        """Pausa o disparo"""
        self.pausado = True
        print("⏸ Disparo pausado")

    def retomar(self):
        """Retoma o disparo"""
        self.pausado = False
        print("▶ Disparo retomado")

    def cancelar(self):
        """Cancela o disparo"""
        self.cancelado = True
        self.pausado = False  # Despausa se estiver pausado
        print("⏹ Disparo cancelado")


class ApagarDisparoThread(QThread):
    """Thread que apaga as mensagens de um disparo (ou cancela os agendamentos)"""

    progresso = pyqtSignal(int, int)   # grupos processados, total de grupos
    concluido = pyqtSignal(list, list)  # ids dos grupos concluídos, erros (texto)

    def __init__(self, telegram_client_manager, loop, envios, agendado, entidades):
        super().__init__()
        self.telegram_client_manager = telegram_client_manager
        self.loop = loop
        self.envios = envios          # [{"grupo_id", "grupo_nome", "ids"}]
        self.agendado = agendado      # True: mensagens ainda agendadas no Telegram
        self.entidades = entidades    # {grupo_id: entity} dos grupos carregados

    def run(self):
        apagados, erros = [], []
        try:
            future = asyncio.run_coroutine_threadsafe(self._apagar(apagados, erros), self.loop)
            future.result()
        except Exception as e:
            print(f"Erro ao apagar disparo: {e}")
            import traceback
            traceback.print_exc()
            erros.append(f"Erro inesperado: {e}")
        self.concluido.emit(apagados, erros)

    async def _apagar(self, apagados, erros):
        client = self.telegram_client_manager.client
        total = len(self.envios)

        for i, envio in enumerate(self.envios, 1):
            try:
                entity = self.entidades.get(envio['grupo_id'])
                if entity is None:
                    entity = await client.get_entity(envio['grupo_id'])
                await self._apagar_envio(client, entity, envio['ids'])
                apagados.append(envio['grupo_id'])
                print(f"🗑 Apagado em: {envio['grupo_nome']} ({len(envio['ids'])} msg)")
            except Exception as e:
                erros.append(f"{envio['grupo_nome']}: {e}")
                print(f"✗ Erro ao apagar em {envio['grupo_nome']}: {e}")

            self.progresso.emit(i, total)
            if i < total:
                await asyncio.sleep(0.5)

    async def _apagar_envio(self, client, entity, ids):
        """Apaga as mensagens de um grupo (uma nova tentativa se o Telegram pedir para esperar)"""
        from telethon import functions
        from telethon.errors import FloodWaitError

        for tentativa in range(2):
            try:
                if self.agendado:
                    # Mensagens agendadas têm IDs próprios e outra chamada de exclusão
                    await client(functions.messages.DeleteScheduledMessagesRequest(peer=entity, id=ids))
                else:
                    await client.delete_messages(entity, ids, revoke=True)  # apaga para todos
                return
            except FloodWaitError as e:
                if tentativa == 1:
                    raise
                await asyncio.sleep(e.seconds + 1)


class EditarDisparoThread(QThread):
    """Thread que edita o texto (ou a legenda) das mensagens de um disparo"""

    progresso = pyqtSignal(int, int)    # grupos processados, total de grupos
    concluido = pyqtSignal(list, list)  # ids dos grupos editados, erros (texto)

    def __init__(self, telegram_client_manager, loop, envios, agendado, entidades,
                 nomes_alunos, texto_template):
        super().__init__()
        self.telegram_client_manager = telegram_client_manager
        self.loop = loop
        self.envios = envios
        self.agendado = agendado
        self.entidades = entidades          # {grupo_id: entity}
        self.nomes_alunos = nomes_alunos    # {grupo_id: nome do aluno} para o {nome}
        self.texto_template = texto_template

    def run(self):
        editados, erros = [], []
        try:
            future = asyncio.run_coroutine_threadsafe(self._editar(editados, erros), self.loop)
            future.result()
        except Exception as e:
            print(f"Erro ao editar disparo: {e}")
            import traceback
            traceback.print_exc()
            erros.append(f"Erro inesperado: {e}")
        self.concluido.emit(editados, erros)

    async def _editar(self, editados, erros):
        client = self.telegram_client_manager.client
        total = len(self.envios)

        for i, envio in enumerate(self.envios, 1):
            try:
                entity = self.entidades.get(envio['grupo_id'])
                if entity is None:
                    entity = await client.get_entity(envio['grupo_id'])
                texto = GroupManager.personalizar_mensagem_grupo(
                    self.texto_template, self.nomes_alunos.get(envio['grupo_id'], ''))
                await self._editar_envio(client, entity, envio.get('ids_edicao') or envio['ids'], texto)
                editados.append(envio['grupo_id'])
                print(f"✏️ Editado em: {envio['grupo_nome']}")
            except Exception as e:
                erros.append(f"{envio['grupo_nome']}: {str(e) or type(e).__name__}")
                print(f"✗ Erro ao editar em {envio['grupo_nome']}: {e}")

            self.progresso.emit(i, total)
            if i < total:
                await asyncio.sleep(random.uniform(INTERVALO_MIN, INTERVALO_MAX))

    async def _editar_envio(self, client, entity, ids, texto):
        """Edita as mensagens de um grupo (uma nova tentativa se o Telegram pedir para esperar)"""
        from telethon import functions
        from telethon.errors import FloodWaitError, MessageNotModifiedError

        datas = {}
        if self.agendado:
            # Mensagem agendada só é editada informando a data em que está agendada
            res = await client(functions.messages.GetScheduledMessagesRequest(peer=entity, id=ids))
            datas = {m.id: m.date for m in res.messages if hasattr(m, 'date')}
            faltando = [i for i in ids if i not in datas]
            if faltando:
                raise Exception("mensagem agendada não encontrada (já foi enviada ou cancelada?)")

        for msg_id in ids:
            for tentativa in range(2):
                try:
                    if self.agendado:
                        await client.edit_message(entity, msg_id, texto, schedule=datas[msg_id])
                    else:
                        await client.edit_message(entity, msg_id, texto)
                    break
                except MessageNotModifiedError:
                    break  # já está com esse texto
                except FloodWaitError as e:
                    if tentativa == 1:
                        raise
                    await asyncio.sleep(e.seconds + 1)


class MainWindow(QWidget):
    """Janela principal do aplicativo"""

    logout_concluido = pyqtSignal()    # o AppController (main.py) volta para a tela de login
    _info_usuario = pyqtSignal(str)    # texto vindo da thread do Telegram
    _atualizacao = pyqtSignal(dict)    # versão nova encontrada (vem de outra thread)

    def __init__(self, telegram_client, loop):
        super().__init__()
        estilo.carregar_fontes()  # Figtree / Caveat (não faz nada se já carregadas)
        print("=" * 60)
        print("MainWindow.__init__ INICIADO")
        print("=" * 60)

        self.telegram_client = telegram_client
        self.loop = loop
        self.thread_disparo = None
        self.thread_apagar = None
        self.thread_carregamento = None
        self.thread_teste = None
        self._ultimo_em_apagamento = None
        self.thread_editar = None
        self._ultimo_em_edicao = None
        self._texto_em_edicao = None
        self.falhas_ultimo = []              # grupos que falharam no último disparo (para reenviar)
        self._params_ultimo_disparo = None   # mensagem/datas/imagens do último disparo
        self._modo_reenvio = False           # True enquanto roda um reenvio aos que falharam
        self._id_historico = None            # registro do último disparo no histórico
        self._fechar_sem_confirmar = False   # True ao sair da conta
        self._ano_inicial = None             # ano de filtro salvo, aplicado quando os anos carregarem
        self.todos_grupos = []
        self.grupos_filtrados = []  # grupos que passam nos filtros atuais
        self.imagens_anexadas = []  # lista de caminhos das imagens anexadas

        # Preferências salvas (preferencias.json, em %APPDATA%)
        self.prefs = preferencias.carregar()
        self.modelos = preferencias.carregar_modelos()  # modelos de mensagem (modelos.json, em %APPDATA%)
        # grupos marcados (independe de filtro e de aba); restaurados se a opção estiver ligada
        self.ids_selecionados = (set(self.prefs["grupos_selecionados"])
                                 if self.prefs["manter_grupos_selecionados"] else set())
        # Salva a seleção com um pequeno atraso, para não gravar o arquivo a cada clique
        self._timer_salvar = QTimer(self)
        self._timer_salvar.setSingleShot(True)
        self._timer_salvar.setInterval(400)
        self._timer_salvar.timeout.connect(self.salvar_preferencias)

        self.init_ui()
        identificar_janela(self)

        # Importar configurações
        from config import WINDOW_FULLSCREEN

        # Verificar se deve abrir em tela cheia
        if WINDOW_FULLSCREEN:
            print("Abrindo em modo tela cheia (maximizado)")

            # Mostrar maximizado
            self.showMaximized()

            # Pequeno delay para garantir foco
            QTimer.singleShot(100, self.raise_)
            QTimer.singleShot(150, self.activateWindow)
        else:
            print("Abrindo em modo janela normal")

            # Mostrar janela normal
            self.show()

            # Centralizar na tela
            screen = QApplication.primaryScreen().geometry()
            x = (screen.width() - self.width()) // 2
            y = (screen.height() - self.height()) // 2
            self.move(x, y)

            # Ativar janela
            self.raise_()
            self.activateWindow()

        print(f"Janela mostrada! Visível: {self.isVisible()}")

        # Carregar informações do usuário
        QTimer.singleShot(200, self.carregar_info_usuario)

        # Carregar grupos
        QTimer.singleShot(500, self.carregar_grupos_inicial)

        # Procurar versão nova no GitHub (em segundo plano; sem internet, não avisa nada)
        self._atualizacao.connect(self.ao_encontrar_atualizacao)
        atualizacao.verificar_em_segundo_plano(self._atualizacao.emit)

        print("=" * 60)
        print("MainWindow.__init__ FINALIZADO")
        print("=" * 60)

    def hideEvent(self, event):
        """Detectar quando janela é escondida"""
        print("=" * 60)
        print("hideEvent CHAMADO!")
        print("=" * 60)
        import traceback
        traceback.print_stack()
        super().hideEvent(event)

    def closeEvent(self, event):
        """Sobrescrever evento de fechar para adicionar confirmação"""
        if self._fechar_sem_confirmar:
            event.accept()
            return

        print("=" * 60)
        print("closeEvent CHAMADO NA MAINWINDOW!")
        print("=" * 60)

        import traceback
        traceback.print_stack()

        reply = QMessageBox.question(
            self,
            'Confirmar Saída',
            'Deseja realmente sair?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            print("Usuário confirmou saída")
            self.salvar_preferencias()  # garante que a seleção atual foi gravada
            event.accept()
        else:
            print("Saída cancelada - janela deve permanecer aberta")
            event.ignore()

    def fechar_sem_confirmar(self):
        """Fecha a janela depois do logout, que já foi confirmado"""
        self._fechar_sem_confirmar = True
        self.close()

    def init_ui(self):
        """Inicializa interface"""
        print("Inicializando interface da MainWindow...")

        self.resize(WINDOW_WIDTH + 400, WINDOW_HEIGHT + 100)
        self.setWindowTitle(f"Automação de Mensagens - Escola Estudita (versão {VERSAO})")

        # Widget de logs oculto (mantido para compatibilidade interna)
        self.text_logs = QTextEdit()
        self.text_logs.setVisible(False)

        # Layout principal
        layout_principal = QVBoxLayout()

        # ADICIONAR BARRA SUPERIOR (NOVO!)
        barra_superior = self.criar_barra_superior()
        layout_principal.addWidget(barra_superior)

        # Conteúdo direto sem tabs
        conteudo = self.criar_tab_grupos()
        layout_principal.addWidget(conteudo)

        self.setLayout(layout_principal)

        self.restaurar_filtros()  # filtros/ordenação salvos (se a opção "lembrar" estiver ligada)

        print("Interface da MainWindow criada com sucesso!")

    def criar_barra_superior(self):
        """Cria barra superior com informações do usuário e logout"""
        widget = QWidget()
        widget.setObjectName("barraSuperior")
        widget.setStyleSheet(f"""
            #barraSuperior {{
                background-color: {estilo.CARD};
                border: 1px solid {estilo.BORDA};
                border-radius: 12px;
            }}
        """)

        layout = QHBoxLayout(widget)
        layout.setContentsMargins(15, 5, 15, 5)

        # Informações do usuário (vazio por enquanto, pode adicionar depois)
        self.label_usuario = QLabel("👤 Usuário conectado")
        self.label_usuario.setStyleSheet("font-weight: bold;")
        self._info_usuario.connect(self.label_usuario.setText)
        layout.addWidget(self.label_usuario)

        layout.addSpacing(20)

        # Lembrar os grupos selecionados e os filtros ao fechar o app
        self.check_manter_grupos = QCheckBox("Lembrar seleção e filtros")
        self.check_manter_grupos.setToolTip(
            "Ao fechar e abrir o app, os grupos marcados, os filtros e a ordenação continuam como estavam"
        )
        self.check_manter_grupos.setChecked(self.prefs["manter_grupos_selecionados"])  # antes de conectar
        self.check_manter_grupos.toggled.connect(self.ao_alternar_manter_grupos)
        layout.addWidget(self.check_manter_grupos)

        layout.addStretch()

        # Só aparece quando há versão nova
        self.botao_atualizacao = QPushButton()
        self.botao_atualizacao.setProperty("tipo", "suave")
        self.botao_atualizacao.setVisible(False)
        self.botao_atualizacao.clicked.connect(self.mostrar_atualizacao)
        layout.addWidget(self.botao_atualizacao)

        self.botao_historico = QPushButton("📜 Histórico")
        self.botao_historico.setToolTip("Disparos já feitos, quem recebeu e exportação para Excel")
        self.botao_historico.clicked.connect(self.abrir_historico)
        layout.addWidget(self.botao_historico)

        self.botao_agendamentos = QPushButton("📅 Agendamentos")
        self.botao_agendamentos.setToolTip("Ver e cancelar mensagens agendadas no Telegram")
        self.botao_agendamentos.clicked.connect(self.abrir_agendamentos)
        layout.addWidget(self.botao_agendamentos)

        # Botão de logout
        self.botao_logout = QPushButton("🚪 Sair")
        self.botao_logout.setProperty("tipo", "perigo")
        self.botao_logout.clicked.connect(self.confirmar_logout)
        layout.addWidget(self.botao_logout)

        return widget

    # =============================================================================
    # ATUALIZAÇÃO DO APP
    # =============================================================================

    def ao_encontrar_atualizacao(self, dados):
        """Mostra o aviso na barra superior, sem interromper o que o usuário está fazendo"""
        self._dados_atualizacao = dados
        self.botao_atualizacao.setText(f"⬆ Versão {dados['versao']} disponível")
        self.botao_atualizacao.setVisible(True)

    def mostrar_atualizacao(self):
        """Mostra as novidades e, se o usuário quiser, abre o download no navegador"""
        dados = self._dados_atualizacao
        novidades = dados["novidades"]
        if len(novidades) > 1500:
            novidades = novidades[:1500].rstrip() + "..."

        caixa = QMessageBox(self)
        caixa.setWindowTitle("Atualização disponível")
        caixa.setTextFormat(Qt.TextFormat.PlainText)
        caixa.setText(f"A versão {dados['versao']} está disponível. Você está usando a {VERSAO}.")
        caixa.setInformativeText(
            (f"Novidades:\n{novidades}\n\n" if novidades else "")
            + "Como atualizar:\n"
              "1. Baixe o .zip e feche o app.\n"
              "2. Descompacte e substitua os arquivos da pasta do programa.\n"
              "3. Abra o app de novo.\n\n"
              "Seu login, seus modelos e o histórico continuam salvos."
        )
        botao_baixar = caixa.addButton("Baixar", QMessageBox.ButtonRole.AcceptRole)
        caixa.addButton("Agora não", QMessageBox.ButtonRole.RejectRole)
        caixa.exec()
        if caixa.clickedButton() is botao_baixar:
            QDesktopServices.openUrl(QUrl(dados["url"]))

    # =============================================================================
    # PREFERÊNCIA: LEMBRAR GRUPOS SELECIONADOS
    # =============================================================================

    def ao_alternar_manter_grupos(self, marcado):
        """Liga/desliga a opção. Ligada: grava seleção e filtros atuais. Desligada: apaga os gravados."""
        self.prefs["manter_grupos_selecionados"] = marcado
        self.salvar_preferencias()

    def agendar_salvar_preferencias(self):
        """Salva em breve (com pausa para juntar vários cliques), se a opção "lembrar" estiver ligada"""
        if self.check_manter_grupos.isChecked():
            self._timer_salvar.start()

    def coletar_filtros(self):
        """Estado atual dos filtros e da ordenação"""
        # Se os anos ainda não carregaram, mantém o ano salvo em vez de sobrescrevê-lo com "Todos"
        ano = self._ano_inicial if self._ano_inicial is not None else self.combo_ano.currentText()
        return {
            "tipo": self.combo_tipo.currentText(),
            "modalidade": self.combo_modalidade.currentText(),
            "ano": ano,
            "nome": self.input_filtro_nome.text(),
            "ordenacao": self.combo_ordenar.currentIndex(),
        }

    def restaurar_filtros(self):
        """Aplica nos campos os filtros salvos (sem disparar a filtragem; os grupos ainda não carregaram)"""
        filtros = self.prefs.get("filtros") or {}
        if not self.prefs["manter_grupos_selecionados"] or not filtros:
            return

        for combo, chave in ((self.combo_tipo, "tipo"), (self.combo_modalidade, "modalidade")):
            indice = combo.findText(str(filtros.get(chave, "")))
            if indice >= 0:
                combo.blockSignals(True)
                combo.setCurrentIndex(indice)
                combo.blockSignals(False)

        self.input_filtro_nome.blockSignals(True)
        self.input_filtro_nome.setText(str(filtros.get("nome", "")))
        self.input_filtro_nome.blockSignals(False)

        ordenacao = filtros.get("ordenacao")
        if isinstance(ordenacao, int) and 0 <= ordenacao < self.combo_ordenar.count():
            self.combo_ordenar.blockSignals(True)
            self.combo_ordenar.setCurrentIndex(ordenacao)
            self.combo_ordenar.blockSignals(False)

        # Os anos só existem depois que os grupos carregam: o ano fica pendente até lá
        ano = filtros.get("ano")
        self._ano_inicial = ano if isinstance(ano, str) and ano != "Todos" else None

    def salvar_preferencias(self):
        """Grava as preferências em preferencias.json (%APPDATA%)"""
        self._timer_salvar.stop()
        manter = self.check_manter_grupos.isChecked()
        self.prefs["manter_grupos_selecionados"] = manter
        self.prefs["grupos_selecionados"] = list(self.ids_selecionados) if manter else []
        self.prefs["filtros"] = self.coletar_filtros() if manter else {}
        self.prefs["rascunho_mensagem"] = self.text_mensagem.toPlainText()  # sempre lembrado
        try:
            preferencias.salvar(self.prefs)
        except OSError as e:
            print(f"⚠️ Erro ao salvar preferências: {e}")

    # =============================================================================
    # MÉTODOS DE LOGOUT
    # =============================================================================

    def confirmar_logout(self):
        """Confirma se usuário quer fazer logout"""
        if any(t is not None and t.isRunning()
               for t in (self.thread_disparo, self.thread_apagar, self.thread_editar, self.thread_teste,
                         self.thread_carregamento)):
            QMessageBox.warning(self, "Atenção", "Espere a operação em andamento terminar antes de sair.")
            return

        resposta = QMessageBox.question(
            self,
            "Confirmar Logout",
            "Deseja realmente sair?\n\nVocê precisará fazer login novamente.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if resposta == QMessageBox.StandardButton.Yes:
            self.fazer_logout()

    def fazer_logout(self):
        """Encerra a sessão no Telegram, apaga os dados de acesso e volta para a tela de login"""
        from config import SESSION_FILE, SESSION_FILE_ANTIGA, LOGIN_FILE

        self.salvar_preferencias()

        encerrada = False
        try:
            encerrada = asyncio.run_coroutine_threadsafe(
                self.telegram_client.encerrar_sessao(), self.loop).result(timeout=15)
        except Exception as e:
            print(f"⚠️ Erro ao encerrar sessão: {e!r}")

        nao_removidos = []
        for caminho in (SESSION_FILE + ".session", SESSION_FILE + ".session-journal",
                        SESSION_FILE_ANTIGA + ".session", LOGIN_FILE):
            try:
                os.remove(caminho)
            except FileNotFoundError:
                pass
            except OSError as e:
                print(f"⚠️ Erro ao remover {caminho}: {e}")
                nao_removidos.append(caminho)

        avisos = []
        if not encerrada:
            avisos.append("O Telegram não confirmou o encerramento da sessão. Para garantir, abra o "
                          "Telegram em Configurações > Dispositivos e encerre a sessão deste app.")
        if nao_removidos:
            avisos.append("Não foi possível apagar:\n" + "\n".join(nao_removidos))
        if avisos:
            QMessageBox.warning(self, "Sair", "\n\n".join(avisos))

        self.logout_concluido.emit()

    # =============================================================================
    # INFO DO USUÁRIO
    # =============================================================================

    def carregar_info_usuario(self):
        """Carrega informações do usuário logado"""
        if not self.telegram_client or not self.telegram_client.client:
            return

        # Agendar para buscar informações do usuário
        QTimer.singleShot(2000, self._buscar_info_usuario)

    def _buscar_info_usuario(self):
        """Busca informações do usuário no Telegram"""
        asyncio.run_coroutine_threadsafe(
            self._buscar_info_usuario_async(),
            self.loop
        )

    async def _buscar_info_usuario_async(self):
        """Busca informações do usuário (async)"""
        try:
            if self.telegram_client and self.telegram_client.client:
                me = await self.telegram_client.client.get_me()

                if me:
                    nome = f"{me.first_name or ''} {me.last_name or ''}".strip()
                    telefone = f"+{me.phone}" if me.phone else ""
                    username = f"@{me.username}" if me.username else ""

                    # Priorizar telefone
                    if telefone:
                        texto = f"👤 {nome} • 📱 {telefone}"
                    elif username:
                        texto = f"👤 {nome} • {username}"
                    else:
                        texto = f"👤 {nome}"

                    self._info_usuario.emit(texto)  # a tela só pode ser alterada na thread principal
        except Exception as e:
            print(f"⚠️ Erro ao buscar info do usuário: {e}")
            import traceback
            traceback.print_exc()

    def criar_tab_grupos(self):
        """Cria tab de disparo em grupos"""
        widget = QWidget()
        layout = QHBoxLayout(widget)

        # Coluna Esquerda: Filtros e Lista de Grupos
        coluna_esquerda = self.criar_coluna_grupos()
        layout.addLayout(coluna_esquerda, 2)

        # Coluna Direita: Mensagem e Controles (rolável, pois a caixa de texto cresce)
        coluna_direita = self.criar_coluna_mensagem()
        container_direita = QWidget()
        container_direita.setObjectName("colunaMensagem")
        container_direita.setLayout(coluna_direita)

        scroll_direita = QScrollArea()
        scroll_direita.setWidgetResizable(True)
        scroll_direita.setFrameShape(QFrame.Shape.NoFrame)
        scroll_direita.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_direita.viewport().setObjectName("viewportMensagem")
        scroll_direita.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
            "#viewportMensagem { background: transparent; }"
            "#colunaMensagem { background: transparent; }"
        )
        scroll_direita.setWidget(container_direita)
        layout.addWidget(scroll_direita, 3)

        return widget

    def criar_coluna_grupos(self):
        """Cria coluna com filtros e lista de grupos"""
        layout = QVBoxLayout()

        # Título
        titulo = QLabel("Selecione os Grupos")
        titulo.setStyleSheet(estilo.STYLE_TITULO)
        layout.addWidget(titulo)

        layout.addSpacing(10)

        # === FILTROS ===
        grupo_filtros = QGroupBox("Filtros")
        layout_filtros = QVBoxLayout(grupo_filtros)

        # Linha única: Tipo / Modalidade / Ano
        LARGURA_ROTULO = 60  # mesma largura do rótulo "Buscar:" para alinhar os campos
        layout_linha = QHBoxLayout()
        layout_linha.setSpacing(6)

        self.combo_tipo = QComboBox()
        self.combo_tipo.addItems(["Todos", "Administrativo", "Estratégia", "Pedagógico", "Redação e Português"])
        self.combo_tipo.currentTextChanged.connect(self.aplicar_filtros)

        self.combo_modalidade = QComboBox()
        self.combo_modalidade.addItems(["Todos", "AE", "AR", "AE + AR"])
        self.combo_modalidade.currentTextChanged.connect(self.aplicar_filtros)

        self.combo_ano = QComboBox()
        self.combo_ano.addItem("Todos")
        self.combo_ano.currentTextChanged.connect(self.aplicar_filtros)

        # Tipo tem os textos mais longos, então recebe mais espaço
        for rotulo, combo, peso in (("Tipo:", self.combo_tipo, 3),
                                    ("Modalidade:", self.combo_modalidade, 2),
                                    ("Ano:", self.combo_ano, 2)):
            label = QLabel(rotulo)
            if combo is self.combo_tipo:
                label.setFixedWidth(LARGURA_ROTULO)  # alinha com o "Buscar:"
            layout_linha.addWidget(label)
            layout_linha.addWidget(combo, peso)
            if combo is not self.combo_ano:
                layout_linha.addSpacing(8)

        layout_filtros.addLayout(layout_linha)

        # Filtro 3: Nome
        layout_nome = QHBoxLayout()
        label_nome = QLabel("Buscar:")
        label_nome.setFixedWidth(LARGURA_ROTULO)
        self.input_filtro_nome = QLineEdit()
        self.input_filtro_nome.setPlaceholderText("Digite para filtrar pelo nome...")
        self.input_filtro_nome.textChanged.connect(self.aplicar_filtros)
        layout_nome.addWidget(label_nome)
        layout_nome.addWidget(self.input_filtro_nome)
        layout_filtros.addLayout(layout_nome)

        layout.addWidget(grupo_filtros)

        layout.addSpacing(10)

        # Botões Selecionar/Desmarcar Todos
        layout_botoes_selecao = QHBoxLayout()

        self.botao_recarregar = QPushButton("🔄 Recarregar")
        self.botao_recarregar.clicked.connect(self.carregar_grupos_inicial)
        layout_botoes_selecao.addWidget(self.botao_recarregar)

        self.botao_selecionar_todos = QPushButton("✓ Selecionar exibidos")
        self.botao_selecionar_todos.setToolTip("Marca os grupos da aba e do filtro atuais")
        self.botao_selecionar_todos.clicked.connect(self.selecionar_todos)
        layout_botoes_selecao.addWidget(self.botao_selecionar_todos)

        self.botao_desmarcar_todos = QPushButton("✗ Desmarcar exibidos")
        self.botao_desmarcar_todos.setToolTip("Desmarca os grupos da aba e do filtro atuais")
        self.botao_desmarcar_todos.clicked.connect(self.desmarcar_todos)
        layout_botoes_selecao.addWidget(self.botao_desmarcar_todos)

        for botao in (self.botao_recarregar, self.botao_selecionar_todos, self.botao_desmarcar_todos):
            botao.setStyleSheet("QPushButton { padding: 10px 8px; }")  # o texto leva a quantidade

        layout.addLayout(layout_botoes_selecao)

        layout.addSpacing(5)

        # Linha: contagem de grupos (esquerda) + ordenação (direita)
        layout_contagem = QHBoxLayout()

        self.label_contagem = QLabel("Carregando grupos...")
        self.label_contagem.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-style: italic;")
        layout_contagem.addWidget(self.label_contagem, 1)

        layout_contagem.addWidget(QLabel("Ordenar:"))
        self.combo_ordenar = QComboBox()
        self.combo_ordenar.addItems(["Mensagem mais recente", "Mensagem mais antiga", "Aluno (A-Z)", "Aluno (Z-A)"])
        self.combo_ordenar.setToolTip("Mensagem = data da última mensagem do grupo no Telegram")
        self.combo_ordenar.currentIndexChanged.connect(self.ao_mudar_ordenacao)
        layout_contagem.addWidget(self.combo_ordenar)

        layout.addLayout(layout_contagem)

        # Abas: Todos / Marcados / Não marcados (a mesma lista é refeita a cada aba)
        self.abas_grupos = QTabBar()
        self.abas_grupos.setExpanding(True)
        self.abas_grupos.setDrawBase(False)
        self.abas_grupos.setCursor(Qt.CursorShape.PointingHandCursor)
        for titulo_aba in ("Todos", "Marcados", "Não marcados"):
            self.abas_grupos.addTab(titulo_aba)
        self.abas_grupos.currentChanged.connect(lambda _: self.atualizar_lista_grupos())
        layout.addWidget(self.abas_grupos)

        # Lista de Grupos (com checkboxes)
        self.lista_grupos = QListWidget()
        self.lista_grupos.setStyleSheet(estilo_lista())
        layout.addWidget(self.lista_grupos)

        return layout

    # (letra, dica do botão, marcador do Telegram, CSS do botão, atalho)
    FORMATOS_TEXTO = [
        ("B", "Negrito (Ctrl+B)", "**",
         "font-weight: bold;", "Ctrl+B"),
        ("I", "Itálico (Ctrl+I)", "__",
         "font-style: italic; font-weight: normal;", "Ctrl+I"),
        ("S", "Tachado (Ctrl+Shift+X)", "~~",
         "text-decoration: line-through; font-weight: normal;", "Ctrl+Shift+X"),
        ("M", "Monoespaçado (Ctrl+Shift+M)", "```",
         "font-family: 'Consolas', 'Courier New', monospace; font-weight: normal;", "Ctrl+Shift+M"),
    ]

    def aplicar_formatacao(self, marcador):
        """
        Coloca o marcador ao redor do texto selecionado. Sem seleção, insere o par de
        marcadores e deixa o cursor entre eles. Espaços nas pontas da seleção ficam
        fora dos marcadores (o Telegram não formata "** texto **").
        """
        caixa = self.text_mensagem
        cursor = caixa.textCursor()
        cursor.beginEditBlock()  # um único "desfazer" (Ctrl+Z)

        selecionado = cursor.selectedText().replace('\u2029', '\n') if cursor.hasSelection() else ""
        conteudo = selecionado.strip()

        if conteudo:
            antes = selecionado[:len(selecionado) - len(selecionado.lstrip())]
            depois = selecionado[len(selecionado.rstrip()):]
            cursor.insertText(f"{antes}{marcador}{conteudo}{marcador}{depois}")
            # Mantém o texto (sem os marcadores) selecionado, para combinar formatos
            fim = cursor.position() - len(depois) - len(marcador)
            cursor.setPosition(fim - len(conteudo))
            cursor.setPosition(fim, QTextCursor.MoveMode.KeepAnchor)
        else:
            cursor.insertText(marcador * 2)
            cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.MoveAnchor, len(marcador))

        cursor.endEditBlock()
        caixa.setTextCursor(cursor)
        caixa.setFocus()

    def criar_coluna_mensagem(self):
        """Cria coluna com mensagem e controles"""
        layout = QVBoxLayout()

        # Título + dica + botões de formatação
        layout_titulo = QHBoxLayout()
        layout_titulo.setSpacing(10)

        titulo = QLabel("Mensagem")
        titulo.setStyleSheet(estilo.STYLE_TITULO)
        layout_titulo.addWidget(titulo)

        # Dica sobre personalização: caixa do tamanho do texto (sem esticar)
        dica = QLabel("💡 Use {nome} ou {aluno} para personalizar com o nome do aluno")
        dica.setStyleSheet(f"""
            background-color: {estilo.AMARELO_SUAVE};
            color: {estilo.AMARELO_FORTE};
            padding: 0px 12px;
            border-radius: 8px;
            border: 1px solid {estilo.STATUS_EM_PROGRESSO};
            font-size: 13px;
        """)
        dica.setFixedHeight(34)
        dica.setMinimumWidth(40)  # em janelas estreitas o texto é cortado em vez de forçar rolagem
        layout_titulo.addWidget(dica, 0, Qt.AlignmentFlag.AlignVCenter)

        # Botões de formatação (inserem os marcadores do Telegram na mensagem)
        layout_formatacao = QHBoxLayout()
        layout_formatacao.setSpacing(4)
        for letra, dica_botao, marcador, css_extra, _atalho in self.FORMATOS_TEXTO:
            botao = QPushButton(letra)
            botao.setToolTip(dica_botao)
            botao.setFixedSize(34, 34)
            botao.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # mantém o foco (e a seleção) na caixa de texto
            # O seletor "QPushButton" é essencial: sem ele o max-width/fonte vazam para o
            # tooltip do botão e cortam o texto ("Neg...")
            botao.setStyleSheet(
                "QPushButton { padding: 0px; font-size: 15px; "
                "min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; "
                f"{css_extra} }}"
            )
            botao.clicked.connect(lambda _, m=marcador: self.aplicar_formatacao(m))
            layout_formatacao.addWidget(botao)
        layout_titulo.addLayout(layout_formatacao)
        layout_titulo.setAlignment(layout_formatacao, Qt.AlignmentFlag.AlignVCenter)

        layout_titulo.addStretch(1)
        layout.addLayout(layout_titulo)

        layout.addSpacing(6)

        # Modelos de mensagem: escolher um salvo, salvar o texto atual ou excluir
        layout_modelos = QHBoxLayout()
        layout_modelos.setSpacing(6)

        layout_modelos.addWidget(QLabel("Modelos:"))

        self.combo_modelos = QComboBox()
        self.combo_modelos.setToolTip("Escolha um modelo para colocar o texto na caixa de mensagem")
        self.combo_modelos.activated.connect(self.ao_escolher_modelo)  # só quando o usuário escolhe
        layout_modelos.addWidget(self.combo_modelos, 1)

        estilo_botao_modelo = "QPushButton { padding: 6px 12px; }"

        self.botao_salvar_modelo = QPushButton("💾 Salvar como modelo")
        self.botao_salvar_modelo.setToolTip("Guarda o texto atual da mensagem como um modelo")
        self.botao_salvar_modelo.setStyleSheet(estilo_botao_modelo)
        self.botao_salvar_modelo.clicked.connect(self.salvar_modelo)
        layout_modelos.addWidget(self.botao_salvar_modelo)

        self.botao_excluir_modelo = QPushButton("🗑 Excluir modelo")
        self.botao_excluir_modelo.setToolTip("Exclui o modelo escolhido na lista")
        self.botao_excluir_modelo.setStyleSheet(estilo_botao_modelo)
        self.botao_excluir_modelo.clicked.connect(self.excluir_modelo)
        layout_modelos.addWidget(self.botao_excluir_modelo)

        layout.addLayout(layout_modelos)
        self.recarregar_combo_modelos()

        layout.addSpacing(6)

        # Campo de mensagem
        self.text_mensagem = QTextEdit()
        self.text_mensagem.setPlaceholderText(
            "Digite sua mensagem aqui...\n\n"
            "Exemplo:\n"
            "Olá {nome}! Lembrete importante sobre sua atividade..."
        )
        # Cresce junto com o texto, sem barra de rolagem interna
        self.text_mensagem.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.text_mensagem.setMinimumHeight(self.ALTURA_MIN_MENSAGEM)
        self.text_mensagem.document().documentLayout().documentSizeChanged.connect(
            self.ajustar_altura_mensagem
        )
        layout.addWidget(self.text_mensagem)

        self.label_caracteres = QLabel("")
        self.label_caracteres.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.label_caracteres)
        self.text_mensagem.textChanged.connect(self.atualizar_contador)
        self.atualizar_contador()

        # Rascunho: o texto da sessão anterior volta na caixa e o que for digitado é salvo
        # (restaurar antes de conectar o sinal, para não regravar à toa)
        self.text_mensagem.setPlainText(self.prefs.get("rascunho_mensagem", ""))
        self.text_mensagem.textChanged.connect(lambda: self._timer_salvar.start())

        # Atalhos iguais aos do Telegram, valem enquanto a caixa de texto está em foco
        for _letra, _dica, marcador, _css, atalho in self.FORMATOS_TEXTO:
            atalho_qt = QShortcut(QKeySequence(atalho), self.text_mensagem)
            atalho_qt.setContext(Qt.ShortcutContext.WidgetShortcut)
            atalho_qt.activated.connect(lambda m=marcador: self.aplicar_formatacao(m))

        layout.addSpacing(10)

        # === ANEXAR IMAGENS ===
        layout_anexo = QHBoxLayout()

        self.botao_anexar_imagem = QPushButton("📎 Anexar Imagem(ns)")
        self.botao_anexar_imagem.clicked.connect(self.anexar_imagens)
        layout_anexo.addWidget(self.botao_anexar_imagem)

        self.botao_limpar_imagens = QPushButton("🗑 Remover todas")
        self.botao_limpar_imagens.clicked.connect(self.limpar_imagens)
        self.botao_limpar_imagens.setEnabled(False)
        layout_anexo.addWidget(self.botao_limpar_imagens)

        layout.addLayout(layout_anexo)

        self.label_imagens_anexadas = QLabel("Nenhuma imagem anexada")
        self.label_imagens_anexadas.setWordWrap(True)
        self.label_imagens_anexadas.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-size: 12px; font-style: italic;")
        layout.addWidget(self.label_imagens_anexadas)

        # Miniaturas, numa faixa que rola para o lado quando há muitas
        self.faixa_miniaturas = QScrollArea()
        self.faixa_miniaturas.setWidgetResizable(True)
        self.faixa_miniaturas.setFrameShape(QFrame.Shape.NoFrame)
        self.faixa_miniaturas.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.faixa_miniaturas.setFixedHeight(self.LADO_MINIATURA + 18)
        self.faixa_miniaturas.setVisible(False)
        layout.addWidget(self.faixa_miniaturas)

        layout.addSpacing(10)

        layout.addSpacing(10)

        # === LINHA DE DUAS COLUNAS: Preview | Agendamento + Botões ===
        linha_inferior = QHBoxLayout()
        linha_inferior.setSpacing(12)

        # ---------- COLUNA 1: Preview ----------
        grupo_preview = QGroupBox("Como a mensagem vai chegar")
        layout_preview = QVBoxLayout(grupo_preview)
        layout_preview.setContentsMargins(10, 20, 10, 10)

        self.label_preview_grupo = QLabel("")
        self.label_preview_grupo.setWordWrap(True)
        self.label_preview_grupo.setTextFormat(Qt.TextFormat.PlainText)
        self.label_preview_grupo.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-size: 12px;")
        layout_preview.addWidget(self.label_preview_grupo)

        self.label_preview = QLabel("")
        self.label_preview.setWordWrap(True)
        self.label_preview.setTextFormat(Qt.TextFormat.RichText)  # mostra negrito/itálico/etc. de verdade
        self.label_preview.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.label_preview.setStyleSheet(f"""
            background-color: {estilo.AMARELO_SUAVE};
            padding: 10px 12px;
            border-radius: 12px;
            border-bottom-right-radius: 2px;
            color: {estilo.TEXTO};
        """)  # balão de mensagem enviada
        layout_preview.addWidget(self.label_preview)
        layout_preview.addStretch(1)

        # Atualiza sozinho, com uma pequena espera para juntar várias teclas ou cliques
        self._timer_preview = QTimer(self)
        self._timer_preview.setSingleShot(True)
        self._timer_preview.setInterval(150)
        self._timer_preview.timeout.connect(self.atualizar_preview)
        self.atualizar_preview()

        self.botao_enviar_teste = QPushButton("🧪 Enviar teste para mim")
        self.botao_enviar_teste.setToolTip(
            "Envia a mensagem (com imagens e formatação) para as suas Mensagens Salvas no Telegram, "
            "como ela chegaria no grupo"
        )
        self.botao_enviar_teste.clicked.connect(self.enviar_teste)
        layout_preview.addWidget(self.botao_enviar_teste)

        linha_inferior.addWidget(grupo_preview, 1)

        # ---------- COLUNA 2: Agendamento + Iniciar / Pausar / Cancelar ----------
        coluna_direita = QVBoxLayout()
        coluna_direita.setSpacing(10)

        grupo_agendamento = QGroupBox("⏰ Agendamento")
        layout_agendamento = QVBoxLayout(grupo_agendamento)

        # Radio buttons: imediato x agendado
        self.radio_imediato = QRadioButton("Disparar imediatamente")
        self.radio_agendado = QRadioButton("Agendar para uma data/hora")
        self.radio_imediato.setChecked(True)

        btn_group = QButtonGroup(grupo_agendamento)
        btn_group.addButton(self.radio_imediato)
        btn_group.addButton(self.radio_agendado)

        layout_agendamento.addWidget(self.radio_imediato)
        layout_agendamento.addWidget(self.radio_agendado)

        # Opções do agendamento (ocultas até escolher "Agendar")
        self.widget_datetime = QWidget()
        self.widget_datetime.setProperty("transparente", True)
        layout_opcoes = QVBoxLayout(self.widget_datetime)
        layout_opcoes.setContentsMargins(0, 4, 0, 0)
        layout_opcoes.setSpacing(8)

        # Data/hora do primeiro (ou único) envio
        layout_dt = QHBoxLayout()
        label_dt = QLabel("Data/Hora:")
        label_dt.setFixedWidth(70)
        self.datetime_edit = QDateTimeEdit()
        self.datetime_edit.setDisplayFormat("dd/MM/yyyy  HH:mm")
        self.datetime_edit.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self.datetime_edit.setCalendarPopup(True)
        self.datetime_edit.setMinimumDateTime(QDateTime.currentDateTime())
        layout_dt.addWidget(label_dt)
        layout_dt.addWidget(self.datetime_edit)
        layout_opcoes.addLayout(layout_dt)

        # Repetição: a cada X dias até a data Y
        layout_rep = QHBoxLayout()
        self.check_repetir = QCheckBox("Repetir a cada")
        self.spin_dias = QSpinBox()
        self.spin_dias.setRange(1, 365)
        self.spin_dias.setValue(7)
        self.spin_dias.setSuffix(" dia(s)")
        self.spin_dias.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.spin_dias.setFixedWidth(100)
        self.spin_dias.setEnabled(False)
        layout_rep.addWidget(self.check_repetir)
        layout_rep.addWidget(self.spin_dias)
        layout_rep.addStretch()
        layout_opcoes.addLayout(layout_rep)

        self.widget_repeticao_ate = QWidget()
        self.widget_repeticao_ate.setProperty("transparente", True)
        layout_ate = QVBoxLayout(self.widget_repeticao_ate)
        layout_ate.setContentsMargins(0, 0, 0, 0)
        layout_ate.setSpacing(6)

        layout_data_final = QHBoxLayout()
        label_ate = QLabel("Até:")
        label_ate.setFixedWidth(70)
        self.date_ate = QDateEdit()
        self.date_ate.setDisplayFormat("dd/MM/yyyy")
        self.date_ate.setCalendarPopup(True)
        self.date_ate.setMinimumDate(QDate.currentDate())
        self.date_ate.setDate(self.datetime_edit.date().addDays(28))
        layout_data_final.addWidget(label_ate)
        layout_data_final.addWidget(self.date_ate)
        layout_ate.addLayout(layout_data_final)

        self.label_repeticao = QLabel("")
        self.label_repeticao.setWordWrap(True)
        layout_ate.addWidget(self.label_repeticao)

        layout_opcoes.addWidget(self.widget_repeticao_ate)
        layout_agendamento.addWidget(self.widget_datetime)

        self.widget_repeticao_ate.setVisible(False)
        self.check_repetir.toggled.connect(self.spin_dias.setEnabled)
        self.check_repetir.toggled.connect(self.widget_repeticao_ate.setVisible)
        self.check_repetir.toggled.connect(self.atualizar_resumo_repeticao)
        self.spin_dias.valueChanged.connect(self.atualizar_resumo_repeticao)
        self.date_ate.dateChanged.connect(self.atualizar_resumo_repeticao)
        self.datetime_edit.dateTimeChanged.connect(self.atualizar_resumo_repeticao)

        # Nota informativa
        label_nota = QLabel("💡 O Telegram enviará no horário mesmo com o app fechado.")
        label_nota.setWordWrap(True)
        label_nota.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-size: 12px; font-style: italic;")
        layout_agendamento.addWidget(label_nota)

        # Mostrar/ocultar widget de data conforme seleção
        self.widget_datetime.setVisible(False)
        self.radio_agendado.toggled.connect(self.widget_datetime.setVisible)
        self.radio_agendado.toggled.connect(lambda _: self.atualizar_texto_iniciar())

        coluna_direita.addWidget(grupo_agendamento)

        # Botões de controle, um embaixo do outro
        self.botao_iniciar = QPushButton("▶ Enviar mensagem")
        self.botao_iniciar.clicked.connect(self.iniciar_disparo)
        self.botao_iniciar.setProperty("tipo", "primario")
        self.botao_iniciar.setStyleSheet("font-size: 16px; padding: 12px;")
        coluna_direita.addWidget(self.botao_iniciar)

        self.botao_pausar = QPushButton("⏸ Pausar")
        self.botao_pausar.clicked.connect(self.pausar_disparo)
        self.botao_pausar.setVisible(False)  # só aparece durante o disparo
        coluna_direita.addWidget(self.botao_pausar)

        self.botao_cancelar = QPushButton("⏹ Cancelar")
        self.botao_cancelar.clicked.connect(self.cancelar_disparo)
        self.botao_cancelar.setVisible(False)  # só aparece durante o disparo
        self.botao_cancelar.setProperty("tipo", "destrutivo")  # vermelho (styles.py)
        coluna_direita.addWidget(self.botao_cancelar)

        # Reenviar só para os grupos que falharam no último disparo (aparece só quando há falhas)
        self.botao_reenviar_falhas = QPushButton("🔁 Reenviar para os que faltaram")
        self.botao_reenviar_falhas.setProperty("tipo", "suave")
        self.botao_reenviar_falhas.clicked.connect(self.reenviar_falhas)
        self.botao_reenviar_falhas.setVisible(False)
        coluna_direita.addWidget(self.botao_reenviar_falhas)

        self.atualizar_botoes_disparo()

        coluna_direita.addStretch(1)  # sobra de altura fica embaixo, não nos botões

        linha_inferior.addLayout(coluna_direita, 1)
        layout.addLayout(linha_inferior)

        layout.addSpacing(10)

        # Resumo da seleção
        self.label_resumo = QLabel("Nenhum grupo selecionado")
        self.label_resumo.setStyleSheet(f"font-weight: bold; color: {estilo.TEXTO_2};")
        layout.addWidget(self.label_resumo)

        layout.addSpacing(6)

        # Progresso
        self.label_progresso = QLabel("Aguardando...")
        layout.addWidget(self.label_progresso)

        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)  # o texto "Enviando: x/y" fica no label acima
        layout.addWidget(self.progress_bar)

        return layout

    # =============================================================================
    # MODELOS DE MENSAGEM
    # =============================================================================

    def recarregar_combo_modelos(self, selecionar=None):
        """Refaz a lista de modelos; opcionalmente deixa um deles selecionado (pelo nome)"""
        self.combo_modelos.blockSignals(True)
        self.combo_modelos.clear()
        self.combo_modelos.addItem("— Escolha um modelo —")
        self.combo_modelos.addItems([m["nome"] for m in self.modelos])
        if selecionar:
            indice = self.combo_modelos.findText(selecionar)
            self.combo_modelos.setCurrentIndex(indice if indice >= 0 else 0)
        self.combo_modelos.blockSignals(False)

    def ao_escolher_modelo(self, indice):
        """Coloca o texto do modelo escolhido na caixa de mensagem"""
        if indice <= 0:
            return

        modelo = self.modelos[indice - 1]
        atual = self.text_mensagem.toPlainText().strip()

        # Não apagar em silêncio um texto que ainda não foi guardado
        if atual and atual != modelo["texto"].strip():
            resposta = QMessageBox.question(
                self,
                "Usar modelo",
                f"Substituir o texto atual da mensagem pelo modelo \"{modelo['nome']}\"?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if resposta != QMessageBox.StandardButton.Yes:
                self.combo_modelos.setCurrentIndex(0)
                return

        self.text_mensagem.setPlainText(modelo["texto"])
        self.adicionar_log(f"📄 Modelo \"{modelo['nome']}\" carregado")

    def salvar_modelo(self):
        """Guarda o texto atual da mensagem como modelo (só o texto; imagens não entram)"""
        texto = self.text_mensagem.toPlainText().strip()
        if not texto:
            QMessageBox.warning(self, "Atenção", "Digite o texto da mensagem antes de salvar como modelo.")
            return

        nome_sugerido = self.combo_modelos.currentText() if self.combo_modelos.currentIndex() > 0 else ""
        nome, ok = QInputDialog.getText(self, "Salvar modelo", "Nome do modelo:", text=nome_sugerido)
        nome = nome.strip()
        if not ok or not nome:
            return

        existente = next((m for m in self.modelos if m["nome"].casefold() == nome.casefold()), None)
        if existente:
            resposta = QMessageBox.question(
                self,
                "Substituir modelo",
                f"Já existe um modelo chamado \"{existente['nome']}\". Substituir o texto dele?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return
            existente["texto"] = texto
            nome = existente["nome"]
        else:
            self.modelos.append({"nome": nome, "texto": texto})
            self.modelos.sort(key=lambda m: chave_ordenacao_texto(m["nome"]))

        try:
            preferencias.salvar_modelos(self.modelos)
        except OSError as e:
            QMessageBox.warning(self, "Erro", f"Não foi possível salvar o modelo:\n{e}")
            return

        self.recarregar_combo_modelos(selecionar=nome)
        self.adicionar_log(f"💾 Modelo \"{nome}\" salvo")

    def excluir_modelo(self):
        """Exclui o modelo escolhido na lista"""
        indice = self.combo_modelos.currentIndex()
        if indice <= 0:
            QMessageBox.warning(self, "Atenção", "Escolha na lista o modelo que deseja excluir.")
            return

        modelo = self.modelos[indice - 1]
        resposta = QMessageBox.question(
            self,
            "Excluir modelo",
            f"Excluir o modelo \"{modelo['nome']}\"?\n\nEssa ação não pode ser desfeita.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        self.modelos.remove(modelo)
        try:
            preferencias.salvar_modelos(self.modelos)
        except OSError as e:
            QMessageBox.warning(self, "Erro", f"Não foi possível salvar a lista de modelos:\n{e}")

        self.recarregar_combo_modelos()
        self.adicionar_log(f"🗑 Modelo \"{modelo['nome']}\" excluído")

    ALTURA_MIN_MENSAGEM = 130

    # Limites do Telegram para contas comuns (o Premium aceita legendas maiores)
    LIMITE_TEXTO = 4096
    LIMITE_LEGENDA = 1024

    def contar_caracteres(self):
        """
        Tamanho da mensagem como o Telegram conta: sem os marcadores de formatação e com o
        maior nome de aluno entre os grupos selecionados.

        Returns:
            tuple: (caracteres, limite)
        """
        from telethon.extensions import markdown

        nomes = [g.get('nome_aluno', '') for g in self.obter_grupos_selecionados()]
        texto = GroupManager.personalizar_mensagem_grupo(
            self.text_mensagem.toPlainText().strip(), max(nomes, key=len, default="Nome"))
        texto, _ = markdown.parse(texto)
        # O Telegram conta em unidades UTF-16 (a maioria dos emojis vale 2)
        return (len(texto.encode("utf-16-le")) // 2,
                self.LIMITE_LEGENDA if self.imagens_anexadas else self.LIMITE_TEXTO)

    def atualizar_contador(self):
        """Mostra os caracteres usados e avisa quando passa do limite"""
        if hasattr(self, "_timer_preview"):  # não existe ainda durante a montagem da tela
            self._timer_preview.start()  # o preview depende das mesmas coisas que o contador
        n, limite = self.contar_caracteres()
        texto = f"{n} / {limite} caracteres" + (" (legenda de imagem)" if self.imagens_anexadas else "")
        cor = estilo.TEXTO_APAGADO
        if n > limite:
            cor = estilo.VERMELHO_TEXTO
            texto = f"⚠️ {texto}: {n - limite} a mais"
        elif n > limite * 0.9:
            cor = estilo.ATENCAO_TEXTO
        self.label_caracteres.setStyleSheet(f"color: {cor}; font-size: 12px;")
        self.label_caracteres.setText(texto)

    def ajustar_altura_mensagem(self, tamanho):
        """Aumenta a caixa de mensagem conforme o texto, para mostrar tudo"""
        altura = int(tamanho.height()) + 2 * self.text_mensagem.frameWidth() + 6
        self.text_mensagem.setMinimumHeight(max(self.ALTURA_MIN_MENSAGEM, altura))

    def criar_tab_logs(self):
        pass  # Não usado

    def carregar_grupos_inicial(self):
        """Carrega grupos do Telegram"""
        print("=" * 60)
        print("carregar_grupos_inicial() CHAMADO!")
        print("=" * 60)

        print(f"Cliente: {self.telegram_client}")

        self.label_contagem.setText("⏳ Carregando grupos...")
        self.botao_recarregar.setEnabled(False)
        if not self.check_manter_grupos.isChecked():
            self.ids_selecionados.clear()  # com "lembrar" ligado, a seleção sobrevive ao recarregar
        self.lista_grupos.clear()

        self.adicionar_log("Carregando grupos do Telegram...")

        print("Criando CarregarGruposThread...")
        # Usar thread normal
        self.thread_carregamento = CarregarGruposThread(self.telegram_client)
        self.thread_carregamento.concluido.connect(self.ao_carregar_grupos)
        self.thread_carregamento.erro.connect(self.ao_erro_carregar_grupos)

        print("Iniciando thread...")
        self.thread_carregamento.start()
        print("Thread iniciada!")
        print("=" * 60)

    def ao_carregar_grupos(self, grupos):
        """Callback quando grupos são carregados"""
        self.todos_grupos = grupos
        self.botao_recarregar.setEnabled(True)

        # Descarta ids salvos de grupos que não existem mais (saiu do grupo, foi renomeado/excluído)
        self.ids_selecionados &= {g['id'] for g in grupos}

        self.adicionar_log(f"✅ {len(grupos)} grupos carregados com sucesso")

        # Preencher filtro de ano com os anos presentes nos nomes (mantém o escolhido)
        ano_atual = self.combo_ano.currentText()
        if self._ano_inicial is not None:  # ano salvo da sessão anterior, ainda não aplicado
            ano_atual = self._ano_inicial
            self._ano_inicial = None
        self.combo_ano.blockSignals(True)
        self.combo_ano.clear()
        self.combo_ano.addItem("Todos")
        self.combo_ano.addItems(GroupManager.extrair_anos(grupos))
        indice = self.combo_ano.findText(ano_atual)
        self.combo_ano.setCurrentIndex(indice if indice >= 0 else 0)
        self.combo_ano.blockSignals(False)

        # Aplicar filtros (mostra todos inicialmente)
        self.aplicar_filtros()

    def ao_erro_carregar_grupos(self, erro):
        """Callback quando há erro ao carregar"""
        self.label_contagem.setText(f"❌ Erro ao carregar grupos")
        self.botao_recarregar.setEnabled(True)

        QMessageBox.critical(self, "Erro", f"Erro ao carregar grupos:\n{erro}")
        self.adicionar_log(f"❌ Erro ao carregar grupos: {erro}")

    ABA_TODOS = 0
    ABA_MARCADOS = 1
    ABA_NAO_MARCADOS = 2

    def aplicar_filtros(self):
        """Aplica os filtros e refaz a lista da aba atual.
        A seleção fica em self.ids_selecionados, então os filtros nunca a perdem."""
        filtro_tipo = self.combo_tipo.currentText()
        filtro_modalidade = self.combo_modalidade.currentText()
        filtro_nome = self.input_filtro_nome.text().strip()
        filtro_ano = self.combo_ano.currentText()

        self.grupos_filtrados = GroupManager.filtrar_grupos(
            self.todos_grupos,
            filtro_tipo if filtro_tipo != "Todos" else None,
            filtro_modalidade if filtro_modalidade != "Todos" else None,
            filtro_nome if filtro_nome else None,
            filtro_ano if filtro_ano != "Todos" else None
        )

        self.atualizar_lista_grupos()
        self.atualizar_contagem()
        self.agendar_salvar_preferencias()  # lembra os filtros (se a opção estiver ligada)

    def ao_mudar_ordenacao(self, _indice=None):
        """Reordena a lista e lembra a ordenação escolhida"""
        self.atualizar_lista_grupos()
        self.agendar_salvar_preferencias()

    ORDEM_RECENTE = 0
    ORDEM_ANTIGA = 1
    ORDEM_ALUNO = 2
    ORDEM_ALUNO_DESC = 3

    def ordenar_grupos(self, grupos):
        """Ordena conforme o seletor. Grupos sem data de mensagem (ou sem aluno) ficam no fim."""
        modo = self.combo_ordenar.currentIndex()

        if modo in (self.ORDEM_ALUNO, self.ORDEM_ALUNO_DESC):
            com_aluno = [g for g in grupos if g.get('nome_aluno')]
            sem_aluno = [g for g in grupos if not g.get('nome_aluno')]
            com_aluno.sort(
                key=lambda g: (chave_ordenacao_texto(g['nome_aluno']), chave_ordenacao_texto(g['nome'])),
                reverse=(modo == self.ORDEM_ALUNO_DESC)
            )
            sem_aluno.sort(key=lambda g: chave_ordenacao_texto(g['nome']))
            return com_aluno + sem_aluno

        com_data = [g for g in grupos if g.get('ultima_msg_ts')]
        sem_data = [g for g in grupos if not g.get('ultima_msg_ts')]
        com_data.sort(key=lambda g: g['ultima_msg_ts'], reverse=(modo == self.ORDEM_RECENTE))
        return com_data + sem_data

    def grupos_da_aba_atual(self):
        """Grupos que a aba selecionada deve mostrar (já ordenados)"""
        aba = self.abas_grupos.currentIndex()
        if aba == self.ABA_MARCADOS:
            # Todos os marcados, mesmo os que estão fora do filtro atual
            grupos = [g for g in self.todos_grupos if g['id'] in self.ids_selecionados]
        elif aba == self.ABA_NAO_MARCADOS:
            grupos = [g for g in self.grupos_filtrados if g['id'] not in self.ids_selecionados]
        else:
            grupos = self.grupos_filtrados
        return self.ordenar_grupos(grupos)

    def atualizar_titulos_abas(self):
        """Mostra a quantidade de grupos em cada aba"""
        nao_marcados = sum(1 for g in self.grupos_filtrados if g['id'] not in self.ids_selecionados)
        self.abas_grupos.setTabText(self.ABA_TODOS, f"Todos ({len(self.grupos_filtrados)})")
        self.abas_grupos.setTabText(self.ABA_MARCADOS, f"Marcados ({len(self.ids_selecionados)})")
        self.abas_grupos.setTabText(self.ABA_NAO_MARCADOS, f"Não marcados ({nao_marcados})")

        # Os botões dizem quantos grupos a aba atual mostra
        aba = self.abas_grupos.currentIndex()
        exibidos = {
            self.ABA_TODOS: len(self.grupos_filtrados),
            self.ABA_MARCADOS: len(self.ids_selecionados),
            self.ABA_NAO_MARCADOS: nao_marcados,
        }[aba]
        marcados = {
            self.ABA_TODOS: exibidos - nao_marcados,
            self.ABA_MARCADOS: exibidos,
            self.ABA_NAO_MARCADOS: 0,
        }[aba]
        alvo = f"os {exibidos} exibidos" if exibidos > 1 else "o exibido" if exibidos else "exibidos"
        self.botao_selecionar_todos.setText(f"✓ Selecionar {alvo}")
        self.botao_selecionar_todos.setEnabled(marcados < exibidos)
        self.botao_desmarcar_todos.setText(f"✗ Desmarcar {alvo}")
        self.botao_desmarcar_todos.setEnabled(marcados > 0)

    def atualizar_lista_grupos(self):
        """Refaz a lista de grupos conforme a aba atual"""
        from datetime import datetime
        aba = self.abas_grupos.currentIndex()
        grupos = self.grupos_da_aba_atual()

        self.lista_grupos.setUpdatesEnabled(False)
        self.lista_grupos.clear()

        # Aplicar CSS
        self.lista_grupos.setStyleSheet(estilo_lista())

        if not grupos:
            self._adicionar_aviso_lista(self._texto_lista_vazia(aba))

        for grupo in grupos:
            # Criar item
            item = QListWidgetItem()

            # Criar widget customizado com checkbox
            widget_container = QWidget()

            # Na aba Marcados, destacar os marcados que estão fora do filtro atual
            esta_selecionado = grupo['id'] in self.ids_selecionados
            fora_do_filtro = (aba == self.ABA_MARCADOS
                              and not self._grupo_passa_filtro_atual(grupo))

            widget_container.setObjectName("itemGrupo")
            if fora_do_filtro:
                widget_container.setStyleSheet(f"""
                    #itemGrupo {{
                        background-color: {estilo.AMARELO_SUAVE};
                        border-left: 3px solid {estilo.AMARELO};
                    }}
                """)
                widget_container.setToolTip("Marcado, mas fora do filtro atual")
            else:
                widget_container.setStyleSheet("#itemGrupo { background-color: transparent; }")

            widget_container.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Minimum
            )

            layout_item = QHBoxLayout(widget_container)
            layout_item.setContentsMargins(15, 10, 15, 10)
            layout_item.setSpacing(15)

            # Checkbox
            checkbox = QCheckBox()
            checkbox.setProperty("grupo_id", grupo['id'])
            checkbox.setChecked(esta_selecionado)  # antes de conectar o sinal
            checkbox.toggled.connect(
                lambda marcado, gid=grupo['id'], it=item: self._ao_alternar_grupo(gid, marcado, it)
            )
            layout_item.addWidget(checkbox)

            # Informações do grupo
            layout_info = QVBoxLayout()

            nome_display = f"⭐ {grupo['nome']}" if fora_do_filtro else grupo['nome']

            label_nome = QLabel(nome_display)
            label_nome.setStyleSheet("""
                font-weight: bold;
                background-color: transparent;
            """)
            layout_info.addWidget(label_nome)

            # Tags: aluno • tipo + chip colorido da modalidade (cores dos planos)
            tags_text = f"👤 {grupo['nome_aluno']}"
            if grupo['tipo'] != 'Outro':
                tags_text += f"  •  📋 {grupo['tipo']}"
            if grupo.get('ultima_msg_ts'):
                ultima = datetime.fromtimestamp(grupo['ultima_msg_ts']).strftime("%d/%m/%y %H:%M")
                tags_text += f"  •  🕒 {ultima}"

            label_tags = QLabel(tags_text)
            label_tags.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-size: 12px;")

            layout_tags = QHBoxLayout()
            layout_tags.setContentsMargins(0, 0, 0, 0)
            layout_tags.setSpacing(8)
            layout_tags.addWidget(label_tags)

            if grupo['modalidade'] != 'Outro':
                cor = estilo.COR_MODALIDADE.get(grupo['modalidade'], estilo.STATUS_NAO_INICIADA)
                chip = QLabel(grupo['modalidade'])
                chip.setStyleSheet(f"""
                    background-color: {cor};
                    color: #ffffff;
                    font-size: 11px;
                    font-weight: bold;
                    border-radius: 8px;
                    padding: 1px 8px;
                """)
                layout_tags.addWidget(chip)

            layout_tags.addStretch()
            layout_info.addLayout(layout_tags)

            layout_item.addLayout(layout_info, 1)

            # Adicionar à lista
            self.lista_grupos.addItem(item)
            self.lista_grupos.setItemWidget(item, widget_container)

            widget_container.adjustSize()
            item.setSizeHint(widget_container.sizeHint())

        self.lista_grupos.setUpdatesEnabled(True)
        self.atualizar_titulos_abas()
        self.atualizar_resumo_selecao()

    def _ao_alternar_grupo(self, grupo_id, marcado, item):
        """Marca/desmarca um grupo. Nas abas Marcados/Não marcados o item sai da
        lista na hora (sem refazer a lista, para não perder a posição da rolagem)."""
        if marcado:
            self.ids_selecionados.add(grupo_id)
        else:
            self.ids_selecionados.discard(grupo_id)

        aba = self.abas_grupos.currentIndex()
        if (aba == self.ABA_MARCADOS and not marcado) or (aba == self.ABA_NAO_MARCADOS and marcado):
            item.setHidden(True)
            # Se era o último da lista, mostrar o aviso de lista vazia
            if all(self.lista_grupos.item(i).isHidden() for i in range(self.lista_grupos.count())):
                self._adicionar_aviso_lista(self._texto_lista_vazia(aba))

        self.atualizar_titulos_abas()
        self.atualizar_resumo_selecao()

        if self.check_manter_grupos.isChecked():
            self._timer_salvar.start()  # regrava depois de uma pausa nos cliques

    def _texto_lista_vazia(self, aba):
        return {
            self.ABA_TODOS: "Nenhum grupo encontrado com esses filtros",
            self.ABA_MARCADOS: "Nenhum grupo marcado ainda",
            self.ABA_NAO_MARCADOS: "Não há grupos desmarcados com esses filtros",
        }[aba]

    def _adicionar_aviso_lista(self, texto):
        """Linha de aviso (sem checkbox) para lista vazia"""
        item = QListWidgetItem()
        item.setFlags(Qt.ItemFlag.NoItemFlags)  # não selecionável nem clicável

        rotulo = QLabel(texto)
        rotulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rotulo.setStyleSheet(f"""
            color: {estilo.TEXTO_APAGADO};
            font-style: italic;
            padding: 25px 15px;
        """)

        self.lista_grupos.addItem(item)
        self.lista_grupos.setItemWidget(item, rotulo)
        item.setSizeHint(rotulo.sizeHint())

    def _grupo_passa_filtro_atual(self, grupo):
        """Verifica se um grupo passa nos filtros atuais"""
        filtro_tipo = self.combo_tipo.currentText()
        filtro_modalidade = self.combo_modalidade.currentText()
        filtro_nome = self.input_filtro_nome.text().strip().lower()

        # Verificar tipo
        if filtro_tipo != "Todos" and grupo['tipo'] != filtro_tipo:
            return False

        # Verificar modalidade
        if not GroupManager.passa_modalidade(grupo, filtro_modalidade):
            return False

        # Verificar ano
        if not GroupManager.passa_ano(grupo, self.combo_ano.currentText()):
            return False

        # Verificar nome
        if filtro_nome and filtro_nome not in grupo['nome'].lower():
            return False

        return True

    def atualizar_contagem(self):
        """Atualiza label de contagem"""
        total = len(self.todos_grupos)
        filtrados = len(self.grupos_filtrados)

        if filtrados == total:
            self.label_contagem.setText(f"📊 {total} grupos disponíveis")
        else:
            self.label_contagem.setText(
                f"📊 Mostrando {filtrados} de {total} grupos"
            )

    def _alternar_grupos_visiveis(self, marcar):
        """Marca/desmarca os grupos exibidos na aba atual"""
        alterados = 0
        for i in range(self.lista_grupos.count()):
            item = self.lista_grupos.item(i)
            if item.isHidden():
                continue
            widget = self.lista_grupos.itemWidget(item)
            checkbox = widget.findChild(QCheckBox) if widget else None
            if checkbox and checkbox.isChecked() != marcar:
                checkbox.setChecked(marcar)
                alterados += 1
        return alterados

    def selecionar_todos(self):
        """Seleciona todos os grupos exibidos na aba atual"""
        n = self._alternar_grupos_visiveis(True)
        self.adicionar_log(f"✓ {n} grupo(s) selecionado(s)")

    def desmarcar_todos(self):
        """Desmarca todos os grupos exibidos na aba atual"""
        n = self._alternar_grupos_visiveis(False)
        self.adicionar_log(f"✗ {n} grupo(s) desmarcado(s)")

    def obter_grupos_selecionados(self):
        """Retorna lista de grupos selecionados (na ordem original)"""
        return [g for g in self.todos_grupos if g['id'] in self.ids_selecionados]

    def atualizar_texto_iniciar(self):
        """O botão principal diz o que vai fazer: enviar ou agendar, e para quantos grupos"""
        n = len(self.obter_grupos_selecionados())
        acao = "📅 Agendar" if self.radio_agendado.isChecked() else "▶ Enviar"
        destino = f"para {n} grupo{'s' if n > 1 else ''}" if n else "mensagem"
        self.botao_iniciar.setText(f"{acao} {destino}")

    def atualizar_resumo_selecao(self):
        """Atualiza resumo de grupos selecionados"""
        self.atualizar_contador()  # o {nome} mais longo depende da seleção
        self.atualizar_texto_iniciar()
        selecionados = self.obter_grupos_selecionados()
        num = len(selecionados)

        if num == 0:
            self.label_resumo.setText("❌ Nenhum grupo selecionado")
            self.label_resumo.setStyleSheet(f"font-weight: bold; color: {estilo.ERRO_TEXTO};")
        else:
            tempo = MessageController.calcular_tempo_estimado(num, INTERVALO_MEDIO)
            self.label_resumo.setText(
                f"✓ {num} grupo(s) selecionado(s) • Tempo estimado: {tempo}"
            )
            self.label_resumo.setStyleSheet(f"font-weight: bold; color: {estilo.SUCESSO_TEXTO};")

    def atualizar_preview(self):
        """Mostra a mensagem como ela chega no primeiro grupo selecionado"""
        template = self.text_mensagem.toPlainText().strip()
        selecionados = self.obter_grupos_selecionados()

        if selecionados:
            self.label_preview_grupo.setText(f"Em: {selecionados[0]['nome']}")
            nome_aluno = selecionados[0].get('nome_aluno', '')
        else:
            self.label_preview_grupo.setText("Exemplo (nenhum grupo selecionado)")
            nome_aluno = "Nome"

        partes = []
        if self.imagens_anexadas:
            partes.append(f"📎 {len(self.imagens_anexadas)} imagem(ns)")
        if template:
            partes.append(telegram_para_html(GroupManager.personalizar_mensagem_grupo(template, nome_aluno)))
        self.label_preview.setText("<br>".join(partes) or "<i>Digite a mensagem para ver o preview</i>")

    # =============================================================================
    # ANEXAR IMAGENS
    # =============================================================================

    LADO_MINIATURA = 84
    IMAGENS_POR_ALBUM = 10  # limite do Telegram

    def anexar_imagens(self):
        """Abre diálogo para escolher imagens, que se somam às já anexadas"""
        arquivos, _ = QFileDialog.getOpenFileNames(
            self,
            "Selecionar Imagens",
            "",
            "Imagens (*.png *.jpg *.jpeg *.webp *.bmp *.gif)"
        )
        novos = [a for a in arquivos if a not in self.imagens_anexadas]
        if novos:
            # Sempre uma lista nova: um disparo em andamento usa a anterior
            self.imagens_anexadas = self.imagens_anexadas + novos
            self.atualizar_label_imagens()
            self.adicionar_log(f"📎 {len(novos)} imagem(ns) anexada(s)")

    def remover_imagem(self, caminho):
        """Remove uma das imagens anexadas"""
        self.imagens_anexadas = [c for c in self.imagens_anexadas if c != caminho]
        self.atualizar_label_imagens()

    def limpar_imagens(self):
        """Remove as imagens anexadas"""
        self.imagens_anexadas = []
        self.atualizar_label_imagens()
        self.adicionar_log("🗑 Imagens removidas")

    def atualizar_label_imagens(self):
        """Atualiza as miniaturas e a contagem de imagens anexadas"""
        self.atualizar_contador()  # com imagem, o limite é o de legenda
        n = len(self.imagens_anexadas)
        texto = f"📎 {n} imagem(ns)" if n else "Nenhuma imagem anexada"
        if n > self.IMAGENS_POR_ALBUM:
            texto += f" (o Telegram vai dividir em álbuns de até {self.IMAGENS_POR_ALBUM})"
        self.label_imagens_anexadas.setText(texto)
        self.botao_limpar_imagens.setEnabled(n > 0)

        faixa = QWidget()
        faixa.setProperty("transparente", True)
        layout = QHBoxLayout(faixa)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for caminho in self.imagens_anexadas:
            layout.addWidget(self._criar_miniatura(caminho), 0, Qt.AlignmentFlag.AlignTop)
        layout.addStretch(1)
        self.faixa_miniaturas.setWidget(faixa)  # o Qt descarta a faixa anterior
        self.faixa_miniaturas.setVisible(n > 0)

    def _criar_miniatura(self, caminho):
        """Miniatura da imagem com um botão "x" no canto para removê-la"""
        lado = self.LADO_MINIATURA
        miniatura = QLabel()
        miniatura.setFixedSize(lado, lado)
        miniatura.setAlignment(Qt.AlignmentFlag.AlignCenter)
        miniatura.setToolTip(os.path.basename(caminho))
        miniatura.setStyleSheet(
            f"QLabel {{ background-color: {estilo.CARD}; border: 1px solid {estilo.BORDA}; border-radius: 8px; }}")

        # Já lê reduzida, para fotos grandes não pesarem na memória
        leitor = QImageReader(caminho)
        leitor.setAutoTransform(True)  # respeita a rotação das fotos de celular
        tamanho = leitor.size()
        if tamanho.isValid():
            leitor.setScaledSize(tamanho.scaled(QSize(lado - 4, lado - 4), Qt.AspectRatioMode.KeepAspectRatio))
        imagem = leitor.read()
        if imagem.isNull():
            miniatura.setText("🖼")
        else:
            miniatura.setPixmap(QPixmap.fromImage(imagem))

        remover = QPushButton("×", miniatura)
        remover.setToolTip("Remover esta imagem")
        remover.setCursor(Qt.CursorShape.PointingHandCursor)
        remover.setStyleSheet(
            f"QPushButton {{ background-color: {estilo.VERMELHO}; color: #ffffff; border: none; padding: 0px; "
            "border-radius: 10px; font-size: 14px; min-width: 20px; max-width: 20px; "
            "min-height: 20px; max-height: 20px; }")
        remover.move(lado - 23, 3)
        # Adiado: remover recria as miniaturas, e este botão não pode sumir durante o próprio clique
        remover.clicked.connect(lambda: QTimer.singleShot(0, lambda: self.remover_imagem(caminho)))
        return miniatura

    LIMITE_AGENDADAS_POR_GRUPO = 100  # limite do Telegram de mensagens agendadas por conversa

    def calcular_datas_agendamento(self):
        """
        Datas (horário local) dos envios agendados.
        Sem repetição: só a data escolhida. Com repetição: a cada X dias, no mesmo
        horário, enquanto a data do envio for menor ou igual à data final (Y).

        Returns:
            tuple: (lista de datetime, mensagem de erro ou None)
        """
        from datetime import datetime, timedelta

        qt_dt = self.datetime_edit.dateTime()
        primeira = datetime(
            qt_dt.date().year(), qt_dt.date().month(), qt_dt.date().day(),
            qt_dt.time().hour(), qt_dt.time().minute(), 0
        )

        if not self.check_repetir.isChecked():
            return [primeira], None

        qd = self.date_ate.date()
        data_final = datetime(qd.year(), qd.month(), qd.day()).date()
        if data_final < primeira.date():
            return [primeira], "A data final deve ser igual ou posterior à do primeiro envio."

        passo = timedelta(days=self.spin_dias.value())
        datas = []
        atual = primeira
        while atual.date() <= data_final and len(datas) <= self.LIMITE_AGENDADAS_POR_GRUPO:
            datas.append(atual)
            atual += passo

        if len(datas) > self.LIMITE_AGENDADAS_POR_GRUPO:
            return datas, (f"O período gera mais de {self.LIMITE_AGENDADAS_POR_GRUPO} envios por grupo "
                           "(limite do Telegram). Aumente o intervalo ou antecipe a data final.")
        return datas, None

    @staticmethod
    def formatar_datas_resumo(datas):
        """Lista curta das datas: 15/12, 22/12, 29/12 … 12/01"""
        curtas = [d.strftime("%d/%m") for d in datas]
        if len(curtas) <= 6:
            return ", ".join(curtas)
        return ", ".join(curtas[:3]) + " … " + ", ".join(curtas[-2:])

    def atualizar_resumo_repeticao(self, *_):
        """Mostra quantos envios a repetição vai gerar (ou o problema, se houver)"""
        if not self.check_repetir.isChecked():
            return

        datas, erro = self.calcular_datas_agendamento()
        if erro:
            self.label_repeticao.setStyleSheet(f"color: {estilo.ATENCAO_TEXTO}; font-size: 12px;")
            self.label_repeticao.setText(f"⚠️ {erro}")
        else:
            self.label_repeticao.setStyleSheet(f"color: {estilo.TEXTO_2}; font-size: 12px;")
            self.label_repeticao.setText(
                f"🔁 {len(datas)} envio(s) por grupo: {self.formatar_datas_resumo(datas)}"
            )

    def _confirmar(self, titulo, texto):
        """Pergunta Sim/Não com "Não" como padrão: um Enter acidental não dispara nada.
        Texto puro, para o que foi digitado na mensagem não ser interpretado como HTML."""
        caixa = QMessageBox(QMessageBox.Icon.Question, titulo, texto,
                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        caixa.setTextFormat(Qt.TextFormat.PlainText)
        caixa.setDefaultButton(QMessageBox.StandardButton.No)
        return caixa.exec() == QMessageBox.StandardButton.Yes

    def iniciar_disparo(self):
        """Inicia disparo em grupos (imediato ou agendado via Telegram)"""
        selecionados = self.obter_grupos_selecionados()
        if not selecionados:
            QMessageBox.warning(self, "Atenção", "Selecione pelo menos um grupo")
            return

        mensagem = self.text_mensagem.toPlainText().strip()
        if not mensagem and not self.imagens_anexadas:
            QMessageBox.warning(self, "Atenção", "Digite uma mensagem ou anexe pelo menos uma imagem")
            return

        caracteres, limite = self.contar_caracteres()
        if caracteres > limite:
            resposta = QMessageBox.question(
                self, "Mensagem muito longa",
                f"A mensagem tem {caracteres} caracteres e o limite comum do Telegram é {limite}"
                f"{' para legenda de imagem' if self.imagens_anexadas else ''}.\n\n"
                "O envio provavelmente será recusado. Continuar mesmo assim?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return

        # Determinar se é agendado e montar as datas (uma por envio)
        schedule_dates = None
        datas_locais = []
        data_fmt = None

        if self.radio_agendado.isChecked():
            from datetime import datetime, timezone
            import time as _time

            datas_locais, erro_datas = self.calcular_datas_agendamento()
            if erro_datas:
                QMessageBox.warning(self, "Atenção", erro_datas)
                return
            if datas_locais[0] <= datetime.now():
                QMessageBox.warning(self, "Atenção", "O horário agendado deve ser no futuro.")
                return
            # Telethon aceita datetime com tzinfo=UTC ou aware local; usamos UTC
            schedule_dates = [
                datetime.fromtimestamp(_time.mktime(d.timetuple()), tz=timezone.utc)
                for d in datas_locais
            ]
            data_fmt = datas_locais[0].strftime("%d/%m/%Y às %H:%M")

        repete = len(datas_locais) > 1
        envios_por_grupo = len(datas_locais) if schedule_dates else 1

        # Montar texto de confirmação, com o começo da mensagem para conferência
        trecho = mensagem if len(mensagem) <= 250 else mensagem[:250].rstrip() + "…"
        linhas = trecho.split("\n")
        if len(linhas) > 8:
            trecho = "\n".join(linhas[:8]) + "\n…"
        resumo = GroupManager.formatar_resumo_grupos(selecionados)
        total_mensagens = len(selecionados) * envios_por_grupo
        tempo_estimado = MessageController.calcular_tempo_estimado(total_mensagens, INTERVALO_MEDIO)

        info_imagens = ""
        if self.imagens_anexadas:
            info_imagens = f"\n📎 {len(self.imagens_anexadas)} imagem(ns) anexada(s)"

        if schedule_dates:
            info_repeticao = ""
            if repete:
                info_repeticao = (
                    f"\n🔁 Repetir a cada {self.spin_dias.value()} dia(s) até "
                    f"{datas_locais[-1].strftime('%d/%m/%Y')}"
                    f"\n     {envios_por_grupo} envios por grupo ({total_mensagens} mensagens no total)"
                    f"\n     Datas: {self.formatar_datas_resumo(datas_locais)}"
                )
            cabecalho = (
                f"Deseja AGENDAR o disparo para {len(selecionados)} grupo(s)?\n\n"
                f"📅 {'Primeiro envio' if repete else 'Data/Hora'}: {data_fmt}{info_repeticao}{info_imagens}\n\n"
                "⚠️ O Telegram enviará automaticamente no horário — o app pode ser fechado após confirmar.\n"
            )
        else:
            cabecalho = f"Deseja enviar mensagem para {len(selecionados)} grupo(s)?{info_imagens}\n"

        texto_confirmacao = f"""{cabecalho}
Mensagem:
{trecho or "(só imagem, sem texto)"}

Resumo:
• Administrativos: {resumo['administrativo']}
• Estratégia: {resumo['estrategia']}
• Pedagógicos: {resumo['pedagogico']}
• [AE]: {resumo['ae']}
• [AR]: {resumo['ar']}
• [AE + AR]: {resumo['ae_ar']}

⏱ Tempo estimado: {tempo_estimado}""".strip()

        if not self._confirmar("Confirmar Agendamento" if schedule_dates else "Confirmar Disparo",
                               texto_confirmacao):
            return

        # Guarda os parâmetros do disparo (o reenvio aos que falharam repete a mesma mensagem)
        self._params_ultimo_disparo = {
            "mensagem": mensagem,
            "schedule_dates": schedule_dates,
            "imagens": list(self.imagens_anexadas),
        }
        self._modo_reenvio = False

        # Iniciar thread passando schedule_dates (None = imediato) e imagens anexadas
        self.thread_disparo = DisparoGruposThread(
            self.telegram_client,
            selecionados,
            mensagem,
            self.loop,
            schedule_dates=schedule_dates,
            imagens=self.imagens_anexadas
        )
        self._iniciar_thread_disparo()

        if schedule_dates and repete:
            self.label_progresso.setText(f"📅 Agendando {envios_por_grupo} envios por grupo...")
            self.adicionar_log(
                f"📅 Agendando {len(selecionados)} grupo(s): {envios_por_grupo} envios, "
                f"de {data_fmt} a cada {self.spin_dias.value()} dia(s) até {datas_locais[-1].strftime('%d/%m/%Y')}"
            )
        elif schedule_dates:
            self.label_progresso.setText(f"📅 Agendando para {data_fmt}...")
            self.adicionar_log(f"📅 Agendando {len(selecionados)} grupo(s) para {data_fmt}")
        else:
            self.label_progresso.setText("Enviando mensagens...")
            self.adicionar_log(f"🚀 Disparo iniciado para {len(selecionados)} grupo(s)")

    def _iniciar_thread_disparo(self):
        """Conecta os sinais de self.thread_disparo, inicia e ajusta os botões (disparo novo ou reenvio)"""
        self.falhas_ultimo = []  # as falhas anteriores deixam de valer
        self.thread_disparo.progresso.connect(self.atualizar_progresso)
        self.thread_disparo.mensagem_enviada.connect(self.registrar_envio_grupo)
        self.thread_disparo.aguardando.connect(self.ao_aguardar_telegram)
        self.thread_disparo.finalizado.connect(self.finalizar_disparo)
        self.thread_disparo.start()

        self.botao_iniciar.setEnabled(False)
        self.botao_pausar.setVisible(True)
        self.botao_cancelar.setVisible(True)
        self.atualizar_botoes_disparo(ocupado=True)
        self.progress_bar.setValue(0)

    def atualizar_botao_reenviar(self, ocupado=False):
        """Mostra o botão de reenvio só quando o último disparo teve falhas"""
        n = len(self.falhas_ultimo)
        self.botao_reenviar_falhas.setVisible(n > 0)
        if n:
            self.botao_reenviar_falhas.setText(f"🔁 Reenviar para os {n} que faltaram")
        self.botao_reenviar_falhas.setEnabled(not ocupado)

    def reenviar_falhas(self):
        """Repete a mesma mensagem só nos grupos que falharam (e só nas datas que faltaram)"""
        falhas = self.falhas_ultimo
        params = self._params_ultimo_disparo
        if not falhas or not params:
            return

        agendado = params["schedule_dates"] is not None

        # Agendamento: datas que já passaram não podem mais ser agendadas
        if agendado:
            from datetime import datetime, timezone
            agora = datetime.now(timezone.utc)
            if any(d is not None and d <= agora for f in falhas for d in f["datas"]):
                QMessageBox.warning(
                    self, "Atenção",
                    "Algumas datas desses agendamentos já passaram e não podem ser reenviadas.\n\n"
                    "Selecione esses grupos e faça um novo agendamento."
                )
                return

        n_msgs = sum(len(f["datas"]) for f in falhas)
        nomes = "\n".join(f"• {f['grupo']['nome']}" for f in falhas[:10])
        if len(falhas) > 10:
            nomes += f"\n… e mais {len(falhas) - 10}"

        if not self._confirmar(
            "Reenviar para os que faltaram",
            f"Reenviar a mensagem para os {len(falhas)} grupo(s) que faltaram?\n\n{nomes}\n\n"
            f"{n_msgs} mensagem(ns) {'a agendar' if agendado else 'a enviar'}. "
            "Os grupos que já receberam não serão afetados."
        ):
            return

        self._modo_reenvio = True
        self.thread_disparo = DisparoGruposThread(
            self.telegram_client,
            [f["grupo"] for f in falhas],
            params["mensagem"],
            self.loop,
            schedule_dates=params["schedule_dates"],
            imagens=params["imagens"],
            datas_por_grupo={f["grupo"]["id"]: f["datas"] for f in falhas}
        )
        self._iniciar_thread_disparo()

        self.label_progresso.setText("🔁 Reenviando para os que faltaram...")
        self.adicionar_log(f"🔁 Reenviando para {len(falhas)} grupo(s) que faltaram")

    def pausar_disparo(self):
        """Pausa/retoma disparo"""
        if not self.thread_disparo:
            return

        if self.thread_disparo.pausado:
            self.thread_disparo.retomar()
            self.botao_pausar.setText("⏸ Pausar")
            self.label_progresso.setText("Enviando mensagens...")
            self.adicionar_log("▶ Disparo retomado")
        else:
            self.thread_disparo.pausar()
            self.botao_pausar.setText("▶ Retomar")
            self.label_progresso.setText("⏸ Pausado")
            self.adicionar_log("⏸ Disparo pausado")

    def cancelar_disparo(self):
        """Cancela disparo"""
        if not self.thread_disparo:
            return

        resposta = QMessageBox.question(
            self,
            "Confirmar Cancelamento",
            "Deseja realmente cancelar o disparo?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )

        if resposta == QMessageBox.StandardButton.Yes:
            self.thread_disparo.cancelar()
            self.adicionar_log("⏹ Disparo cancelado pelo usuário")

    def atualizar_progresso(self, atual, total):
        """Atualiza barra de progresso"""
        progresso = int((atual / total) * 100)
        self.progress_bar.setValue(progresso)
        self.label_progresso.setText(f"Enviando: {atual}/{total}")

    def ao_aguardar_telegram(self, segundos):
        """O Telegram pediu uma pausa: avisa quando o envio continua (sozinho)"""
        volta = QDateTime.currentDateTime().addSecs(segundos).toString("HH:mm")
        self.label_progresso.setText(
            f"⏳ O Telegram pediu uma pausa. O envio continua sozinho às {volta}; mantenha o app aberto.")
        self.adicionar_log(f"⏳ Pausa de {segundos}s pedida pelo Telegram")

    def registrar_envio_grupo(self, nome_grupo, nome_aluno, sucesso, erro):
        """Registra resultado do envio"""
        if sucesso:
            self.adicionar_log(f"✅ Enviado para: {nome_grupo} (aluno: {nome_aluno})")
        else:
            self.adicionar_log(f"❌ Erro ao enviar para {nome_grupo}: {erro}")

    def finalizar_disparo(self):
        """Finaliza processo de disparo"""
        self.botao_iniciar.setEnabled(True)
        self.botao_pausar.setVisible(False)
        self.botao_pausar.setText("⏸ Pausar")
        self.botao_cancelar.setVisible(False)

        thread = self.thread_disparo
        grupos = thread.resultado()
        agendado = thread.schedule_dates[0] is not None
        interrompido = bool(thread.pendentes)

        # O histórico vem primeiro: o registro do último disparo guarda o id dele
        self._registrar_historico(grupos, interrompido)
        self.registrar_ultimo_disparo()  # IDs enviados (inclusive de disparo cancelado)
        self._modo_reenvio = False

        # Quem falhou ou ficou de fora por cancelamento fica disponível para reenvio
        self.falhas_ultimo = thread.falhas + thread.pendentes
        self.atualizar_botoes_disparo(ocupado=False)

        n_ok = sum(1 for g in grupos if g["enviados"] >= g["total"])
        if interrompido:
            texto = f"⏹ Disparo interrompido: {n_ok} de {len(grupos)} grupo(s) concluído(s)"
        elif thread.falhas:
            texto = f"⚠️ Concluído com {len(thread.falhas)} falha(s)"
        elif agendado:
            texto = "✅ Mensagens agendadas com sucesso!"
        else:
            texto = "✅ Disparo concluído!"
        self.label_progresso.setText(texto)
        self.adicionar_log(texto)

        from ui.dialogos import ResultadoDialog
        if ResultadoDialog(self, grupos, agendado, interrompido).exec() == QDialog.DialogCode.Accepted:
            self.reenviar_falhas()

    # =============================================================================
    # TESTE: ENVIAR PARA MIM
    # =============================================================================

    def enviar_teste(self):
        """Envia a mensagem para as Mensagens Salvas do usuário, personalizada como no 1º grupo selecionado"""
        mensagem_template = self.text_mensagem.toPlainText().strip()
        if not mensagem_template and not self.imagens_anexadas:
            QMessageBox.warning(self, "Atenção", "Digite uma mensagem ou anexe uma imagem para testar")
            return

        if not self.telegram_client or not self.telegram_client.client:
            QMessageBox.warning(self, "Atenção", "Não há conexão com o Telegram.")
            return

        # Mesmo exemplo do preview: nome do aluno do primeiro grupo selecionado. Fiel ao envio real:
        # se o grupo não tem nome de aluno, a mensagem sai com ele vazio (só sem grupo usa "Nome")
        selecionados = self.obter_grupos_selecionados()
        nome_aluno = selecionados[0].get('nome_aluno', '') if selecionados else "Nome"
        mensagem = GroupManager.personalizar_mensagem_grupo(mensagem_template, nome_aluno)

        self.botao_enviar_teste.setEnabled(False)
        self.botao_enviar_teste.setText("⏳ Enviando teste...")

        self.thread_teste = EnviarTesteThread(
            self.telegram_client, self.loop, mensagem, list(self.imagens_anexadas)
        )
        self.thread_teste.concluido.connect(self.ao_concluir_teste)
        self.thread_teste.start()

    def ao_concluir_teste(self, sucesso, erro):
        self.botao_enviar_teste.setEnabled(True)
        self.botao_enviar_teste.setText("🧪 Enviar teste para mim")

        if sucesso:
            self.label_progresso.setText("🧪 Teste enviado para as suas Mensagens Salvas")
            self.adicionar_log("🧪 Teste enviado para as Mensagens Salvas")
        else:
            self.adicionar_log(f"❌ Erro ao enviar teste: {erro}")
            QMessageBox.warning(self, "Erro", f"Não foi possível enviar o teste:\n{erro}")

    # =============================================================================
    # APAGAR ÚLTIMO DISPARO
    # =============================================================================

    def registrar_ultimo_disparo(self):
        """Salva em ultimo_disparo.json (%APPDATA%) os IDs do disparo que acabou de terminar.
        Se nada foi enviado, mantém o registro anterior."""
        thread = self.thread_disparo
        if not thread or not thread.registro:
            return

        from datetime import datetime
        agendado = thread.schedule_dates[0] is not None
        envios = thread.registro
        data = datetime.now().strftime("%d/%m/%Y %H:%M")

        # Reenvio aos que falharam: soma aos IDs do disparo original, para o botão
        # "Apagar último disparo" continuar cobrindo o disparo inteiro
        if self._modo_reenvio:
            anterior = preferencias.carregar_ultimo_disparo()
            # Se o original não enviou nada, o registro salvo é de outro disparo: não misturar
            if anterior and anterior.get("historico_id") == self._id_historico:
                por_grupo = {e["grupo_id"]: e for e in anterior["envios"]}
                for novo in thread.registro:
                    existente = por_grupo.get(novo["grupo_id"])
                    if existente:
                        existente["ids"].extend(novo["ids"])
                        existente.setdefault("ids_edicao", []).extend(novo.get("ids_edicao", []))
                    else:
                        anterior["envios"].append(novo)
                envios = anterior["envios"]
                data = anterior.get("data", data)

        try:
            preferencias.salvar_ultimo_disparo({
                "data": data,
                "historico_id": self._id_historico,
                "agendado": agendado,
                "mensagem": thread.mensagem_template,
                "com_imagens": bool(thread.imagens),
                "envios": envios,
            })
        except OSError as e:
            print(f"⚠️ Erro ao salvar último disparo: {e}")
            self.adicionar_log(f"⚠️ Não foi possível registrar o disparo para exclusão: {e}")

    def atualizar_botoes_disparo(self, ocupado=False):
        """Ajusta o que pode ser usado enquanto há disparo, edição ou exclusão em andamento"""
        self._ocupado = ocupado
        self.atualizar_botao_reenviar(ocupado)
        self.botao_agendamentos.setEnabled(not ocupado)

    def editar_ultimo_disparo(self):
        """Pede o novo texto e o aplica às mensagens do último disparo (enviadas ou agendadas)"""
        ultimo = preferencias.carregar_ultimo_disparo()
        if not ultimo:
            self.atualizar_botoes_disparo()
            return

        if not self.telegram_client or not self.telegram_client.client:
            QMessageBox.warning(self, "Atenção", "Não há conexão com o Telegram.")
            return

        envios = ultimo["envios"]
        agendado = bool(ultimo.get("agendado"))
        com_imagens = bool(ultimo.get("com_imagens"))
        n_msgs = sum(len(e.get("ids_edicao") or e["ids"]) for e in envios)

        dialogo = QDialog(self)
        dialogo.setWindowTitle("Editar último disparo")
        dialogo.resize(560, 420)
        layout = QVBoxLayout(dialogo)

        quando = "agendado" if agendado else "enviado"
        aviso = QLabel(
            f"Disparo {quando} em {ultimo.get('data', '?')}: {len(envios)} grupo(s), "
            f"{n_msgs} mensagem(ns).\n"
            f"O novo texto substitui {'a legenda' if com_imagens else 'o texto'} em todas elas. "
            "{nome} continua valendo, e a formatação (**negrito**, __itálico__) também."
        )
        aviso.setWordWrap(True)
        layout.addWidget(aviso)

        caixa = QTextEdit()
        caixa.setAcceptRichText(False)
        caixa.setPlainText(ultimo.get("mensagem", ""))
        layout.addWidget(caixa, 1)

        if not agendado:
            nota = QLabel("Obs.: o Telegram pode recusar a edição de mensagens muito antigas; "
                          "os grupos com erro ficam listados no final.")
            nota.setWordWrap(True)
            nota.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-size: 12px; font-style: italic;")
            layout.addWidget(nota)

        botoes = QHBoxLayout()
        botoes.addStretch(1)
        cancelar = QPushButton("Cancelar")
        cancelar.clicked.connect(dialogo.reject)
        salvar = QPushButton("Salvar edição")
        salvar.setDefault(True)
        salvar.clicked.connect(dialogo.accept)
        botoes.addWidget(cancelar)
        botoes.addWidget(salvar)
        layout.addLayout(botoes)

        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return

        novo_texto = caixa.toPlainText().strip()
        if not novo_texto and not com_imagens:
            QMessageBox.warning(self, "Atenção", "A mensagem não pode ficar vazia.")
            return
        if novo_texto == ultimo.get("mensagem", "").strip():
            QMessageBox.information(self, "Editar último disparo", "O texto não foi alterado.")
            return

        entidades = {g['id']: g['entity'] for g in self.todos_grupos}
        # O nome vem do próprio registro: a lista de grupos pode ainda não ter carregado
        nomes_alunos = {
            e['grupo_id']: e.get('nome_aluno', GroupManager.extrair_nome_aluno(e['grupo_nome']))
            for e in envios
        }

        self._ultimo_em_edicao = ultimo
        self._texto_em_edicao = novo_texto
        self.thread_editar = EditarDisparoThread(
            self.telegram_client, self.loop, envios, agendado, entidades, nomes_alunos, novo_texto
        )
        self.thread_editar.progresso.connect(self.ao_progresso_editar)
        self.thread_editar.concluido.connect(self.ao_concluir_editar)

        self.botao_iniciar.setEnabled(False)
        self.atualizar_botoes_disparo(ocupado=True)
        self.progress_bar.setValue(0)
        self.label_progresso.setText("✏️ Editando mensagens...")
        self.adicionar_log(f"✏️ Editando último disparo: {len(envios)} grupo(s), {n_msgs} mensagem(ns)")
        self.thread_editar.start()

    def ao_progresso_editar(self, atual, total):
        self.progress_bar.setValue(int((atual / total) * 100))
        self.label_progresso.setText(f"Editando: {atual}/{total} grupo(s)")

    def ao_concluir_editar(self, grupos_ok, erros):
        """Guarda o novo texto no registro (para a próxima edição partir dele)"""
        ultimo = self._ultimo_em_edicao or {}
        if grupos_ok:
            ultimo["mensagem"] = self._texto_em_edicao
            try:
                preferencias.salvar_ultimo_disparo(ultimo)
            except OSError as e:
                print(f"⚠️ Erro ao atualizar registro do último disparo: {e}")
            self._anotar_historico(
                ultimo, f"texto editado em {len(grupos_ok)} grupo(s) para: {self._texto_em_edicao}")

        self._ultimo_em_edicao = None
        self._texto_em_edicao = None
        self.botao_iniciar.setEnabled(True)
        self.atualizar_botoes_disparo(ocupado=False)

        if erros:
            self.label_progresso.setText(f"⚠️ Edição concluída com {len(erros)} erro(s)")
            self.adicionar_log(f"⚠️ Editar disparo: {len(grupos_ok)} grupo(s) ok, {len(erros)} com erro")
            detalhes = "\n".join(f"• {e}" for e in erros[:10])
            if len(erros) > 10:
                detalhes += f"\n… e mais {len(erros) - 10}"
            QMessageBox.warning(
                self, "Concluído com erros",
                f"{len(grupos_ok)} grupo(s) editado(s), {len(erros)} com erro:\n\n{detalhes}"
            )
        else:
            self.progress_bar.setValue(100)
            self.label_progresso.setText("✅ Último disparo editado")
            self.adicionar_log(f"✅ Último disparo editado em {len(grupos_ok)} grupo(s)")
            QMessageBox.information(self, "Concluído", f"Mensagens editadas em {len(grupos_ok)} grupo(s).")

    def apagar_ultimo_disparo(self):
        """Apaga (para todos) as mensagens do último disparo, ou cancela os agendamentos"""
        ultimo = preferencias.carregar_ultimo_disparo()
        if not ultimo:
            self.atualizar_botoes_disparo()
            return

        if not self.telegram_client or not self.telegram_client.client:
            QMessageBox.warning(self, "Atenção", "Não há conexão com o Telegram.")
            return

        envios = ultimo["envios"]
        agendado = bool(ultimo.get("agendado"))
        n_msgs = sum(len(e["ids"]) for e in envios)

        if agendado:
            texto = (
                f"Cancelar os agendamentos do disparo de {ultimo.get('data', '?')}?\n\n"
                f"• {len(envios)} grupo(s), {n_msgs} mensagem(ns) agendada(s)\n\n"
                "⚠️ Só dá para cancelar o que o Telegram ainda não enviou. "
                "Mensagens que já saíram no horário agendado NÃO são apagadas por aqui."
            )
            titulo = "Cancelar agendamentos"
        else:
            texto = (
                f"Apagar as mensagens do disparo de {ultimo.get('data', '?')}?\n\n"
                f"• {len(envios)} grupo(s), {n_msgs} mensagem(ns)\n\n"
                "⚠️ As mensagens serão apagadas PARA TODOS os participantes dos grupos. "
                "Não dá para desfazer."
            )
            titulo = "Apagar último disparo"

        resposta = QMessageBox.question(
            self, titulo, texto,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return

        self._ultimo_em_apagamento = ultimo
        entidades = {g['id']: g['entity'] for g in self.todos_grupos}

        self.thread_apagar = ApagarDisparoThread(
            self.telegram_client, self.loop, envios, agendado, entidades
        )
        self.thread_apagar.progresso.connect(self.ao_progresso_apagar)
        self.thread_apagar.concluido.connect(self.ao_concluir_apagar)

        self.botao_iniciar.setEnabled(False)
        self.atualizar_botoes_disparo(ocupado=True)
        self.progress_bar.setValue(0)
        self.label_progresso.setText("🗑 Apagando mensagens...")
        self.adicionar_log(f"🗑 Apagando último disparo: {len(envios)} grupo(s), {n_msgs} mensagem(ns)")
        self.thread_apagar.start()

    def ao_progresso_apagar(self, atual, total):
        self.progress_bar.setValue(int((atual / total) * 100))
        self.label_progresso.setText(f"Apagando: {atual}/{total} grupo(s)")

    def ao_concluir_apagar(self, grupos_ok, erros):
        """Atualiza o registro: o que foi apagado sai, o que falhou fica para nova tentativa"""
        ultimo = self._ultimo_em_apagamento or {}
        restantes = [e for e in ultimo.get("envios", []) if e["grupo_id"] not in set(grupos_ok)]

        try:
            if restantes:
                ultimo["envios"] = restantes
                preferencias.salvar_ultimo_disparo(ultimo)
            else:
                preferencias.apagar_registro_ultimo_disparo()
        except OSError as e:
            print(f"⚠️ Erro ao atualizar registro do último disparo: {e}")

        if grupos_ok:
            acao = "agendamentos cancelados" if ultimo.get("agendado") else "mensagens apagadas"
            self._anotar_historico(ultimo, f"{acao} em {len(grupos_ok)} grupo(s)")

        self._ultimo_em_apagamento = None
        self.botao_iniciar.setEnabled(True)
        self.atualizar_botoes_disparo(ocupado=False)
        self.progress_bar.setValue(100 if not erros else self.progress_bar.value())

        if erros:
            self.label_progresso.setText(f"⚠️ Concluído com {len(erros)} erro(s)")
            self.adicionar_log(f"⚠️ Apagar disparo: {len(grupos_ok)} grupo(s) ok, {len(erros)} com erro")
            detalhes = "\n".join(f"• {e}" for e in erros[:10])
            if len(erros) > 10:
                detalhes += f"\n… e mais {len(erros) - 10}"
            QMessageBox.warning(
                self, "Concluído com erros",
                f"{len(grupos_ok)} grupo(s) concluído(s), {len(erros)} com erro:\n\n{detalhes}\n\n"
                "Os grupos com erro continuam registrados: abra o Histórico para tentar outra vez."
            )
        else:
            self.label_progresso.setText("✅ Último disparo apagado")
            self.adicionar_log(f"✅ Último disparo apagado em {len(grupos_ok)} grupo(s)")
            QMessageBox.information(self, "Concluído", f"Mensagens apagadas em {len(grupos_ok)} grupo(s).")

    # =============================================================================
    # HISTÓRICO E AGENDAMENTOS
    # =============================================================================

    def _registrar_historico(self, grupos, cancelado):
        """Grava o disparo que terminou (o reenvio atualiza o disparo original)"""
        thread = self.thread_disparo
        try:
            if self._modo_reenvio and historico.somar_reenvio(self._id_historico, grupos):
                return
            self._id_historico = historico.registrar(
                thread.mensagem_template, len(thread.imagens),
                [d.astimezone().replace(tzinfo=None).isoformat() for d in thread.schedule_dates if d],
                grupos, cancelado)
        except OSError as e:
            print(f"⚠️ Erro ao salvar histórico: {e}")
            QMessageBox.warning(self, "Histórico", f"Não foi possível gravar o disparo no histórico:\n{e}")

    def _anotar_historico(self, ultimo, texto):
        try:
            historico.anotar(ultimo.get("historico_id"), texto)
        except OSError as e:
            print(f"⚠️ Erro ao anotar no histórico: {e}")

    def abrir_historico(self):
        from ui.dialogos import HistoricoDialog
        dialogo = HistoricoDialog(self, preferencias.carregar_ultimo_disparo(), self._ocupado)
        dialogo.exec()
        if dialogo.acao == "editar":
            self.editar_ultimo_disparo()
        elif dialogo.acao == "apagar":
            self.apagar_ultimo_disparo()

    def abrir_agendamentos(self):
        from ui.dialogos import AgendamentosDialog
        if not self.todos_grupos:
            QMessageBox.information(self, "Agendamentos", "Espere a lista de grupos carregar e tente de novo.")
            return
        conhecidos = historico.grupos_com_agendamento()
        ultimo = preferencias.carregar_ultimo_disparo()  # pode ser anterior ao histórico
        if ultimo and ultimo.get("agendado"):
            conhecidos |= {e["grupo_id"] for e in ultimo["envios"]}
        dialogo = AgendamentosDialog(self, self.telegram_client, self.loop, self.todos_grupos, conhecidos)
        dialogo.cancelados.connect(self.ao_cancelar_agendamentos)
        dialogo.exec()

    def ao_cancelar_agendamentos(self, ids_por_grupo):
        """Tira do registro do último disparo o que foi cancelado pelo painel de agendamentos"""
        try:
            historico.anotar_cancelamentos(ids_por_grupo)
            ultimo = preferencias.carregar_ultimo_disparo()
            if ultimo and ultimo.get("agendado"):
                for envio in ultimo["envios"]:
                    cancelados = ids_por_grupo.get(envio["grupo_id"], set())
                    for chave in ("ids", "ids_edicao"):
                        envio[chave] = [i for i in envio.get(chave, []) if i not in cancelados]
                ultimo["envios"] = [e for e in ultimo["envios"] if e["ids"]]
                if ultimo["envios"]:
                    preferencias.salvar_ultimo_disparo(ultimo)
                else:
                    preferencias.apagar_registro_ultimo_disparo()
        except OSError as e:
            print(f"⚠️ Erro ao atualizar registros após cancelamento: {e}")
        self.atualizar_botoes_disparo()

    def adicionar_log(self, mensagem):
        """Adiciona mensagem ao log"""
        from datetime import datetime
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.text_logs.append(f"[{timestamp}] {mensagem}")

    def exportar_logs(self):
        """Exporta logs para arquivo"""
        arquivo, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar Logs",
            "logs.txt",
            "Text Files (*.txt)"
        )

        if arquivo:
            try:
                with open(arquivo, 'w', encoding='utf-8') as f:
                    f.write(self.text_logs.toPlainText())
                QMessageBox.information(self, "Sucesso", "Logs exportados com sucesso!")
                self.adicionar_log(f"📄 Logs exportados para: {arquivo}")
            except Exception as e:
                QMessageBox.warning(self, "Erro", f"Erro ao exportar logs: {str(e)}")
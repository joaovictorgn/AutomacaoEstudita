"""
Janela principal - Disparo de mensagens em grupos
"""
import os
import re
import html
import asyncio
import random
import copy
import unicodedata
from datetime import datetime, timedelta, timezone

from PyQt6.QtWidgets import (QBoxLayout, QSystemTrayIcon, QWidget, QPushButton, QVBoxLayout, QHBoxLayout,
                              QTextEdit, QLineEdit, QListWidget, QProgressBar,
                              QTabWidget, QFileDialog, QComboBox,
                              QListWidgetItem, QCheckBox, QGroupBox, QApplication,
                              QDateTimeEdit, QRadioButton, QButtonGroup, QSizePolicy,
                              QSpinBox, QDateEdit, QInputDialog,
                              QScrollArea, QFrame, QMenu, QTabBar, QDialog, QProgressDialog)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer, QDateTime, QDate, QTime, QSize, QUrl
from PyQt6.QtGui import (QColor, QPainter, QPainterPath, QDesktopServices, QFont, QImageReader, QPixmap, QTextCursor, QShortcut,
                         QKeySequence)

from config import (INSTALADO, WINDOW_WIDTH, WINDOW_HEIGHT, INTERVALO_MIN, INTERVALO_MAX, INTERVALO_MEDIO,
                    VERSAO, HORARIO_INICIO, HORARIO_FIM)
from controllers.message_controller import MessageController
from telegram import conexao, mensagens, respostas
from ui import corretor as corretor_ui
from ui.barra import BarraNavegacao
from ui.textos import QLabel, QMessageBox
from ui.tarefas import PorGrupoThread, TarefaThread
from ui.vigia import VigiaRespostas
from utils.group_manager import GroupManager, REGEX_SAUDACAO, saudacao
from utils.icone import icone_app, identificar_janela
from utils import atualizacao, backup, equipe, erros, historico, preferencias
from utils import telefone as fone
from utils.erros import registrar as registrar_erro
from utils.ortografia import corretor

try:
    from ui import styles as estilo
except ImportError:  # styles.py na raiz do projeto
    import styles as estilo


def chave_ordenacao_texto(texto):
    """Chave para ordem alfabética sem diferenciar maiúsculas nem acentos (Álvaro junto do A)"""
    sem_acento = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in sem_acento if not unicodedata.combining(c)).casefold().strip()


def formatar_telefone(numero):
    """"5511999999999" -> "+55 (11) 99999-9999" """
    return fone.formatar(numero)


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


class AreaDeEnvio(QWidget):
    """A área com as colunas de grupos e de mensagem. Avisa quando a largura muda."""

    def __init__(self, ao_mudar_largura):
        super().__init__()
        self._ao_mudar_largura = ao_mudar_largura

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        if evento.size().width() != evento.oldSize().width():
            self._ao_mudar_largura(evento.size().width())


def deixar_encolher(combo, minimo):
    """Em janelas estreitas (ou com a barra na lateral), a lista encolhe até "minimo" pixels em vez de
    empurrar o resto da tela para fora. Aberta, ela mostra os textos inteiros."""
    combo.setMinimumWidth(minimo)
    combo.setStyleSheet("QComboBox { padding: 8px 2px 8px 10px; } QComboBox::drop-down { width: 22px; }")
    combo.view().setTextElideMode(Qt.TextElideMode.ElideNone)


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

    def __init__(self, telegram_client_manager, loop):
        super().__init__()
        self.telegram_client_manager = telegram_client_manager
        self.loop = loop

    LIMITE = 120  # segundos, mesmo com a internet funcionando

    def run(self):
        """Executa carregamento"""
        manager = self.telegram_client_manager
        try:
            grupos = asyncio.run_coroutine_threadsafe(
                asyncio.wait_for(conexao.acompanhar(manager, self._carregar()), self.LIMITE),
                self.loop).result()
        except Exception as e:
            registrar_erro("Erro ao carregar os grupos", e)
            self.erro.emit(mensagens.explicar_erro(e))
        else:
            self.concluido.emit(grupos)

    async def _carregar(self):
        """Busca os grupos e retorna os que interessam, já processados"""
        client = self.telegram_client_manager.client
        if client is None:
            raise conexao.SemConexao()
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
        grupos = [d for d in grupos_ativos if not GroupManager.foi_desativado(d)]
        for d in grupos_ativos:
            if d not in grupos:
                print(f"Grupo ignorado (banido ou desativado pelo Telegram): {d.name}")

        # FILTRO FIXO: Apenas grupos com "Administrativo" (ou "Adm"), "Estratégia" ou "Pedagógico" no nome
        grupos_filtrados = []
        for grupo in grupos:
            nome = grupo.name or ""
            # Verificar se contém as palavras-chave (case-insensitive)
            if (GroupManager.eh_administrativo(nome)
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
        return grupos_processados


class EnvioCancelado(Exception):
    """O usuário cancelou enquanto o envio esperava (o Telegram ou a internet)"""

    def __init__(self, talvez_entregue=False):
        super().__init__()
        self.talvez_entregue = talvez_entregue  # a internet caiu antes da confirmação


class BaixarAtualizacaoThread(QThread):
    """Baixa e confere o instalador da versão nova (ver utils/atualizacao.py)"""

    progresso = pyqtSignal(int, int)   # bytes baixados, total
    concluido = pyqtSignal(str, str)   # caminho do instalador, erro ("" = deu certo; "cancelado")

    def __init__(self, instalador):
        super().__init__()
        self.instalador = instalador
        self._cancelado = False

    def cancelar(self):
        self._cancelado = True

    def run(self):
        try:
            caminho = atualizacao.baixar(self.instalador, self.progresso.emit, lambda: self._cancelado)
            self.concluido.emit(caminho, "")
        except atualizacao.AtualizacaoCancelada:
            self.concluido.emit("", "cancelado")
        except atualizacao.ArquivoDiferente as e:
            self.concluido.emit("", str(e))
        except Exception as e:
            registrar_erro("Erro ao baixar a atualização", e)
            self.concluido.emit("", "sem conexão com o GitHub" if isinstance(e, OSError) else str(e))


class EnviarTesteThread(QThread):
    """Envia a mensagem para as "Mensagens Salvas" do próprio usuário (teste antes do disparo)"""

    concluido = pyqtSignal(bool, str)  # sucesso, erro

    def __init__(self, telegram_client_manager, loop, mensagem, anexos, previa=True):
        super().__init__()
        self.telegram_client_manager = telegram_client_manager
        self.loop = loop
        self.mensagem = mensagem
        self.anexos = anexos
        self.previa = previa

    def run(self):
        try:
            # Sem prazo enquanto houver internet, porque um arquivo grande demora a subir
            asyncio.run_coroutine_threadsafe(
                conexao.acompanhar(self.telegram_client_manager, self._enviar()), self.loop).result()
            self.concluido.emit(True, "")
        except Exception as e:
            registrar_erro("Erro ao enviar teste", e)
            self.concluido.emit(False, mensagens.explicar_erro(e))

    async def _enviar(self):
        # 'me' = conversa do usuário consigo mesmo (Mensagens Salvas)
        for parte in mensagens.separar_partes(self.anexos) or [None]:
            await mensagens.enviar_parte(self.telegram_client_manager.client, 'me', self.mensagem, parte,
                                         previa=self.previa)


class CopiaAutomaticaThread(QThread):
    """Grava a cópia semanal dos dados sem travar a tela (a pasta pode ser lenta, como a do Drive)"""
    concluido = pyqtSignal(str, str)  # caminho do arquivo, erro ("" = deu certo)

    def __init__(self, pasta, modelos):
        super().__init__()
        self.pasta = pasta
        self.modelos = copy.deepcopy(modelos)

    def run(self):
        try:
            self.concluido.emit(backup.fazer_copia(self.pasta, self.modelos), "")
        except OSError as e:  # pasta sumida, disco cheio, Drive desconectado: só avisa, sem encher o erros.log
            self.concluido.emit("", str(e) or e.__class__.__name__)
        except Exception as e:
            registrar_erro("Não foi possível fazer a cópia automática", e)
            self.concluido.emit("", str(e) or e.__class__.__name__)


class DisparoGruposThread(QThread):
    """Thread para disparo de mensagens com controles de pausa/cancelamento"""

    # OS SINAIS DEVEM FICAR AQUI (Escopo da classe)
    progresso = pyqtSignal(int, int)
    mensagem_enviada = pyqtSignal(str, str, bool, str)  # grupo, aluno, sucesso, erro
    aguardando = pyqtSignal(int)  # o Telegram pediu para esperar (segundos)
    finalizado = pyqtSignal()

    MAX_ESPERAS = 3  # vezes que espera o Telegram numa mesma mensagem antes de desistir do grupo

    def __init__(self, telegram_client_manager, grupos_selecionados, mensagem_template,
                 loop_compartilhado, schedule_dates=None, anexos=None, datas_por_grupo=None,
                 fixar=False, previa=True):
        super().__init__()
        # Fixar a mensagem no topo de cada grupo (só no envio imediato: a agendada ainda não existe)
        self.fixar = fixar and not schedule_dates
        self.previa = previa  # False = sem o quadro de prévia embaixo dos links
        self.nao_fixados = {}  # {grupo_id: motivo} onde a mensagem saiu, mas não pôde ser fixada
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
        self.anexos = list(anexos or [])  # caminhos dos arquivos a anexar
        # Cada parte sai numa chamada; [None] = só texto
        self._partes = mensagens.separar_partes(self.anexos) or [None]
        # Arquivos já enviados uma vez {parte: mídias}: os próximos grupos reaproveitam, sem novo upload
        self._midias_prontas = {}
        self.pausado = False
        self.cancelado = False
        # Envios feitos {grupo_id: [envio]}, no formato do histórico (para editar ou apagar depois)
        self.registro = {}
        # Grupos em que o envio deu erro (usado para reenviar só neles)
        # Cada item: {"grupo": dict do grupo, "datas": [datas que faltaram], "erro": texto}
        self.falhas = []
        # Grupos (e datas) que o cancelamento deixou sem enviar; também podem ser reenviados
        # Cada item: {"grupo": dict do grupo, "datas": [datas que faltaram], "erro": texto}
        self.pendentes = []
        self.motivo_parada = "cancelado antes do envio"
        self._ids_processados = set()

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
            registrar_erro("Erro inesperado no disparo", e)
            for grupo in self.grupos:
                if grupo['id'] not in self._ids_processados:
                    self.pendentes.append({"grupo": grupo, "datas": self._datas_do_grupo(grupo),
                                           "erro": f"erro inesperado: {mensagens.explicar_erro(e)}"})

        self.finalizado.emit()

    async def _enviar_um(self, client, entity, nome_aluno, data_agendada):
        """Envia (ou agenda) a mensagem do aluno com todos os anexos e retorna o envio, no formato do
        histórico. Se parar no meio dos anexos, apaga o que já tinha saído: o grupo recebe tudo
        ou nada, e o reenvio não repete arquivos."""
        await self._esperar_rede()  # antes de ver a hora: a {saudacao} é a de quando a mensagem sai
        data = data_agendada.astimezone().replace(tzinfo=None) if data_agendada else datetime.now()
        mensagem = GroupManager.personalizar_mensagem_grupo(self.mensagem_template, nome_aluno, data)
        envio = {"data": data.isoformat(timespec="seconds"), "agendado": data_agendada is not None,
                 "ids": [], "edicao": None}
        try:
            for i, parte in enumerate(self._partes):
                if i:
                    await asyncio.sleep(0.7)
                criadas = await self._enviar_parte(client, entity, mensagem, i, data_agendada)
                envio["ids"] += [m.id for m in criadas]
                if parte and parte.legenda_em is not None and len(criadas) == len(parte.arquivos):
                    envio["edicao"] = criadas[parte.legenda_em].id
        except Exception as e:
            if envio["ids"]:
                await self._desfazer(client, entity, envio, e)
            raise
        if envio["edicao"] is None and envio["ids"]:
            envio["edicao"] = envio["ids"][0]
        return envio

    async def _desfazer(self, client, entity, envio, erro):
        """Apaga a parte que já tinha saído. Se não conseguir, guarda o envio incompleto em "erro"."""
        try:
            if envio["agendado"]:
                desfazer = mensagens.apagar_agendadas(client, entity, envio["ids"])
            else:
                desfazer = self._apagar(client, entity, envio["ids"])
            await conexao.acompanhar(self.telegram_client_manager, desfazer)
        except Exception as e:
            print(f"⚠️ Não foi possível desfazer o envio incompleto: {e!r}")
            envio["edicao"] = envio["edicao"] or envio["ids"][0]
            erro.envio_incompleto = envio

    @staticmethod
    async def _apagar(client, entity, ids):
        await client.delete_messages(entity, ids, revoke=True)

    async def _esperar_rede(self):
        while conexao.sem_rede(self.telegram_client_manager) and not self.cancelado:
            await asyncio.sleep(0.5)

    async def _enviar_acompanhado(self, client, entity, mensagem, indice, data_agendada):
        """Envia uma parte. Se a internet cair, espera ela voltar (ou o usuário cancelar)."""
        manager = self.telegram_client_manager
        await self._esperar_rede()
        if self.cancelado:
            raise EnvioCancelado()
        if data_agendada and data_agendada <= datetime.now(timezone.utc):
            raise ValueError("a data do agendamento passou antes de a mensagem ser agendada")
        try:
            return await conexao.acompanhar(
                manager, mensagens.enviar_parte(client, entity, mensagem, self._partes[indice],
                                                self._midias_prontas.get(indice), data_agendada,
                                                previa=self.previa),
                limite=None, cancelado=lambda: self.cancelado)
        except conexao.SemConexao as e:
            if self.cancelado:
                raise EnvioCancelado(e.talvez_entregue) from e
            raise

    async def _enviar_parte(self, client, entity, mensagem, indice, data_agendada):
        """Envia uma das partes da mensagem. Se o Telegram pedir para esperar, espera e tenta de novo."""
        from telethon import errors

        parte = self._partes[indice]
        esperas = 0
        while True:
            try:
                criadas = await self._enviar_acompanhado(client, entity, mensagem, indice, data_agendada)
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
                if indice not in self._midias_prontas:
                    raise
                del self._midias_prontas[indice]  # a referência venceu: envia os arquivos de novo

        if parte and indice not in self._midias_prontas:
            midias = [getattr(m, 'media', None) for m in criadas]
            if len(midias) == len(parte.arquivos) and all(midias):
                self._midias_prontas[indice] = midias
        return criadas

    async def _fixar(self, client, grupo, envio):
        """Fixa a mensagem enviada. Se não der, ela continua enviada: só fica anotado o motivo."""
        if mensagens.pode_fixar(grupo.get('entity')) is False:
            self.nao_fixados[grupo['id']] = "sua conta não tem permissão para fixar mensagens neste grupo"
            return
        try:
            await asyncio.sleep(0.5)
            await conexao.acompanhar(self.telegram_client_manager,
                                     mensagens.fixar(client, grupo['entity'], envio["edicao"]))
            envio["fixada"] = True
        except Exception as e:
            motivo = mensagens.explicar_erro(e)
            print(f"⚠️ Não foi possível fixar em {grupo['nome']}: {motivo}")
            self.nao_fixados[grupo['id']] = motivo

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

            erro = None
            duvida = False  # cancelado sem internet, sem saber se a última mensagem chegou
            datas_faltantes = []
            enviados = 0
            envios = self.registro.setdefault(grupo['id'], [])

            for k, data in enumerate(datas, 1):
                # A pausa vem antes da checagem: cancelar durante a pausa não pode enviar mais nada
                await self._aguardar_retomada()
                if self.cancelado:
                    break

                try:
                    envio = await self._enviar_um(client, grupo['entity'], nome_aluno, data)
                    if envio["ids"]:
                        envios.append(envio)
                        if self.fixar:
                            await self._fixar(client, grupo, envio)
                except EnvioCancelado as e:
                    if hasattr(e, "envio_incompleto"):
                        envios.append(e.envio_incompleto)
                    duvida = e.talvez_entregue
                    break
                except Exception as e:
                    incompleto = getattr(e, "envio_incompleto", None)
                    if incompleto:
                        envios.append(incompleto)
                    if isinstance(e, PeerFloodError):
                        # Conta limitada por excesso de envios: insistir só piora
                        self.motivo_parada = "o Telegram limitou os envios desta conta; tente mais tarde"
                        self.cancelado = True
                        e = self.motivo_parada
                    elif isinstance(e, mensagens.SESSAO_ENCERRADA):
                        self.motivo_parada = mensagens.explicar_erro(e)  # nenhum outro vai funcionar
                        self.cancelado = True
                    texto_erro = mensagens.explicar_erro(e) if isinstance(e, Exception) else e
                    if incompleto:
                        texto_erro += " (uma parte da mensagem chegou ao grupo)"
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
                self.pendentes.append({"grupo": grupo, "datas": datas[enviados:], "erro":
                                       "cancelado sem internet: a mensagem pode ter chegado; confira no grupo "
                                       "antes de reenviar" if duvida else self.motivo_parada})
            self._ids_processados.add(grupo['id'])

            if erro:
                self.falhas.append({"grupo": grupo, "datas": datas_faltantes, "erro": erro})
                self.mensagem_enviada.emit(grupo['nome'], nome_aluno, False, erro)
            elif enviados == por_grupo:
                self.mensagem_enviada.emit(grupo['nome'], nome_aluno, True, "")
                print(f"✓ Mensagem enviada para: {grupo['nome']}")

    def resultado(self):
        """Situação final de cada grupo, no formato do histórico (ver utils/historico.py)"""
        faltas = {f["grupo"]["id"]: f for f in self.falhas + self.pendentes}
        grupos = []
        for g in self.grupos:
            total = len(self._datas_do_grupo(g))
            falta = faltas.get(g["id"])
            grupos.append({
                "grupo_id": g["id"], "nome": g["nome"], "aluno": g.get("nome_aluno", ""),
                "enviados": total - (len(falta["datas"]) if falta else 0), "total": total,
                "erro": falta["erro"] if falta else "", "envios": list(self.registro.get(g["id"], [])),
                "apagado": False,
            })
            if g["id"] in self.nao_fixados:
                grupos[-1]["aviso"] = f"não foi fixada: {self.nao_fixados[g['id']]}"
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


class MainWindow(QWidget):
    """Janela principal do aplicativo"""

    logout_concluido = pyqtSignal()    # o AppController (main.py) volta para a tela de login
    _info_usuario = pyqtSignal(str)    # texto vindo da thread do Telegram
    _foto_usuario = pyqtSignal(bytes, str)  # foto de perfil (vazia se não houver) e iniciais do nome
    _atualizacao = pyqtSignal(dict)    # versão nova encontrada (vem de outra thread)
    _equipe_github = pyqtSignal(list)  # lista da equipe publicada no GitHub (vem de outra thread)
    _conexao = pyqtSignal(str)         # estado novo da conexão (vem da thread do Telegram)
    _sessao_encerrada = pyqtSignal()   # a conta foi desconectada deste app pelo Telegram

    def __init__(self, telegram_client, loop):
        super().__init__()
        estilo.carregar_fontes()  # Figtree / Caveat (não faz nada se já carregadas)
        print("=" * 60)
        print("MainWindow.__init__ INICIADO")
        print("=" * 60)

        self.telegram_client = telegram_client
        self.loop = loop
        self.thread_disparo = None
        self.thread_carregamento = None
        self.thread_teste = None
        self.thread_atualizacao = None       # download da versão nova ("Atualizar agora")
        self._bandeja = None                 # ícone na bandeja do Windows, criado no primeiro aviso
        self._ao_clicar_aviso = None         # o que o clique no aviso do Windows abre
        self._timer_bandeja = QTimer(self)   # tira o ícone da bandeja depois do aviso
        self._timer_bandeja.setSingleShot(True)
        self._timer_bandeja.timeout.connect(self._esconder_bandeja)
        self._esperando = {}                 # grupos esperando resposta, na última conferência
        self._respostas_abertas = False      # o painel "Esperando resposta" está aberto
        self.thread_copia = None             # cópia automática semanal dos dados
        self._copia_falha_avisada = False
        self.thread_historico = None         # edição ou exclusão de um disparo do histórico
        self.falhas_ultimo = []              # grupos que falharam no último disparo (para reenviar)
        self._params_ultimo_disparo = None   # mensagem/datas/anexos do último disparo
        self._modo_reenvio = False           # True enquanto roda um reenvio aos que falharam
        self._id_historico = None            # registro do último disparo no histórico
        self._fechar_sem_confirmar = False   # True ao sair da conta
        self._sessao_perdida_avisada = False
        self._apagar_dados_ao_sair = False
        self._nao_salvar = False             # True depois de apagar os dados ao sair
        self._erro_preferencias_avisado = False
        self._ano_inicial = None             # ano de filtro salvo, aplicado quando os anos carregarem
        self.todos_grupos = []
        self.grupos_filtrados = []  # grupos que passam nos filtros atuais
        self.anexos = []  # caminhos dos arquivos anexados (fotos, PDFs...)

        # Preferências salvas (preferencias.json, em %APPDATA%)
        self.prefs = preferencias.carregar()
        self.equipe = equipe.carregar()  # quem trabalha na escola, com a tag e o @ de cada um
        self.modelos = preferencias.carregar_modelos()  # modelos de mensagem (modelos.json, em %APPDATA%)
        try:
            historico.importar_ultimo_disparo()
        except (OSError, KeyError, TypeError) as e:
            registrar_erro("Não foi possível passar o último disparo para o histórico", e)
        historico.carregar()  # se não puder ser lido, o aviso aparece já na abertura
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

        # Carregar grupos (as informações do usuário vêm quando a conexão é confirmada)
        QTimer.singleShot(500, self.carregar_grupos_se_faltam)

        # Procurar versão nova no GitHub (assim que houver internet; ver ao_mudar_conexao)
        self._atualizacao.connect(self.ao_encontrar_atualizacao)
        self._atualizacao_verificada = False
        self._timer_buscas = QTimer(self)
        self._timer_buscas.timeout.connect(self._repetir_buscas)
        self._equipe_github.connect(self.ao_receber_equipe)
        self._equipe_aberta = False      # a tela Equipe está aberta
        self._equipe_pendente = None     # lista que chegou com a tela aberta

        # Conferir quem espera resposta, a partir de quando os grupos carregarem (ver ao_carregar_grupos)
        self.vigia = VigiaRespostas(self, self.telegram_client, self.loop, self._dados_do_vigia)
        self.vigia.conferido.connect(self.ao_conferir_respostas)

        # Acompanhar a conexão enquanto o app estiver aberto
        self._conexao.connect(self.ao_mudar_conexao)
        self._sessao_encerrada.connect(self.ao_perder_sessao)
        self.iniciar_monitor()

        QTimer.singleShot(600, self.mostrar_avisos_iniciais)
        # Cópia semanal: confere ao abrir e, para quem deixa o app aberto por dias, a cada 3 horas
        QTimer.singleShot(8000, self.verificar_copia_automatica)
        self._timer_copia = QTimer(self)
        self._timer_copia.timeout.connect(self.verificar_copia_automatica)
        self._timer_copia.start(3 * 60 * 60 * 1000)

        print("=" * 60)
        print("MainWindow.__init__ FINALIZADO")
        print("=" * 60)

    def _confirmar_fechar(self):
        caixa = QMessageBox(QMessageBox.Icon.Question, "Confirmar Saída", "Deseja realmente sair?",
                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        caixa.setDefaultButton(QMessageBox.StandardButton.No)
        sim = caixa.button(QMessageBox.StandardButton.Yes)
        sim.setProperty("tipo", "primario")  # amarelo
        sim.style().unpolish(sim)  # o estilo já tinha sido aplicado: refaz com a nova propriedade
        sim.style().polish(sim)
        return caixa.exec() == QMessageBox.StandardButton.Yes

    def closeEvent(self, event):
        """Sobrescrever evento de fechar para adicionar confirmação"""
        if self._fechar_sem_confirmar:
            event.accept()
            return

        if self._confirmar_fechar():
            print("Usuário confirmou saída")
            self.salvar_preferencias()  # garante que a seleção atual foi gravada
            self.vigia.parar()
            if self._em_andamento(self.thread_copia):  # não deixa a cópia pela metade
                self.thread_copia.wait(10000)
            if self._em_andamento(self.thread_atualizacao):  # download pela metade: desiste dele
                self.thread_atualizacao.cancelar()
                self.thread_atualizacao.wait(3000)
            event.accept()
        else:
            print("Saída cancelada - janela deve permanecer aberta")
            event.ignore()

    def fechar_sem_confirmar(self):
        """Fecha a janela depois do logout, que já foi confirmado"""
        self.vigia.parar()
        if self._em_andamento(self.thread_copia):  # não deixa a cópia pela metade
            self.thread_copia.wait(10000)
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
        layout_principal = QBoxLayout(QBoxLayout.Direction.TopToBottom)

        layout_principal.addWidget(self.criar_barra())

        # Conteúdo direto sem tabs
        conteudo = self.criar_tab_grupos()
        layout_principal.addWidget(conteudo, 1)

        self.setLayout(layout_principal)
        self._posicionar_barra()

        self.restaurar_filtros()  # filtros/ordenação salvos (se a opção "lembrar" estiver ligada)

        print("Interface da MainWindow criada com sucesso!")

    def criar_barra(self):
        """Barra de navegação, no alto ou na lateral (ver ui/barra.py)"""
        self.barra = barra = BarraNavegacao(self, self._avatar, **self.prefs["barra"])
        # Os botões continuam acessíveis pela janela, que é quem sabe o que cada um faz
        for nome in ("label_foto", "label_usuario", "check_manter_grupos", "botao_atualizacao", "botao_historico",
                     "botao_agendamentos", "botao_respostas", "botao_equipe", "botao_dados", "label_conexao", "botao_logout"):
            setattr(self, nome, getattr(barra, nome))

        self._foto_usuario.connect(barra.mostrar_foto)
        self._info_usuario.connect(barra.mostrar_usuario)
        self.check_manter_grupos.setChecked(self.prefs["manter_grupos_selecionados"])  # antes de conectar
        self.check_manter_grupos.toggled.connect(self.ao_alternar_manter_grupos)
        self.botao_atualizacao.clicked.connect(self.mostrar_atualizacao)
        self.botao_historico.clicked.connect(self.abrir_historico)
        self.botao_agendamentos.clicked.connect(self.abrir_agendamentos)
        self.botao_respostas.clicked.connect(self.abrir_respostas)
        self.botao_equipe.clicked.connect(self.abrir_equipe)
        self.botao_logout.clicked.connect(self.confirmar_logout)
        barra.acao_dados("Exportar dados...", "exportar", self.exportar_dados)
        barra.acao_dados("Importar dados...", "importar", self.importar_dados)
        barra.acao_dados("Cópia automática semanal...", "copia", self.configurar_copia_automatica)
        self.mostrar_estado_conexao(conexao.CONECTANDO)
        barra.montar()
        barra.posicao_mudou.connect(self._ao_mover_barra)
        return barra

    def _ao_mover_barra(self):
        self._posicionar_barra()
        self.prefs["barra"] = {"lateral": self.barra.lateral, "recolhida": self.barra.recolhida}
        self.salvar_preferencias()

    def _posicionar_barra(self):
        self.layout().setDirection(QBoxLayout.Direction.LeftToRight if self.barra.lateral
                                   else QBoxLayout.Direction.TopToBottom)

    # =============================================================================
    # CONEXÃO
    # =============================================================================

    ESTADOS_CONEXAO = {  # estado: (texto, cor do texto, fundo, explicação)
        conexao.CONECTADO: ("Conectado", estilo.SUCESSO_TEXTO, estilo.SUCESSO_FUNDO,
                            "O app está conectado ao Telegram"),
        conexao.CONECTANDO: ("Conectando...", estilo.ATENCAO_TEXTO, estilo.ATENCAO_FUNDO,
                             "Conectando ao Telegram"),
        conexao.SEM_INTERNET: ("Sem internet", estilo.VERMELHO_TEXTO, estilo.VERMELHO_FUNDO,
                               "Confira o Wi-Fi ou o cabo de rede. O app reconecta sozinho."),
        conexao.SEM_TELEGRAM: ("Sem acesso ao Telegram", estilo.VERMELHO_TEXTO, estilo.VERMELHO_FUNDO,
                               "Há internet, mas o Telegram não responde. Ele pode estar fora do ar ou "
                               "bloqueado nesta rede. O app reconecta sozinho."),
    }

    def iniciar_monitor(self):
        if not self.telegram_client or not self.loop:
            return
        self.telegram_client.monitor = conexao.MonitorConexao(self.telegram_client, self._conexao.emit)
        self.telegram_client.monitor.iniciar(self.loop)

    def mostrar_estado_conexao(self, estado):
        texto, cor, fundo, explicacao = self.ESTADOS_CONEXAO[estado]
        self.barra.mostrar_conexao(texto, cor, fundo, explicacao)

    def ao_mudar_conexao(self, estado):
        """Atualiza o indicador e, quando a conexão volta, refaz o que ficou faltando"""
        self.mostrar_estado_conexao(estado)
        self.adicionar_log(f"Conexão: {self.ESTADOS_CONEXAO[estado][0]}")
        ocupado = self._em_andamento(self.thread_disparo, self.thread_historico)

        if estado in (conexao.SEM_INTERNET, conexao.SEM_TELEGRAM):
            if self._em_andamento(self.thread_disparo):
                self.label_progresso.setText(
                    "📡 Sem conexão. O envio está parado e continua sozinho quando ela voltar; "
                    "mantenha o app aberto.")
            elif ocupado:
                self.label_progresso.setText("📡 Sem conexão. Esperando ela voltar...")
        elif estado == conexao.CONECTADO:
            if ocupado:
                self.label_progresso.setText("📡 Conexão restabelecida. Continuando...")
            self.carregar_grupos_se_faltam()
            self._buscar_info_usuario()  # também descobre se a sessão foi encerrada
            if not self._atualizacao_verificada:
                self._buscar_no_github()
                if not self._timer_buscas.isActive():
                    self._timer_buscas.start(self.PRIMEIRA_REPETICAO)

    # A versão nova e a lista da equipe são buscadas ao conectar e, com o app aberto, de novo nestes intervalos
    # (em ms): uma busca pode falhar ou cair logo depois da publicação, quando o GitHub ainda responde com a anterior
    PRIMEIRA_REPETICAO = 5 * 60_000
    DEMAIS_REPETICOES = 3 * 60 * 60_000

    def _buscar_no_github(self):
        self._atualizacao_verificada = True
        atualizacao.verificar_em_segundo_plano(self._atualizacao.emit)
        equipe.buscar_em_segundo_plano(self._equipe_github.emit)

    def _repetir_buscas(self):
        self._timer_buscas.setInterval(self.DEMAIS_REPETICOES)
        if conexao.sem_rede(self.telegram_client):
            self._atualizacao_verificada = False  # busca assim que a conexão voltar
        else:
            self._buscar_no_github()

    @staticmethod
    def _em_andamento(*threads):
        return any(t is not None and t.isRunning() for t in threads)

    def _avisar_sem_conexao(self):
        """Se não houver conexão, avisa e retorna True: a ação nem começa"""
        if not conexao.sem_rede(self.telegram_client):
            return False
        QMessageBox.warning(self, "Sem conexão",
                            conexao.explicar_estado(self.telegram_client.monitor.estado)
                            + "\n\nTente de novo quando o indicador no alto da tela mostrar \"Conectado\".")
        return True

    def ao_perder_sessao(self):
        """A conta foi desconectada pelo Telegram: só um novo login resolve"""
        if self._sessao_perdida_avisada or self._fechar_sem_confirmar:
            return
        self._sessao_perdida_avisada = True
        if self._confirmar("Sessão encerrada",
                           "O Telegram encerrou a sessão deste app (isso acontece, por exemplo, ao removê-lo em "
                           "Configurações > Dispositivos).\n\nÉ preciso entrar de novo para continuar. "
                           "Ir para a tela de login agora?"):
            self.fazer_logout(sessao_encerrada=True)

    def mostrar_avisos_iniciais(self):
        """Problemas encontrados ao ler os dados salvos (histórico, modelos, preferências)"""
        avisos = erros.retirar_avisos()
        if avisos:
            QMessageBox.warning(self, "Dados do app", "\n\n".join(avisos))

    # =============================================================================
    # ATUALIZAÇÃO DO APP
    # =============================================================================

    def ao_encontrar_atualizacao(self, dados):
        """Mostra o aviso na barra superior, sem interromper o que o usuário está fazendo"""
        self._dados_atualizacao = dados
        self.barra.mostrar_atualizacao(dados["versao"])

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
        automatica = INSTALADO and dados.get("instalador")
        if automatica:
            como = ("Clique em \"Atualizar agora\": o app baixa a versão nova, fecha, instala sozinho e "
                    "abre de novo em cerca de 1 minuto.\n\n")
        elif INSTALADO:
            como = ("Como atualizar:\n1. Baixe o instalador e feche o app.\n"
                    "2. Abra o arquivo baixado e siga as instruções.\n\n")
        else:
            como = ("Como atualizar:\n1. Baixe o .zip e feche o app.\n"
                    "2. Descompacte e substitua os arquivos da pasta do programa.\n"
                    "3. Abra o app de novo.\n\n")
        caixa.setInformativeText((f"Novidades:\n{novidades}\n\n" if novidades else "") + como
                                 + "Seu login, seus modelos e o histórico continuam salvos.")
        botao_agora = caixa.addButton("Atualizar agora", QMessageBox.ButtonRole.AcceptRole) if automatica else None
        botao_baixar = caixa.addButton("Baixar pelo navegador" if automatica else "Baixar",
                                       QMessageBox.ButtonRole.ActionRole if automatica
                                       else QMessageBox.ButtonRole.AcceptRole)
        caixa.addButton("Agora não", QMessageBox.ButtonRole.RejectRole)
        if botao_agora:
            caixa.setDefaultButton(botao_agora)
        caixa.exec()
        if botao_agora and caixa.clickedButton() is botao_agora:
            self.atualizar_agora()
        elif caixa.clickedButton() is botao_baixar:
            QDesktopServices.openUrl(QUrl(dados["url"]))

    def atualizar_agora(self):
        """Baixa o instalador (com andamento), confere e, se tudo der certo, fecha o app para instalar"""
        if self._em_andamento(self.thread_disparo, self.thread_historico) or getattr(self, "_ocupado", False):
            QMessageBox.information(self, "Atualizar agora",
                                    "Espere o envio ou a alteração em andamento terminar e tente de novo.")
            return
        dados = self._dados_atualizacao
        andamento = QProgressDialog(f"Baixando a versão {dados['versao']}...", "Cancelar", 0, 100, self)
        andamento.setWindowTitle("Atualizar agora")
        andamento.setWindowModality(Qt.WindowModality.WindowModal)
        andamento.setMinimumDuration(0)
        andamento.setAutoClose(False)
        andamento.setAutoReset(False)
        andamento.setValue(0)
        self.thread_atualizacao = BaixarAtualizacaoThread(dados["instalador"])
        self.thread_atualizacao.progresso.connect(
            lambda feito, total: (andamento.setValue(int(feito * 100 / total)),
                                  andamento.setLabelText(f"Baixando a versão {dados['versao']}... "
                                                         f"{feito / 1048576:.0f} de {total / 1048576:.0f} MB")))
        andamento.canceled.connect(self.thread_atualizacao.cancelar)
        self.thread_atualizacao.concluido.connect(lambda caminho, erro: self._ao_baixar_atualizacao(
            andamento, dados, caminho, erro))
        self.thread_atualizacao.start()

    def _ao_baixar_atualizacao(self, andamento, dados, caminho, erro):
        andamento.close()
        if erro == "cancelado":
            return
        if erro:
            resposta = QMessageBox.warning(
                self, "Atualizar agora", f"Não foi possível baixar a atualização: {erro}.\n\n"
                                         "Quer baixar pelo navegador?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes)
            if resposta == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl(dados["url"]))
            return
        if self._em_andamento(self.thread_disparo, self.thread_historico):  # começou durante o download
            QMessageBox.information(self, "Atualizar agora", "Um envio começou durante o download. "
                                    "Clique em atualizar de novo quando ele terminar.")
            return
        try:
            atualizacao.instalar(caminho, dados["instalador"]["sha256"])
        except (OSError, atualizacao.ArquivoDiferente) as e:
            registrar_erro("Não foi possível abrir o instalador", e)
            QMessageBox.warning(self, "Atualizar agora", f"Não foi possível abrir o instalador:\n{e}")
            return
        self.adicionar_log(f"⬆ Instalando a versão {dados['versao']}; o app abre de novo sozinho")
        self.salvar_preferencias()  # o rascunho e a seleção continuam na versão nova
        self.fechar_sem_confirmar()
        QApplication.quit()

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
        if self._nao_salvar:  # os dados acabaram de ser apagados, a pedido do usuário
            return
        manter = self.check_manter_grupos.isChecked()
        self.prefs["manter_grupos_selecionados"] = manter
        self.prefs["grupos_selecionados"] = list(self.ids_selecionados) if manter else []
        self.prefs["filtros"] = self.coletar_filtros() if manter else {}
        self.prefs["rascunho_mensagem"] = self.text_mensagem.toPlainText()  # sempre lembrado
        try:
            preferencias.salvar(self.prefs)
        except OSError as e:
            registrar_erro("Erro ao salvar preferências", e)
            if not self._erro_preferencias_avisado:  # é salvo a toda hora: avisa uma vez só
                self._erro_preferencias_avisado = True
                QMessageBox.warning(self, "Preferências", "Não foi possível salvar o rascunho e a seleção de "
                                    f"grupos. Eles serão perdidos ao fechar o app.\n\nMotivo: {e}")

    # =============================================================================
    # MÉTODOS DE LOGOUT
    # =============================================================================

    def confirmar_logout(self):
        """Confirma se usuário quer fazer logout"""
        if self._em_andamento(self.thread_disparo, self.thread_historico, self.thread_teste,
                              self.thread_carregamento):
            QMessageBox.warning(self, "Atenção", "Espere a operação em andamento terminar antes de sair.")
            return

        sair, apagar_dados = self._perguntar_saida()
        if sair:
            self.fazer_logout(apagar_dados=apagar_dados)

    def _perguntar_saida(self):
        """Retorna (quer sair, quer apagar também os dados deste computador)"""
        caixa = QMessageBox(
            QMessageBox.Icon.Question, "Sair da conta",
            "Deseja realmente sair?\n\nVocê precisará fazer login novamente."
            + ("\n\nVocê está sem conexão: não será possível encerrar a sessão no Telegram agora."
               if conexao.sem_rede(self.telegram_client) else ""),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        caixa.setTextFormat(Qt.TextFormat.PlainText)
        caixa.setDefaultButton(QMessageBox.StandardButton.No)
        apagar = QCheckBox("Apagar também os modelos, o histórico, a equipe e o rascunho deste computador")
        apagar.setToolTip("Marque se outra pessoa vai usar este computador. Não dá para desfazer.\n"
                          "As mensagens continuam no Telegram, e as cópias automáticas já feitas continuam na pasta.")
        caixa.setCheckBox(apagar)
        sair = caixa.exec() == QMessageBox.StandardButton.Yes
        if sair and apagar.isChecked() and not self._confirmar(
                "Apagar os dados", "Os modelos (com os anexos), o histórico de disparos, o rascunho, a equipe, as "
                "preferências e as palavras do corretor serão apagados deste computador. Não dá para desfazer.\n\n"
                "Se quiser guardar uma cópia, escolha Não e use \"Dados\" > \"Exportar dados\" antes.\n\n"
                "Apagar e sair?"):
            return False, False
        return sair, sair and apagar.isChecked()

    def fazer_logout(self, sessao_encerrada=False, apagar_dados=False):
        """Encerra a sessão no Telegram (em segundo plano) e depois conclui a saída"""
        self._apagar_dados_ao_sair = apagar_dados
        self._timer_copia.stop()  # depois de sair, esta janela não faz mais cópias
        self._timer_buscas.stop()
        self.vigia.parar()
        self._esconder_bandeja()
        self.salvar_preferencias()
        self.setEnabled(False)
        self.barra.mostrar_saindo()
        monitor = getattr(self.telegram_client, "monitor", None)
        sem_rede = conexao.sem_rede(self.telegram_client)
        if monitor:
            monitor.parar()  # não pode reconectar no meio da saída

        async def encerrar():
            if sem_rede:
                await self.telegram_client.desconectar()
                return False
            try:
                return await asyncio.wait_for(self.telegram_client.encerrar_sessao(), 15)
            except (OSError, asyncio.TimeoutError):
                await self.telegram_client.desconectar()  # libera o arquivo da sessão
                return False

        self.thread_logout = TarefaThread(self.telegram_client, self.loop, encerrar)
        self.thread_logout.concluida.connect(
            lambda encerrada, erro: self._concluir_logout(sessao_encerrada or bool(encerrada)))
        self.thread_logout.start()

    def _concluir_logout(self, encerrada):
        """Apaga os dados de acesso e volta para a tela de login"""
        from config import apagar_dados_pessoais, arquivos_de_acesso

        self.setEnabled(True)
        nao_removidos = []
        for caminho in arquivos_de_acesso():
            try:
                os.remove(caminho)
            except FileNotFoundError:
                pass
            except OSError as e:
                print(f"⚠️ Erro ao remover {caminho}: {e}")
                nao_removidos.append(caminho)

        if self._apagar_dados_ao_sair:
            if self._em_andamento(self.thread_copia):  # ela grava as preferências ao terminar
                self.thread_copia.wait(10000)
            self._nao_salvar = True
            self._timer_salvar.stop()
            nao_removidos += apagar_dados_pessoais()
            corretor.esquecer_pessoais()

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
                me = await conexao.acompanhar(self.telegram_client, self.telegram_client.client.get_me())
                if me is None:  # o Telegram não reconhece mais a sessão
                    self._sessao_encerrada.emit()

                if me:
                    nome = f"{me.first_name or ''} {me.last_name or ''}".strip()
                    telefone = formatar_telefone(me.phone)
                    username = f"@{me.username}" if me.username else ""

                    # Priorizar telefone
                    if telefone:
                        texto = f"{nome} • 📱 {telefone}"
                    elif username:
                        texto = f"{nome} • {username}"
                    else:
                        texto = nome

                    self._info_usuario.emit(texto)  # a tela só pode ser alterada na thread principal
                    iniciais = "".join(p[0] for p in nome.split()[:2]).upper()
                    try:
                        foto = await conexao.acompanhar(
                            self.telegram_client,
                            self.telegram_client.client.download_profile_photo(me, file=bytes))
                    except Exception as e:
                        print(f"⚠️ Não foi possível baixar a foto de perfil: {e!r}")
                        foto = None
                    self._foto_usuario.emit(foto or b"", iniciais)
        except Exception as e:
            print(f"⚠️ Erro ao buscar info do usuário: {e!r}")  # tenta de novo quando a conexão voltar

    def _avatar(self, dados, iniciais, tamanho):
        """Foto redonda; sem foto, um círculo amarelo com as iniciais (ou um boneco, antes de saber o nome)"""
        escala = self.devicePixelRatioF() or 1
        lado = round(tamanho * escala)
        resultado = QPixmap(lado, lado)
        resultado.fill(Qt.GlobalColor.transparent)
        foto = QPixmap()
        if dados:
            foto.loadFromData(dados)
        pintor = QPainter(resultado)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        circulo = QPainterPath()
        circulo.addEllipse(0, 0, lado, lado)
        pintor.setClipPath(circulo)
        if not foto.isNull():
            foto = foto.scaled(lado, lado, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                               Qt.TransformationMode.SmoothTransformation)
            pintor.drawPixmap((lado - foto.width()) // 2, (lado - foto.height()) // 2, foto)
        else:
            pintor.fillRect(0, 0, lado, lado, QColor(estilo.AMARELO))
            pintor.setPen(QColor(estilo.FUNDO))
            fonte = QFont(self.font())
            fonte.setBold(True)
            fonte.setPixelSize(round(lado * (0.4 if iniciais else 0.5)))
            pintor.setFont(fonte)
            pintor.drawText(0, 0, lado, lado, Qt.AlignmentFlag.AlignCenter, iniciais or "👤")
        pintor.end()
        resultado.setDevicePixelRatio(escala)
        return resultado

    def criar_tab_grupos(self):
        """Cria tab de disparo em grupos"""
        widget = AreaDeEnvio(self._ajustar_a_largura)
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

    # Abaixo destas larguras (em pixels), as duas colunas não cabem como estão. Acontece com a barra na lateral
    # em telas de 1366 (a primeira) e de 1280 (a segunda)
    LARGURA_COMPACTA = 1180
    LARGURA_EMPILHADA = 1085

    def _ajustar_a_largura(self, largura):
        """Em janelas estreitas, encurta o "Recarregar" e, se ainda faltar espaço, os botões de modelo, e põe o preview em cima do
        agendamento em vez de ao lado. Sem isso, a coluna da mensagem ficaria cortada à direita."""
        self.botao_recarregar.setText("🔄" if largura < self.LARGURA_COMPACTA else "🔄 Recarregar")
        empilhar = largura < self.LARGURA_EMPILHADA
        self._linha_inferior.setDirection(
            QBoxLayout.Direction.TopToBottom if empilhar else QBoxLayout.Direction.LeftToRight)
        self.botao_salvar_modelo.setText("💾 Salvar" if empilhar else "💾 Salvar como modelo")
        self.botao_excluir_modelo.setText("🗑 Excluir" if empilhar else "🗑 Excluir modelo")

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
        layout_linha.setSpacing(4)

        self.combo_tipo = QComboBox()
        self.combo_tipo.addItems(["Todos", "Administrativo", "Estratégia", "Pedagógico", "Redação e Português"])
        self.combo_tipo.currentTextChanged.connect(self.aplicar_filtros)

        self.combo_modalidade = QComboBox()
        self.combo_modalidade.addItems(["Todos", "AE", "AR", "AE + AR"])
        self.combo_modalidade.currentTextChanged.connect(self.aplicar_filtros)

        self.combo_ano = QComboBox()
        self.combo_ano.addItem("Todos")
        self.combo_ano.currentTextChanged.connect(self.aplicar_filtros)

        deixar_encolher(self.combo_tipo, 80)
        deixar_encolher(self.combo_modalidade, 84)
        deixar_encolher(self.combo_ano, 84)
        self.combo_tipo.view().setMinimumWidth(190)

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
                layout_linha.addSpacing(4)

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
        self.botao_recarregar.setToolTip("Recarregar a lista de grupos")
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

    def mostrar_menu_equipe(self):
        """Lista da equipe: escolher uma pessoa põe a tag dela na mensagem"""
        menu = QMenu(self)
        for p in self.equipe:
            menu.addAction(f"{{{p['tag']}}}   @{p['usuario']}",
                           lambda tag=p["tag"]: self._inserir_tag(tag))
        if self.equipe:
            menu.addSeparator()
        menu.addAction("{saudacao}   Bom dia, boa tarde ou boa noite", lambda: self._inserir_tag("saudacao"))
        menu.addSeparator()
        menu.addAction("Gerenciar a equipe...", self.abrir_equipe)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(self.botao_marcar.mapToGlobal(self.botao_marcar.rect().bottomLeft()))

    def _inserir_tag(self, tag):
        self.text_mensagem.textCursor().insertText(f"{{{tag}}}")
        self.text_mensagem.setFocus()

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
        dica = QLabel("💡 Use {nome} para o aluno e {saudacao} para bom dia/tarde/noite")
        dica.setToolTip("{nome} vira o nome do aluno.\n{saudacao} vira bom dia, boa tarde ou boa noite, "
                        "conforme a hora em que a mensagem chega.")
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

        self.botao_marcar = QPushButton("@")
        self.botao_marcar.setToolTip("Marcar alguém da equipe da escola ou pôr a saudação do horário")
        self.botao_marcar.setFixedSize(34, 34)
        self.botao_marcar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.botao_marcar.setStyleSheet(
            "QPushButton { padding: 0px; font-size: 15px; font-weight: bold; "
            "min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; }")
        self.botao_marcar.clicked.connect(self.mostrar_menu_equipe)
        layout_formatacao.addWidget(self.botao_marcar)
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
        self.combo_modelos.setToolTip("Escolha um modelo para usar o texto e os anexos dele")
        self.combo_modelos.activated.connect(self.ao_escolher_modelo)  # só quando o usuário escolhe
        deixar_encolher(self.combo_modelos, 100)
        self.combo_modelos.view().setMinimumWidth(260)
        layout_modelos.addWidget(self.combo_modelos, 1)

        estilo_botao_modelo = "QPushButton { padding: 6px 8px; }"

        self.botao_salvar_modelo = QPushButton("💾 Salvar como modelo")
        self.botao_salvar_modelo.setToolTip("Guarda o texto atual da mensagem e os arquivos anexados como um modelo")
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
        # Palavras com erro ficam sublinhadas; sugestões no botão direito do mouse
        corretor_ui.ativar(self.text_mensagem)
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

        self.botao_anexar = QPushButton("📎 Anexar arquivos")
        self.botao_anexar.setToolTip("Imagens, PDF, Word, planilhas... Fotos vão como foto; o resto, como arquivo")
        self.botao_anexar.clicked.connect(self.anexar_arquivos)
        layout_anexo.addWidget(self.botao_anexar)

        self.botao_limpar_anexos = QPushButton("🗑 Remover todos")
        self.botao_limpar_anexos.clicked.connect(self.limpar_anexos)
        self.botao_limpar_anexos.setEnabled(False)
        layout_anexo.addWidget(self.botao_limpar_anexos)

        layout.addLayout(layout_anexo)

        self.label_anexos = QLabel("Nenhum arquivo anexado")
        self.label_anexos.setWordWrap(True)
        self.label_anexos.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-size: 12px; font-style: italic;")
        layout.addWidget(self.label_anexos)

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
        linha_inferior = self._linha_inferior = QHBoxLayout()  # empilhada em janelas estreitas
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
        self._timer_saudacao = QTimer(self)  # a {saudacao} do preview muda com a hora
        self._timer_saudacao.timeout.connect(self._timer_preview.start)
        self._timer_saudacao.start(60_000)
        self._timer_preview.start()  # com a tela pronta: o preview depende do agendamento

        self.botao_enviar_teste = QPushButton("🧪 Enviar teste para mim")
        self.botao_enviar_teste.setToolTip(
            "Envia a mensagem (com anexos e formatação) para as suas Mensagens Salvas no Telegram, "
            "como ela chegaria no grupo"
        )
        self.botao_enviar_teste.setStyleSheet("QPushButton { padding: 10px 8px; }")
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
        self.datetime_edit.dateTimeChanged.connect(lambda _: self._timer_preview.start())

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

        # Opções do envio
        grupo_opcoes = QGroupBox("⚙️ Opções do envio")
        layout_opcoes_envio = QVBoxLayout(grupo_opcoes)
        self.check_fixar = QCheckBox("📌 Fixar a mensagem nos grupos")
        self.check_fixar.setToolTip(
            "Depois de enviar, fixa a mensagem no topo de cada grupo, sem notificar os participantes.\n"
            "Sua conta precisa ter permissão para fixar mensagens no grupo (normalmente, ser administrador).")
        self.check_sem_previa = QCheckBox("🔗 Sem prévia de links")
        self.check_sem_previa.setToolTip(
            "Os links da mensagem continuam funcionando, mas sem o quadro com imagem e título do site "
            "que o Telegram coloca embaixo.\nNão muda nada em mensagens com anexo.")
        layout_opcoes_envio.addWidget(self.check_fixar)
        layout_opcoes_envio.addWidget(self.check_sem_previa)
        coluna_direita.addWidget(grupo_opcoes)
        # Mensagem agendada só existe no grupo na hora do envio: não dá para fixá-la antes
        self.radio_agendado.toggled.connect(self._ajustar_opcao_fixar)
        self.radio_agendado.toggled.connect(lambda _: self._timer_preview.start())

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
        for m in self.modelos:
            self.combo_modelos.addItem(f"{m['nome']}  📎 {len(m['anexos'])}" if m["anexos"] else m["nome"],
                                       m["nome"])
        if selecionar:
            indice = self.combo_modelos.findData(selecionar)
            self.combo_modelos.setCurrentIndex(indice if indice >= 0 else 0)
        self.combo_modelos.blockSignals(False)

    def ao_escolher_modelo(self, indice):
        """Coloca na tela o texto e os anexos do modelo escolhido"""
        if indice <= 0:
            return

        modelo = self.modelos[indice - 1]
        atual = self.text_mensagem.toPlainText().strip()

        # Os anexos de um modelo escolhido antes saem junto com ele. Os que o usuário anexou só
        # são trocados se este modelo tiver os seus.
        proprios = [a for a in self.anexos if not preferencias.eh_anexo_de_modelo(a)]

        # Não apagar em silêncio um texto ou anexo que ainda não foi guardado
        trocas = []
        if atual and atual != modelo["texto"].strip():
            trocas.append("o texto atual da mensagem")
        if modelo["anexos"] and proprios:
            trocas.append("os arquivos anexados")
        if trocas:
            resposta = QMessageBox.question(
                self,
                "Usar modelo",
                f"Substituir {' e '.join(trocas)} pelo modelo \"{modelo['nome']}\"?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if resposta != QMessageBox.StandardButton.Yes:
                self.combo_modelos.setCurrentIndex(0)
                return

        self.text_mensagem.setPlainText(modelo["texto"])
        self.anexos = list(modelo["anexos"] or proprios)
        self.atualizar_anexos()
        self.adicionar_log(f"📄 Modelo \"{modelo['nome']}\" carregado")

    def salvar_modelo(self):
        """Guarda como modelo o texto atual da mensagem e uma cópia dos arquivos anexados"""
        texto = self.text_mensagem.toPlainText().strip()
        if not texto and not self.anexos:
            QMessageBox.warning(self, "Atenção",
                                "Digite o texto da mensagem ou anexe um arquivo antes de salvar como modelo.")
            return
        problema = mensagens.problema_nos_anexos(self.anexos)
        if problema:
            QMessageBox.warning(self, "Anexos", problema)
            return

        nome_sugerido = self.combo_modelos.currentData() or ""
        nome, ok = QInputDialog.getText(self, "Salvar modelo", "Nome do modelo:", text=nome_sugerido)
        nome = nome.strip()
        if not ok or not nome:
            return

        existente = next((m for m in self.modelos if m["nome"].casefold() == nome.casefold()), None)
        if existente:
            resposta = QMessageBox.question(
                self,
                "Substituir modelo",
                f"Já existe um modelo chamado \"{existente['nome']}\". Substituir o texto e os anexos dele?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return
            nome = existente["nome"]

        try:
            novo = {"nome": nome, "texto": texto, "anexos": preferencias.copiar_anexos_modelo(self.anexos)}
            modelos = [m for m in self.modelos if m is not existente] + [novo]
            modelos.sort(key=lambda m: chave_ordenacao_texto(m["nome"]))
            preferencias.salvar_modelos(modelos)
        except OSError as e:
            QMessageBox.warning(self, "Erro", f"Não foi possível salvar o modelo:\n{e}")
            return

        self.modelos = modelos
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

    def texto_com_equipe(self):
        """O texto da caixa com as tags da equipe já trocadas pelos @ (o {nome} continua)"""
        return equipe.trocar_tags(self.text_mensagem.toPlainText().strip(), self.equipe)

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
            self.texto_com_equipe(), max(nomes, key=len, default="Nome"),
            datetime(2000, 1, 1, 12))  # "boa tarde": a saudação mais longa, já que a hora pode mudar
        texto, _ = markdown.parse(texto)
        # O Telegram conta em unidades UTF-16 (a maioria dos emojis vale 2)
        return (len(texto.encode("utf-16-le")) // 2,
                self.LIMITE_LEGENDA if self.anexos else self.LIMITE_TEXTO)

    def atualizar_contador(self):
        """Mostra os caracteres usados e avisa quando passa do limite"""
        if hasattr(self, "_timer_preview"):  # não existe ainda durante a montagem da tela
            self._timer_preview.start()  # o preview depende das mesmas coisas que o contador
        n, limite = self.contar_caracteres()
        texto = f"{n} / {limite} caracteres" + (" (legenda de anexo)" if self.anexos else "")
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

    def carregar_grupos_se_faltam(self):
        if not self.todos_grupos and not self._em_andamento(self.thread_carregamento):
            self.carregar_grupos_inicial()

    def carregar_grupos_inicial(self):
        """Carrega grupos do Telegram"""
        print("=" * 60)
        print("carregar_grupos_inicial() CHAMADO!")
        print("=" * 60)

        print(f"Cliente: {self.telegram_client}")

        self.label_contagem.setText("⏳ Carregando grupos...")
        self.botao_recarregar.setEnabled(False)
        self.lista_grupos.clear()

        self.adicionar_log("Carregando grupos do Telegram...")

        print("Criando CarregarGruposThread...")
        # Usar thread normal
        self.thread_carregamento = CarregarGruposThread(self.telegram_client, self.loop)
        self.thread_carregamento.concluido.connect(self.ao_carregar_grupos)
        self.thread_carregamento.erro.connect(self.ao_erro_carregar_grupos)

        print("Iniciando thread...")
        self.thread_carregamento.start()
        print("Thread iniciada!")
        print("=" * 60)

    def ao_carregar_grupos(self, grupos):
        """Callback quando grupos são carregados"""
        if self.todos_grupos and not self.check_manter_grupos.isChecked():
            self.ids_selecionados.clear()  # com "lembrar" ligado, a seleção sobrevive ao recarregar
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
        self.vigia.agendar(3000)

    def ao_erro_carregar_grupos(self, erro):
        """Callback quando há erro ao carregar"""
        self.botao_recarregar.setEnabled(True)
        self.adicionar_log(f"❌ Erro ao carregar grupos: {erro}")
        if self.todos_grupos:
            self.aplicar_filtros()  # mantém a lista que já estava na tela
        elif conexao.sem_rede(self.telegram_client):
            self.label_contagem.setText("📡 Sem conexão. Os grupos serão carregados quando ela voltar.")
            return
        else:
            self.label_contagem.setText("❌ Os grupos não foram carregados. Clique em Recarregar.")
        QMessageBox.warning(self, "Grupos", f"Não foi possível carregar os grupos: {erro}.\n\n"
                                            "Clique em Recarregar para tentar de novo.")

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

    def _hora_de_chegada(self):
        """Quando a mensagem da tela chegaria: no horário agendado ou agora"""
        if self.radio_agendado.isChecked():
            return self.datetime_edit.dateTime().toPyDateTime()
        return datetime.now()

    def atualizar_preview(self):
        """Mostra a mensagem como ela chega no primeiro grupo selecionado"""
        template = self.texto_com_equipe()
        selecionados = self.obter_grupos_selecionados()

        if selecionados:
            self.label_preview_grupo.setText(f"Em: {selecionados[0]['nome']}")
            nome_aluno = selecionados[0].get('nome_aluno', '')
        else:
            self.label_preview_grupo.setText("Exemplo (nenhum grupo selecionado)")
            nome_aluno = "Nome"

        partes, fotos, arquivos = [], [], []
        if self.anexos:
            fotos = [a for a in self.anexos if mensagens.eh_foto(a)]
            if fotos:
                partes.append(f"🖼 {len(fotos)} foto(s)")
            arquivos = [f"📄 {html.escape(os.path.basename(a))}" for a in self.anexos if a not in fotos]
        if template:
            partes.append(telegram_para_html(GroupManager.personalizar_mensagem_grupo(
                template, nome_aluno, self._hora_de_chegada())))
        # O texto acompanha as fotos e os arquivos vêm em seguida; sem fotos, fica embaixo dos arquivos
        partes = partes + arquivos if fotos else arquivos + partes
        self.label_preview.setText("<br>".join(partes) or "<i>Digite a mensagem para ver o preview</i>")

    # =============================================================================
    # ANEXAR IMAGENS
    # =============================================================================

    LADO_MINIATURA = 84
    LARGURA_CARTAO_ARQUIVO = 170

    def anexar_arquivos(self):
        """Abre diálogo para escolher arquivos, que se somam aos já anexados"""
        arquivos, _ = QFileDialog.getOpenFileNames(
            self,
            "Selecionar arquivos",
            "",
            "Todos os arquivos (*);;Imagens (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;PDF (*.pdf)"
        )
        novos = [a for a in arquivos if a not in self.anexos]
        if novos:
            # Sempre uma lista nova: um disparo em andamento usa a anterior
            self.anexos = self.anexos + novos
            self.atualizar_anexos()
            self.adicionar_log(f"📎 {len(novos)} arquivo(s) anexado(s)")

    def remover_anexo(self, caminho):
        """Remove um dos arquivos anexados"""
        self.anexos = [c for c in self.anexos if c != caminho]
        self.atualizar_anexos()

    def limpar_anexos(self):
        """Remove todos os arquivos anexados"""
        self.anexos = []
        self.atualizar_anexos()
        self.adicionar_log("🗑 Anexos removidos")

    def atualizar_anexos(self):
        """Atualiza as miniaturas e a contagem de anexos"""
        self.atualizar_contador()  # com anexo, o limite é o de legenda
        n = len(self.anexos)
        texto = f"📎 {n} arquivo(s)" if n else "Nenhum arquivo anexado"
        if len(mensagens.separar_partes(self.anexos)) > 1:
            texto += (" • chegam em mais de uma mensagem (o Telegram não junta fotos com arquivos "
                      f"e aceita até {mensagens.ITENS_POR_ALBUM} por vez)")
        self.label_anexos.setText(texto)
        self.botao_limpar_anexos.setEnabled(n > 0)

        faixa = QWidget()
        faixa.setProperty("transparente", True)
        layout = QHBoxLayout(faixa)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for caminho in self.anexos:
            layout.addWidget(self._criar_miniatura(caminho), 0, Qt.AlignmentFlag.AlignTop)
        layout.addStretch(1)
        self.faixa_miniaturas.setWidget(faixa)  # o Qt descarta a faixa anterior
        self.faixa_miniaturas.setVisible(n > 0)

    def _criar_miniatura(self, caminho):
        """Miniatura da imagem (ou cartão com o nome do arquivo) com um botão "x" para remover"""
        lado = self.LADO_MINIATURA
        largura = lado
        nome = os.path.basename(caminho)
        miniatura = QLabel()
        miniatura.setAlignment(Qt.AlignmentFlag.AlignCenter)
        miniatura.setToolTip(nome)
        miniatura.setStyleSheet(
            f"QLabel {{ background-color: {estilo.CARD}; border: 1px solid {estilo.BORDA}; "
            "border-radius: 8px; font-size: 12px; }")

        # Já lê reduzida, para fotos grandes não pesarem na memória
        imagem = None
        if caminho.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")):
            leitor = QImageReader(caminho)
            leitor.setAutoTransform(True)  # respeita a rotação das fotos de celular
            tamanho = leitor.size()
            if tamanho.isValid():
                leitor.setScaledSize(
                    tamanho.scaled(QSize(lado - 4, lado - 4), Qt.AspectRatioMode.KeepAspectRatio))
            imagem = leitor.read()
        if imagem is None or imagem.isNull():
            largura = self.LARGURA_CARTAO_ARQUIVO
            miniatura.ensurePolished()  # para medir o nome com a fonte do estilo
            curto = miniatura.fontMetrics().elidedText(nome, Qt.TextElideMode.ElideMiddle, largura - 20)
            miniatura.setTextFormat(Qt.TextFormat.PlainText)
            miniatura.setText(f"📄\n{curto}")
        else:
            miniatura.setPixmap(QPixmap.fromImage(imagem))
        miniatura.setFixedSize(largura, lado)

        remover = QPushButton("×", miniatura)
        remover.setToolTip("Remover este arquivo")
        remover.setCursor(Qt.CursorShape.PointingHandCursor)
        remover.setStyleSheet(
            f"QPushButton {{ background-color: {estilo.VERMELHO}; color: #ffffff; border: none; padding: 0px; "
            "border-radius: 10px; font-size: 14px; min-width: 20px; max-width: 20px; "
            "min-height: 20px; max-height: 20px; }")
        remover.move(largura - 23, 3)
        # Adiado: remover recria as miniaturas, e este botão não pode sumir durante o próprio clique
        remover.clicked.connect(lambda: QTimer.singleShot(0, lambda: self.remover_anexo(caminho)))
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

    def _escolher(self, icone, titulo, texto, opcoes):
        """Pergunta com botões próprios, além de "Voltar" (o padrão).
        Retorna o texto do botão clicado, ou None se o usuário voltou."""
        caixa = QMessageBox(icone, titulo, texto, QMessageBox.StandardButton.NoButton, self)
        caixa.setTextFormat(Qt.TextFormat.PlainText)
        botoes = [caixa.addButton(opcao, QMessageBox.ButtonRole.ActionRole) for opcao in opcoes]
        voltar = caixa.addButton("Voltar", QMessageBox.ButtonRole.RejectRole)
        caixa.setDefaultButton(voltar)
        caixa.setEscapeButton(voltar)
        for botao in botoes:  # sem isso, a caixa encolhe os botões e corta os textos
            botao.ensurePolished()
            botao.setMinimumWidth(botao.sizeHint().width())
        caixa.exec()
        return next((opcao for botao, opcao in zip(botoes, opcoes) if caixa.clickedButton() is botao), None)

    def conferir_repetidos(self, selecionados, mensagem):
        """Avisa quando algum grupo recebeu esta mesma mensagem há pouco tempo (ou já a tem
        agendada). Retorna os grupos para os quais enviar ([] = desistiu)."""
        ids = historico.grupos_com_mensagem(mensagem, self.anexos)
        novos = [g for g in selecionados if g['id'] not in ids]
        repetidos = [g for g in selecionados if g['id'] in ids]
        if not repetidos:
            return selecionados

        nomes = "\n".join(f"• {g['nome']}" for g in repetidos[:8])
        if len(repetidos) > 8:
            nomes += f"\n… e mais {len(repetidos) - 8}"
        so_novos = f"Só os outros {len(novos)}" if len(novos) > 1 else "Só o outro"
        todos = "Todos mesmo assim"
        escolha = self._escolher(
            QMessageBox.Icon.Warning, "Mensagem repetida",
            f"{len(repetidos)} de {len(selecionados)} grupo(s) já receberam esta mesma mensagem nos últimos "
            f"2 dias, ou já estão com ela agendada:\n\n{nomes}\n\nPara quem você quer enviar?",
            [so_novos, todos] if novos else [todos])
        if escolha == todos:
            return selecionados
        return novos if escolha == so_novos else []

    def iniciar_disparo(self):
        """Inicia disparo em grupos (imediato ou agendado via Telegram)"""
        selecionados = self.obter_grupos_selecionados()
        if not selecionados:
            QMessageBox.warning(self, "Atenção", "Selecione pelo menos um grupo")
            return
        if self._avisar_sem_conexao():
            return

        # Daqui em diante (envio, reenvio e histórico), o texto já leva os @ da equipe
        mensagem = self.texto_com_equipe()
        if not mensagem and not self.anexos:
            QMessageBox.warning(self, "Atenção", "Digite uma mensagem ou anexe pelo menos um arquivo")
            return

        problema = mensagens.problema_nos_anexos(self.anexos)
        if problema:
            QMessageBox.warning(self, "Anexos", problema)
            return

        caracteres, limite = self.contar_caracteres()
        if caracteres > limite:
            resposta = QMessageBox.question(
                self, "Mensagem muito longa",
                f"A mensagem tem {caracteres} caracteres e o limite comum do Telegram é {limite}"
                f"{' para texto com anexo' if self.anexos else ''}.\n\n"
                "O envio provavelmente será recusado. Continuar mesmo assim?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if resposta != QMessageBox.StandardButton.Yes:
                return

        if self.radio_imediato.isChecked() and not self._perguntar_horario():
            return

        # Determinar se é agendado e montar as datas (uma por envio)
        schedule_dates = None
        datas_locais = []
        data_fmt = None

        if self.radio_agendado.isChecked():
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

        selecionados = self.conferir_repetidos(selecionados, mensagem)
        if not selecionados:
            return

        # Montar texto de confirmação, com o começo da mensagem para conferência
        trecho = mensagem if len(mensagem) <= 250 else mensagem[:250].rstrip() + "…"
        linhas = trecho.split("\n")
        if len(linhas) > 8:
            trecho = "\n".join(linhas[:8]) + "\n…"
        resumo = GroupManager.formatar_resumo_grupos(selecionados)
        total_mensagens = len(selecionados) * envios_por_grupo
        tempo_estimado = MessageController.calcular_tempo_estimado(total_mensagens, INTERVALO_MEDIO)

        outros = f"\n• Outros: {resumo['outro']}" if resumo['outro'] else ""

        info_anexos = ""
        if self.anexos:
            nomes = [os.path.basename(a) for a in self.anexos]
            info_anexos = f"\n📎 {len(nomes)} anexo(s): " + ", ".join(nomes[:4])
            if len(nomes) > 4:
                info_anexos += f" e mais {len(nomes) - 4}"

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
                f"📅 {'Primeiro envio' if repete else 'Data/Hora'}: {data_fmt}{info_repeticao}{info_anexos}\n\n"
                "⚠️ O Telegram enviará automaticamente no horário — o app pode ser fechado após confirmar.\n"
            )
        else:
            cabecalho = f"Deseja enviar mensagem para {len(selecionados)} grupo(s)?{info_anexos}\n"
        fixar = self.check_fixar.isChecked() and not schedule_dates
        sem_previa = self.check_sem_previa.isChecked()
        opcoes = [t for t, ativo in (("📌 Fixar a mensagem nos grupos", fixar),
                                     ("🔗 Sem prévia de links", sem_previa)) if ativo]
        if opcoes:
            cabecalho += "\n".join(opcoes) + "\n"
        if fixar:
            sem_permissao = [g for g in selecionados if mensagens.pode_fixar(g.get('entity')) is False]
            if sem_permissao:
                nomes = "\n".join(f"   • {g['nome']}" for g in sem_permissao[:6])
                if len(sem_permissao) > 6:
                    nomes += f"\n   … e mais {len(sem_permissao) - 6}"
                quantos = ("em nenhum dos grupos" if len(sem_permissao) == len(selecionados)
                           else f"em {len(sem_permissao)} grupo(s)")
                cabecalho += (f"⚠️ Sua conta não tem permissão para fixar {quantos}. A mensagem será "
                              f"enviada, mas não fixada:\n{nomes}\n")
        if REGEX_SAUDACAO.search(mensagem):
            cabecalho += (f"👋 Saudação: {saudacao(datas_locais[0] if schedule_dates else datetime.now())}"
                          + ("" if schedule_dates else " (acompanha a hora em que cada mensagem sai)") + "\n")
        desconhecidas = equipe.tags_desconhecidas(mensagem)
        if desconhecidas:
            cabecalho += (f"⚠️ {', '.join(desconhecidas[:6])} não corresponde a ninguém da equipe e vai aparecer "
                          "assim mesmo na mensagem.\n")
        suspeitas = self._palavras_suspeitas(mensagem)
        if suspeitas:
            lista = ", ".join(suspeitas[:8]) + (f" e mais {len(suspeitas) - 8}" if len(suspeitas) > 8 else "")
            cabecalho += f"✏️ Confira a ortografia: {lista}\n"

        texto_confirmacao = f"""{cabecalho}
Mensagem:
{trecho or "(só anexos, sem texto)"}

Resumo:
• Administrativos: {resumo['administrativo']}
• Estratégia: {resumo['estrategia']}
• Pedagógicos: {resumo['pedagogico']}
• Redação e Português: {resumo['redacao']}{outros}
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
            "anexos": list(self.anexos),
            "fixar": fixar,
            "previa": not sem_previa,
        }
        self._modo_reenvio = False

        # Iniciar thread passando schedule_dates (None = imediato) e anexos
        self.thread_disparo = DisparoGruposThread(
            self.telegram_client,
            selecionados,
            mensagem,
            self.loop,
            schedule_dates=schedule_dates,
            anexos=self.anexos,
            fixar=fixar,
            previa=not sem_previa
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

    @staticmethod
    def _palavras_suspeitas(texto):
        """Palavras que o corretor sublinharia, sem repetir, na ordem do texto"""
        vistas = []
        for inicio, tamanho in corretor.erros(texto):
            palavra = texto[inicio:inicio + tamanho]
            if palavra.casefold() not in (v.casefold() for v in vistas):
                vistas.append(palavra)
        return vistas

    def _perguntar_horario(self, agora=None):
        """Envio na hora fora do horário comercial: oferece agendar para o início do dia.
        Retorna False se o usuário desistiu. Se ele escolher agendar, a tela passa para o agendamento."""
        agora = agora or datetime.now()
        if HORARIO_INICIO <= agora.hour < HORARIO_FIM:
            return True
        inicio = agora.replace(hour=HORARIO_INICIO, minute=0, second=0, microsecond=0)
        if agora.hour >= HORARIO_FIM:
            inicio += timedelta(days=1)
        dia = "amanhã" if inicio.date() > agora.date() else "hoje"
        agendar = f"Agendar para {dia} às {HORARIO_INICIO}h"
        texto = (f"Agora são {agora:%H:%M}. Os alunos receberiam a mensagem fora do horário comercial.\n\n"
                 f"Quer agendar para {dia} ({inicio:%d/%m}) às {HORARIO_INICIO}h?")
        if self.check_fixar.isChecked():
            texto += "\n\nObs.: mensagens agendadas não podem ser fixadas."
        escolha = self._escolher(QMessageBox.Icon.Question, "Fora do horário", texto, [agendar, "Enviar agora"])
        if escolha is None:
            return False
        if escolha == agendar:
            self.radio_agendado.setChecked(True)
            self.check_repetir.setChecked(False)
            self.datetime_edit.setDateTime(QDateTime(QDate(inicio.year, inicio.month, inicio.day),
                                                     QTime(inicio.hour, 0)))
        return True

    def _ajustar_opcao_fixar(self, agendado):
        self.check_fixar.setEnabled(not agendado)
        if agendado:
            self.check_fixar.setChecked(False)
            self.check_fixar.setToolTip("Só dá para fixar mensagens enviadas na hora: a agendada ainda não "
                                        "existe no grupo.")
        else:
            self.check_fixar.setToolTip(
                "Depois de enviar, fixa a mensagem no topo de cada grupo, sem notificar os participantes.\n"
                "Sua conta precisa ter permissão para fixar mensagens no grupo (normalmente, ser administrador).")

    def _iniciar_thread_disparo(self):
        """Conecta os sinais de self.thread_disparo, inicia e ajusta os botões (disparo novo ou reenvio)"""
        self.falhas_ultimo = []  # as falhas anteriores deixam de valer
        self.thread_disparo.progresso.connect(self.atualizar_progresso)
        self.thread_disparo.mensagem_enviada.connect(self.registrar_envio_grupo)
        self.thread_disparo.aguardando.connect(self.ao_aguardar_telegram)
        self.thread_disparo.finalizado.connect(self.finalizar_disparo)
        # As mensagens do disparo só são reconhecidas depois de ir para o histórico: até lá, pareceriam respostas
        self.vigia.interromper()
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
        if not falhas or not params or self._avisar_sem_conexao():
            return

        agendado = params["schedule_dates"] is not None

        problema = mensagens.problema_nos_anexos(params["anexos"])
        if problema:
            QMessageBox.warning(self, "Anexos", problema)
            return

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
            anexos=params["anexos"],
            datas_por_grupo={f["grupo"]["id"]: f["datas"] for f in falhas},
            fixar=params.get("fixar", False),
            previa=params.get("previa", True)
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

        self._registrar_historico(grupos, interrompido)
        self.vigia.agendar(3000)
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
        self._notificar_fim(texto, n_ok, len(grupos), agendado)

        from ui.dialogos import ResultadoDialog
        if ResultadoDialog(self, grupos, agendado, interrompido).exec() == QDialog.DialogCode.Accepted:
            self.reenviar_falhas()

    def _notificar_fim(self, texto, n_ok, n_grupos, agendado):
        """Se a janela não está em primeiro plano, avisa no Windows que o disparo terminou
        (e faz o ícone piscar na barra de tarefas)"""
        if self.isActiveWindow() and not self.isMinimized():
            return
        QApplication.alert(self)
        titulo = texto.split(" ", 1)[1] if texto[:1] in "✅⚠⏹" else texto
        acao = "agendada" if agendado else "enviada"
        self._avisar_no_windows(titulo, f"Mensagem {acao} em {n_ok} de {n_grupos} grupo(s). "
                                "Clique para ver o resultado.", self._trazer_para_frente)
        self._timer_bandeja.start(20000)  # o ícone sai da bandeja depois do aviso

    def _avisar_no_windows(self, titulo, texto, ao_clicar):
        """Mostra um aviso do Windows. O ícone do app fica na bandeja até "_esconder_bandeja"."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        if self._bandeja is None:
            self._bandeja = QSystemTrayIcon(icone_app(), self)
            self._bandeja.setToolTip("Automação Estudita")
            self._bandeja.messageClicked.connect(lambda: self._ao_clicar_aviso())
            self._bandeja.activated.connect(lambda *_: self._ao_clicar_aviso())
        self._ao_clicar_aviso = ao_clicar
        self._timer_bandeja.stop()
        self._bandeja.show()
        self._bandeja.showMessage(titulo, texto, icone_app(), 15000)

    def _esconder_bandeja(self):
        self._timer_bandeja.stop()
        if self._bandeja is not None:
            self._bandeja.hide()

    def _trazer_para_frente(self):
        if self.isMinimized():
            self.showMaximized()
        self.raise_()
        self.activateWindow()

    # =============================================================================
    # TESTE: ENVIAR PARA MIM
    # =============================================================================

    def enviar_teste(self):
        """Envia a mensagem para as Mensagens Salvas do usuário, personalizada como no 1º grupo selecionado"""
        mensagem_template = self.texto_com_equipe()
        if not mensagem_template and not self.anexos:
            QMessageBox.warning(self, "Atenção", "Digite uma mensagem ou anexe um arquivo para testar")
            return
        if self._avisar_sem_conexao():
            return

        if not self.telegram_client or not self.telegram_client.client:
            QMessageBox.warning(self, "Atenção", "Não há conexão com o Telegram.")
            return

        problema = mensagens.problema_nos_anexos(self.anexos)
        if problema:
            QMessageBox.warning(self, "Anexos", problema)
            return

        # Mesmo exemplo do preview: nome do aluno do primeiro grupo selecionado. Fiel ao envio real:
        # se o grupo não tem nome de aluno, a mensagem sai com ele vazio (só sem grupo usa "Nome")
        selecionados = self.obter_grupos_selecionados()
        nome_aluno = selecionados[0].get('nome_aluno', '') if selecionados else "Nome"
        mensagem = GroupManager.personalizar_mensagem_grupo(mensagem_template, nome_aluno, self._hora_de_chegada())

        self.botao_enviar_teste.setEnabled(False)
        self.botao_enviar_teste.setText("⏳ Enviando teste...")

        self.thread_teste = EnviarTesteThread(
            self.telegram_client, self.loop, mensagem, list(self.anexos),
            previa=not self.check_sem_previa.isChecked()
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
    # EDITAR, APAGAR E REAPROVEITAR DISPAROS DO HISTÓRICO
    # =============================================================================

    def atualizar_botoes_disparo(self, ocupado=False):
        """Ajusta o que pode ser usado enquanto há disparo, edição ou exclusão em andamento"""
        self._ocupado = ocupado
        self.atualizar_botao_reenviar(ocupado)
        self.botao_agendamentos.setEnabled(not ocupado)

    def entidades(self):
        return {g['id']: g['entity'] for g in self.todos_grupos}

    def usar_de_novo(self, disparo):
        """Traz a mensagem, os anexos e os grupos de um disparo do histórico para a tela"""
        if not self.todos_grupos:
            QMessageBox.information(self, "Usar de novo", "Espere a lista de grupos carregar e tente de novo.")
            return
        atual = self.text_mensagem.toPlainText().strip()
        muda_texto = atual and atual != disparo["mensagem"].strip()
        if (muda_texto or self.anexos or self.ids_selecionados) and not self._confirmar(
                "Usar de novo", "Substituir a mensagem, os anexos e os grupos marcados agora pelos deste disparo?"):
            return

        disponiveis = {g['id'] for g in self.todos_grupos}
        pedidos = {g["grupo_id"] for g in disparo["grupos"]}
        # Os disparos importados só trazem o nome dos anexos, sem a pasta
        self.anexos = [a for a in disparo.get("anexos", []) if os.path.isabs(a) and os.path.isfile(a)]
        self.combo_modelos.setCurrentIndex(0)  # o texto não é mais o do modelo escolhido antes
        self.text_mensagem.setPlainText(disparo["mensagem"])
        self.ids_selecionados = pedidos & disponiveis
        self.radio_imediato.setChecked(True)
        self.check_fixar.setChecked(disparo.get("fixar", False))
        self.check_sem_previa.setChecked(disparo.get("sem_previa", False))
        self.atualizar_anexos()
        self.abas_grupos.setCurrentIndex(self.ABA_MARCADOS)  # para conferir quem foi marcado
        self.atualizar_lista_grupos()
        self.agendar_salvar_preferencias()

        avisos = []
        if pedidos - disponiveis:
            avisos.append(f"{len(pedidos - disponiveis)} grupo(s) não estão mais na sua lista e ficaram de fora.")
        faltam = disparo["imagens"] - len(self.anexos)
        if faltam > 0:
            avisos.append(f"{faltam} anexo(s) não foram encontrados no computador. Anexe de novo antes de enviar.")
        if avisos:
            QMessageBox.warning(self, "Usar de novo", "\n\n".join(avisos))

    TEXTOS_LEMBRETE = {
        "viram": "{nome}, passando para lembrar da mensagem acima 👆",
        "responderam": "{nome}, conseguiu ver a mensagem acima? 👆",
        "resposta": "",  # do painel "Esperando resposta": o texto é de quem responde
    }

    def preparar_lembrete(self, ids_grupos, modo):
        """Marca só os grupos escolhidos em "Quem visualizou"/"Quem respondeu" e deixa um texto de
        lembrete na caixa, para o usuário conferir e enviar como de costume. No modo "resposta" (painel
        "Esperando resposta"), a caixa fica vazia."""
        titulo = "Responder" if modo == "resposta" else "Lembrete"
        if not self.todos_grupos:
            QMessageBox.information(self, titulo, "Espere a lista de grupos carregar e tente de novo.")
            return
        if (self.text_mensagem.toPlainText().strip() or self.anexos or self.ids_selecionados) and not self._confirmar(
                titulo, "Substituir a mensagem, os anexos e os grupos marcados agora "
                + ("pelo grupo que vai receber a resposta?" if modo == "resposta" else "pelo lembrete?")):
            return
        disponiveis = {g['id'] for g in self.todos_grupos}
        pedidos = set(ids_grupos)
        self.anexos = []
        self.combo_modelos.setCurrentIndex(0)
        self.text_mensagem.setPlainText(self.TEXTOS_LEMBRETE.get(modo, self.TEXTOS_LEMBRETE["viram"]))
        self.ids_selecionados = pedidos & disponiveis
        self.radio_imediato.setChecked(True)
        self.check_fixar.setChecked(False)
        self.check_sem_previa.setChecked(False)
        self.atualizar_anexos()
        self.abas_grupos.setCurrentIndex(self.ABA_MARCADOS)
        self.atualizar_lista_grupos()
        self.agendar_salvar_preferencias()
        self.text_mensagem.setFocus()
        self.text_mensagem.moveCursor(QTextCursor.MoveOperation.End)
        texto = ("💬 Grupo marcado. Escreva a resposta e envie."
                 if modo == "resposta" else
                 f"🔔 Lembrete pronto para {len(self.ids_selecionados)} grupo(s). "
                 "Confira o texto e os grupos e envie quando quiser.")
        self.label_progresso.setText(texto)
        self.adicionar_log(texto)
        if pedidos - disponiveis:
            QMessageBox.warning(self, titulo, f"{len(pedidos - disponiveis)} grupo(s) não estão mais na "
                                "sua lista e ficaram de fora.")

    def _executar_no_historico(self, grupos, acao, intervalo, rotulo, ao_concluir):
        """Roda uma edição ou exclusão em segundo plano, com o andamento na tela principal.
        "ao_concluir" recebe os ids dos grupos concluídos e grava o resultado no histórico."""
        if not self.telegram_client or not self.telegram_client.client:
            QMessageBox.warning(self, "Atenção", "Não há conexão com o Telegram.")
            return
        if self._avisar_sem_conexao():
            return

        def progresso(atual, total):
            self.progress_bar.setValue(int((atual / total) * 100))
            self.label_progresso.setText(f"{rotulo}: {atual}/{total} grupo(s)")

        def concluir(feitos, erros):
            self.botao_iniciar.setEnabled(True)
            self.atualizar_botoes_disparo(ocupado=False)
            try:
                ao_concluir(feitos)
            except OSError as e:
                erros = erros + [f"Não foi possível atualizar o histórico: {e}"]
            texto = f"{rotulo}: {len(feitos)} grupo(s) concluído(s)"
            if erros:
                texto += f", {len(erros)} com erro"
            self.label_progresso.setText(f"{'⚠️' if erros else '✅'} {texto}")
            self.adicionar_log(texto)
            if erros:
                detalhes = "\n".join(f"• {e}" for e in erros[:10])
                if len(erros) > 10:
                    detalhes += f"\n… e mais {len(erros) - 10}"
                QMessageBox.warning(self, "Concluído com erros", f"{texto}:\n\n{detalhes}")

        self.thread_historico = PorGrupoThread(
            self.telegram_client, self.loop, grupos, self.entidades(), acao, intervalo)
        self.thread_historico.progresso.connect(progresso)
        self.thread_historico.concluido.connect(concluir)
        self.botao_iniciar.setEnabled(False)
        self.atualizar_botoes_disparo(ocupado=True)
        self.progress_bar.setValue(0)
        self.label_progresso.setText(f"{rotulo}...")
        self.thread_historico.start()

    @staticmethod
    def _texto_enviado(disparo, grupo, envio):
        """Texto que o grupo recebeu nesse envio, já com o nome do aluno e a saudação do horário"""
        return GroupManager.personalizar_mensagem_grupo(
            envio.get("texto", disparo["mensagem"]), grupo["aluno"], datetime.fromisoformat(envio["data"]))

    def editar_disparo(self, disparo):
        """Pede o novo texto e o aplica às mensagens do disparo (enviadas ou agendadas)"""
        grupos = [g for g in disparo["grupos"] if g["envios"]]
        envios = [e for g in grupos for e in g["envios"]]
        pendentes = [e for e in envios if mensagens.esta_pendente(e)]
        com_anexos = bool(disparo["imagens"])

        dialogo = QDialog(self)
        dialogo.setWindowTitle("Editar disparo")
        dialogo.resize(560, 420)
        layout = QVBoxLayout(dialogo)
        aviso = QLabel(
            f"{len(grupos)} grupo(s), {len(envios)} envio(s)"
            + (f", sendo {len(pendentes)} ainda agendado(s)" if pendentes else "") + ".\n"
            f"O novo texto substitui {'o texto que acompanha os anexos' if com_anexos else 'o atual'}. "
            "{nome}, {saudacao} e as tags da equipe continuam valendo, e a formatação (**negrito**, __itálico__) também."
        )
        aviso.setWordWrap(True)
        layout.addWidget(aviso)

        caixa = QTextEdit()
        caixa.setAcceptRichText(False)
        corretor_ui.ativar(caixa)
        caixa.setPlainText(disparo["mensagem"])
        layout.addWidget(caixa, 1)

        # Disparo repetido em que parte das datas já passou: normalmente só as próximas interessam
        check_enviadas = QCheckBox("Editar também as mensagens que já foram enviadas")
        check_enviadas.setVisible(0 < len(pendentes) < len(envios))
        layout.addWidget(check_enviadas)
        if len(pendentes) < len(envios):
            nota = QLabel("Obs.: o Telegram recusa a edição de mensagens enviadas há mais tempo (em geral, "
                          "2 dias). Os grupos com erro são listados no final.")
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

        novo_texto = equipe.trocar_tags(caixa.toPlainText().strip(), self.equipe)
        if not novo_texto and not com_anexos:
            QMessageBox.warning(self, "Atenção", "A mensagem não pode ficar vazia.")
            return

        so_pendentes = bool(pendentes) and not check_enviadas.isChecked()
        texto_antigo = disparo["mensagem"]
        alvos = {id(e) for e in envios if (mensagens.esta_pendente(e) or not so_pendentes)
                 and e.get("texto", texto_antigo).strip() != novo_texto}
        if not alvos:
            QMessageBox.information(self, "Editar disparo", "O texto não foi alterado.")
            return
        editados = set()

        async def acao(client, entity, grupo):
            for envio in grupo["envios"]:
                if id(envio) not in alvos:
                    continue
                await mensagens.editar_envio(
                    client, entity, envio, self._texto_enviado(disparo, grupo, envio),
                    GroupManager.personalizar_mensagem_grupo(
                        novo_texto, grupo["aluno"], datetime.fromisoformat(envio["data"])),
                    previa=not disparo.get("sem_previa", False))
                editados.add(id(envio))
                await asyncio.sleep(0.3)

        def ao_concluir(feitos):
            if not editados:
                return
            # O histórico passa a mostrar o texto novo; quem ficou com outro guarda o seu
            for envio in envios:
                atual = novo_texto if id(envio) in editados else envio.get("texto", texto_antigo)
                envio.pop("texto", None)
                if atual != novo_texto:
                    envio["texto"] = atual
            historico.atualizar_grupos(
                disparo["id"], grupos,
                f"texto editado em {len(feitos)} grupo(s). Texto anterior: {texto_antigo}", novo_texto)

        self._executar_no_historico([g for g in grupos if any(id(e) in alvos for e in g["envios"])],
                                    acao, (INTERVALO_MIN, INTERVALO_MAX), "Edição", ao_concluir)

    def apagar_disparo(self, disparo):
        """Apaga (para todos) as mensagens de um disparo e/ou cancela os agendamentos dele"""
        grupos = [g for g in disparo["grupos"] if g["envios"]]
        envios = [e for g in grupos for e in g["envios"]]
        n_pendentes = sum(1 for e in envios if mensagens.esta_pendente(e))
        n_enviados = len(envios) - n_pendentes
        aviso_apagar = ("⚠️ As mensagens já enviadas serão apagadas PARA TODOS os participantes dos grupos. "
                        "Não dá para desfazer.")

        so_pendentes = not n_enviados
        if n_pendentes and n_enviados:
            so_agendados, tudo = "Só cancelar os agendados", "Cancelar e apagar tudo"
            escolha = self._escolher(
                QMessageBox.Icon.Question, "Apagar disparo",
                f"Este disparo tem {n_pendentes} envio(s) ainda agendado(s) e {n_enviados} já feito(s), em "
                f"{len(grupos)} grupo(s).\n\nSe escolher apagar tudo:\n{aviso_apagar}", [so_agendados, tudo])
            if escolha is None:
                return
            so_pendentes = escolha == so_agendados
        elif n_pendentes:
            if not self._confirmar("Cancelar agendamentos",
                                   f"Cancelar {n_pendentes} envio(s) agendado(s) em {len(grupos)} grupo(s)?\n\n"
                                   "Eles não serão mais enviados. Não dá para desfazer."):
                return
        elif not self._confirmar("Apagar disparo",
                                 f"Apagar {n_enviados} envio(s) em {len(grupos)} grupo(s)?\n\n{aviso_apagar}"):
            return

        if so_pendentes:
            grupos = [g for g in grupos if any(map(mensagens.esta_pendente, g["envios"]))]
        removidos = []

        async def acao(client, entity, grupo):
            for envio in list(grupo["envios"]):
                # Se a hora do agendamento chegou agora, não apaga o que o usuário só queria cancelar
                if so_pendentes and not mensagens.esta_pendente(envio):
                    continue
                await mensagens.apagar_envio(client, entity, envio, self._texto_enviado(disparo, grupo, envio))
                historico.remover_envio(grupo, envio)
                removidos.append(envio)
                await asyncio.sleep(0.3)

        def ao_concluir(feitos):
            if removidos:
                o_que = "agendamentos cancelados" if so_pendentes else "mensagens apagadas"
                historico.atualizar_grupos(disparo["id"], grupos, f"{o_que} em {len(feitos)} grupo(s)")

        self._executar_no_historico(grupos, acao, (0.5, 0.5),
                                    "Cancelamento" if so_pendentes else "Exclusão", ao_concluir)

    def desafixar_disparo(self, disparo):
        """Tira do topo dos grupos as mensagens que este disparo fixou"""
        grupos = [g for g in disparo["grupos"] if any(e.get("fixada") for e in g["envios"])]
        if not grupos or not self._confirmar(
                "Desafixar", f"Tirar esta mensagem do topo de {len(grupos)} grupo(s)?\n\n"
                             "Ela continua nos grupos; só deixa de ficar fixada."):
            return
        desafixados = []

        async def acao(client, entity, grupo):
            for envio in grupo["envios"]:
                if envio.get("fixada"):
                    await mensagens.desafixar(client, entity, envio["edicao"])
                    desafixados.append(envio)

        def ao_concluir(feitos):
            for envio in desafixados:
                envio.pop("fixada", None)
            if desafixados:
                historico.atualizar_grupos(disparo["id"], grupos, f"desafixada em {len(feitos)} grupo(s)")

        self._executar_no_historico(grupos, acao, (0.5, 0.5), "Desafixar", ao_concluir)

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
                thread.mensagem_template, thread.anexos,
                [d.astimezone().replace(tzinfo=None).isoformat() for d in thread.schedule_dates if d],
                grupos, cancelado, fixar=thread.fixar, sem_previa=not thread.previa)
        except OSError as e:
            registrar_erro("Erro ao salvar histórico", e)
            QMessageBox.warning(self, "Histórico", f"Não foi possível gravar o disparo no histórico:\n{e}")

    def abrir_historico(self):
        from ui.dialogos import HistoricoDialog
        dialogo = HistoricoDialog(self, self.telegram_client, self.loop, self.entidades(), self._ocupado)
        dialogo.exec()
        acoes = {"reusar": self.usar_de_novo, "editar": self.editar_disparo, "apagar": self.apagar_disparo,
                 "desafixar": self.desafixar_disparo,
                 "lembrete": lambda d: self.preparar_lembrete(dialogo.grupos_lembrete, dialogo.modo_lembrete)}
        if dialogo.acao in acoes:
            acoes[dialogo.acao](dialogo.disparo)

    def abrir_respostas(self):
        """Grupos em que a família escreveu e ninguém da escola respondeu"""
        from ui.dialogos import RespostasDialog
        if not self.todos_grupos:
            QMessageBox.information(self, "Esperando resposta",
                                    "Espere a lista de grupos carregar e tente de novo.")
            return
        if self._avisar_sem_conexao():
            return
        self._esconder_bandeja()  # quem está esperando vai aparecer no painel
        dialogo = RespostasDialog(self, self.telegram_client, self.loop, self.todos_grupos, self.equipe,
                                  self.prefs["respostas_dispensadas"], self.prefs["aviso_respostas"])
        dialogo.dispensadas_mudaram.connect(self.salvar_preferencias)
        dialogo.aviso_mudou.connect(self.salvar_preferencias)
        self._respostas_abertas = True
        try:
            dialogo.exec()
        finally:
            self._respostas_abertas = False
        # O que apareceu no painel já foi visto: não precisa de aviso
        vistos = dialogo.achados()
        self._anotar_avisadas(respostas.atrasados(vistos, self.prefs["aviso_respostas"]["horas"]), vistos)
        self._mostrar_esperando()  # o prazo pode ter mudado
        self.vigia.agendar(1000)
        if dialogo.grupos_resposta:
            self.preparar_lembrete(dialogo.grupos_resposta, "resposta")

    def _dados_do_vigia(self):
        """O que o vigia precisa para conferir, ou None se agora não der"""
        if (not self.todos_grupos or not self.isEnabled() or self._respostas_abertas
                or conexao.sem_rede(self.telegram_client)
                or self._em_andamento(self.thread_disparo, self.thread_historico)):
            return None
        return self.todos_grupos, self.equipe, self.prefs["respostas_dispensadas"]

    def ao_conferir_respostas(self, achados):
        """Atualiza o contador e avisa no Windows se alguém passou do prazo"""
        if not self.isEnabled() or self._respostas_abertas:  # saindo da conta, ou já olhando a lista
            return
        self._esperando = achados
        self._mostrar_esperando()
        self._avisar_atrasados()

    def _atrasados(self):
        aviso = self.prefs["aviso_respostas"]
        return respostas.atrasados(self._esperando, aviso["horas"]) if aviso["ligado"] else []

    def _mostrar_esperando(self):
        self.barra.mostrar_esperando(len(self._esperando), len(self._atrasados()),
                                     respostas.texto_prazo(self.prefs["aviso_respostas"]["horas"]))

    def _avisar_atrasados(self, agora=None):
        """Um aviso só, com todos os que passaram do prazo desde o último. De madrugada, espera o dia começar."""
        if not HORARIO_INICIO <= (agora or datetime.now()).hour < HORARIO_FIM:
            return
        novos = respostas.sem_aviso(self._atrasados(), self._esperando, self.prefs["respostas_avisadas"])
        if not novos:
            return
        nomes = {g["id"]: g["nome"] for g in self.todos_grupos}
        prazo = respostas.texto_prazo(self.prefs["aviso_respostas"]["horas"])
        titulo = (f"1 grupo espera resposta há mais de {prazo}" if len(novos) == 1 else
                  f"{len(novos)} grupos esperam resposta há mais de {prazo}")
        linhas = [nomes.get(gid, "Grupo") for gid in novos[:3]]
        if len(novos) > 3:
            linhas.append(f"e mais {len(novos) - 3}")
        self._avisar_no_windows(titulo, "\n".join(linhas), self._abrir_respostas_pelo_aviso)
        QApplication.alert(self)
        self.adicionar_log(f"🔔 {titulo}")
        self._anotar_avisadas(novos, self._esperando)

    def _anotar_avisadas(self, ids, achados):
        if ids:
            self.prefs["respostas_avisadas"].update({str(gid): achados[gid]["ultimo_id"] for gid in ids})
            self.salvar_preferencias()

    def _abrir_respostas_pelo_aviso(self):
        self._trazer_para_frente()
        if self.isEnabled() and QApplication.activeModalWidget() is None:  # não abre por cima de outra janela
            self.abrir_respostas()

    def abrir_equipe(self):
        """Quem trabalha na escola: as tags que marcam cada pessoa na mensagem"""
        from ui.dialogos import EquipeDialog
        dialogo = EquipeDialog(self, self.equipe)
        self._equipe_aberta = True
        aceito = dialogo.exec() == QDialog.DialogCode.Accepted
        self._equipe_aberta = False
        if aceito and dialogo.pessoas != self.equipe:
            self._salvar_equipe(dialogo.pessoas)
        if self._equipe_pendente is not None:
            nova, self._equipe_pendente = self._equipe_pendente, None
            self.ao_receber_equipe(nova)

    def _salvar_equipe(self, pessoas):
        try:
            equipe.salvar(pessoas)
        except OSError as e:
            registrar_erro("Não foi possível salvar a equipe", e)
            QMessageBox.warning(self, "Equipe da escola", f"Não foi possível salvar a lista:\n{e}")
            return
        self.equipe = pessoas
        self.atualizar_contador()  # e o preview
        self.adicionar_log(f"👥 Equipe da escola atualizada: {len(self.equipe)} pessoa(s)")

    def ao_receber_equipe(self, nova):
        """Aplica a lista da equipe publicada no GitHub, buscada a cada abertura do app"""
        if not self.isEnabled():  # saindo da conta: os dados podem estar sendo apagados
            return
        if self._equipe_aberta:  # salvar a tela gravaria a lista antiga por cima
            self._equipe_pendente = nova
            return
        try:
            pessoas = equipe.aplicar(nova)
        except OSError as e:
            registrar_erro("Não foi possível atualizar a equipe pelo GitHub", e)
            return
        if pessoas != self.equipe:
            self.equipe = pessoas
            self.atualizar_contador()  # e o preview
            self.adicionar_log(f"👥 Equipe da escola atualizada pelo GitHub: {len(pessoas)} pessoa(s)")

    def abrir_agendamentos(self):
        from ui.dialogos import AgendamentosDialog
        if not self.todos_grupos:
            QMessageBox.information(self, "Agendamentos", "Espere a lista de grupos carregar e tente de novo.")
            return
        if self._avisar_sem_conexao():
            return
        conhecidos = historico.grupos_com_agendamento()
        ultimo = preferencias.carregar_ultimo_disparo()  # da versão 2.0, anterior ao histórico
        if ultimo and ultimo.get("agendado"):
            conhecidos |= {e["grupo_id"] for e in ultimo["envios"]}
        dialogo = AgendamentosDialog(self, self.telegram_client, self.loop, self.todos_grupos, conhecidos)
        dialogo.cancelados.connect(self.ao_cancelar_agendamentos)
        dialogo.exec()

    def ao_cancelar_agendamentos(self, ids_por_grupo):
        """Tira do histórico o que foi cancelado pelo painel de agendamentos"""
        try:
            historico.anotar_cancelamentos(ids_por_grupo)
        except OSError as e:
            registrar_erro("Erro ao atualizar o histórico após cancelamento", e)
            QMessageBox.warning(self, "Histórico", "Os envios foram cancelados no Telegram, mas o histórico não "
                                                   f"pôde ser atualizado:\n{e}")

    # =============================================================================
    # DADOS (levar para outro computador)
    # =============================================================================

    def exportar_dados(self):
        """Grava os modelos e o histórico num .zip"""
        pasta = os.path.join(os.path.expanduser("~"), "Documents")
        caminho, _ = QFileDialog.getSaveFileName(
            self, "Exportar dados", os.path.join(pasta, backup.nome_sugerido()), "Arquivo zip (*.zip)")
        if not caminho:
            return
        if not caminho.lower().endswith(".zip"):
            caminho += ".zip"
        try:
            n_modelos, n_disparos = backup.exportar(caminho, self.modelos)
        except OSError as e:
            registrar_erro("Não foi possível exportar os dados", e)
            QMessageBox.warning(self, "Exportar dados", f"Não foi possível gravar o arquivo:\n{e}")
            return
        self.adicionar_log(f"💾 Dados exportados para {caminho}")
        QMessageBox.information(
            self, "Exportar dados",
            f"Arquivo salvo com {n_modelos} modelo(s) e {n_disparos} disparo(s) do histórico:\n{caminho}\n\n"
            "No outro computador, use \"Dados\" > \"Importar dados\" e escolha este arquivo. "
            "O login não vai junto: lá, entre com sua conta normalmente.")

    def importar_dados(self):
        """Soma ao app os modelos e o histórico de um .zip exportado"""
        if getattr(self, "_ocupado", False) or self._em_andamento(self.thread_disparo, self.thread_historico):
            QMessageBox.information(self, "Importar dados",
                                    "Espere o envio ou a alteração em andamento terminar e tente de novo.")
            return
        caminho, _ = QFileDialog.getOpenFileName(
            self, "Importar dados", os.path.join(os.path.expanduser("~"), "Documents"), "Arquivo zip (*.zip)")
        if not caminho:
            return
        if not self._confirmar(
                "Importar dados",
                "Os modelos, o histórico e a equipe do arquivo serão somados aos deste computador. "
                "Nada do que já existe aqui será apagado ou substituído.\n\nContinuar?"):
            return
        try:
            modelos, resumo = backup.importar(caminho, self.modelos)
        except backup.ArquivoInvalido as e:
            QMessageBox.warning(self, "Importar dados", str(e))
            return
        except OSError as e:
            registrar_erro("Não foi possível importar os dados", e)
            QMessageBox.warning(self, "Importar dados", f"Não foi possível importar os dados:\n{e}")
            return
        modelos.sort(key=lambda m: chave_ordenacao_texto(m["nome"]))
        self.modelos = modelos
        self.equipe = equipe.carregar()
        self.atualizar_contador()
        self.recarregar_combo_modelos(selecionar=self.combo_modelos.currentData())
        self.adicionar_log(f"💾 Dados importados de {caminho}")
        QMessageBox.information(self, "Importar dados", resumo)

    def verificar_copia_automatica(self, agora_mesmo=False):
        """Faz a cópia semanal se ela estiver ligada e já tiver passado uma semana"""
        config = self.prefs["copia_automatica"]
        if not config["pasta"] or self._em_andamento(self.thread_copia):
            return
        if not agora_mesmo and not backup.copia_vencida(config["ultima"]):
            return
        self.thread_copia = CopiaAutomaticaThread(config["pasta"], self.modelos)
        self.thread_copia.concluido.connect(lambda caminho, erro: self._ao_copiar(caminho, erro, agora_mesmo))
        self.thread_copia.start()

    def _ao_copiar(self, caminho, erro, agora_mesmo):
        config = self.prefs["copia_automatica"]
        config["erro"] = erro
        if not erro:
            config["ultima"] = datetime.now().isoformat(timespec="seconds")
        self.salvar_preferencias()
        if erro:
            self.adicionar_log(f"⚠️ A cópia automática dos dados não foi feita: {erro}")
        else:
            self.adicionar_log(f"💾 Cópia automática dos dados salva em {caminho}")
        if agora_mesmo:
            if erro:
                QMessageBox.warning(self, "Cópia automática", f"Não foi possível fazer a cópia:\n{erro}")
            else:
                QMessageBox.information(self, "Cópia automática", f"Cópia salva em:\n{caminho}")
        elif erro and not self._copia_falha_avisada and backup.copia_vencida(config["ultima"]) \
                and self._dias_sem_copia() >= 2 * backup.DIAS_ENTRE_COPIAS:
            self._copia_falha_avisada = True  # avisa uma vez por abertura do app
            QMessageBox.warning(
                self, "Cópia automática",
                f"Há mais de {self._dias_sem_copia()} dias a cópia automática dos dados não é feita.\n\n"
                f"Motivo: {erro}\n\nConfira a pasta em \"Dados\" > \"Cópia automática semanal\".")

    def _dias_sem_copia(self):
        try:
            return (datetime.now() - datetime.fromisoformat(self.prefs["copia_automatica"]["ultima"])).days
        except ValueError:
            return 9999

    def configurar_copia_automatica(self):
        """Liga, muda a pasta ou desliga a cópia semanal dos dados"""
        config = self.prefs["copia_automatica"]
        if not config["pasta"]:
            if not self._confirmar(
                    "Cópia automática",
                    "Uma vez por semana, o app vai salvar uma cópia dos modelos, do histórico, da equipe e das palavras do "
                    f"corretor numa pasta escolhida por você. Ficam guardadas as {backup.COPIAS_GUARDADAS} "
                    "cópias mais recentes.\n\nDe preferência, escolha uma pasta do Google Drive ou do OneDrive: "
                    "assim a cópia fica a salvo mesmo se o computador quebrar.\n\nEscolher a pasta agora?"):
                return
            self._escolher_pasta_copia()
            return

        ultima = (datetime.fromisoformat(config["ultima"]).strftime("%d/%m/%Y às %H:%M")
                  if config["ultima"] else "nenhuma ainda")
        texto = f"A cópia automática está ligada.\n\nPasta: {config['pasta']}\nÚltima cópia: {ultima}"
        if config["erro"]:
            texto += f"\n\n⚠️ A última tentativa falhou: {config['erro']}"
        escolha = self._escolher(QMessageBox.Icon.Information, "Cópia automática", texto,
                                 ["Fazer uma cópia agora", "Trocar a pasta", "Desligar"])
        if escolha == "Fazer uma cópia agora":
            if self._em_andamento(self.thread_copia):
                QMessageBox.information(self, "Cópia automática", "Uma cópia já está sendo feita. Espere um pouco.")
            else:
                self.verificar_copia_automatica(agora_mesmo=True)
        elif escolha == "Trocar a pasta":
            self._escolher_pasta_copia()
        elif escolha == "Desligar":
            config.update(pasta="", ultima="", erro="")
            self.salvar_preferencias()
            self.adicionar_log("💾 Cópia automática desligada (as cópias já feitas continuam na pasta)")

    def _escolher_pasta_copia(self):
        config = self.prefs["copia_automatica"]
        inicio = config["pasta"] or os.path.expanduser("~")
        pasta = QFileDialog.getExistingDirectory(self, "Pasta da cópia automática", inicio)
        if not pasta:
            return
        config.update(pasta=os.path.normpath(pasta), ultima="", erro="")
        self.salvar_preferencias()
        self.verificar_copia_automatica(agora_mesmo=True)  # a primeira cópia sai na hora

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
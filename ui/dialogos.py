"""
Janelas auxiliares: resultado do disparo, histórico e agendamentos
"""
import os
import asyncio
from collections import defaultdict
from datetime import datetime

from PyQt6.QtCore import Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
                             QLineEdit, QListWidget, QListWidgetItem, QProgressBar,
                             QPushButton, QSpinBox, QSplitter, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget,
                             QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from config import HORARIO_FIM, HORARIO_INICIO
from ui import styles as estilo
from telegram import conexao, mensagens, respostas
from ui.tarefas import PorGrupoThread, TarefaThread
from ui.textos import QLabel, QMessageBox, dica
from utils import equipe, historico, preferencias
from utils.erros import registrar as registrar_erro
from utils.group_manager import GroupManager

ESTILO_TABELA = f"""
    QTableWidget, QTreeWidget {{
        background-color: {estilo.CARD}; border: 1px solid {estilo.BORDA};
        border-radius: 8px; gridline-color: {estilo.BORDA}; outline: none;
    }}
    QHeaderView::section {{
        background-color: {estilo.CARD_DESTAQUE}; color: {estilo.TEXTO_2};
        border: none; border-bottom: 1px solid {estilo.BORDA}; padding: 6px 8px; font-weight: bold;
    }}
    QTableWidget::item, QTreeWidget::item {{ padding: 4px; }}
    QTableWidget::item:selected, QTreeWidget::item:selected {{
        background-color: {estilo.AMARELO_SUAVE}; color: {estilo.AMARELO_FORTE};
    }}
    QTreeWidget::indicator {{
        width: 14px; height: 14px; border: 2px solid {estilo.TEXTO_APAGADO};
        border-radius: 4px; background-color: {estilo.FUNDO};
    }}
    QTreeWidget::indicator:checked {{
        background-color: {estilo.AMARELO}; border-color: {estilo.AMARELO};
        image: url(ui/icons/check.svg);
    }}
    QTreeWidget::indicator:indeterminate {{
        background-color: {estilo.AMARELO_SUAVE}; border-color: {estilo.AMARELO};
    }}
"""


def _tabela(colunas, linhas):
    """Tabela só de leitura; a primeira e a última coluna dividem o espaço que sobra"""
    tabela = QTableWidget(len(linhas), len(colunas))
    tabela.setStyleSheet(ESTILO_TABELA)
    tabela.setHorizontalHeaderLabels(colunas)
    tabela.verticalHeader().setVisible(False)
    tabela.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    for i, linha in enumerate(linhas):
        for j, valor in enumerate(linha):
            item = QTableWidgetItem(valor)
            item.setToolTip(dica(valor))
            tabela.setItem(i, j, item)
    cabecalho = tabela.horizontalHeader()
    for j in range(len(colunas)):
        esticar = j in (0, len(colunas) - 1)
        cabecalho.setSectionResizeMode(j, QHeaderView.ResizeMode.Stretch if esticar
                                       else QHeaderView.ResizeMode.ResizeToContents)
    return tabela


def _trocar(layout, antiga, nova):
    """Põe a tabela nova no lugar da antiga. O deleteLater só age depois que a janela fecha, então a
    antiga precisa sair da tela já; senão, fica por cima dos outros itens."""
    layout.replaceWidget(antiga, nova)
    antiga.hide()
    antiga.deleteLater()
    return nova


class _LinhaInteira(QStyledItemDelegate):
    """Reserva espaço para o texto inteiro. A medida do Qt ignora o espaçamento definido no estilo
    e, quando o texto passa por pouco da largura, corta a última linha."""

    MARGEM = 24

    def sizeHint(self, opcao, indice):
        tamanho = super().sizeHint(opcao, indice)
        largura = self.parent().columnWidth(indice.column()) - self.MARGEM
        texto = opcao.fontMetrics.boundingRect(0, 0, max(largura, 50), 10000, Qt.TextFlag.TextWordWrap,
                                               indice.data() or "")
        tamanho.setHeight(max(tamanho.height(), texto.height() + 18))
        return tamanho


# =============================================================================
# RESULTADO DO DISPARO
# =============================================================================

class ResultadoDialog(QDialog):
    """Mostra quem recebeu e quem não recebeu. Aceito = o usuário quer reenviar aos que faltaram."""

    def __init__(self, parent, grupos, agendado, cancelado):
        super().__init__(parent)
        ok = [g for g in grupos if g["enviados"] >= g["total"]]
        faltaram = [g for g in grupos if g["enviados"] < g["total"]]

        if cancelado:
            titulo = "Disparo interrompido"
        elif faltaram:
            titulo = "Disparo concluído com falhas"
        else:
            titulo = "Mensagens agendadas" if agendado else "Disparo concluído"
        self.setWindowTitle(titulo)
        self.resize(760, 520)

        layout = QVBoxLayout(self)
        rotulo = QLabel(titulo)
        rotulo.setStyleSheet(estilo.STYLE_TITULO)
        layout.addWidget(rotulo)

        verbo = "com agendamento" if agendado else "receberam"
        resumo = f"✅ {len(ok)} de {len(grupos)} grupo(s) {verbo}"
        if faltaram:
            resumo += f"   •   ❌ {len(faltaram)} ficaram sem {'agendamento' if agendado else 'receber'}"
        label_resumo = QLabel(resumo)
        label_resumo.setWordWrap(True)
        layout.addWidget(label_resumo)
        if agendado and ok:
            layout.addWidget(QLabel("O Telegram enviará no horário escolhido. Você pode fechar o aplicativo."))
        nao_fixados = [g for g in ok if g.get("aviso")]
        if nao_fixados:
            aviso = QLabel(f"📌 A mensagem chegou, mas não foi fixada em {len(nao_fixados)} grupo(s). "
                           "O motivo aparece na aba \"Receberam\".")
            aviso.setWordWrap(True)
            layout.addWidget(aviso)

        abas = QTabWidget()
        abas.addTab(_tabela(["Grupo", "Situação", "Motivo"],
                            [[g["nome"], historico.situacao(g, agendado), g["erro"]] for g in faltaram]),
                    f"{'Não agendados' if agendado else 'Não receberam'} ({len(faltaram)})")
        colunas = ["Grupo", "Aluno"] + (["Aviso"] if nao_fixados else [])
        abas.addTab(_tabela(colunas, [[g["nome"], g["aluno"]] + ([g.get("aviso", "")] if nao_fixados else [])
                                      for g in ok]),
                    f"{'Agendados' if agendado else 'Receberam'} ({len(ok)})")
        abas.setCurrentIndex(0 if faltaram else 1)
        layout.addWidget(abas, 1)

        botoes = QHBoxLayout()
        botoes.addStretch(1)
        if faltaram:
            reenviar = QPushButton(f"🔁 Reenviar para os {len(faltaram)} que faltaram")
            reenviar.setProperty("tipo", "suave")
            reenviar.setAutoDefault(False)
            reenviar.clicked.connect(self.accept)
            botoes.addWidget(reenviar)
        fechar = QPushButton("Fechar")
        fechar.setDefault(True)
        fechar.clicked.connect(self.reject)
        botoes.addWidget(fechar)
        layout.addLayout(botoes)


# =============================================================================
# HISTÓRICO
# =============================================================================

def _sem_acento(texto):
    import unicodedata
    texto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in texto if not unicodedata.combining(c)).casefold()


class HistoricoDialog(QDialog):
    """Lista os disparos já feitos, com a situação de cada grupo, e exporta para Excel.
    Também é por aqui que se reaproveita, edita ou apaga um disparo: depois de fechar, "acao" diz
    o que o usuário escolheu ("reusar", "editar", "desafixar", "apagar" ou None) e "disparo", em qual."""

    def __init__(self, parent, telegram_client, loop, entidades, ocupado):
        super().__init__(parent)
        self.telegram_client = telegram_client
        self.loop = loop
        self.entidades = entidades
        self.ocupado = ocupado
        self.acao = None
        self.disparo = None
        self.setWindowTitle("Histórico de disparos")
        self.resize(1120, 700)
        self.disparos = historico.carregar()

        layout = QVBoxLayout(self)
        titulo = QLabel("Histórico de disparos")
        titulo.setStyleSheet(estilo.STYLE_TITULO)
        layout.addWidget(titulo)

        divisor = QSplitter(Qt.Orientation.Horizontal)
        coluna_lista = QWidget()
        coluna_lista.setProperty("transparente", True)
        layout_lista = QVBoxLayout(coluna_lista)
        layout_lista.setContentsMargins(0, 0, 0, 0)
        self.busca = QLineEdit()
        self.busca.setPlaceholderText("🔎 Buscar por texto, aluno ou grupo")
        self.busca.setClearButtonEnabled(True)
        self.busca.textChanged.connect(self._filtrar)
        layout_lista.addWidget(self.busca)
        self.label_sem_resultado = QLabel("Nenhum disparo encontrado.")
        self.label_sem_resultado.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-style: italic;")
        self.label_sem_resultado.hide()
        layout_lista.addWidget(self.label_sem_resultado)
        # Texto de cada disparo onde a busca procura (sem acentos nem maiúsculas)
        self._textos_busca = [_sem_acento(" ".join(
            [d["mensagem"]] + [x for g in d["grupos"] for x in (g["nome"], g["aluno"])]
            + [os.path.basename(a) for a in d.get("anexos", [])])) for d in self.disparos]
        self.lista = QListWidget()
        for d in self.disparos:
            ok, total = historico.contar(d)
            icone = "📅" if d["agendado_para"] else "✉️"
            aviso = "" if ok == total else "  ⚠️"
            data = datetime.fromisoformat(d["data"]).strftime("%d/%m/%Y %H:%M")
            trecho = " ".join(d["mensagem"].split()) or "(só anexos)"
            trecho = trecho[:45] + "…" if len(trecho) > 45 else trecho
            self.lista.addItem(QListWidgetItem(f"{icone} {data}  •  {ok}/{total} grupo(s){aviso}\n{trecho}"))
        self.lista.currentRowChanged.connect(self._mostrar)
        layout_lista.addWidget(self.lista, 1)
        self.busca.setEnabled(bool(self.disparos))
        divisor.addWidget(coluna_lista)

        self.painel = QWidget()
        self.painel.setProperty("transparente", True)
        layout_painel = QVBoxLayout(self.painel)
        layout_painel.setContentsMargins(10, 0, 0, 0)
        self.label_detalhes = QLabel("Nenhum disparo registrado ainda. Os próximos aparecerão aqui.")
        self.label_detalhes.setTextFormat(Qt.TextFormat.PlainText)
        self.label_detalhes.setWordWrap(True)
        layout_painel.addWidget(self.label_detalhes)
        self.texto = QTextEdit()
        self.texto.setReadOnly(True)
        self.texto.setMaximumHeight(170)
        layout_painel.addWidget(self.texto)
        layout_painel.addLayout(self._criar_acoes())
        self.tabela = _tabela([], [])
        layout_painel.addWidget(self.tabela, 1)
        divisor.addWidget(self.painel)
        divisor.setSizes([380, 700])
        layout.addWidget(divisor, 1)

        botoes = QHBoxLayout()
        self.botao_um = QPushButton("Exportar este disparo")
        self.botao_um.clicked.connect(lambda: self._exportar([self.disparos[self.lista.currentRow()]]))
        self.botao_todos = QPushButton("📊 Exportar tudo para Excel")
        self.botao_todos.setProperty("tipo", "suave")
        self.botao_todos.clicked.connect(lambda: self._exportar(self.disparos))
        for botao in (self.botao_um, self.botao_todos):
            botao.setAutoDefault(False)
            botao.setEnabled(bool(self.disparos))
            botoes.addWidget(botao)
        botoes.addStretch(1)
        fechar = QPushButton("Fechar")
        fechar.clicked.connect(self.reject)
        botoes.addWidget(fechar)
        layout.addLayout(botoes)

        if self.disparos:
            self.lista.setCurrentRow(0)
        else:
            self.texto.hide()
            for botao in self.botoes_acao:
                botao.hide()
            self.tabela.hide()

    def _filtrar(self, texto):
        """Mostra só os disparos que têm todas as palavras buscadas"""
        palavras = _sem_acento(texto).split()
        visiveis = []
        for i, alvo in enumerate(self._textos_busca):
            mostra = all(p in alvo for p in palavras)
            self.lista.setRowHidden(i, not mostra)
            if mostra:
                visiveis.append(i)
        self.label_sem_resultado.setVisible(not visiveis)
        self.painel.setVisible(bool(visiveis))
        if visiveis and self.lista.currentRow() not in visiveis:
            self.lista.setCurrentRow(visiveis[0])
        self.botao_um.setEnabled(bool(visiveis))

    def _criar_acoes(self):
        """Botões que valem para o disparo selecionado na lista"""
        linha = QHBoxLayout()
        linha.setSpacing(6)
        self.botao_reusar = QPushButton("↩ Usar de novo")
        self.botao_reusar.setToolTip("Traz a mensagem, os anexos e os grupos deste disparo para a tela de envio")
        self.botao_reusar.clicked.connect(lambda: self._escolher("reusar"))
        self.botao_viram = QPushButton("👁 Quem visualizou")
        self.botao_viram.clicked.connect(lambda: self._ver_visualizacoes(VisualizacoesDialog.VIRAM))
        self.botao_responderam = QPushButton("💬 Quem respondeu")
        self.botao_responderam.clicked.connect(lambda: self._ver_visualizacoes(VisualizacoesDialog.RESPONDERAM))
        self.botao_editar = QPushButton("✏️ Editar texto")
        self.botao_editar.clicked.connect(lambda: self._escolher("editar"))
        self.botao_desafixar = QPushButton("📌 Desafixar")
        self.botao_desafixar.setToolTip("Tira esta mensagem do topo dos grupos. Ela continua nos grupos.")
        self.botao_desafixar.clicked.connect(lambda: self._escolher("desafixar"))
        self.botao_apagar = QPushButton("🗑 Apagar")
        self.botao_apagar.setProperty("tipo", "destrutivo")
        self.botao_apagar.clicked.connect(lambda: self._escolher("apagar"))
        self.botoes_acao = (self.botao_reusar, self.botao_viram, self.botao_responderam, self.botao_editar,
                            self.botao_desafixar, self.botao_apagar)
        for botao in self.botoes_acao:
            botao.setAutoDefault(False)
            botao.setStyleSheet("QPushButton { padding: 8px 10px; }")
            if botao is self.botao_apagar:
                linha.addStretch(1)  # longe dos outros, para evitar clique errado
            linha.addWidget(botao)
        return linha

    def _atualizar_acoes(self, disparo):
        envios = [e for g in disparo["grupos"] for e in g["envios"]]
        pendentes = sum(1 for e in envios if mensagens.esta_pendente(e))
        tem_enviada = pendentes < len(envios)
        self.botao_viram.setEnabled(tem_enviada)
        self.botao_viram.setToolTip("O Telegram informa isso em grupos pequenos e por cerca de 7 dias"
                                    if tem_enviada else "Não há mensagem enviada neste disparo")
        self.botao_responderam.setEnabled(tem_enviada)
        self.botao_responderam.setToolTip("Quem escreveu em cada grupo depois da mensagem"
                                          if tem_enviada else "Não há mensagem enviada neste disparo")
        for botao in (self.botao_editar, self.botao_apagar):
            botao.setEnabled(bool(envios) and not self.ocupado)
            botao.setToolTip("Espere a operação em andamento terminar" if self.ocupado else
                             "" if envios else "Não há mensagens deste disparo no Telegram")
        self.botao_apagar.setText("🗑 Cancelar envios" if pendentes and not tem_enviada else "🗑 Apagar")
        fixadas = any(e.get("fixada") for e in envios)
        self.botao_desafixar.setVisible(fixadas)  # só aparece em disparos que fixaram a mensagem
        self.botao_desafixar.setEnabled(not self.ocupado)
        self.botao_desafixar.setToolTip("Espere a operação em andamento terminar" if self.ocupado else
                                        "Tira esta mensagem do topo dos grupos. Ela continua nos grupos.")

    def _escolher(self, acao):
        self.acao = acao
        self.disparo = self.disparos[self.lista.currentRow()]
        self.accept()

    def _ver_visualizacoes(self, modo):
        if conexao.sem_rede(self.telegram_client):
            QMessageBox.warning(self, "Sem conexão", "Você está sem internet. Tente de novo quando ela voltar.")
            return
        consulta = VisualizacoesDialog(self, self.telegram_client, self.loop, self.entidades,
                                       self.disparos[self.lista.currentRow()], modo, equipe.carregar())
        if consulta.exec() == QDialog.DialogCode.Accepted and consulta.grupos_lembrete:
            self.grupos_lembrete = consulta.grupos_lembrete
            self.modo_lembrete = modo
            self._escolher("lembrete")

    def _mostrar(self, indice):
        if indice < 0:
            return
        d = self.disparos[indice]
        agendado = bool(d["agendado_para"])
        ok, total = historico.contar(d)
        linhas = [f"{ok} de {total} grupo(s) {'com agendamento' if agendado else 'receberam'}"]
        if agendado:
            datas = [datetime.fromisoformat(x).strftime("%d/%m/%Y %H:%M") for x in d["agendado_para"]]
            linhas.append("Agendado para: " + ", ".join(datas[:6])
                          + (f" e mais {len(datas) - 6}" if len(datas) > 6 else ""))
        if d["imagens"]:
            nomes = ", ".join(os.path.basename(a) for a in d.get("anexos", []))
            linhas.append(f"📎 {d['imagens']} anexo(s)" + (f": {nomes}" if nomes else ""))
        if d["cancelado"]:
            linhas.append("⏹ Interrompido antes do fim")
        if d.get("fixar"):
            fixados = sum(1 for g in d["grupos"] if any(e.get("fixada") for e in g["envios"]))
            linhas.append(f"📌 Fixada em {fixados} grupo(s)")
        if d.get("sem_previa"):
            linhas.append("🔗 Sem prévia de links")
        linhas += [f"📝 {o}" for o in d["observacoes"]]
        self.label_detalhes.setText("\n".join(linhas))
        self.texto.setPlainText(d["mensagem"])
        self._atualizar_acoes(d)

        # Quem não recebeu aparece primeiro
        grupos = sorted(d["grupos"], key=lambda g: g["enviados"] >= g["total"])
        nova = _tabela(["Grupo", "Aluno", "Situação", "Motivo / aviso"],
                       [[g["nome"], g["aluno"], historico.situacao(g, agendado), g["erro"] or g.get("aviso", "")]
                        for g in grupos])
        self.tabela = _trocar(self.painel.layout(), self.tabela, nova)

    def _exportar(self, disparos):
        sugestao = f"disparos_{datetime.now().strftime('%Y-%m-%d')}.xlsx"
        caminho, _ = QFileDialog.getSaveFileName(self, "Exportar para Excel", sugestao, "Excel (*.xlsx)")
        if not caminho:
            return
        if not caminho.lower().endswith(".xlsx"):
            caminho += ".xlsx"
        try:
            historico.exportar_excel(disparos, caminho)
        except ImportError:
            QMessageBox.warning(self, "Erro", "Falta instalar o openpyxl:\n\npip install -r requirements.txt")
        except PermissionError:
            QMessageBox.warning(self, "Erro", "Não foi possível gravar. Se a planilha estiver aberta no Excel, "
                                              "feche-a e tente de novo.")
        except Exception as e:
            registrar_erro("Erro ao exportar para Excel", e)
            QMessageBox.warning(self, "Erro", f"Não foi possível exportar:\n{e}")
        else:
            QMessageBox.information(self, "Exportado", f"Planilha salva em:\n{caminho}")


# =============================================================================
# QUEM VISUALIZOU
# =============================================================================

class VisualizacoesDialog(QDialog):
    """Consulta no Telegram, em cada grupo, quem já viu a mensagem de um disparo (modo "viram") ou
    quem escreveu depois dela (modo "responderam"). Dali dá para preparar um lembrete para os grupos
    em que ninguém viu ou ninguém respondeu."""

    VIRAM, RESPONDERAM = "viram", "responderam"

    def __init__(self, parent, telegram_client, loop, entidades, disparo, modo=VIRAM, pessoas=()):
        super().__init__(parent)
        self.modo = modo
        self.leituras = {}  # {grupo_id: (viram, nao_viram, equipe)} ou {grupo_id: (respostas, equipe)}
        self.grupos_lembrete = []  # ids escolhidos para o lembrete (ao fechar com o botão)
        nome = "Quem visualizou" if modo == self.VIRAM else "Quem respondeu"
        self.setWindowTitle(nome)
        self.resize(980, 600)

        layout = QVBoxLayout(self)
        titulo = QLabel(nome)
        titulo.setStyleSheet(estilo.STYLE_TITULO)
        layout.addWidget(titulo)
        self.label_status = QLabel("")
        self.label_status.setWordWrap(True)
        layout.addWidget(self.label_status)
        self.tabela = _tabela([], [])
        layout.addWidget(self.tabela, 1)
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        layout.addWidget(self.barra)
        nota = QLabel("Você e a equipe da escola não entram na conta. O Telegram só informa quem viu em grupos pequenos (até cerca "
                      "de 100 pessoas) e por cerca de 7 dias depois do envio." if modo == self.VIRAM else
                      "Conta quem escreveu qualquer coisa no grupo depois da mensagem (até 300 mensagens "
                      "seguintes), sem contar você, a equipe da escola e os bots.")
        nota.setWordWrap(True)
        nota.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-size: 12px; font-style: italic;")
        layout.addWidget(nota)
        botoes = QHBoxLayout()
        self.botao_lembrete = QPushButton()
        self.botao_lembrete.setAutoDefault(False)
        self.botao_lembrete.setToolTip("Marca só esses grupos na tela de envio e deixa um texto de lembrete "
                                       "pronto para você conferir. Nada é enviado ainda.")
        self.botao_lembrete.clicked.connect(self._preparar_lembrete)
        self.botao_lembrete.hide()
        botoes.addWidget(self.botao_lembrete)
        botoes.addStretch(1)
        fechar = QPushButton("Fechar")
        fechar.clicked.connect(self.reject)
        botoes.addWidget(fechar)
        layout.addLayout(botoes)

        # Em disparos repetidos, vale a última data que já saiu
        self.grupos = []
        for g in disparo["grupos"]:
            enviados = [e for e in g["envios"] if not mensagens.esta_pendente(e)]
            if enviados:
                self.grupos.append({**g, "ultimo": dict(max(enviados, key=lambda e: e["data"]))})

        async def acao(client, entity, grupo):
            envio = grupo["ultimo"]
            texto = GroupManager.personalizar_mensagem_grupo(
                envio.get("texto", disparo["mensagem"]), grupo["aluno"], datetime.fromisoformat(envio["data"]))
            consulta = mensagens.quem_viu if modo == self.VIRAM else mensagens.quem_respondeu
            self.leituras[grupo["grupo_id"]] = await consulta(
                client, entity, envio, texto, lambda pessoa: equipe.eh_da_equipe(pessoa, pessoas))

        self.label_status.setText(f"⏳ Consultando {len(self.grupos)} grupo(s) no Telegram...")
        self.thread_consulta = PorGrupoThread(telegram_client, loop, self.grupos, entidades, acao, (0.3, 0.6))
        self.thread_consulta.progresso.connect(self._progresso)
        self.thread_consulta.concluido.connect(self._mostrar)
        self.thread_consulta.start()

    def _progresso(self, atual, total):
        self.barra.setValue(int(atual / total * 100))

    def _mostrar(self, feitos, erros):
        self.barra.hide()
        if self.modo == self.RESPONDERAM:
            self._mostrar_respostas(feitos, erros)
            return
        vistos = {gid for gid, (viram, _, _) in self.leituras.items() if viram}
        self._oferecer_lembrete([gid for gid in self.leituras if gid not in vistos], "em que ninguém viu")
        texto = f"👁 Vista por alguém em {len(vistos)} de {len(feitos)} grupo(s) consultado(s)."
        if erros:
            texto += f"   ⚠️ {len(erros)} não puderam ser consultados."
        self.label_status.setText(texto)

        linhas = []
        for g in sorted(self.grupos, key=lambda g: g["grupo_id"] in vistos):  # quem ninguém viu vem primeiro
            if g["grupo_id"] not in self.leituras:
                motivo = self.thread_consulta.motivos.get(g["grupo_id"], "não consultado")
                linhas.append([g["nome"], "—", f"⚠️ {motivo}"])
                continue
            viram, nao_viram, da_equipe = self.leituras[g["grupo_id"]]
            linhas.append([
                g["nome"],
                (self._nomes(viram) or "Ninguém ainda")
                + (f"\nEquipe da escola: {self._nomes(da_equipe)}" if da_equipe else ""),
                "(lista de participantes indisponível)" if nao_viram is None else ", ".join(nao_viram) or "—",
            ])
        nova = _tabela(["Grupo", "Viram", "Ainda não viram"], linhas)
        nova.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        nova.setItemDelegate(_LinhaInteira(nova))
        self.tabela = _trocar(self.layout(), self.tabela, nova)
        nova.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)  # nomes em várias linhas

    @staticmethod
    def _nomes(leituras):
        return ", ".join(f"{nome} ({data.strftime('%d/%m %H:%M')})" if data else nome for nome, data in leituras)

    def _mostrar_respostas(self, feitos, erros):
        com_resposta = {gid for gid, (respostas, _) in self.leituras.items() if respostas}
        self._oferecer_lembrete([gid for gid in self.leituras if gid not in com_resposta], "sem resposta")
        texto = f"💬 Alguém respondeu em {len(com_resposta)} de {len(feitos)} grupo(s) consultado(s)."
        if erros:
            texto += f"   ⚠️ {len(erros)} não puderam ser consultados."
        self.label_status.setText(texto)

        linhas = []
        for g in sorted(self.grupos, key=lambda g: g["grupo_id"] in com_resposta):  # sem resposta primeiro
            if g["grupo_id"] not in self.leituras:
                motivo = self.thread_consulta.motivos.get(g["grupo_id"], "não consultado")
                linhas.append([g["nome"], g["aluno"], f"⚠️ {motivo}"])
                continue
            respostas, da_equipe = self.leituras[g["grupo_id"]]
            linhas.append([g["nome"], g["aluno"], "\n".join(
                f"{nome} ({data.strftime('%d/%m %H:%M')}): {trecho}" for nome, data, trecho in respostas)
                or "Ninguém respondeu"])
            if da_equipe:
                linhas[-1][2] += "\nEquipe da escola: " + self._nomes([(nome, data) for nome, data, _ in da_equipe])
        nova = _tabela(["Grupo", "Aluno", "Responderam"], linhas)
        nova.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        nova.setItemDelegate(_LinhaInteira(nova))
        self.tabela = _trocar(self.layout(), self.tabela, nova)
        nova.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)

    def _oferecer_lembrete(self, ids, descricao):
        self._ids_lembrete = ids
        quantos = "o grupo" if len(ids) == 1 else f"os {len(ids)} grupos"
        self.botao_lembrete.setText(f"🔔 Lembrete para {quantos} {descricao}")
        self.botao_lembrete.setVisible(bool(ids))

    def _preparar_lembrete(self):
        self.grupos_lembrete = list(self._ids_lembrete)
        self.accept()

    def reject(self):
        self.thread_consulta.cancelado = True
        for sinal in (self.thread_consulta.progresso, self.thread_consulta.concluido):
            try:
                sinal.disconnect()
            except TypeError:
                pass  # já desconectado
        super().reject()


# =============================================================================
# AGENDAMENTOS
# =============================================================================

class ListarAgendadosThread(QThread):
    """Consulta no Telegram as mensagens agendadas de cada grupo"""

    progresso = pyqtSignal(int, int)
    concluido = pyqtSignal(list, list)  # agendamentos, erros (texto)

    _vivas = set()  # evita que o Python destrua a thread ainda em execução se a janela for fechada

    def __init__(self, telegram_client_manager, loop, grupos):
        super().__init__()
        self.telegram_client_manager = telegram_client_manager
        self.loop = loop
        self.grupos = grupos
        self.cancelado = False
        self._vivas.add(self)
        self.finished.connect(lambda: self._vivas.discard(self))

    def run(self):
        itens, erros = [], []
        try:
            asyncio.run_coroutine_threadsafe(self._listar(itens, erros), self.loop).result()
        except Exception as e:
            registrar_erro("Erro inesperado ao consultar agendamentos", e)
            erros.append(f"Erro inesperado: {mensagens.explicar_erro(e)}")
        self.concluido.emit(itens, erros)

    async def _consultar(self, entity):
        from telethon import functions
        return await self.telegram_client_manager.client(
            functions.messages.GetScheduledHistoryRequest(peer=entity, hash=0))

    async def _listar(self, itens, erros):
        for i, grupo in enumerate(self.grupos, 1):
            if self.cancelado:
                return
            try:
                res = await conexao.acompanhar(
                    self.telegram_client_manager, self._consultar(grupo["entity"]))
                itens.extend(self._agrupar(grupo, res.messages))
            except Exception as e:
                print(f"✗ {grupo['nome']}: {e!r}")
                parar = isinstance(e, (conexao.SemConexao, *mensagens.SESSAO_ENCERRADA))
                erros.extend(f"{g['nome']}: {mensagens.explicar_erro(e)}"
                             for g in (self.grupos[i - 1:] if parar else [grupo]))
                if parar:
                    return
            self.progresso.emit(i, len(self.grupos))
            await asyncio.sleep(0.2)

    @staticmethod
    def _agrupar(grupo, mensagens):
        """Uma entrada por envio: as fotos de um álbum são várias mensagens com o mesmo grouped_id"""
        envios = {}
        for m in mensagens:
            if getattr(m, "date", None) is None:
                continue
            chave = getattr(m, "grouped_id", None) or f"m{m.id}"
            envio = envios.setdefault(chave, {"grupo_id": grupo["id"], "grupo_nome": grupo["nome"],
                                              "data": m.date.astimezone(), "texto": "", "ids": []})
            envio["ids"].append(m.id)
            envio["texto"] = envio["texto"] or getattr(m, "message", "") or ""
        return list(envios.values())


class AgendamentosDialog(QDialog):
    """Mostra as mensagens agendadas no Telegram, por data, e cancela as marcadas"""

    # {grupo_id: set(ids das mensagens canceladas)}
    cancelados = pyqtSignal(dict)

    def __init__(self, parent, telegram_client, loop, grupos, ids_conhecidos):
        super().__init__(parent)
        self.telegram_client = telegram_client
        self.loop = loop
        self.grupos = grupos
        self.ids_conhecidos = ids_conhecidos  # grupos com agendamento feito por este app
        self.itens = []
        self._grupos_consultados = []
        self.thread_listar = None
        self.thread_cancelar = None

        self.setWindowTitle("Agendamentos")
        self.resize(920, 640)
        layout = QVBoxLayout(self)
        titulo = QLabel("Agendamentos")
        titulo.setStyleSheet(estilo.STYLE_TITULO)
        layout.addWidget(titulo)

        self.label_status = QLabel("")
        self.label_status.setWordWrap(True)
        layout.addWidget(self.label_status)

        self.filtro = QLineEdit()
        self.filtro.setPlaceholderText("Filtrar por grupo ou texto da mensagem...")
        self.filtro.textChanged.connect(self._montar_arvore)
        layout.addWidget(self.filtro)

        self.arvore = QTreeWidget()
        self.arvore.setStyleSheet(ESTILO_TABELA)
        self.arvore.setHeaderLabels(["Data / Grupo", "Mensagem"])
        self.arvore.setColumnWidth(0, 420)
        self.arvore.itemChanged.connect(lambda *_: self._atualizar_botoes())
        layout.addWidget(self.arvore, 1)

        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        layout.addWidget(self.barra)

        botoes = QHBoxLayout()
        self.botao_atualizar = QPushButton("🔄 Atualizar")
        self.botao_atualizar.clicked.connect(lambda: self._listar(self._grupos_consultados))
        self.botao_todos = QPushButton(f"🔎 Procurar em todos os {len(grupos)} grupos")
        self.botao_todos.setToolTip("Encontra também o que foi agendado direto no Telegram")
        self.botao_todos.clicked.connect(lambda: self._listar(self.grupos))
        self.botao_cancelar = QPushButton("")
        self.botao_cancelar.setProperty("tipo", "destrutivo")
        self.botao_cancelar.clicked.connect(self._cancelar_marcados)
        self.botao_fechar = QPushButton("Fechar")
        self.botao_fechar.clicked.connect(self.reject)
        for botao in (self.botao_atualizar, self.botao_todos):
            botao.setAutoDefault(False)
            botoes.addWidget(botao)
        botoes.addStretch(1)
        self.botao_cancelar.setAutoDefault(False)
        botoes.addWidget(self.botao_cancelar)
        botoes.addWidget(self.botao_fechar)
        layout.addLayout(botoes)

        self._listar([g for g in grupos if g["id"] in ids_conhecidos])

    # ---------- Consulta ----------

    def _ocupado(self):
        return self.thread_listar is not None or self.thread_cancelar is not None

    def _listar(self, grupos):
        self._grupos_consultados = grupos
        if not grupos:
            self.itens = []
            self._montar_arvore()
            self._mostrar_total([])
            return
        self.label_status.setText(f"⏳ Consultando {len(grupos)} grupo(s) no Telegram...")
        self.barra.setValue(0)
        self.thread_listar = ListarAgendadosThread(self.telegram_client, self.loop, grupos)
        self.thread_listar.progresso.connect(self._progresso)
        self.thread_listar.concluido.connect(self._ao_listar)
        self._atualizar_botoes()
        self.thread_listar.start()

    def _progresso(self, atual, total):
        self.barra.setValue(int(atual / total * 100))

    def _ao_listar(self, itens, erros):
        self.thread_listar = None
        self.itens = sorted(itens, key=lambda i: (i["data"], i["grupo_nome"]))
        self._montar_arvore()
        self._mostrar_total(erros)

    def _mostrar_total(self, erros):
        grupos = {i["grupo_id"] for i in self.itens}
        if self.itens:
            texto = f"{len(self.itens)} envio(s) agendado(s) em {len(grupos)} grupo(s)."
        elif erros and len(erros) >= len(self._grupos_consultados):
            motivo = erros[0].removeprefix(f"{self._grupos_consultados[0]['nome']}: ")
            self.label_status.setText(f"⚠️ Não foi possível consultar os agendamentos: {motivo}.\n"
                                      "Clique em Atualizar para tentar de novo.")
            return
        else:
            texto = "Nenhum agendamento encontrado."
        if len(self._grupos_consultados) < len(self.grupos):
            texto += (" Só foram consultados os grupos agendados por este app; use \"Procurar em todos\" "
                      "para ver os demais.")
        if erros:
            texto += f"\n⚠️ {len(erros)} grupo(s) não puderam ser consultados. Ex.: {erros[0]}"
        self.label_status.setText(texto)

    # ---------- Lista ----------

    def _montar_arvore(self, *_):
        busca = self.filtro.text().strip().casefold()
        por_data = defaultdict(list)
        for item in self.itens:
            if busca in f"{item['grupo_nome']} {item['texto']}".casefold():
                por_data[item["data"].replace(second=0, microsecond=0)].append(item)

        self.arvore.blockSignals(True)
        self.arvore.clear()
        marcavel = Qt.ItemFlag.ItemIsUserCheckable
        for data, itens in sorted(por_data.items()):
            pai = QTreeWidgetItem([f"📅 {data.strftime('%d/%m/%Y às %H:%M')}  ({len(itens)} grupo(s))", ""])
            pai.setFlags(pai.flags() | marcavel | Qt.ItemFlag.ItemIsAutoTristate)
            for item in itens:
                texto = " ".join(item["texto"].split()) or "(só anexos)"
                filho = QTreeWidgetItem([item["grupo_nome"], texto])
                filho.setToolTip(0, dica(item["grupo_nome"]))
                filho.setToolTip(1, dica(item["texto"]))
                filho.setFlags(filho.flags() | marcavel)
                filho.setCheckState(0, Qt.CheckState.Unchecked)
                filho.setData(0, Qt.ItemDataRole.UserRole, item)
                pai.addChild(filho)
            self.arvore.addTopLevelItem(pai)
        if len(por_data) == 1:
            self.arvore.expandAll()
        self.arvore.blockSignals(False)
        self._atualizar_botoes()

    def _marcados(self):
        marcados = []
        for i in range(self.arvore.topLevelItemCount()):
            pai = self.arvore.topLevelItem(i)
            for j in range(pai.childCount()):
                if pai.child(j).checkState(0) == Qt.CheckState.Checked:
                    marcados.append(pai.child(j).data(0, Qt.ItemDataRole.UserRole))
        return marcados

    def _atualizar_botoes(self):
        ocupado = self._ocupado()
        n = len(self._marcados())
        self.botao_cancelar.setText(f"🗑 Cancelar {n} envio(s)" if n else "Marque o que deseja cancelar")
        self.botao_cancelar.setEnabled(n > 0 and not ocupado)
        self.botao_atualizar.setEnabled(bool(self._grupos_consultados) and not ocupado)
        self.botao_todos.setEnabled(bool(self.grupos) and not ocupado)
        self.arvore.setEnabled(not ocupado)
        self.filtro.setEnabled(not ocupado)
        self.botao_fechar.setEnabled(self.thread_cancelar is None)
        self.barra.setVisible(ocupado)

    # ---------- Cancelamento ----------

    def _cancelar_marcados(self):
        marcados = self._marcados()
        grupos = {m["grupo_id"] for m in marcados}
        resposta = QMessageBox.question(
            self, "Cancelar agendamentos",
            f"Cancelar {len(marcados)} envio(s) agendado(s) em {len(grupos)} grupo(s)?\n\n"
            "Eles não serão mais enviados. Não dá para desfazer.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if resposta != QMessageBox.StandardButton.Yes:
            return

        envios = {}
        for m in marcados:
            envio = envios.setdefault(m["grupo_id"], {"grupo_id": m["grupo_id"], "nome": m["grupo_nome"],
                                                      "ids": []})
            envio["ids"].extend(m["ids"])
        self._em_cancelamento = envios

        async def acao(client, entity, grupo):
            await mensagens.apagar_agendadas(client, entity, grupo["ids"])

        self.thread_cancelar = PorGrupoThread(self.telegram_client, self.loop, list(envios.values()),
                                              {g["id"]: g["entity"] for g in self.grupos}, acao)
        self.thread_cancelar.progresso.connect(self._progresso)
        self.thread_cancelar.concluido.connect(self._ao_cancelar)
        self.label_status.setText("🗑 Cancelando agendamentos...")
        self.barra.setValue(0)
        self._atualizar_botoes()
        self.thread_cancelar.start()

    def _ao_cancelar(self, grupos_ok, erros):
        self.thread_cancelar.wait()
        self.thread_cancelar = None
        feitos = {gid: set(self._em_cancelamento[gid]["ids"]) for gid in grupos_ok}
        if feitos:
            self.cancelados.emit(feitos)
        if erros:
            QMessageBox.warning(self, "Concluído com erros",
                                "Não foi possível cancelar em:\n\n" + "\n".join(f"• {e}" for e in erros[:10]))
        self._listar(self._grupos_consultados)  # mostra o que de fato sobrou no Telegram

    def reject(self):
        if self.thread_cancelar is not None:
            return  # espera o cancelamento terminar
        if self.thread_listar is not None:
            self.thread_listar.cancelado = True
            self.thread_listar.progresso.disconnect()
            self.thread_listar.concluido.disconnect()
        super().reject()


# =============================================================================
# EQUIPE DA ESCOLA
# =============================================================================

class EquipeDialog(QDialog):
    """Lista de quem trabalha na escola. Aceito = a lista foi alterada e está em self.pessoas."""

    def __init__(self, parent, pessoas):
        super().__init__(parent)
        self.pessoas = list(pessoas)
        self.setWindowTitle("Equipe da escola")
        self.resize(620, 520)

        layout = QVBoxLayout(self)
        titulo = QLabel("Equipe da escola")
        titulo.setStyleSheet(estilo.STYLE_TITULO)
        layout.addWidget(titulo)
        explicacao = QLabel(
            "Escreva a tag entre chaves na mensagem, como {maria}, e o app a troca pelo @ da pessoa ao enviar. "
            "Quem participa do grupo é avisado pelo Telegram.\n\n"
            "Quem está nesta lista não conta em \"Quem visualizou\" e \"Quem respondeu\": os lembretes vão para "
            "os grupos em que nem o aluno nem a família viram ou responderam.")
        explicacao.setWordWrap(True)
        explicacao.setStyleSheet(f"color: {estilo.TEXTO_2};")
        layout.addWidget(explicacao)

        self.tabela = QTableWidget(0, 2)
        self.tabela.setStyleSheet(ESTILO_TABELA)
        self.tabela.setHorizontalHeaderLabels(["Tag", "@ no Telegram"])
        self.tabela.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.verticalHeader().setDefaultSectionSize(40)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                    | QAbstractItemView.EditTrigger.EditKeyPressed
                                    | QAbstractItemView.EditTrigger.AnyKeyPressed)
        for p in self.pessoas:
            self._acrescentar(f"{{{p['tag']}}}", f"@{p['usuario']}")
        layout.addWidget(self.tabela, 1)
        dica_editar = QLabel(
            "Para mudar uma tag ou um @, clique duas vezes nele. A lista da escola é atualizada sozinha quando o "
            "app abre; o que você mudar aqui vale só neste computador.")
        dica_editar.setWordWrap(True)
        dica_editar.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-size: 12px; font-style: italic;")
        layout.addWidget(dica_editar)

        botoes = QHBoxLayout()
        self.botao_adicionar = QPushButton("Adicionar pessoa")
        self.botao_adicionar.clicked.connect(self._adicionar)
        self.botao_remover = QPushButton("Remover")
        self.botao_remover.clicked.connect(self._remover)
        cancelar = QPushButton("Cancelar")
        cancelar.clicked.connect(self.reject)
        self.botao_salvar = QPushButton("Salvar")
        self.botao_salvar.setProperty("tipo", "primario")
        self.botao_salvar.clicked.connect(self._salvar)
        for botao in (self.botao_adicionar, self.botao_remover, None, cancelar, self.botao_salvar):
            if botao is None:
                botoes.addStretch(1)
                continue
            botao.setAutoDefault(False)  # o Enter termina a edição da linha, sem fechar a janela
            botoes.addWidget(botao)
        layout.addLayout(botoes)
        self.tabela.itemSelectionChanged.connect(self._atualizar_botoes)
        self._atualizar_botoes()

    def _atualizar_botoes(self):
        self.botao_remover.setEnabled(bool(self.tabela.selectionModel().selectedRows()))

    def _acrescentar(self, tag, usuario):
        linha = self.tabela.rowCount()
        self.tabela.insertRow(linha)
        self.tabela.setItem(linha, 0, QTableWidgetItem(tag))
        self.tabela.setItem(linha, 1, QTableWidgetItem(usuario))
        return linha

    def _adicionar(self):
        linha = self._acrescentar("", "")
        self.tabela.setCurrentCell(linha, 0)
        self.tabela.editItem(self.tabela.item(linha, 0))

    def _remover(self):
        for linha in sorted((i.row() for i in self.tabela.selectionModel().selectedRows()), reverse=True):
            self.tabela.removeRow(linha)

    def _salvar(self):
        pessoas = [{"tag": equipe.limpar_tag(self.tabela.item(i, 0).text()),
                    "usuario": equipe.limpar_usuario(self.tabela.item(i, 1).text())}
                   for i in range(self.tabela.rowCount())]
        pessoas = [p for p in pessoas if p["tag"] or p["usuario"]]  # linhas deixadas em branco
        problema = equipe.problema(pessoas)
        if problema:
            QMessageBox.warning(self, "Equipe da escola", problema)
            return
        self.pessoas = pessoas
        self.accept()


# =============================================================================
# ESPERANDO RESPOSTA
# =============================================================================

class RespostasDialog(QDialog):
    """Grupos em que a família escreveu e ninguém da escola respondeu, de quem espera há mais tempo para
    quem escreveu agora"""

    dispensadas_mudaram = pyqtSignal()
    aviso_mudou = pyqtSignal()
    PERIODOS = ((7, "Últimos 7 dias"), (30, "Últimos 30 dias"), (90, "Últimos 90 dias"))

    def __init__(self, parent, telegram_client, loop, grupos, pessoas, dispensadas, aviso):
        super().__init__(parent)
        self.telegram_client = telegram_client
        self.loop = loop
        self.grupos = grupos
        self.pessoas = pessoas
        self.dispensadas = dispensadas  # {id do grupo (texto): id da mensagem}; alterado aqui mesmo
        self.aviso = aviso              # {"ligado", "horas"}: o aviso do Windows; alterado aqui mesmo
        self.grupos_resposta = []       # ids escolhidos em "Responder pelo app"
        self._achados = {}              # {grupo_id: resultado de respostas.consultar}
        self._erros = []
        self._desfazer_lista = []       # [(grupo_id, resultado, dispensa anterior)]
        self._thread = None
        self._consulta = 0              # descarta o resultado de uma consulta já substituída
        self.linhas = []                # grupo de cada linha da tabela

        self.setWindowTitle("Esperando resposta")
        self.resize(1000, 620)
        layout = QVBoxLayout(self)
        topo = QHBoxLayout()
        titulo = QLabel("Esperando resposta")
        titulo.setStyleSheet(estilo.STYLE_TITULO)
        topo.addWidget(titulo)
        topo.addStretch(1)
        self.combo_periodo = QComboBox()
        for dias, texto in self.PERIODOS:
            self.combo_periodo.addItem(texto, dias)
        self.combo_periodo.setCurrentIndex(1)
        self.combo_periodo.currentIndexChanged.connect(lambda _: self._listar())
        topo.addWidget(self.combo_periodo)
        layout.addLayout(topo)
        self.label_status = QLabel("")
        self.label_status.setWordWrap(True)
        layout.addWidget(self.label_status)
        self.tabela = _tabela([], [])
        layout.addWidget(self.tabela, 1)
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        layout.addWidget(self.barra)
        nota = QLabel("Aparecem os grupos em que alguém de fora da equipe escreveu e ninguém da escola respondeu. "
                      "Um disparo para vários grupos feito neste computador não conta como resposta. Reações "
                      "também não."
                      + ("" if pessoas else "\n⚠️ A equipe está vazia: cadastre-a em \"Equipe\" para que as "
                                            "mensagens dela não apareçam aqui."))
        nota.setWordWrap(True)
        nota.setStyleSheet(f"color: {estilo.TEXTO_APAGADO}; font-size: 12px; font-style: italic;")
        layout.addWidget(nota)

        self.check_aviso = QCheckBox("Avisar no Windows quando alguém esperar mais de")
        self.check_aviso.setToolTip("O app confere a cada 15 minutos, enquanto estiver aberto, e avisa uma vez por "
                                    f"espera, só entre {HORARIO_INICIO}h e {HORARIO_FIM}h.\n"
                                    "Passado o prazo, o contador do botão também fica vermelho.")
        self.check_aviso.setChecked(aviso["ligado"])
        self.campo_horas = QSpinBox()
        self.campo_horas.setRange(1, preferencias.HORAS_AVISO_MAX)
        self.campo_horas.setKeyboardTracking(False)  # ao digitar "48", não passa pelo "4"
        self.campo_horas.setValue(aviso["horas"])
        self.campo_horas.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.campo_horas.setToolTip("De 1 a 720 horas (30 dias)")
        self.campo_horas.setFixedWidth(110)
        self.campo_horas.setEnabled(aviso["ligado"])
        self.check_aviso.toggled.connect(self.campo_horas.setEnabled)
        self.check_aviso.toggled.connect(self._mudar_aviso)
        self.campo_horas.valueChanged.connect(self._mudar_aviso)
        self._ajustar_sufixo()
        linha_aviso = QHBoxLayout()
        linha_aviso.addWidget(self.check_aviso)
        linha_aviso.addWidget(self.campo_horas)
        linha_aviso.addStretch(1)
        layout.addLayout(linha_aviso)

        self.botao_atualizar = QPushButton("🔄 Atualizar")
        self.botao_atualizar.clicked.connect(self._listar)
        self.botao_desfazer = QPushButton("Desfazer")
        self.botao_desfazer.setToolTip("Traz de volta o último grupo dispensado")
        self.botao_desfazer.clicked.connect(self._desfazer)
        self.botao_dispensar = QPushButton("Não precisa de resposta")
        self.botao_dispensar.setToolTip("Tira o grupo desta lista. Ele volta se a família escrever de novo.")
        self.botao_dispensar.clicked.connect(self._dispensar)
        self.botao_abrir = QPushButton("Abrir no Telegram")
        self.botao_abrir.clicked.connect(self._abrir_telegram)
        self.botao_responder = QPushButton("Responder pelo app")
        self.botao_responder.setProperty("tipo", "primario")
        self.botao_responder.clicked.connect(self._responder)
        fechar = QPushButton("Fechar")
        fechar.clicked.connect(self.reject)
        botoes = QHBoxLayout()
        for botao in (self.botao_atualizar, self.botao_desfazer, None, self.botao_dispensar, self.botao_abrir,
                      self.botao_responder, fechar):
            if botao is None:
                botoes.addStretch(1)
                continue
            botao.setAutoDefault(False)
            botoes.addWidget(botao)
        layout.addLayout(botoes)
        self.finished.connect(lambda _: self._parar())
        self._listar()

    def _ajustar_sufixo(self):
        self.campo_horas.setSuffix(" hora" if self.campo_horas.value() == 1 else " horas")

    def _mudar_aviso(self, _=None):
        self._ajustar_sufixo()
        self.aviso.update(ligado=self.check_aviso.isChecked(), horas=self.campo_horas.value())
        self.aviso_mudou.emit()

    def achados(self):
        """O que está na lista agora: {id do grupo: resultado da consulta}"""
        return dict(self._achados)

    # ---------- Consulta ----------

    def _parar(self):
        self._consulta += 1
        if isinstance(self._thread, PorGrupoThread):
            self._thread.cancelado = True
        self._thread = None

    def _da_equipe(self, pessoa):
        return equipe.eh_da_equipe(pessoa, self.pessoas)

    def _dispensa(self, grupo_id):
        return self.dispensadas.get(str(grupo_id), 0)

    def _listar(self):
        self._parar()
        atual = self._consulta
        self._achados, self._erros = {}, []
        self._desfazer_lista = []
        self._mostrar_tabela()
        dias = self.combo_periodo.currentData()
        disparos = respostas.Disparos(historico.carregar())
        ignorados = {g["id"]: self._dispensa(g["id"]) for g in self.grupos}
        self.label_status.setText("⏳ Procurando no Telegram os grupos com mensagens novas...")
        self.barra.setRange(0, 0)  # sem porcentagem: é uma consulta só
        self.barra.show()

        def criar():
            return respostas.candidatos(self.telegram_client.client, self.grupos, dias, self._da_equipe,
                                        disparos, ignorados)

        def ao_achar(candidatos, erro):
            if atual != self._consulta:
                return
            if erro is not None:
                self._terminar([f"{mensagens.explicar_erro(erro)}"], falhou=True)
                return
            if not candidatos:
                self._terminar([])
                return
            self.label_status.setText(f"⏳ Lendo as últimas mensagens de {len(candidatos)} grupo(s)...")
            self.barra.setRange(0, len(candidatos))
            achados = self._achados

            async def acao(client, entity, grupo):
                gid = grupo["grupo_id"]
                achado = await respostas.consultar(client, entity, gid, dias, self._da_equipe, disparos,
                                                   ignorados.get(gid, 0))
                if achado:
                    achados[gid] = {**achado, "supergrupo": mensagens.eh_supergrupo(entity)}

            entidades = {g["id"]: g["entity"] for g in self.grupos}
            self._thread = PorGrupoThread(self.telegram_client, self.loop, candidatos, entidades, acao, (0.15, 0.3))
            self._thread.progresso.connect(
                lambda n, _: self.barra.setValue(n) if atual == self._consulta else None)
            self._thread.concluido.connect(
                lambda _, erros: self._terminar(erros) if atual == self._consulta else None)
            self._thread.start()

        self._thread = TarefaThread(self.telegram_client, self.loop, criar)
        self._thread.concluida.connect(ao_achar)
        self._thread.start()

    def _terminar(self, erros, falhou=False):
        self._thread = None
        self.barra.hide()
        self._erros = erros
        self._mostrar_tabela()
        if falhou:
            self.label_status.setText(f"⚠️ Não foi possível consultar: {erros[0]}.\nClique em Atualizar para "
                                      "tentar de novo.")
            return
        self._mostrar_total()

    def _mostrar_total(self):
        n = len(self._achados)
        texto = ("🎉 Nenhum grupo esperando resposta neste período." if not n else
                 "💬 1 grupo esperando resposta." if n == 1 else f"💬 {n} grupos esperando resposta.")
        if self._erros:
            texto = texto if n else "Nenhum grupo esperando resposta entre os que puderam ser consultados."
            texto += f"\n⚠️ {len(self._erros)} grupo(s) não puderam ser consultados. Ex.: {self._erros[0]}"
        self.label_status.setText(texto)

    def _mostrar_tabela(self):
        nomes = {g["id"]: g["nome"] for g in self.grupos}
        self.linhas = sorted(self._achados, key=lambda gid: self._achados[gid]["desde"])
        nova = _tabela(["Grupo", "Esperando", "Quem escreveu", "Mensagem"], [
            [nomes[gid], respostas.ha_quanto_tempo(a["desde"]) + a["desde"].strftime("\n%d/%m %H:%M"),
             ", ".join(a["quem"]), a["texto"]]
            for gid, a in ((gid, self._achados[gid]) for gid in self.linhas)])
        cabecalho = nova.horizontalHeader()
        for coluna, peso in ((0, 260), (2, 180)):
            cabecalho.setSectionResizeMode(coluna, QHeaderView.ResizeMode.Interactive)
            nova.setColumnWidth(coluna, peso)
        nova.setWordWrap(True)
        nova.setItemDelegate(_LinhaInteira(nova))
        self.tabela = _trocar(self.layout(), self.tabela, nova)
        nova.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        nova.itemSelectionChanged.connect(self._atualizar_botoes)
        self._atualizar_botoes()

    # ---------- Ações ----------

    def _escolhidos(self):
        return [self.linhas[i.row()] for i in self.tabela.selectionModel().selectedRows()]

    def _atualizar_botoes(self):
        ids = self._escolhidos()
        self.botao_dispensar.setEnabled(bool(ids))
        # Um por vez: um envio para vários grupos é um disparo, que não conta como resposta
        self.botao_responder.setEnabled(len(ids) == 1)
        self.botao_responder.setToolTip("Escolha um grupo só" if len(ids) > 1 else
                                        "Marca o grupo na tela de envio, para você escrever a resposta. "
                                        "Nada é enviado ainda.")
        abre = len(ids) == 1 and self._achados[ids[0]]["supergrupo"]
        self.botao_abrir.setEnabled(abre)
        self.botao_abrir.setToolTip(
            "Abre a conversa no aplicativo do Telegram deste computador" if abre or not ids else
            "Escolha um grupo só" if len(ids) > 1 else
            "O Telegram não permite abrir este tipo de grupo por link. Procure-o no Telegram pelo nome.")
        self.botao_desfazer.setVisible(bool(self._desfazer_lista))

    def _dispensar(self):
        for gid in self._escolhidos():
            achado = self._achados.pop(gid)
            self._desfazer_lista.append((gid, achado, self._dispensa(gid)))
            self.dispensadas[str(gid)] = achado["ultimo_id"]
        self.dispensadas_mudaram.emit()
        self._mostrar_tabela()
        self._mostrar_total()

    def _desfazer(self):
        gid, achado, anterior = self._desfazer_lista.pop()
        if anterior:
            self.dispensadas[str(gid)] = anterior
        else:
            self.dispensadas.pop(str(gid), None)
        self._achados[gid] = achado
        self.dispensadas_mudaram.emit()
        self._mostrar_tabela()
        self._mostrar_total()

    def _abrir_telegram(self):
        gid = self._escolhidos()[0]
        entity = next(g["entity"] for g in self.grupos if g["id"] == gid)
        link = f"tg://privatepost?channel={entity.id}&post={self._achados[gid]['ultimo_id']}"
        if not QDesktopServices.openUrl(QUrl(link)):
            QMessageBox.warning(self, "Abrir no Telegram", "O aplicativo do Telegram não foi encontrado neste "
                                                           "computador.")

    def _responder(self):
        self.grupos_resposta = self._escolhidos()
        self.accept()

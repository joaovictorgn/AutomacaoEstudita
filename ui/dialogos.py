"""
Janelas auxiliares: resultado do disparo, histórico e agendamentos
"""
import os
import asyncio
from collections import defaultdict
from datetime import datetime

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
                             QLineEdit, QListWidget, QListWidgetItem, QProgressBar,
                             QPushButton, QSplitter, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget,
                             QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ui import styles as estilo
from telegram import conexao, mensagens
from ui.tarefas import PorGrupoThread
from ui.textos import QLabel, QMessageBox, dica
from utils import historico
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
                                       self.disparos[self.lista.currentRow()], modo)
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

    def __init__(self, parent, telegram_client, loop, entidades, disparo, modo=VIRAM):
        super().__init__(parent)
        self.modo = modo
        self.leituras = {}  # {grupo_id: (viram, nao_viram)} ou {grupo_id: [respostas]}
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
        nota = QLabel("Você não entra na conta. O Telegram só informa quem viu em grupos pequenos (até cerca "
                      "de 100 pessoas) e por cerca de 7 dias depois do envio." if modo == self.VIRAM else
                      "Conta quem escreveu qualquer coisa no grupo depois da mensagem (até 300 mensagens "
                      "seguintes), sem contar você e os bots.")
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
                envio.get("texto", disparo["mensagem"]), grupo["aluno"])
            consulta = mensagens.quem_viu if modo == self.VIRAM else mensagens.quem_respondeu
            self.leituras[grupo["grupo_id"]] = await consulta(client, entity, envio, texto)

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
        vistos = {gid for gid, (viram, _) in self.leituras.items() if viram}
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
            viram, nao_viram = self.leituras[g["grupo_id"]]
            linhas.append([
                g["nome"],
                ", ".join(f"{nome} ({data.strftime('%d/%m %H:%M')})" if data else nome
                          for nome, data in viram) or "Ninguém ainda",
                "(lista de participantes indisponível)" if nao_viram is None else ", ".join(nao_viram) or "—",
            ])
        nova = _tabela(["Grupo", "Viram", "Ainda não viram"], linhas)
        nova.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        nova.setItemDelegate(_LinhaInteira(nova))
        self.tabela = _trocar(self.layout(), self.tabela, nova)
        nova.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)  # nomes em várias linhas

    def _mostrar_respostas(self, feitos, erros):
        com_resposta = {gid for gid, respostas in self.leituras.items() if respostas}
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
            respostas = self.leituras[g["grupo_id"]]
            linhas.append([g["nome"], g["aluno"], "\n".join(
                f"{nome} ({data.strftime('%d/%m %H:%M')}): {trecho}" for nome, data, trecho in respostas)
                or "Ninguém respondeu"])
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

"""
Barra de navegação da tela principal: no alto da janela ou na lateral (que pode ser recolhida, só com
os ícones). Os botões são os mesmos nas duas posições; só mudam de lugar e de aparência.
"""
from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QMenu, QPushButton, QVBoxLayout, QWidget

from ui import styles as estilo
from ui.textos import QLabel

LARGURA = 248
LARGURA_RECOLHIDA = 76

# Desenhos de 24x24, só com linhas
_DESENHOS = {
    "enviar": "M21 3 10 14M21 3l-7 18-4-7-7-4z",
    "historico": "M12 7v5l3 2M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0",
    "agenda": "M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM3 10h18M8 3v4M16 3v4M9 15l2 2 4-4",
    "respostas": "M5 4h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-7l-5 4v-4H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM12 7.5v3.2l2 1.3",
    "equipe": "M5 8a4 4 0 1 0 8 0 4 4 0 1 0-8 0M2 21v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1M16 4.2a4 4 0 0 1 0 7.6M18.5 14.6A6 6 0 0 1 22 20v1",
    "dados": "M3 6a2 2 0 0 1 2-2h4l2 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
    "exportar": "M12 15V3M7 8l5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
    "importar": "M12 3v12M7 10l5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
    "copia": "M4 11a8 8 0 0 1 14-4l2 2M20 4v5h-5M20 13a8 8 0 0 1-14 4l-2-2M4 20v-5h5",
    "sair": "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9",
    "baixo": "M6 9l6 6 6-6",
    "cima": "M6 15l6-6 6 6",
    "esquerda": "M15 6l-6 6 6 6",
    "direita": "M9 6l6 6-6 6",
    "barra_alto": "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM3 9h18",
    "barra_lateral": "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM9 3v18",
}


def _desenho(nome, cor, lado, escala=1.0):
    pixels = round(lado * escala)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{pixels}" height="{pixels}" viewBox="0 0 24 24">'
           f'<path d="{_DESENHOS[nome]}" fill="none" stroke="{cor}" stroke-width="1.8" stroke-linecap="round" '
           'stroke-linejoin="round"/></svg>')
    imagem = QPixmap()
    imagem.loadFromData(svg.encode(), "SVG")
    imagem.setDevicePixelRatio(escala)
    return imagem


def icone(nome, cor=estilo.TEXTO_2, lado=20):
    """Ícone de linha, nítido também em telas com escala de 125%, 150%..."""
    resultado = QIcon()
    for escala in (1.0, 1.25, 1.5, 2.0):
        resultado.addPixmap(_desenho(nome, cor, lado, escala))
    resultado.addPixmap(_desenho(nome, estilo.TEXTO_APAGADO, lado, 2.0), QIcon.Mode.Disabled)
    return resultado


def _estilo_item(ativo=False, recolhido=False, sub=False, alto=False, seta=False):
    margem = ("9px 0px" if recolhido else f"8px {30 if seta else 9}px 8px 9px" if alto
              else f"9px 12px 9px {38 if sub else 16}px")
    fundo, borda, cor, peso = ((estilo.AMARELO_SUAVE, estilo.AMARELO_FORTE, estilo.TEXTO, "bold") if ativo
                               else ("transparent", "transparent", estilo.TEXTO_2, "normal"))
    return f"""
        QPushButton {{
            background-color: {fundo}; border: 1px solid {borda}; border-radius: 12px; color: {cor};
            font-size: {14 if sub or alto else 15}px; font-weight: {peso}; padding: {margem};
            text-align: {'center' if recolhido else 'left'};
        }}
        QPushButton:hover {{ background-color: {fundo if ativo else estilo.CARD_DESTAQUE}; color: {estilo.TEXTO}; }}
        QPushButton:focus {{ border-color: {estilo.AMARELO_FORTE if ativo else estilo.BORDA}; }}
        QPushButton:disabled {{ color: {estilo.TEXTO_APAGADO}; background-color: transparent; }}
    """


_ESTILO_SO_ICONE = f"""
    QPushButton {{ background-color: transparent; border: none; border-radius: 8px; padding: 6px; }}
    QPushButton:hover {{ background-color: {estilo.BORDA}; }}
"""


class BarraNavegacao(QWidget):
    posicao_mudou = pyqtSignal()  # foi para o alto ou para a lateral, ou foi recolhida (para gravar)

    FOTO_ALTO, FOTO_LATERAL, FOTO_RECOLHIDA = 36, 40, 40

    def __init__(self, parent, desenhar_avatar, lateral=False, recolhida=False):
        super().__init__(parent)
        self.setObjectName("barraNavegacao")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.desenhar_avatar = desenhar_avatar  # (dados da foto, iniciais, lado) -> QPixmap
        self.lateral = lateral
        self.recolhida = recolhida
        self._foto = (None, "")
        self._usuario = "Usuário conectado"
        self._conexao = ("", "")
        self._versao_nova = ""
        self._saindo = False
        self._dados_aberto = False
        self._miolo = None

        self.label_foto = QLabel()
        self.label_usuario = QLabel()
        self.label_usuario.setTextFormat(Qt.TextFormat.PlainText)
        self.label_detalhe = QLabel()  # telefone ou @usuário, na lateral
        self.label_detalhe.setTextFormat(Qt.TextFormat.PlainText)
        self.check_manter_grupos = QCheckBox("Lembrar seleção e filtros")
        self.check_manter_grupos.setToolTip(
            "Ao fechar e abrir o app, os grupos marcados, os filtros e a ordenação continuam como estavam")
        self.botao_atualizacao = QPushButton()
        self.botao_atualizacao.setProperty("tipo", "suave")
        self.botao_enviar = QPushButton()  # a tela atual
        self.botao_historico = QPushButton()
        self.botao_agendamentos = QPushButton()
        self.botao_respostas = QPushButton()
        self.botao_equipe = QPushButton()
        self.botao_dados = QPushButton()
        self.menu_dados = QMenu(self)
        self.botao_dados.clicked.connect(self._ao_clicar_dados)
        self.label_conexao = QLabel()
        self.botao_logout = QPushButton()
        self.botao_posicao = QPushButton()
        self.botao_posicao.clicked.connect(lambda: self.mudar(lateral=not self.lateral))
        self._seta_dados = QLabel(self.botao_dados)
        self._seta_dados.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._contador = QLabel(self.botao_respostas)  # quantos grupos esperam resposta
        self._contador.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._contador.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._esperando = (0, 0, "")  # grupos esperando, quantos passaram do prazo e o prazo por extenso
        self._sub_dados = []  # botões de "Dados" abertos dentro da lateral

        # Alça redonda na borda da lateral. É filha da janela, porque metade dela fica fora da barra
        self.alca = QPushButton(parent)
        self.alca.setFixedSize(26, 26)
        self.alca.setIconSize(QSize(14, 14))
        self.alca.setCursor(Qt.CursorShape.PointingHandCursor)
        self.alca.setStyleSheet(f"""
            QPushButton {{ background-color: {estilo.CARD}; border: 1px solid {estilo.BORDA};
                           border-radius: 13px; padding: 0px; }}
            QPushButton:hover {{ background-color: {estilo.CARD_DESTAQUE}; border-color: {estilo.AMARELO_FORTE}; }}
        """)
        self.alca.clicked.connect(lambda: self.mudar(recolhida=not self.recolhida))

        self._externo = QVBoxLayout(self)
        self._externo.setContentsMargins(0, 0, 0, 0)
        self._fixos = (self.label_foto, self.label_usuario, self.label_detalhe, self.check_manter_grupos,
                       self.botao_atualizacao, self.botao_enviar, self.botao_historico, self.botao_agendamentos,
                       self.botao_respostas, self.botao_equipe, self.botao_dados, self.label_conexao,
                       self.botao_logout, self.botao_posicao)

    # ---------- O que a tela principal informa ----------

    def acao_dados(self, texto, nome_icone, funcao):
        """Acrescenta uma opção a "Dados" (menu no alto; lista aberta na lateral)"""
        self.menu_dados.addAction(texto, funcao)
        sub = QPushButton(texto.removesuffix("...").removesuffix(" semanal"))
        sub.setIcon(icone(nome_icone, lado=18))
        sub.setIconSize(QSize(18, 18))
        sub.setStyleSheet(_estilo_item(sub=True))
        sub.setCursor(Qt.CursorShape.PointingHandCursor)
        sub.clicked.connect(funcao)
        self._sub_dados.append(sub)
        self._fixos += (sub,)

    def mostrar_usuario(self, texto):
        self._usuario = texto
        self._atualizar_textos()

    def mostrar_foto(self, dados, iniciais):
        self._foto = (dados, iniciais)
        self._atualizar_textos()

    def mostrar_conexao(self, texto, cor, fundo, explicacao):
        self._conexao = (texto, explicacao)
        self.label_conexao.setStyleSheet(
            f"color: {cor}; background-color: {fundo}; border-radius: 12px; padding: 6px 12px; font-weight: bold;")
        self._atualizar_textos()

    def mostrar_esperando(self, total, atrasados, prazo):
        """Contador do botão "Respostas": amarelo, ou vermelho se alguém passou do prazo"""
        self._esperando = (total, atrasados, prazo)
        self._atualizar_textos()

    def mostrar_atualizacao(self, versao):
        self._versao_nova = versao
        self._atualizar_textos()

    def mostrar_saindo(self):
        self._saindo = True
        self._atualizar_textos()

    # ---------- Posição ----------

    def mudar(self, lateral=None, recolhida=None):
        self.lateral = self.lateral if lateral is None else lateral
        self.recolhida = self.recolhida if recolhida is None else recolhida
        self.montar()
        self.posicao_mudou.emit()

    def montar(self):
        """Coloca os botões nos lugares da posição atual"""
        self.setUpdatesEnabled(False)
        for w in self._fixos:  # saem do miolo antigo antes de ele ser descartado
            w.setParent(self)
        if self._miolo is not None:
            self._externo.removeWidget(self._miolo)
            self._miolo.hide()
            self._miolo.deleteLater()
        self._miolo = QWidget()
        self._miolo.setProperty("transparente", True)
        if self.lateral:
            self.setFixedWidth(LARGURA_RECOLHIDA if self.recolhida else LARGURA)
            self._montar_lateral(QVBoxLayout(self._miolo))
        else:
            self.setMinimumWidth(0)
            self.setMaximumWidth(16777215)
            self._montar_alto(QHBoxLayout(self._miolo))
        self._externo.addWidget(self._miolo)
        self.setStyleSheet(
            f"#barraNavegacao {{ background-color: {estilo.CARD}; border: 1px solid {estilo.BORDA}; "
            "border-radius: 12px; }"
            "#cartaoUsuario, #cartaoOpcao { border-radius: 12px; background-color: " + estilo.CARD_DESTAQUE + "; }"
            "#cartaoOpcao { border: 1px solid " + estilo.BORDA + "; border-radius: 18px; }")
        self._atualizar_textos()
        self.setUpdatesEnabled(True)
        self.posicionar_alca()

    def _montar_alto(self, layout):
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(4)
        layout.addWidget(self.botao_posicao)
        layout.addWidget(self.label_foto)
        layout.addSpacing(4)
        nomes = QVBoxLayout()
        nomes.setSpacing(0)
        nomes.addStretch()
        nomes.addWidget(self.label_usuario)
        nomes.addWidget(self.label_detalhe)
        nomes.addStretch()
        layout.addLayout(nomes)
        layout.addSpacing(10)
        layout.addWidget(self.check_manter_grupos)
        layout.addStretch()
        for w in (self.botao_atualizacao, self.botao_enviar, self.botao_historico, self.botao_agendamentos,
                  self.botao_respostas, self.botao_equipe, self.botao_dados, self.label_conexao, self.botao_logout):
            layout.addWidget(w)

    def _montar_lateral(self, layout):
        fechada = self.recolhida
        layout.setContentsMargins(*(10, 16, 10, 12) if fechada else (14, 16, 14, 12))
        layout.setSpacing(4)

        logo = QLabel()
        logo.setPixmap(self._logo(fechada))
        topo = QHBoxLayout()
        if fechada:
            topo.addWidget(logo, 0, Qt.AlignmentFlag.AlignCenter)
        else:
            topo.addWidget(logo)
            topo.addStretch(1)
            topo.addWidget(self.botao_posicao)
            topo.addSpacing(8)  # a alça cobre a borda
        layout.addLayout(topo)
        layout.addSpacing(14)

        for w in (self.botao_enviar, self.botao_historico, self.botao_agendamentos, self.botao_respostas,
                  self.botao_equipe, self.botao_dados, *self._sub_dados):
            layout.addWidget(w)
        layout.addStretch(1)

        layout.addWidget(self.botao_atualizacao)
        opcao = QFrame()
        opcao.setObjectName("cartaoOpcao")
        layout_opcao = QHBoxLayout(opcao)
        layout_opcao.setContentsMargins(12, 8, 12, 8)
        layout_opcao.addWidget(self.check_manter_grupos)
        opcao.setVisible(not fechada)
        layout.addWidget(opcao)
        layout.addSpacing(4)

        cartao = QFrame()
        cartao.setObjectName("cartaoUsuario")
        if fechada:
            dentro = QVBoxLayout(cartao)
            dentro.setContentsMargins(4, 8, 4, 8)
            dentro.addWidget(self.label_foto, 0, Qt.AlignmentFlag.AlignCenter)
            dentro.addWidget(self.botao_logout, 0, Qt.AlignmentFlag.AlignCenter)
        else:
            dentro = QHBoxLayout(cartao)
            dentro.setContentsMargins(10, 12, 4, 12)
            dentro.setSpacing(8)
            dentro.addWidget(self.label_foto)
            nomes = QVBoxLayout()
            nomes.setSpacing(1)
            nomes.addWidget(self.label_usuario)
            nomes.addWidget(self.label_detalhe)
            dentro.addLayout(nomes, 1)
            dentro.addWidget(self.botao_logout)
        layout.addWidget(cartao)
        layout.addSpacing(4)
        layout.addWidget(self.label_conexao, 0, Qt.AlignmentFlag.AlignCenter if fechada else Qt.AlignmentFlag.AlignLeft)

    def _logo(self, pequeno):
        escala = self.devicePixelRatioF() or 1
        if pequeno:
            return QIcon("ui/icons/logo_app.ico").pixmap(QSize(40, 40), escala)
        imagem = QPixmap("ui/icons/logo_escola.png").copy(40, 25, 800, 235)  # sem a margem transparente
        imagem = imagem.scaledToWidth(round(140 * escala), Qt.TransformationMode.SmoothTransformation)
        imagem.setDevicePixelRatio(escala)
        return imagem

    # ---------- Aparência ----------

    def _atualizar_textos(self):
        """Textos, ícones e o que aparece, conforme a posição e o estado atuais"""
        if self._miolo is None:
            return
        lateral, fechada = self.lateral, self.lateral and self.recolhida
        nome, _, detalhe = self._usuario.partition(" • ")

        lado = self.FOTO_RECOLHIDA if fechada else self.FOTO_LATERAL if lateral else self.FOTO_ALTO
        self.label_foto.setFixedSize(lado, lado)
        self.label_foto.setPixmap(self.desenhar_avatar(*self._foto, lado))
        self.label_foto.setToolTip(self._usuario if fechada else "")
        self.label_foto.show()
        self.label_usuario.setText("Saindo..." if self._saindo else nome)
        self.label_usuario.setWordWrap(lateral)
        self.label_usuario.setStyleSheet(f"font-weight: bold; font-size: {15 if lateral else 14}px;")
        self.label_usuario.setVisible(not fechada)
        self.label_detalhe.setText(detalhe.removeprefix("📱 "))
        self.label_detalhe.setStyleSheet(f"color: {estilo.TEXTO_2}; font-size: 11px;")
        self.label_detalhe.setWordWrap(lateral)
        self.label_detalhe.setVisible(not fechada and bool(detalhe))
        self.check_manter_grupos.setVisible(not fechada)
        # No alto, textos curtos: a barra precisa caber em telas de 1366 pixels
        self.check_manter_grupos.setText("Lembrar seleção e filtros" if lateral else "Lembrar seleção")

        for botao, texto, nome_icone, dica in (
                (self.botao_enviar, "Enviar mensagens" if lateral else "Enviar", "enviar", ""),
                (self.botao_historico, "Histórico", "historico",
                 "Disparos já feitos, quem recebeu e exportação para Excel"),
                (self.botao_agendamentos, "Agendamentos" if lateral else "Agenda", "agenda",
                 "Ver e cancelar mensagens agendadas no Telegram"),
                (self.botao_respostas, "Esperando resposta" if lateral else "Respostas", "respostas",
                 "Grupos em que a família escreveu e ninguém da escola respondeu"),
                (self.botao_equipe, "Equipe", "equipe", "Quem trabalha na escola e as tags que marcam cada pessoa"),
                (self.botao_dados, "Dados", "dados", "Levar os modelos, o histórico e a equipe para outro computador")):
            ativo = botao is self.botao_enviar
            botao.setText("" if fechada else f"  {texto}" if lateral else f" {texto}")
            botao.setIcon(icone(nome_icone, estilo.TEXTO if ativo else estilo.TEXTO_2))
            botao.setIconSize(QSize(20, 20))
            botao.setStyleSheet(_estilo_item(ativo, fechada, alto=not lateral, seta=botao is self.botao_dados
                                             or (botao is self.botao_respostas and self._esperando[0] > 0)))
            botao.setCursor(Qt.CursorShape.ArrowCursor if ativo else Qt.CursorShape.PointingHandCursor)
            botao.setToolTip(f"{texto}: {dica[:1].lower()}{dica[1:]}" if fechada and dica else dica or texto)
            botao.show()
        self._atualizar_contador()
        self.botao_enviar.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # é só a marca da tela atual

        aberto = lateral and not fechada and self._dados_aberto
        for sub in self._sub_dados:
            sub.setVisible(aberto)
        self._seta_dados.setPixmap(_desenho("cima" if aberto else "baixo", estilo.TEXTO_2, 16,
                                            self.devicePixelRatioF() or 1))
        self._seta_dados.setStyleSheet("background: transparent;")
        self._seta_dados.setFixedSize(16, 16)
        if lateral:
            self._seta_dados.move(LARGURA - 2 * 14 - 32, 11)
        else:
            tamanho = self.botao_dados.sizeHint()
            self._seta_dados.move(tamanho.width() - 26, (tamanho.height() - 16) // 2)
        self._seta_dados.setVisible(not fechada)

        aviso = f"Versão {self._versao_nova}"  # curto no alto, onde falta largura em telas pequenas
        self.botao_atualizacao.setText(
            "⬆" if fechada else f"⬆ {aviso} disponível" if lateral else f"⬆ {aviso}")
        self.botao_atualizacao.setToolTip(f"{aviso} disponível")
        self.botao_atualizacao.setStyleSheet("QPushButton { padding: 9px 4px; }" if lateral else "")
        self.botao_atualizacao.setVisible(bool(self._versao_nova))

        texto, explicacao = self._conexao
        self.label_conexao.setText("●" if fechada else f"● {texto}")
        self.label_conexao.setToolTip(f"{texto}. {explicacao}" if fechada else explicacao)
        self.label_conexao.show()

        self.botao_logout.setIcon(icone("sair"))
        self.botao_logout.setIconSize(QSize(20, 20))
        self.botao_logout.setStyleSheet(_ESTILO_SO_ICONE)
        self.botao_logout.setToolTip("Saindo..." if self._saindo else "Sair da conta")
        self.botao_logout.setAccessibleName("Sair da conta")
        self.botao_logout.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_logout.show()

        self.botao_posicao.setIcon(icone("barra_alto" if lateral else "barra_lateral"))
        self.botao_posicao.setIconSize(QSize(20, 20))
        self.botao_posicao.setStyleSheet(_ESTILO_SO_ICONE)
        self.botao_posicao.setToolTip("Mover esta barra para o alto" if lateral else "Mover esta barra para a lateral")
        self.botao_posicao.setAccessibleName(self.botao_posicao.toolTip())
        self.botao_posicao.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_posicao.setVisible(not fechada)

        self.alca.setIcon(icone("direita" if fechada else "esquerda", lado=14))
        self.alca.setToolTip("Abrir a barra" if fechada else "Recolher a barra (só os ícones)")
        self.alca.setVisible(lateral)

    def _atualizar_contador(self):
        total, atrasados, prazo = self._esperando
        self._contador.setVisible(total > 0)
        if not total:
            return
        botao, fechada = self.botao_respostas, self.lateral and self.recolhida
        resumo = "1 grupo esperando resposta" if total == 1 else f"{total} grupos esperando resposta"
        if atrasados:
            resumo += f", {atrasados} há mais de {prazo}"
        botao.setToolTip(f"{resumo}.\n{botao.toolTip()}")
        cor, fundo = ((estilo.VERMELHO_TEXTO, estilo.VERMELHO_FUNDO) if atrasados
                      else (estilo.AMARELO_FORTE, estilo.AMARELO_SUAVE))
        self._contador.setText(str(total) if total < 100 else "99+")
        self._contador.setStyleSheet(f"color: {cor}; background-color: {fundo}; border: 1px solid {cor}; "
                                     "border-radius: 9px; font-size: 11px; font-weight: bold; padding: 0px;")
        largura = {1: 18, 2: 22}.get(len(self._contador.text()), 30)
        self._contador.setFixedSize(largura, 18)
        if fechada:
            self._contador.move(LARGURA_RECOLHIDA - 2 * 10 - largura, 2)
        elif self.lateral:
            self._contador.move(LARGURA - 2 * 14 - largura - 10, 10)
        else:
            tamanho = botao.sizeHint()
            self._contador.move(tamanho.width() - largura - 4, (tamanho.height() - 18) // 2)

    def _ao_clicar_dados(self):
        if self.lateral and not self.recolhida:
            self._dados_aberto = not self._dados_aberto
            self._atualizar_textos()
            return
        canto = self.botao_dados.rect().topRight() if self.lateral else self.botao_dados.rect().bottomLeft()
        self.menu_dados.popup(self.botao_dados.mapToGlobal(canto))

    def posicionar_alca(self):
        self.alca.move(self.geometry().right() - self.alca.width() // 2, self.y() + 30)
        self.alca.raise_()

    def event(self, evento):
        if evento.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            self.posicionar_alca()
        return super().event(evento)

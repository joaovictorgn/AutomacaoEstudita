"""
Janela de login do Telegram
"""
from PyQt6.QtWidgets import (QWidget, QPushButton, QVBoxLayout, QHBoxLayout,
                              QLineEdit, QStackedLayout, QGraphicsOpacityEffect, QComboBox)
from PyQt6.QtGui import QDesktopServices, QFont
from PyQt6.QtWidgets import QStyle, QStyleOptionComboBox, QStylePainter
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QPropertyAnimation, QUrl
import asyncio
import threading
import os

from config import WINDOW_WIDTH, WINDOW_HEIGHT, WINDOW_TITLE, TRANSITION_DURATION, LOGIN_FILE, SESSION_FILE
from ui.textos import QLabel
from utils.icone import identificar_janela
from utils.login_manager import LoginManager
from utils import telefone as fone
from telegram import conexao
from telegram.client import TelegramClientManager, traduzir_erro
from utils.erros import registrar as registrar_erro


class ComboPais(QComboBox):
    """Lista de países: aberta, mostra "Brasil  +55"; fechada, só o DDI ("+55")"""

    def paintEvent(self, _evento):
        pintor = QStylePainter(self)
        opcao = QStyleOptionComboBox()
        self.initStyleOption(opcao)
        sigla = self.currentData()
        if sigla:
            opcao.currentText = f"+{fone.ddi(sigla)}"
        pintor.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opcao)
        pintor.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, opcao)


class LoginWindow(QWidget):
    """Janela de autenticação no Telegram"""
    
    login_sucesso = pyqtSignal()
    # Funções que mexem na tela, pedidas pela thread do Telegram. Um QTimer criado naquela
    # thread nunca dispara, então tudo passa por este sinal, que roda na thread da interface
    _na_interface = pyqtSignal(object)
    
    def __init__(self):
        super().__init__()
        # 1. Impede redimensionamento e remove o botão de Maximizar
        self.setWindowFlags(Qt.WindowType.Window | 
                            Qt.WindowType.CustomizeWindowHint | 
                            Qt.WindowType.WindowTitleHint | 
                            Qt.WindowType.WindowCloseButtonHint | 
                            Qt.WindowType.WindowMinimizeButtonHint)
        
        # 2. Trava o tamanho da janela (ela não poderá ser esticada)
        self.setFixedSize(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.telegram_client = TelegramClientManager()
        self._na_interface.connect(self._executar_na_interface)
        
        # Criar loop que roda para sempre
        self.loop = asyncio.new_event_loop()
        
        def run_loop_forever():
            asyncio.set_event_loop(self.loop)
            self.loop.run_forever()
        
        self.loop_thread = threading.Thread(target=run_loop_forever, daemon=True)
        self.loop_thread.start()
        
        self.init_ui()
        identificar_janela(self)
        self.aplicar_fontes()
        self.carregar_dados_salvos()
        
        # NOVO: Carregar telefone salvo após criar a UI
        QTimer.singleShot(300, self.carregar_telefone_salvo)
        
    def init_ui(self):
        """Inicializa interface"""
        self.resize(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.setWindowTitle(WINDOW_TITLE)
        
        self.stack = QStackedLayout()
        self.criar_tela_config()
        self.criar_tela_codigo()
        self.criar_tela_2fa()
        self.criar_tela_entrando()

        # Com uma sessão salva, tenta entrar direto; o formulário só aparece se não der certo
        self._entrada_direta = os.path.exists(SESSION_FILE + ".session")
        if self._entrada_direta:
            self.stack.setCurrentIndex(self.TELA_ENTRANDO)
        
        layout_principal = QVBoxLayout()
        layout_principal.addLayout(self.stack)
        self.setLayout(layout_principal)
        
    def criar_tela_config(self):
        """Tela inicial"""
        tela = QWidget()
        layout = QVBoxLayout(tela)
        
        # Criar container centralizado com largura fixa
        container = QWidget()
        container.setMaximumWidth(400)  # Largura máxima dos campos
        layout_container = QVBoxLayout(container)
        layout_container.setSpacing(10)
        
        self.titulo = QLabel("Login")
        
        self.label_api_id = QLabel("Insira seu API ID:")
        self.label_status = self._criar_label_status()
        
        self.input_api_id = QLineEdit()
        self.input_api_id.setPlaceholderText("Seu API ID")
        self.input_api_id.setFixedHeight(40)  # Altura fixa
        
        self.label_hash = QLabel("Insira seu API Hash:")
        
        self.input_api_hash = QLineEdit()
        self.input_api_hash.setPlaceholderText("Seu API Hash")
        # Visível só enquanto é digitado ou colado
        self.input_api_hash.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.input_api_hash.setFixedHeight(40)
        
        self.label_telefone = QLabel("Telefone:")

        # País (com o DDI) e o número, formatado enquanto é digitado
        self.combo_pais = ComboPais()
        self.combo_pais.setFixedHeight(40)
        self.combo_pais.setFixedWidth(100)
        self.combo_pais.setMaxVisibleItems(12)
        for sigla, nome, ddi in fone.PAISES:
            self.combo_pais.addItem(f"{nome}  +{ddi}", sigla)
        self.combo_pais.view().setMinimumWidth(280)
        self.combo_pais.currentIndexChanged.connect(self._ao_mudar_pais)

        self.input_telefone = QLineEdit()
        self.input_telefone.setFixedHeight(40)
        self.input_telefone.textEdited.connect(self._formatar_telefone)
        self._telefone_anterior = ""

        linha_telefone = QHBoxLayout()
        linha_telefone.setSpacing(8)
        linha_telefone.addWidget(self.combo_pais)
        linha_telefone.addWidget(self.input_telefone)
        self._ao_mudar_pais()
        
        # Página do Telegram onde se criam o API ID e o API Hash
        self.botao_credenciais = QPushButton("🔑 Pegar API ID e API Hash no site")
        self.botao_credenciais.setProperty("tipo", "suave")
        self.botao_credenciais.setFixedHeight(36)
        self.botao_credenciais.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_credenciais.setToolTip(f"Abre {self.PAGINA_CREDENCIAIS} no navegador. Entre com o seu "
                                          "telefone, abra \"API development tools\" e copie os dois códigos.")
        self.botao_credenciais.clicked.connect(self.abrir_pagina_credenciais)

        self.botao_enviar_codigo = QPushButton("Login")
        self.botao_enviar_codigo.setFixedHeight(45)
        self.botao_enviar_codigo.setFixedWidth(200)
        self.botao_enviar_codigo.clicked.connect(self.iniciar_login)
        
        # Adicionar widgets ao container
        layout_container.addWidget(self.titulo, alignment=Qt.AlignmentFlag.AlignCenter)
        layout_container.addSpacing(20)
        layout_container.addWidget(self.botao_credenciais)
        layout_container.addSpacing(10)
        layout_container.addWidget(self.label_api_id, alignment=Qt.AlignmentFlag.AlignLeft)
        layout_container.addWidget(self.input_api_id)
        layout_container.addSpacing(10)
        layout_container.addWidget(self.label_hash, alignment=Qt.AlignmentFlag.AlignLeft)
        layout_container.addWidget(self.input_api_hash)
        layout_container.addSpacing(10)
        layout_container.addWidget(self.label_telefone, alignment=Qt.AlignmentFlag.AlignLeft)
        layout_container.addLayout(linha_telefone)
        layout_container.addWidget(self.label_status)
        layout_container.addSpacing(20)
        layout_container.addWidget(self.botao_enviar_codigo, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # Adicionar container centralizado ao layout principal
        layout.addStretch()
        layout.addWidget(container, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        
        self.stack.addWidget(tela)
        
    def criar_tela_codigo(self):
        """Tela de código"""
        tela = QWidget()
        layout = QVBoxLayout(tela)
        
        # Container centralizado
        container = QWidget()
        container.setMaximumWidth(400)
        layout_container = QVBoxLayout(container)
        layout_container.setSpacing(15)
        
        label = QLabel("Digite o código enviado")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.input_codigo = QLineEdit()
        self.input_codigo.setPlaceholderText("12345")
        self.input_codigo.setFixedHeight(40)
        self.input_codigo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.botao_confirmar_codigo = QPushButton("Confirmar código")
        self.botao_confirmar_codigo.setFixedHeight(45)
        self.botao_confirmar_codigo.setFixedWidth(200)
        self.botao_confirmar_codigo.clicked.connect(self.confirmar_codigo)
        
        layout_container.addWidget(label)
        layout_container.addWidget(self.input_codigo)
        self.label_status_codigo = self._criar_label_status()
        layout_container.addWidget(self.label_status_codigo)
        layout_container.addWidget(self.botao_confirmar_codigo, alignment=Qt.AlignmentFlag.AlignCenter)

        self.botao_voltar = QPushButton("Voltar")
        self.botao_voltar.setFixedWidth(200)
        self.botao_voltar.setToolTip("Corrigir o telefone ou pedir um novo código")
        self.botao_voltar.clicked.connect(self._voltar_para_inicio)
        layout_container.addWidget(self.botao_voltar, alignment=Qt.AlignmentFlag.AlignCenter)
        
        layout.addStretch()
        layout.addWidget(container, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        
        self.stack.addWidget(tela)
        
    def criar_tela_2fa(self):
        """Tela 2FA"""
        tela = QWidget()
        layout = QVBoxLayout(tela)
        
        # Container centralizado
        container = QWidget()
        container.setMaximumWidth(400)
        layout_container = QVBoxLayout(container)
        layout_container.setSpacing(15)
        
        label = QLabel("Senha 2FA")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.input_senha = QLineEdit()
        self.input_senha.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_senha.setPlaceholderText("Sua senha 2FA")
        self.input_senha.setFixedHeight(40)
        
        self.botao_confirmar_senha = QPushButton("Confirmar senha")
        self.botao_confirmar_senha.setFixedHeight(45)
        self.botao_confirmar_senha.setFixedWidth(200)
        self.botao_confirmar_senha.clicked.connect(self.confirmar_senha)
        
        layout_container.addWidget(label)
        layout_container.addWidget(self.input_senha)
        self.label_status_senha = self._criar_label_status()
        layout_container.addWidget(self.label_status_senha)
        layout_container.addWidget(self.botao_confirmar_senha, alignment=Qt.AlignmentFlag.AlignCenter)
        
        layout.addStretch()
        layout.addWidget(container, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        
        self.stack.addWidget(tela)
        
    TELA_LOGIN = 0
    TELA_ENTRANDO = 3
    LIMITE_RESPOSTA = 30        # segundos de espera pelo Telegram em cada etapa do login
    INTERVALO_TENTATIVAS = 8    # segundos entre as tentativas de entrar sem internet

    def criar_tela_entrando(self):
        """Aviso mostrado enquanto o app entra com a sessão salva"""
        tela = QWidget()
        layout = QVBoxLayout(tela)
        self.label_entrando = QLabel("Entrando na sua conta...")
        self.label_entrando.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_entrando.setWordWrap(True)

        # Só aparecem se não der para conectar
        self.botao_tentar = QPushButton("Tentar agora")
        self.botao_tentar.setFixedSize(220, 45)
        self.botao_tentar.clicked.connect(self._tentar_entrar_agora)
        self.botao_outra_conta = QPushButton("Entrar com outra conta")
        self.botao_outra_conta.setFixedWidth(220)
        self.botao_outra_conta.clicked.connect(self._desistir_entrada_direta)

        layout.addStretch()
        layout.addWidget(self.label_entrando)
        layout.addSpacing(20)
        for botao in (self.botao_tentar, self.botao_outra_conta):
            botao.hide()
            layout.addWidget(botao, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        self.stack.addWidget(tela)

    def _mostrar_falha_entrada(self, motivo):
        self.label_entrando.setText(f"{motivo}\n\nO app tenta de novo sozinho a cada poucos segundos.")
        self.botao_tentar.setEnabled(True)
        self.botao_tentar.show()
        self.botao_outra_conta.show()

    def _tentar_entrar_agora(self):
        self.label_entrando.setText("Entrando na sua conta...")
        self.botao_tentar.setEnabled(False)
        self.loop.call_soon_threadsafe(self._tentar_ja.set)

    def _desistir_entrada_direta(self):
        self._entrada.cancel()
        self._set_label_text("")
        self.stack.setCurrentIndex(self.TELA_LOGIN)

    async def _entrar_direto_async(self, api_id, api_hash):
        """Entra com a sessão salva. Nunca pede código: se ela não valer mais, mostra o formulário.
        Sem internet, continua tentando em vez de pedir o login à toa."""
        self._tentar_ja = asyncio.Event()
        while True:
            try:
                await conexao.exigir_conexao()
                await asyncio.wait_for(self.telegram_client.conectar(api_id, api_hash), self.LIMITE_RESPOSTA)
                if await asyncio.wait_for(self.telegram_client.esta_autorizado(), self.LIMITE_RESPOSTA):
                    self.login_sucesso.emit()
                    return
                aviso = ("O login salvo é de outro usuário do Windows ou de outro computador. Entre de novo."
                         if self.telegram_client.sessao_ilegivel else "Sua sessão foi encerrada. Entre de novo.")
                break
            except (ConnectionError, asyncio.TimeoutError) as e:
                motivo = traduzir_erro(e)
                print(f"Não foi possível entrar direto: {e!r}")
                self._na_interface.emit(lambda texto=motivo: self._mostrar_falha_entrada(texto))
            except Exception as e:
                aviso = traduzir_erro(e)
                break
            try:
                await asyncio.wait_for(self._tentar_ja.wait(), self.INTERVALO_TENTATIVAS)
            except asyncio.TimeoutError:
                pass
            self._tentar_ja.clear()
        self._atualizar_label_status(aviso)
        self._na_interface.emit(lambda: self.stack.setCurrentIndex(self.TELA_LOGIN))

    @staticmethod
    def _criar_label_status():
        """Linha de aviso (erros e andamento) das telas de código e de senha"""
        label = QLabel("")
        label.setWordWrap(True)
        label.setMinimumHeight(40)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return label

    def _executar_na_interface(self, funcao):
        funcao()

    def _voltar_para_inicio(self):
        self.input_codigo.clear()
        self._set_label_text("")
        self.trocar_tela_animada(0)

    # =========================================================================
    # TELEFONE
    # =========================================================================

    PAGINA_CREDENCIAIS = "https://my.telegram.org/apps"

    def abrir_pagina_credenciais(self):
        if not QDesktopServices.openUrl(QUrl(self.PAGINA_CREDENCIAIS)):
            self.label_status.setText(f"Não foi possível abrir o navegador. Acesse {self.PAGINA_CREDENCIAIS}")

    def _sigla_pais(self):
        return self.combo_pais.currentData() or fone.PADRAO

    def _ao_mudar_pais(self, *_):
        """Mostra o DDI do país no campo fechado e reformata o número para ele"""
        sigla = self._sigla_pais()
        self.combo_pais.setToolTip(f"{self.combo_pais.currentText()}. Clique para escolher outro país; "
                                   "com a lista aberta, digite o nome do país para achá-lo.")
        exemplo = {"BR": "11999999999", "US": "2025550123", "PT": "912345678"}
        self.input_telefone.setPlaceholderText(
            fone.formatar_nacional(sigla, exemplo.get(sigla, "")) or "Número")
        self._formatar_telefone(self.input_telefone.text())

    def _formatar_telefone(self, texto):
        """Formata enquanto a pessoa digita, sem tirar o cursor do lugar"""
        cursor = self.input_telefone.cursorPosition()
        com_ddi = texto.lstrip().startswith("+")
        sigla = fone.separar(texto, padrao=None)[0] if com_ddi else None
        if sigla:  # número colado ou digitado com o DDI: escolhe o país sozinho
            digitos = fone.separar(texto)[1]
            antes = len(digitos)
            self._mudar_pais(sigla)
        else:
            sigla, digitos = self._sigla_pais(), "".join(c for c in texto if c.isdigit())
            antes = sum(c.isdigit() for c in texto[:cursor])  # dígitos antes do cursor
            anterior = self._telefone_anterior
            # Backspace num "(", ")", "-" ou espaço: apaga também o dígito antes dele,
            # senão a formatação devolveria o símbolo e o cursor ficaria parado
            if (len(texto) < len(anterior) and len(digitos) == sum(c.isdigit() for c in anterior)
                    and antes > 0 and cursor < len(anterior) and not anterior[cursor].isdigit()):
                posicao_digito = [i for i, c in enumerate(texto[:cursor]) if c.isdigit()][-1]
                texto = texto[:posicao_digito] + texto[posicao_digito + 1:]
                digitos = "".join(c for c in texto if c.isdigit())
                antes -= 1
        novo = fone.formatar_nacional(sigla, digitos)
        if novo != self.input_telefone.text():
            self.input_telefone.setText(novo)
        posicao = 0
        for i, c in enumerate(novo):  # o cursor fica logo depois do mesmo dígito
            if antes == 0:
                break
            if c.isdigit():
                antes -= 1
                posicao = i + 1
        self.input_telefone.setCursorPosition(posicao if posicao or digitos else len(novo))
        self._telefone_anterior = novo

    def _mudar_pais(self, sigla):
        indice = self.combo_pais.findData(sigla)
        if indice >= 0 and indice != self.combo_pais.currentIndex():
            self.combo_pais.blockSignals(True)
            self.combo_pais.setCurrentIndex(indice)
            self.combo_pais.blockSignals(False)
            self._ao_mudar_pais()

    def _telefone_completo(self):
        """"+5511999999999", ou None se o número estiver incompleto"""
        sigla = self._sigla_pais()
        digitos = "".join(c for c in self.input_telefone.text() if c.isdigit())
        if not fone.minimo_digitos(sigla) <= len(digitos) <= fone.maximo_digitos(sigla):
            return None
        return fone.internacional(sigla, digitos)

    def aplicar_fontes(self):
        """Aplica fontes"""
        fonte_normal = QFont()
        fonte_normal.setPointSize(14)
        fonte_titulo = QFont()
        fonte_titulo.setPointSize(30)
        
        self.setFont(fonte_normal)
        if hasattr(self, 'titulo'):
            self.titulo.setFont(fonte_titulo)
    
    # =========================================================================
    # NOVOS MÉTODOS PARA SALVAR/CARREGAR DADOS COMPLETOS
    # =========================================================================
    
    def salvar_dados_login(self, api_id, api_hash, telefone):
        """Salva API ID, API Hash e telefone no arquivo login.txt"""
        try:
            # Criar diretório se não existir
            os.makedirs(os.path.dirname(LOGIN_FILE), exist_ok=True)
            
            # Escrever no formato especificado
            with open(LOGIN_FILE, 'w', encoding='utf-8') as f:
                f.write(f"api_id = {api_id}\n")
                f.write(f"api_hash = {api_hash}\n")
                f.write(f"phone = {telefone}\n")
            
            print(f"✓ Dados salvos em {LOGIN_FILE}")
            return True
        except Exception as e:
            registrar_erro("Erro ao salvar os dados de login", e)
            return False
    
    def carregar_dados_login(self):
        """Carrega API ID, API Hash e telefone do arquivo login.txt"""
        try:
            if not os.path.exists(LOGIN_FILE):
                print(f"Arquivo {LOGIN_FILE} não existe ainda")
                return None, None, None
            
            api_id = None
            api_hash = None
            telefone = None
            
            with open(LOGIN_FILE, 'r', encoding='utf-8') as f:
                for linha in f:
                    linha = linha.strip()
                    if linha.startswith('api_id ='):
                        api_id = linha.split('=', 1)[1].strip()
                    elif linha.startswith('api_hash ='):
                        api_hash = linha.split('=', 1)[1].strip()
                    elif linha.startswith('phone ='):
                        telefone = linha.split('=', 1)[1].strip()
            
            print("✓ Dados de login carregados")
            return api_id, api_hash, telefone
            
        except Exception as e:
            registrar_erro("Erro ao ler os dados de login", e)
            return None, None, None
    
    def carregar_telefone_salvo(self):
        """Carrega todos os dados salvos e preenche os campos"""
        api_id, api_hash, telefone = self.carregar_dados_login()
        
        campos_preenchidos = []
        
        if api_id:
            self.input_api_id.setText(api_id)
            campos_preenchidos.append("API ID")
        
        if api_hash:
            self.input_api_hash.setText(api_hash)
            campos_preenchidos.append("API Hash")
        
        if telefone:
            sigla, digitos = fone.separar(telefone)
            self._mudar_pais(sigla)
            self.input_telefone.setText(fone.formatar_nacional(sigla, digitos))
            self._telefone_anterior = self.input_telefone.text()
            campos_preenchidos.append("Telefone")

        if self._entrada_direta:
            if api_id and api_id.isdigit() and api_hash:
                self._entrada = asyncio.run_coroutine_threadsafe(
                    self._entrar_direto_async(api_id, api_hash), self.loop)
                return
            self.stack.setCurrentIndex(self.TELA_LOGIN)

        if campos_preenchidos:
            campos_texto = ", ".join(campos_preenchidos)
            print(f"✓ Campos carregados: {campos_texto}")
            
            # Adicionar feedback visual
            self.label_status.setText(f"✓ {campos_texto} carregado(s)")
            self.label_status.setStyleSheet("color: #28a745;")
            
            # Resetar cor depois de 2 segundos
            QTimer.singleShot(2000, lambda: self.label_status.setStyleSheet(""))
            QTimer.singleShot(2000, lambda: self.label_status.setText(""))
    
    # =========================================================================
            
    def carregar_dados_salvos(self):
        """Carrega credenciais salvas (REMOVIDO - agora usa carregar_telefone_salvo)"""
        # Este método não é mais necessário, pois carregar_telefone_salvo
        # já carrega API ID, API Hash e Telefone
        pass
            
    def iniciar_login(self):
        """Inicia login"""
        print("=" * 60)
        print("iniciar_login() CHAMADO!")
        print("=" * 60)
        
        api_id = self.input_api_id.text().strip()
        api_hash = self.input_api_hash.text().strip()
        
        # Validar campos
        if not api_id or not api_hash:
            self.label_status.setText("Preencha API ID e API Hash")
            return

        if not api_id.isdigit():
            self.label_status.setText("O API ID deve ter só números")
            return

        if not self.input_telefone.text().strip():
            self.label_status.setText("Digite o telefone")
            print("ERRO: Telefone vazio, abortando")
            return

        telefone = self._telefone_completo()
        if not telefone:
            self.label_status.setText("Telefone incompleto. Confira o DDD e o número."
                                      if self._sigla_pais() == "BR" else "Confira o número do telefone.")
            return
        
        # NOVO: Salvar todos os dados (API ID, API Hash e Telefone)
        self.salvar_dados_login(api_id, api_hash, telefone)
        
        print("Desabilitando botão...")
        self.botao_enviar_codigo.setEnabled(False)
        self.label_status.setText("Enviando...")
        
        print("Agendando corotina no loop...")
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._enviar_codigo_async(api_id, api_hash, telefone),
                self.loop
            )
            print(f"Future criado: {future}")
            
            def done_callback(f):
                print("Callback done_callback chamado!")
                self._na_interface.emit(lambda: self.botao_enviar_codigo.setEnabled(True))
            
            future.add_done_callback(done_callback)
            print("Callback adicionado ao future")
        except Exception as e:
            print(f"ERRO ao criar future: {e}")
            import traceback
            traceback.print_exc()
        
        print("=" * 60)
        
    async def _enviar_codigo_async(self, api_id, api_hash, telefone):
        """Envia código"""
        print("=" * 80)
        print("_enviar_codigo_async() INICIADO!")
        print("=" * 80)
        try:
            await conexao.exigir_conexao()
            await asyncio.wait_for(self.telegram_client.conectar(int(api_id), api_hash), self.LIMITE_RESPOSTA)
            print("[1/4] ✓ Cliente conectado!")
            
            print("[2/4] Verificando autorização...")
            autorizado = await asyncio.wait_for(self.telegram_client.esta_autorizado(), self.LIMITE_RESPOSTA)
            print(f"[2/4] Status de autorização: {autorizado}")
            
            if autorizado:
                print("[2/4] ✓ Já está autorizado!")
                print("Emitindo sinal login_sucesso...")
                self.login_sucesso.emit()
                print("Sinal emitido!")
                self._atualizar_label_status("Já logado ✅")
                return
            
            resultado = await asyncio.wait_for(self.telegram_client.enviar_codigo(telefone),
                                               self.LIMITE_RESPOSTA)
            print(f"[3/4] ✓ Código enviado! Resultado: {resultado}")
            
            print("[4/4] Atualizando UI...")
            self._atualizar_label_status("Código enviado para o seu Telegram")
            self._na_interface.emit(self._ir_para_tela_codigo)
            print("[4/4] Troca de tela agendada")
            
            print("=" * 80)
            print("_enviar_codigo_async() CONCLUÍDO COM SUCESSO!")
            print("=" * 80)
        except Exception as e:
            print("=" * 80)
            print(f"ERRO CRÍTICO em _enviar_codigo_async: {e}")
            print("=" * 80)
            import traceback
            traceback.print_exc()
            self._atualizar_label_status(traduzir_erro(e))
    
    def _atualizar_label_status(self, mensagem):
        """Atualiza o label de status (thread-safe)"""
        self._na_interface.emit(lambda: self._set_label_text(mensagem))
    
    def _set_label_text(self, texto):
        """Define o texto do aviso (nas três telas, pois só uma fica visível)"""
        for label in (self.label_status, self.label_status_codigo, self.label_status_senha):
            label.setText(texto)
        print(f"Label status atualizado para: {texto}")
    
    def _ir_para_tela_codigo(self):
        """Muda para tela de código"""
        print("Trocando para tela de código (índice 1)")
        self.trocar_tela_animada(1)
        print("Troca de tela solicitada")
            
    def confirmar_codigo(self):
        """Confirma código"""
        codigo = self.input_codigo.text().strip()
        if not codigo:
            return
        
        self.botao_confirmar_codigo.setEnabled(False)
        self._set_label_text("Confirmando...")
        asyncio.run_coroutine_threadsafe(self._confirmar_codigo_async(codigo), self.loop)
        
    async def _confirmar_codigo_async(self, codigo):
        """Confirma código async"""
        try:
            await conexao.exigir_conexao(self.telegram_client.client)
            sucesso, requer_2fa, msg = await asyncio.wait_for(
                self.telegram_client.fazer_login(codigo), self.LIMITE_RESPOSTA)
            print(f"Resultado fazer_login: sucesso={sucesso}, requer_2fa={requer_2fa}, msg={msg}")
            
            if sucesso:
                print("Login bem-sucedido! Emitindo sinal...")
                self.login_sucesso.emit()
                print("Sinal emitido!")
                self._atualizar_label_status(msg)
            elif requer_2fa:
                print("2FA necessário! Mudando para tela de senha...")
                self._atualizar_label_status(msg)
                self._na_interface.emit(self._ir_para_tela_2fa)
            else:
                print(f"Erro no login: {msg}")
                self._atualizar_label_status(msg)
        except Exception as e:
            print(f"ERRO em _confirmar_codigo_async: {e}")
            import traceback
            traceback.print_exc()
            self._atualizar_label_status(traduzir_erro(e))
        finally:
            self._na_interface.emit(lambda: self.botao_confirmar_codigo.setEnabled(True))
    
    def _ir_para_tela_2fa(self):
        """Muda para tela de 2FA"""
        print("Trocando para tela de 2FA (índice 2)")
        self.trocar_tela_animada(2)
            
    def confirmar_senha(self):
        """Confirma senha"""
        senha = self.input_senha.text().strip()
        if not senha:
            return
        
        self.botao_confirmar_senha.setEnabled(False)
        self._set_label_text("Confirmando...")
        asyncio.run_coroutine_threadsafe(self._confirmar_senha_async(senha), self.loop)
        
    async def _confirmar_senha_async(self, senha):
        """Confirma senha async"""
        print(f"_confirmar_senha_async iniciado")
        try:
            await conexao.exigir_conexao(self.telegram_client.client)
            sucesso, msg = await asyncio.wait_for(
                self.telegram_client.fazer_login_2fa(senha), self.LIMITE_RESPOSTA)
            print(f"Resultado fazer_login_2fa: sucesso={sucesso}, msg={msg}")
            
            if sucesso:
                print("Login 2FA bem-sucedido! Emitindo sinal...")
                self.login_sucesso.emit()
                print("Sinal emitido!")
                self._atualizar_label_status(msg)
            else:
                print(f"Erro no login 2FA: {msg}")
                self._atualizar_label_status(msg)
        except Exception as e:
            print(f"ERRO em _confirmar_senha_async: {e}")
            import traceback
            traceback.print_exc()
            self._atualizar_label_status(traduzir_erro(e))
        finally:
            self._na_interface.emit(lambda: self.botao_confirmar_senha.setEnabled(True))
            
    def trocar_tela_animada(self, indice, duracao=TRANSITION_DURATION):
        """Anima troca de tela"""
        print(f"trocar_tela_animada chamado com índice={indice}")
        tela_atual = self.stack.currentWidget()
        efeito = QGraphicsOpacityEffect()
        tela_atual.setGraphicsEffect(efeito)
        
        anim_out = QPropertyAnimation(efeito, b"opacity")
        anim_out.setDuration(duracao)
        anim_out.setStartValue(1)
        anim_out.setEndValue(0)
        
        def trocar():
            print(f"Executando troca para índice {indice}")
            tela_atual.setGraphicsEffect(None)
            self.stack.setCurrentIndex(indice)
            print(f"Índice atual do stack: {self.stack.currentIndex()}")
            
            nova_tela = self.stack.currentWidget()
            efeito_in = QGraphicsOpacityEffect()
            nova_tela.setGraphicsEffect(efeito_in)
            
            anim_in = QPropertyAnimation(efeito_in, b"opacity")
            anim_in.setDuration(duracao)
            anim_in.setStartValue(0)
            anim_in.setEndValue(1)
            nova_tela.anim = anim_in
            anim_in.start()
            print("Animação de entrada iniciada")
            
        anim_out.finished.connect(trocar)
        tela_atual.anim = anim_out
        anim_out.start()
        print("Animação de saída iniciada")
        
    def limpar_campos(self):
        """Depois do login, a senha, o código e o API Hash não ficam guardados na tela"""
        for campo in (self.input_senha, self.input_codigo, self.input_api_hash):
            campo.setText("")  # ao contrário de clear(), também apaga o que Ctrl+Z traria de volta

    def obter_cliente(self):
        """Retorna cliente"""
        if not self.telegram_client.api_id or not self.telegram_client.api_hash:
            api_id, api_hash = LoginManager.carregar_credenciais()
            if api_id and api_hash:
                self.telegram_client.api_id = api_id
                self.telegram_client.api_hash = api_hash
        
        return self.telegram_client
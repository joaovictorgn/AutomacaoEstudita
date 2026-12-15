"""
Ponto de entrada da aplicação
"""
import sys
import os
import ctypes
import threading


def avisar_e_sair(texto):
    """Mostra o problema sem depender do PyQt. O app abre sem console: sem isto, nada apareceria."""
    print(texto)
    if sys.platform == 'win32':
        ctypes.windll.user32.MessageBoxW(None, texto, "Automação Estudita", 0x10)
    sys.exit(CODIGO_JA_AVISADO)


CODIGO_JA_AVISADO = 3  # o AutomacaoEstudita.vbs só avisa nos outros casos

try:
    from PyQt6.QtWidgets import QApplication, QMessageBox
    from PyQt6.QtCore import QLockFile, QTimer

    from config import DATA_DIR, INSTALADO
    from ui.login_window import LoginWindow
    from ui.main_window import MainWindow
    from ui.styles import STYLE_MAIN, carregar_fontes
    from utils import erros
    from utils.icone import ID_APP, icone_app
except ImportError as e:
    if getattr(sys, "frozen", False):
        avisar_e_sair(f"Não foi possível abrir o app: falta um componente ({e.name or e}).\n\n"
                      "Instale o app de novo. Seu login, seus modelos e o histórico continuam salvos.")
    avisar_e_sair(f"Não foi possível abrir o app: falta um componente ({e.name or e}).\n\n"
                  "Na pasta do programa, abra o cmd e execute:\npip install -r requirements.txt")
except OSError as e:
    avisar_e_sair(f"Não foi possível abrir o app:\n{e}")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def fix_taskbar_icon():
    if sys.platform == 'win32':
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ID_APP)

def avisar_instalador():
    """O instalador procura este nome ([Code] de instalador/instalador.iss) para pedir que o app
    seja fechado antes de atualizar ou remover. O Windows o libera quando o app fecha."""
    if sys.platform == 'win32':
        return ctypes.windll.kernel32.CreateMutexW(None, False, "AutomacaoEstudita.Aberto")


def traduzir_qt(app):
    """Textos do próprio Qt em português: botões Sim/Não, menu do botão direito (Copiar, Colar...)"""
    from PyQt6.QtCore import QLibraryInfo, QTranslator
    tradutor = QTranslator(app)
    pasta = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if tradutor.load("qtbase_pt_BR", pasta):
        app.installTranslator(tradutor)
        return True
    print("⚠️ Tradução do Qt não encontrada; alguns botões aparecerão em inglês")
    return False


def testar():
    """AutomacaoEstudita.exe --testar: confere se o programa montado está completo, sem abrir janela"""
    import openpyxl, ssl, telethon  # noqa: F401, E401  (carregados só quando usados)
    from PyQt6.QtGui import QImageReader, QPixmap
    from utils import historico  # noqa: F401

    app = QApplication(sys.argv)
    formatos = {bytes(f).decode() for f in QImageReader.supportedImageFormats()}
    problemas = [f"formato {f}" for f in ("svg", "png", "jpeg", "webp", "ico") if f not in formatos]
    problemas += [a for a in ("ui/icons/check.svg", "ui/icons/arrow_down.svg", "ui/icons/arrow_up.svg",
                              "ui/icons/logo_app.ico") if QPixmap(a).isNull()]
    if not carregar_fontes():
        problemas.append("fontes")
    if not traduzir_qt(app):
        problemas.append("tradução do Qt")
    from utils.ortografia import corretor
    corretor._carregar()
    if not corretor.pronto or corretor.erros("redação") or not corretor.erros("concerteza"):
        problemas.append("dicionário do corretor ortográfico")
    from telegram import sessao  # noqa: F401
    from utils import protecao
    try:
        if protecao.decifrar(protecao.cifrar(b"teste")) != b"teste":
            raise OSError("o conteúdo voltou diferente")
    except OSError as e:
        problemas.append(f"proteção da conta pelo Windows ({e})")
    del app
    if problemas:
        print("Falta:", ", ".join(problemas))
        sys.exit(1)
    sys.exit(0)

class AppController:
    """Gerenciador central da aplicação para manter referências das janelas"""
    def __init__(self):
        self.janela_login = None
        self.janela_principal = None
        
        # Iniciar interface
        self.mostrar_login()

    def mostrar_login(self):
        self.janela_login = LoginWindow()
        self.janela_login.setWindowIcon(icone_app())
        # Conectar o sinal usando um QTimer para garantir que a troca 
        # de janelas ocorra na Thread da GUI (Main Thread)
        self.janela_login.login_sucesso.connect(self.preparar_troca_janela)
        self.janela_login.show()

    def preparar_troca_janela(self):
        # O QTimer.singleShot(0, ...) garante que o código rode na thread principal
        # evitando crashes de threading com o Telethon
        QTimer.singleShot(0, self.ao_login_sucesso)

    def ao_login_sucesso(self):
        telegram_client = self.janela_login.obter_cliente()
        loop = self.janela_login.loop  # <-- PEGAR O LOOP
        
        # Passar o loop aqui
        self.janela_principal = MainWindow(telegram_client, loop)
        self.janela_principal.logout_concluido.connect(self.ao_logout)
        self.janela_principal.setWindowIcon(icone_app())
        self.janela_principal.show()
            
        # 3. Fechar a de login
        if self.janela_login:
            self.janela_login.close()
            self.janela_login.limpar_campos()
            # Opcional: remover referência para liberar memória
            # self.janela_login = None 

    def ao_logout(self):
        """Volta para a tela de login. Ela abre antes de a principal fechar, pois o Qt
        encerra o app quando a última janela visível é fechada."""
        janela_antiga = self.janela_principal
        self.mostrar_login()
        self.janela_principal = None
        janela_antiga.fechar_sem_confirmar()
        janela_antiga.loop.call_soon_threadsafe(janela_antiga.loop.stop)

def main():
    """Função principal"""
    os.chdir(BASE_DIR)  # os estilos usam caminhos como ui/icons/check.svg
    if "--testar" in sys.argv:
        testar()
    if INSTALADO:
        avisar_instalador()
        from utils import atualizacao
        threading.Thread(target=atualizacao.limpar_downloads, daemon=True).start()  # instaladores já usados
    fix_taskbar_icon()
    app = QApplication(sys.argv)
    traduzir_qt(app)
    carregar_fontes()
    app.setStyleSheet(STYLE_MAIN)
    app.setWindowIcon(icone_app())
    erros.instalar()

    # Duas janelas do app disputariam a mesma sessão do Telegram, e uma delas falharia
    trava = QLockFile(os.path.join(DATA_DIR, "app.lock"))
    trava.setStaleLockTime(0)  # só vale enquanto o outro app estiver mesmo aberto
    if not trava.tryLock(100) and trava.error() == QLockFile.LockError.LockFailedError:
        QMessageBox.information(None, "Automação Estudita", "O app já está aberto. Procure a janela dele na "
                                                            "barra de tarefas.")
        return

    # Criar o controlador que manterá a aplicação viva
    controller = AppController()
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
"""
Ponto de entrada da aplicação
"""
import sys
import os
import ctypes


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

    from config import DATA_DIR
    from ui.login_window import LoginWindow
    from ui.main_window import MainWindow
    from ui.styles import STYLE_MAIN
    from utils import erros
    from utils.icone import ID_APP, icone_app
except ImportError as e:
    avisar_e_sair(f"Não foi possível abrir o app: falta um componente ({e.name or e}).\n\n"
                  "Na pasta do programa, abra o cmd e execute:\npip install -r requirements.txt")
except OSError as e:
    avisar_e_sair(f"Não foi possível abrir o app:\n{e}")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def fix_taskbar_icon():
    if sys.platform == 'win32':
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ID_APP)

def resource_path(relative_path):
    """ Retorna o caminho absoluto para o recurso, funciona em dev e no PyInstaller """
    try:
        # Caminho da pasta temporária do PyInstaller
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)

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
    fix_taskbar_icon()
    app = QApplication(sys.argv)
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
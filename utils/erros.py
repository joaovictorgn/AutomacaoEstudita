"""
Erros inesperados: ficam gravados em erros.log (%APPDATA%/AutomacaoEstudita) e aparecem numa janela.
Sem isso, o PyQt encerra o app sem explicação quando um erro escapa numa tela.
"""
import os
import sys
import threading
import traceback
from datetime import datetime

from PyQt6.QtCore import QObject, pyqtSignal

from config import DATA_DIR, VERSAO

ARQUIVO_ERROS = os.path.join(DATA_DIR, "erros.log")
TAMANHO_MAX = 1024 * 1024

_avisos = []  # problemas encontrados ao ler os dados, para a tela principal mostrar ao abrir


def avisar(texto):
    """Guarda um aviso para o usuário, quando o problema aparece longe da interface"""
    print(f"⚠️ {texto}")
    if texto not in _avisos:
        _avisos.append(texto)


def retirar_avisos():
    avisos = list(_avisos)
    _avisos.clear()
    return avisos


def registrar(contexto, erro):
    """Grava o erro, com os detalhes técnicos, em erros.log"""
    detalhes = "".join(traceback.format_exception(type(erro), erro, erro.__traceback__))
    print(f"✗ {contexto}\n{detalhes}")
    try:
        if os.path.exists(ARQUIVO_ERROS) and os.path.getsize(ARQUIVO_ERROS) > TAMANHO_MAX:
            os.replace(ARQUIVO_ERROS, ARQUIVO_ERROS + ".antigo")
        with open(ARQUIVO_ERROS, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%d/%m/%Y %H:%M:%S}] versão {VERSAO} - {contexto}\n{detalhes}\n")
    except OSError as e:
        print(f"⚠️ Não foi possível gravar {ARQUIVO_ERROS}: {e}")
    return detalhes


class _Janela(QObject):
    """Mostra o erro na thread da interface, venha ele de onde vier"""

    _mostrar = pyqtSignal(str, str)

    def __init__(self):
        super().__init__()
        self._aberta = False
        self._mostrar.connect(self._abrir)

    def mostrar(self, erro, detalhes):
        self._mostrar.emit(str(erro) or type(erro).__name__, detalhes)

    def _abrir(self, resumo, detalhes):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication
        from ui.textos import QMessageBox

        if self._aberta:  # um erro que se repete não abre uma pilha de janelas
            return
        self._aberta = True
        try:
            caixa = QMessageBox(QMessageBox.Icon.Critical, "Erro inesperado",
                                "Aconteceu um erro inesperado e a última ação pode não ter sido concluída.",
                                QMessageBox.StandardButton.Ok, QApplication.activeWindow())
            caixa.setTextFormat(Qt.TextFormat.PlainText)
            caixa.setInformativeText(
                f"{resumo[:300]}\n\nSe continuar acontecendo, feche e abra o app. Os detalhes ficaram "
                f"gravados em:\n{ARQUIVO_ERROS}")
            caixa.setDetailedText(detalhes)
            caixa.exec()
        finally:
            self._aberta = False


_janela = None


def instalar():
    """Passa a capturar os erros que escaparem. Chame depois de criar o QApplication."""
    global _janela
    _janela = _Janela()

    def tratar(tipo, erro, rastro):
        if issubclass(tipo, KeyboardInterrupt):
            sys.__excepthook__(tipo, erro, rastro)
            return
        erro = (erro or tipo()).with_traceback(rastro)
        _janela.mostrar(erro, registrar("Erro inesperado", erro))

    sys.excepthook = tratar
    threading.excepthook = lambda args: tratar(args.exc_type, args.exc_value, args.exc_traceback)

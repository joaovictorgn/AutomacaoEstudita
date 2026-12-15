"""
Rótulos e avisos que mostram o texto exatamente como ele é. Por padrão, o Qt interpreta como HTML qualquer
texto que pareça HTML: um grupo com uma tag no nome poderia carregar uma imagem ou mudar a tela.
Use estas classes no lugar das do PyQt. Quem precisa mesmo de formatação chama setTextFormat(RichText).
"""
import html

from PyQt6 import QtWidgets
from PyQt6.QtCore import Qt


def dica(texto):
    """Texto para setToolTip, que não tem a opção de texto comum"""
    texto = texto or ""
    if not Qt.mightBeRichText(texto):
        return texto
    return "<span>" + html.escape(texto).replace("\n", "<br>") + "</span>"


class QLabel(QtWidgets.QLabel):
    def __init__(self, texto="", parent=None):
        if texto is None or isinstance(texto, QtWidgets.QWidget):  # QLabel(parent)
            texto, parent = "", texto
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(texto)

    def setToolTip(self, texto):
        super().setToolTip(dica(texto))


_Botao = QtWidgets.QMessageBox.StandardButton
_Icone = QtWidgets.QMessageBox.Icon


class QMessageBox(QtWidgets.QMessageBox):
    def __init__(self, icone=_Icone.NoIcon, titulo="", texto="", botoes=_Botao.NoButton, parent=None):
        if icone is None or isinstance(icone, QtWidgets.QWidget):  # QMessageBox(parent)
            icone, parent = _Icone.NoIcon, icone
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setIcon(icone)
        self.setWindowTitle(titulo)
        self.setText(texto)
        self.setStandardButtons(botoes)

    def setInformativeText(self, texto):
        super().setInformativeText("")
        super().setInformativeText(" ")  # cria o rótulo, para ajustá-lo antes de pôr o texto
        rotulo = self.findChild(QtWidgets.QLabel, "qt_msgbox_informativelabel")
        if rotulo is not None:
            rotulo.setTextFormat(Qt.TextFormat.PlainText)
        super().setInformativeText(texto)

    @classmethod
    def _mostrar(cls, icone, parent, titulo, texto, botoes, padrao):
        caixa = cls(icone, titulo, texto, botoes, parent)
        if padrao != _Botao.NoButton:
            caixa.setDefaultButton(padrao)
        return _Botao(caixa.exec())

    @classmethod
    def information(cls, parent, titulo, texto, botoes=_Botao.Ok, padrao=_Botao.NoButton):
        return cls._mostrar(_Icone.Information, parent, titulo, texto, botoes, padrao)

    @classmethod
    def warning(cls, parent, titulo, texto, botoes=_Botao.Ok, padrao=_Botao.NoButton):
        return cls._mostrar(_Icone.Warning, parent, titulo, texto, botoes, padrao)

    @classmethod
    def question(cls, parent, titulo, texto, botoes=_Botao.Yes | _Botao.No, padrao=_Botao.NoButton):
        return cls._mostrar(_Icone.Question, parent, titulo, texto, botoes, padrao)

"""
Liga o corretor ortográfico (utils/ortografia.py) a uma caixa de texto: sublinhado vermelho nas
palavras desconhecidas e sugestões no botão direito do mouse.
"""
from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat, QTextCursor

from utils.ortografia import corretor


def _utf16(texto, i):
    """Posição em Python -> posição no Qt (que conta emoji como 2)"""
    return len(texto[:i].encode("utf-16-le")) // 2


def _python(texto, posicao_qt):
    """Posição no Qt -> posição em Python"""
    contadas = 0
    for i, c in enumerate(texto):
        if contadas >= posicao_qt:
            return i
        contadas += 2 if ord(c) > 0xFFFF else 1
    return len(texto)


class _Realce(QSyntaxHighlighter):
    def __init__(self, documento):
        super().__init__(documento)
        self.formato = QTextCharFormat()
        self.formato.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SpellCheckUnderline)
        self.formato.setUnderlineColor(QColor("#e5484d"))

    def highlightBlock(self, texto):
        for inicio, tamanho in corretor.erros(texto):
            a = _utf16(texto, inicio)
            self.setFormat(a, _utf16(texto, inicio + tamanho) - a, self.formato)


class _Aviso(QObject):
    pronto = pyqtSignal()


_aviso = _Aviso()
_realces = []


def _ao_carregar():
    _aviso.pronto.emit()  # vem da thread de carga; o sinal leva para a thread da interface


corretor.ao_carregar = _ao_carregar
_aviso.pronto.connect(lambda: [r.rehighlight() for r in list(_realces)])


def ativar(caixa):
    """Liga o corretor na caixa de texto (QTextEdit)"""
    if not corretor.pronto and not getattr(corretor, "_carregando", False):
        corretor._carregando = True
        corretor.carregar_em_segundo_plano()
    realce = _Realce(caixa.document())
    _realces.append(realce)
    realce.destroyed.connect(lambda *_: _realces.remove(realce) if realce in _realces else None)
    caixa._realce_ortografia = realce
    caixa.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    caixa.customContextMenuRequested.connect(lambda pos: _menu(caixa, pos))


def opcoes_para(caixa, cursor):
    """(início, fim, palavra, sugestões) da palavra errada no cursor, ou None"""
    bloco = cursor.block()
    texto = bloco.text()
    posicao = _python(texto, cursor.position() - bloco.position())
    achada = corretor.palavra_em(texto, posicao)
    if not achada:
        return None
    inicio, palavra = achada
    if (inicio, len(palavra)) not in corretor.erros(texto):
        return None
    a = bloco.position() + _utf16(texto, inicio)
    b = bloco.position() + _utf16(texto, inicio + len(palavra))
    return a, b, palavra, corretor.sugestoes(palavra)


def trocar(caixa, inicio, fim, nova):
    cursor = caixa.textCursor()
    cursor.setPosition(inicio)
    cursor.setPosition(fim, QTextCursor.MoveMode.KeepAnchor)
    cursor.insertText(nova)


def adicionar(palavra):
    corretor.adicionar(palavra)
    for r in list(_realces):
        r.rehighlight()


def _menu(caixa, pos):
    menu = caixa.createStandardContextMenu(pos)
    achada = opcoes_para(caixa, caixa.cursorForPosition(pos))
    if achada:
        inicio, fim, palavra, sugestoes = achada
        primeira = menu.actions()[0] if menu.actions() else None
        novas = []
        if sugestoes:
            for s in sugestoes:
                acao = menu.addAction(s)
                fonte = acao.font()
                fonte.setBold(True)
                acao.setFont(fonte)
                acao.triggered.connect(lambda _=False, s=s: trocar(caixa, inicio, fim, s))
                novas.append(acao)
        else:
            sem = menu.addAction("(nenhuma sugestão)")
            sem.setEnabled(False)
            novas.append(sem)
        incluir = menu.addAction(f"Adicionar \"{palavra}\" ao dicionário")
        incluir.triggered.connect(lambda: adicionar(palavra))
        novas.append(incluir)
        separador = menu.addSeparator()
        novas.append(separador)
        for acao in novas:  # as sugestões vêm antes de Copiar/Colar
            menu.removeAction(acao)
            menu.insertAction(primeira, acao)
    menu.exec(caixa.viewport().mapToGlobal(pos))
    menu.deleteLater()

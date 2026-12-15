"""
Estilos da interface PyQt6 - MODO NOTURNO (mesma identidade da plataforma Estudita)

Fontes:
    Caveat  -> títulos manuscritos
    Figtree -> todo o resto do texto
    (arquivos .ttf na pasta "fonts"; chame carregar_fontes() depois de criar o QApplication)

Cores: tokens de :root[data-theme="dark"] da plataforma.
Os valores ficam em constantes para que as telas usem os mesmos nomes
(ex.: from styles import AMARELO, BORDA) em vez de repetir códigos hexadecimais.
"""
import os
from string import Template

# =============================================================================
# CORES
# =============================================================================

# Base
FUNDO = "#1f1d18"            # fundo da página
CARD = "#2a2822"             # cartões
CARD_DESTAQUE = "#32302a"    # cartões em destaque / cabeçalhos de tabela / botões secundários
BORDA = "#3e3b32"
TEXTO = "#f3efe4"            # texto principal
TEXTO_2 = "#b7b2a4"          # texto secundário
TEXTO_APAGADO = "#817d72"

# Marca (amarelo Estudita)
AMARELO = "#efd355"          # botões, avatar
AMARELO_LOGO = "#ffde59"
AMARELO_FORTE = "#f2cf63"    # texto em amarelo
AMARELO_SUAVE = "#463f24"    # fundo amarelo suave

# Estados: cor / fundo suave / texto
INFO = "#7fb0d6"
INFO_FUNDO = "#2b3a46"
INFO_TEXTO = "#7fb0d6"

ATENCAO = "#f0a63c"
ATENCAO_FUNDO = "#40311e"
ATENCAO_TEXTO = "#f0a63c"

ERRO = "#e58e63"             # erro / atraso (coral)
ERRO_FUNDO = "#43291f"
ERRO_TEXTO = "#e58e63"

VERMELHO = "#d6453d"         # ações destrutivas (cancelar / apagar)
VERMELHO_FUNDO = "#40201f"
VERMELHO_TEXTO = "#f0827a"
VERMELHO_DESATIVADO = "#7a4a46"  # texto do botão vermelho quando desativado

SUCESSO = "#56b97f"
SUCESSO_FUNDO = "#1e3527"
SUCESSO_TEXTO = "#7bd49f"

ENCONTROS = "#c48ef0"
ENCONTROS_FUNDO = "#3b2c47"
ENCONTROS_TEXTO = "#d1a6f5"

# Disciplinas
MATEMATICA = "#de6054"
FISICA = "#5493cd"
QUIMICA = "#22a672"
PORTUGUES = "#9a7dc6"
INGLES = "#a3afbd"

# Planos
PLANO_AE = "#199e70"
PLANO_AR = "#3987e5"
PLANO_AE_AR = "#c2408f"
PLANO_PE = "#d95926"

# Status do planejamento: cor / fundo suave / texto
STATUS_NAO_INICIADA = "#4f4c43"
STATUS_NAO_INICIADA_FUNDO = "#38362f"
STATUS_NAO_INICIADA_TEXTO = "#cfcabc"

STATUS_EM_PROGRESSO = "#b38c15"
STATUS_EM_PROGRESSO_FUNDO = "#463f24"
STATUS_EM_PROGRESSO_TEXTO = "#f2cf63"

STATUS_FINALIZADA = "#257c3a"
STATUS_FINALIZADA_FUNDO = "#243629"
STATUS_FINALIZADA_TEXTO = "#93d69c"

STATUS_PARA_REVISAR = "#bc598c"
STATUS_PARA_REVISAR_FUNDO = "#3f2533"
STATUS_PARA_REVISAR_TEXTO = "#e6a0c3"

# Cor do chip de modalidade (valor de grupo['modalidade'])
COR_MODALIDADE = {
    "AE": PLANO_AE,
    "AR": PLANO_AR,
    "AE + AR": PLANO_AE_AR,
}

# =============================================================================
# FONTES
# =============================================================================

FONTE_TEXTO = "Figtree"
FONTE_TITULO = "Caveat"

_FONTES_CARREGADAS = False


def carregar_fontes():
    """
    Registra os arquivos .ttf da pasta "fonts" no Qt.
    Precisa ser chamada depois de criar o QApplication (e antes de abrir a primeira janela).
    Se as fontes não forem encontradas, o Qt usa Segoe UI/Arial no lugar.

    Returns:
        int: quantidade de arquivos de fonte carregados
    """
    global _FONTES_CARREGADAS
    if _FONTES_CARREGADAS:
        return 0

    from PyQt6.QtGui import QFontDatabase

    aqui = os.path.dirname(os.path.abspath(__file__))
    candidatas = [
        os.path.join(aqui, "fonts"),
        os.path.join(aqui, "..", "fonts"),
        os.path.join(os.getcwd(), "fonts"),
    ]

    carregadas = 0
    for pasta in candidatas:
        if not os.path.isdir(pasta):
            continue
        for nome in sorted(os.listdir(pasta)):
            if nome.lower().endswith((".ttf", ".otf")):
                if QFontDatabase.addApplicationFont(os.path.join(pasta, nome)) != -1:
                    carregadas += 1
        if carregadas:
            break

    if carregadas:
        print(f"✓ {carregadas} arquivo(s) de fonte carregado(s) (Figtree/Caveat)")
    else:
        print("⚠️ Pasta 'fonts' não encontrada - usando fonte padrão do sistema")

    _FONTES_CARREGADAS = True
    return carregadas


# =============================================================================
# FOLHA DE ESTILO PRINCIPAL
# =============================================================================

_TOKENS = {nome: valor for nome, valor in globals().items()
           if nome.isupper() and isinstance(valor, str)}
_TOKENS.update(FONTE_TEXTO=FONTE_TEXTO, FONTE_TITULO=FONTE_TITULO)


def _montar(css):
    return Template(css).safe_substitute(_TOKENS)


STYLE_MAIN = _montar("""
QWidget {
    background-color: $FUNDO;
    color: $TEXTO;
    font-family: '$FONTE_TEXTO', 'Segoe UI', Arial, sans-serif;
    font-size: 14px;
}

/* Contêineres que precisam deixar o fundo do cartão aparecer */
QWidget[transparente="true"] {
    background-color: transparent;
}

QLabel {
    background-color: transparent;
    color: $TEXTO;
}

QToolTip {
    background-color: $CARD_DESTAQUE;
    color: $TEXTO;
    border: 1px solid $BORDA;
    padding: 4px 8px;
}

/* ---------- Botões ---------- */
/* padrão = secundário */
QPushButton {
    background-color: $CARD_DESTAQUE;
    color: $TEXTO;
    border: 1px solid $BORDA;
    padding: 10px 18px;
    border-radius: 10px;
    font-weight: bold;
}

QPushButton:hover {
    background-color: $BORDA;
    border-color: $STATUS_NAO_INICIADA;
}

QPushButton:pressed {
    background-color: $CARD;
}

QPushButton:disabled {
    background-color: $CARD;
    color: $TEXTO_APAGADO;
    border-color: $BORDA;
}

/* principal = amarelo Estudita (uso: setProperty("tipo", "primario")) */
QPushButton[tipo="primario"] {
    background-color: $AMARELO;
    color: $FUNDO;
    border: 1px solid $AMARELO;
}

QPushButton[tipo="primario"]:hover {
    background-color: $AMARELO_LOGO;
    border-color: $AMARELO_LOGO;
}

QPushButton[tipo="primario"]:pressed {
    background-color: $AMARELO_FORTE;
    border-color: $AMARELO_FORTE;
}

QPushButton[tipo="primario"]:disabled {
    background-color: $AMARELO_SUAVE;
    color: $TEXTO_APAGADO;
    border-color: $AMARELO_SUAVE;
}

/* suave = amarelo fraco, destaque leve (uso: setProperty("tipo", "suave")) */
QPushButton[tipo="suave"] {
    background-color: $AMARELO_SUAVE;
    color: $AMARELO_FORTE;
    border: 1px solid $STATUS_EM_PROGRESSO;
}

QPushButton[tipo="suave"]:hover {
    background-color: $AMARELO_SUAVE;
    color: $AMARELO_LOGO;
    border-color: $AMARELO;
}

QPushButton[tipo="suave"]:pressed {
    background-color: $CARD_DESTAQUE;
    border-color: $AMARELO_FORTE;
}

QPushButton[tipo="suave"]:disabled {
    background-color: $CARD;
    color: $TEXTO_APAGADO;
    border-color: $BORDA;
}

/* perigo = coral (uso: setProperty("tipo", "perigo")) */
QPushButton[tipo="perigo"] {
    background-color: $ERRO_FUNDO;
    color: $ERRO_TEXTO;
    border: 1px solid $ERRO;
}

QPushButton[tipo="perigo"]:hover {
    background-color: $ERRO;
    color: $FUNDO;
}

QPushButton[tipo="perigo"]:pressed {
    background-color: $ERRO_TEXTO;
    color: $FUNDO;
}

QPushButton[tipo="perigo"]:disabled {
    background-color: $CARD;
    color: $TEXTO_APAGADO;
    border-color: $BORDA;
}

/* destrutivo = vermelho (uso: setProperty("tipo", "destrutivo")) */
QPushButton[tipo="destrutivo"] {
    background-color: $VERMELHO_FUNDO;
    color: $VERMELHO_TEXTO;
    border: 1px solid $VERMELHO;
}

QPushButton[tipo="destrutivo"]:hover {
    background-color: $VERMELHO;
    color: $TEXTO;
}

QPushButton[tipo="destrutivo"]:pressed {
    background-color: $VERMELHO_FUNDO;
    color: $VERMELHO_TEXTO;
}

QPushButton[tipo="destrutivo"]:disabled {
    background-color: $CARD;
    color: $VERMELHO_DESATIVADO;
    border-color: $VERMELHO_FUNDO;
}

/* ---------- Campos ---------- */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateTimeEdit, QSpinBox {
    background-color: $FUNDO;
    color: $TEXTO;
    border: 1px solid $BORDA;
    border-radius: 8px;
    padding: 8px 10px;
    selection-background-color: $AMARELO;
    selection-color: $FUNDO;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QSpinBox:focus {
    border-color: $AMARELO;
}

QLineEdit:disabled, QTextEdit:disabled, QComboBox:disabled, QDateTimeEdit:disabled, QSpinBox:disabled {
    color: $TEXTO_APAGADO;
    background-color: $CARD;
}

QComboBox::drop-down, QDateTimeEdit::drop-down {
    border: none;
    width: 28px;
}

QComboBox::down-arrow, QDateTimeEdit::down-arrow {
    image: url(ui/icons/arrow_down.svg);
    width: 10px;
    height: 7px;
}

QComboBox::down-arrow:on {
    image: url(ui/icons/arrow_up.svg);
}

QComboBox QAbstractItemView {
    background-color: $CARD;
    color: $TEXTO;
    border: 1px solid $BORDA;
    border-radius: 8px;
    padding: 4px;
    outline: none;
    selection-background-color: $AMARELO_SUAVE;
    selection-color: $AMARELO_FORTE;
}

QMenu {
    background-color: $CARD;
    color: $TEXTO;
    border: 1px solid $BORDA;
    border-radius: 8px;
    padding: 4px;
}

QMenu::item {
    padding: 6px 16px;
    border-radius: 6px;
}

QMenu::item:selected {
    background-color: $AMARELO_SUAVE;
    color: $AMARELO_FORTE;
}

QPushButton::menu-indicator {
    image: none;
    width: 0px;
}

QCalendarWidget QWidget {
    background-color: $CARD;
    color: $TEXTO;
}

QCalendarWidget QAbstractItemView {
    selection-background-color: $AMARELO;
    selection-color: $FUNDO;
    outline: none;
}

/* ---------- Listas ---------- */
QListWidget {
    background-color: $CARD;
    color: $TEXTO;
    border: 1px solid $BORDA;
    border-radius: 12px;
    padding: 0px;
    outline: none;
}

QListWidget::item {
    padding: 8px;
    color: $TEXTO;
}

QListWidget::item:hover {
    background-color: $CARD_DESTAQUE;
}

QListWidget::item:selected {
    background-color: $AMARELO_SUAVE;
    color: $AMARELO_FORTE;
}

/* ---------- Progresso ---------- */
QProgressBar {
    border: 1px solid $BORDA;
    border-radius: 7px;
    background-color: $FUNDO;
    color: $TEXTO;
    height: 14px;
    text-align: center;
}

QProgressBar::chunk {
    background-color: $AMARELO;
    border-radius: 6px;
}

/* ---------- Checkbox / Radio ---------- */
QCheckBox, QRadioButton {
    background-color: transparent;
    color: $TEXTO;
    spacing: 8px;
}

QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border: 2px solid $STATUS_NAO_INICIADA;
    border-radius: 5px;
    background-color: $FUNDO;
}

QCheckBox::indicator:hover {
    border-color: $AMARELO;
}

QCheckBox::indicator:checked {
    background-color: $AMARELO;
    border-color: $AMARELO;
    image: url(ui/icons/check.svg);
}

QRadioButton::indicator {
    width: 14px;
    height: 14px;
    border: 2px solid $STATUS_NAO_INICIADA;
    border-radius: 9px;
    background-color: $FUNDO;
}

QRadioButton::indicator:hover {
    border-color: $AMARELO;
}

QRadioButton::indicator:checked {
    background-color: $AMARELO;
    border-color: $AMARELO;
}

QRadioButton:checked {
    font-weight: bold;
}

/* ---------- Cartões (QGroupBox) ---------- */
QGroupBox {
    background-color: $CARD;
    border: 1px solid $BORDA;
    border-radius: 12px;
    margin-top: 0px;
    padding: 32px 12px 12px 12px;
    font-weight: bold;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 14px;
    top: 9px;
    padding: 0px;
    color: $TEXTO;
    background-color: transparent;
}

/* ---------- Abas ---------- */
QTabWidget::pane {
    border: 1px solid $BORDA;
    border-radius: 12px;
    background-color: $CARD;
}

QTabBar {
    background-color: transparent;
}

QTabBar::tab {
    background-color: $CARD;
    color: $TEXTO_2;
    padding: 9px 14px;
    border: none;
    border-bottom: 2px solid $BORDA;
}

QTabBar::tab:hover {
    background-color: $CARD_DESTAQUE;
    color: $TEXTO;
}

QTabBar::tab:selected {
    color: $AMARELO_FORTE;
    font-weight: bold;
    border-bottom: 2px solid $AMARELO;
}

/* ---------- Barras de rolagem ---------- */
QScrollArea {
    border: none;
}

QScrollBar:vertical {
    border: none;
    background-color: transparent;
    width: 10px;
    margin: 2px;
}

QScrollBar:horizontal {
    border: none;
    background-color: transparent;
    height: 10px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background-color: $BORDA;
    border-radius: 4px;
    min-height: 30px;
}

QScrollBar::handle:horizontal {
    background-color: $BORDA;
    border-radius: 4px;
    min-width: 30px;
}

QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {
    background-color: $STATUS_NAO_INICIADA;
}

QScrollBar::add-line, QScrollBar::sub-line {
    width: 0px;
    height: 0px;
}

QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}

/* ---------- Caixas de mensagem ---------- */
QMessageBox, QDialog {
    background-color: $CARD;
}

QMessageBox QLabel {
    color: $TEXTO;
}

QMessageBox QPushButton {
    min-width: 80px;
}
""")

# Título manuscrito (Caveat) - ex.: label.setStyleSheet(STYLE_TITULO)
STYLE_TITULO = _montar("""
    font-family: '$FONTE_TITULO', 'Segoe Script', cursive;
    font-size: 34px;
    font-weight: bold;
    color: $TEXTO;
    background-color: transparent;
""")

# Caixas de aviso (mesmas cores dos estados da plataforma)
STYLE_INFO_BOX = _montar("""
    background-color: $INFO_FUNDO;
    color: $INFO_TEXTO;
    padding: 12px;
    border-radius: 10px;
    border: 1px solid $INFO;
""")

STYLE_SUCCESS_BOX = _montar("""
    background-color: $SUCESSO_FUNDO;
    color: $SUCESSO_TEXTO;
    padding: 12px;
    border-radius: 10px;
    border: 1px solid $SUCESSO;
""")

STYLE_WARNING_BOX = _montar("""
    background-color: $ATENCAO_FUNDO;
    color: $ATENCAO_TEXTO;
    padding: 12px;
    border-radius: 10px;
    border: 1px solid $ATENCAO;
""")

STYLE_DANGER_BOX = _montar("""
    background-color: $ERRO_FUNDO;
    color: $ERRO_TEXTO;
    padding: 12px;
    border-radius: 10px;
    border: 1px solid $ERRO;
""")
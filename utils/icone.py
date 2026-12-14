"""
Ícone do aplicativo (ui/icons/logo_app.ico: o símbolo do logo, sem o texto, que some
em tamanhos pequenos) e identidade do app na barra de tarefas do Windows
"""
import ctypes
import os
import sys
from ctypes import wintypes

from PyQt6.QtGui import QIcon

from config import INSTALADO

PASTA_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_PATH = os.path.join(PASTA_RAIZ, "ui", "icons", "logo_app.ico")
# Comando que abre o app de novo (usado pelo Windows quando ele é fixado na barra de tarefas)
COMANDO_ABRIR = (f'"{sys.executable}"' if INSTALADO
                 else f'wscript.exe "{os.path.join(PASTA_RAIZ, "AutomacaoEstudita.vbs")}"')

ID_APP = "estudita.automacao.telegram.1"
NOME_APP = "Automação Estudita"

_cache = None


def icone_app():
    """QIcon do app (o .ico já traz vários tamanhos)"""
    global _cache
    if _cache is None:
        if not os.path.exists(ICON_PATH):
            print(f"⚠️ Ícone não encontrado: {ICON_PATH}")
        _cache = QIcon(ICON_PATH)
    return _cache


# =============================================================================
# BARRA DE TAREFAS
# =============================================================================

class _GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD),
                ("d4", ctypes.c_ubyte * 8)]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", wintypes.DWORD)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                ("r3", ctypes.c_ushort), ("texto", ctypes.c_wchar_p), ("resto", ctypes.c_void_p)]


_IID_IPROPERTYSTORE = _GUID(0x886D8EEB, 0x8CF2, 0x4446,
                            (ctypes.c_ubyte * 8)(0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99))
_FMTID_APPUSERMODEL = _GUID(0x9F4C2855, 0x9F79, 0x4B39,
                            (ctypes.c_ubyte * 8)(0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3))
_VT_LPWSTR = 31


def identificar_janela(janela):
    """
    Dá à janela a identidade do app na barra de tarefas. Chamar antes de mostrar a janela.

    O Python da Microsoft Store tem identidade própria, que o Windows usa no lugar da definida
    para o processo (SetCurrentProcessExplicitAppUserModelID); por isso aparecia o ícone do
    Python. A identidade definida na janela tem prioridade sobre as duas.
    """
    if sys.platform != "win32":
        return
    propriedades = [
        (2, COMANDO_ABRIR),  # o que abrir se o app for fixado na barra
        (4, NOME_APP),
        (3, f"{ICON_PATH},0"),
        (5, ID_APP),
    ]
    try:
        abrir = ctypes.WinDLL("shell32").SHGetPropertyStoreForWindow
        abrir.argtypes = [wintypes.HWND, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
        abrir.restype = ctypes.HRESULT  # falhas viram OSError
        loja = ctypes.c_void_p()
        abrir(int(janela.winId()), ctypes.byref(_IID_IPROPERTYSTORE), ctypes.byref(loja))

        # Métodos do IPropertyStore pela posição na tabela: 2 = Release, 6 = SetValue, 7 = Commit
        tabela = ctypes.cast(loja, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        definir = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(_PROPERTYKEY),
                                     ctypes.POINTER(_PROPVARIANT))(tabela[6])
        confirmar = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(tabela[7])
        liberar = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(tabela[2])
        try:
            for pid, texto in propriedades:
                definir(loja, ctypes.byref(_PROPERTYKEY(_FMTID_APPUSERMODEL, pid)),
                        ctypes.byref(_PROPVARIANT(vt=_VT_LPWSTR, texto=texto)))
            confirmar(loja)
        finally:
            liberar(loja)
    except OSError as e:
        print(f"⚠️ Não foi possível definir o ícone da barra de tarefas: {e}")

"""
Cifra dados com a conta do Windows de quem usa o app (DPAPI). Não há senha para lembrar: o Windows abre
os dados sozinho, mas só para o mesmo usuário, no mesmo computador. Copiados para outro lugar, não abrem.
Não protege de um programa malicioso que rode na conta da própria pessoa.
"""
import ctypes
import sys
from ctypes import wintypes

DISPONIVEL = sys.platform == "win32"

_SEM_PERGUNTAS = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
_FINALIDADE = b"AutomacaoEstudita/sessao"  # dados cifrados para outro fim não são aceitos


class _Dados(ctypes.Structure):
    _fields_ = [("tamanho", wintypes.DWORD), ("inicio", ctypes.POINTER(ctypes.c_char))]


def _chamar(funcao, dados):
    if not DISPONIVEL:
        raise OSError("A proteção do Windows não existe neste sistema")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    chamada = getattr(crypt32, funcao)
    chamada.argtypes = [ctypes.POINTER(_Dados), ctypes.c_void_p, ctypes.POINTER(_Dados), ctypes.c_void_p,
                        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Dados)]
    chamada.restype = wintypes.BOOL

    def entrada(conteudo):
        return _Dados(len(conteudo), ctypes.cast(ctypes.create_string_buffer(conteudo, len(conteudo)),
                                                 ctypes.POINTER(ctypes.c_char)))

    saida = _Dados()
    if not chamada(ctypes.byref(entrada(dados)), None, ctypes.byref(entrada(_FINALIDADE)), None, None,
                   _SEM_PERGUNTAS, ctypes.byref(saida)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(saida.inicio, saida.tamanho)
    finally:
        kernel32.LocalFree(saida.inicio)


def cifrar(dados):
    """OSError se o Windows não conseguir"""
    return _chamar("CryptProtectData", dados)


def decifrar(dados):
    """OSError se os dados forem de outro usuário ou computador, ou estiverem danificados"""
    return _chamar("CryptUnprotectData", dados)

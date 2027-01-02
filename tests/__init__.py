"""
Testes do app. Na pasta do projeto: python -m unittest

Nada aqui usa a internet, o Telegram ou os dados de verdade: os dados ficam numa pasta temporária, as contas e os
grupos são fictícios, e as janelas abrem sem aparecer na tela.
"""
import asyncio  # noqa: F401  (antes do msvcrt de mentira, que o confundiria)
import atexit
import os
import shutil
import sys
import tempfile
import types

PASTA = tempfile.mkdtemp(prefix="testes_automacao_")
atexit.register(shutil.rmtree, PASTA, ignore_errors=True)
# Antes de importar o app, que escolhe a pasta dos dados ao ser carregado
os.environ["APPDATA"] = PASTA
os.environ["LOCALAPPDATA"] = os.path.join(PASTA, "local")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(RAIZ)  # os estilos usam caminhos como ui/icons/check.svg

from config import DATA_DIR  # noqa: E402

if not os.path.abspath(DATA_DIR).startswith(os.path.abspath(PASTA)):
    raise SystemExit("Os testes usariam os dados de verdade. Nada foi executado.")

if sys.platform != "win32":  # só a instalação da atualização usa; os testes não passam por ela
    sys.modules.setdefault("msvcrt", types.ModuleType("msvcrt"))

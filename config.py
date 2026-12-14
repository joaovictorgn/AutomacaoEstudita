"""
Configurações gerais do projeto
"""

import os
import shutil
import sys

# Versão do app. Ao publicar uma nova, a tag no GitHub precisa ser igual (VERSAO 3.2 = tag v3.2)
VERSAO = "3.2"
REPOSITORIO = "joaovictorgn/AutomacaoEstudita"  # onde o app procura atualizações

# Arquivos do usuário (login, sessão, preferências, modelos, último disparo)
# ficam em %APPDATA%\AutomacaoEstudita (no Windows), fora da pasta do programa.
NOME_PASTA_DADOS = "AutomacaoEstudita"


def _pasta_dados():
    base = os.environ.get("APPDATA")
    if not base:  # fora do Windows (desenvolvimento/testes)
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, NOME_PASTA_DADOS)


DATA_DIR = _pasta_dados()
os.makedirs(DATA_DIR, exist_ok=True)

# Pasta "data" antiga, ao lado do programa (versões anteriores)
_PASTA_DATA_ANTIGA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


# Marca que a migração já foi feita. Sem ela, a sessão antiga voltaria a cada abertura,
# mesmo depois de o usuário clicar em "Sair"
_MARCA_MIGRACAO = os.path.join(DATA_DIR, ".migrado")


def _migrar_dados_antigos():
    """Copia (uma única vez) os arquivos da pasta data/ antiga para o APPDATA, sem sobrescrever
    nada. Os originais ficam onde estão."""
    if os.path.exists(_MARCA_MIGRACAO) or not os.path.isdir(_PASTA_DATA_ANTIGA):
        return
    falhou = False
    for nome in os.listdir(_PASTA_DATA_ANTIGA):
        origem = os.path.join(_PASTA_DATA_ANTIGA, nome)
        destino = os.path.join(DATA_DIR, nome)
        if os.path.isfile(origem) and not os.path.exists(destino):
            try:
                shutil.copy2(origem, destino)
            except OSError as e:
                print(f"⚠️ Não foi possível migrar {nome}: {e}")
                falhou = True
    if not falhou:
        with open(_MARCA_MIGRACAO, "w", encoding="utf-8") as f:
            f.write("ok")


_migrar_dados_antigos()

LOGIN_FILE = os.path.join(DATA_DIR, "login.txt")
SESSION_FILE = os.path.join(DATA_DIR, "session")
# Cópia da sessão deixada pela versão antiga (também é apagada ao sair)
SESSION_FILE_ANTIGA = os.path.join(_PASTA_DATA_ANTIGA, "session")

# Interface
WINDOW_WIDTH = 720
WINDOW_HEIGHT = 720
WINDOW_TITLE = "Automação de Mensagens - Escola Estudita"
WINDOW_FULLSCREEN = True

# Animações
TRANSITION_DURATION = 300

# Fontes
FONT_SIZE_NORMAL = 14
FONT_SIZE_TITLE = 30

# Telegram
# Intervalo entre mensagens, em segundos: sorteado entre o mínimo e o máximo a cada envio
INTERVALO_MIN = 1.5
INTERVALO_MAX = 3.5
INTERVALO_MEDIO = (INTERVALO_MIN + INTERVALO_MAX) / 2  # usado no tempo estimado


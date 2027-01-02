"""
Configurações gerais do projeto
"""

import glob
import os
import shutil
import sys

# Versão do app. Ao publicar uma nova, a tag no GitHub precisa ser igual (VERSAO 3.4 = tag v3.4)
VERSAO = "4.0.4"
REPOSITORIO = "joaovictorgn/AutomacaoEstudita"  # onde o app procura atualizações

# True no app instalado (AutomacaoEstudita.exe); False quando roda pelo Python
INSTALADO = bool(getattr(sys, "frozen", False))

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



# O Python da Microsoft Store desvia o %APPDATA% para uma pasta só dele. O app instalado não passa
# por esse desvio: sem trazer os dados de lá, o login, os modelos e o histórico pareceriam perdidos.
_SESSAO = ("session.session-journal", "login.txt", "session.session")  # a sessão por último
_MARCA_PYTHON_STORE = os.path.join(DATA_DIR, ".migrado_python_store")


def _pastas_python_store():
    """Pastas de dados deixadas pelo app no Python da Store, da usada por último para a mais antiga"""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return []
    pastas = glob.glob(os.path.join(glob.escape(base), "Packages", "PythonSoftwareFoundation.Python.*",
                                    "LocalCache", "Roaming", NOME_PASTA_DADOS))

    def ultimo_uso(pasta):
        datas = [os.path.getmtime(c) for c in glob.glob(os.path.join(glob.escape(pasta), "*")) if os.path.isfile(c)]
        return max(datas, default=0)

    return sorted(pastas, key=ultimo_uso, reverse=True)


def _copiar(origem, destino):
    """Copia sem deixar arquivo pela metade no destino se algo falhar no meio"""
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    parcial = destino + ".parcial"
    shutil.copy2(origem, parcial)
    os.replace(parcial, destino)


def _migrar_python_store():
    """Na primeira abertura do app instalado, copia os dados do Python da Store, sem sobrescrever
    nada. Os originais ficam onde estão. Se algo falhar, tenta de novo na próxima abertura."""
    if not INSTALADO or os.path.exists(_MARCA_PYTHON_STORE):
        return
    try:
        for pasta in _pastas_python_store()[:1]:
            for atual, _, nomes in os.walk(pasta):
                for nome in nomes:
                    origem = os.path.join(atual, nome)
                    relativo = os.path.relpath(origem, pasta)
                    destino = os.path.join(DATA_DIR, relativo)
                    if relativo not in _SESSAO and relativo not in (".migrado", "app.lock") \
                            and not os.path.exists(destino):
                        _copiar(origem, destino)
            # Os arquivos da sessão dependem uns dos outros: vêm todos juntos ou nenhum
            if not os.path.exists(os.path.join(DATA_DIR, _SESSAO[-1])):
                for nome in _SESSAO:
                    if os.path.exists(os.path.join(pasta, nome)):
                        _copiar(os.path.join(pasta, nome), os.path.join(DATA_DIR, nome))
        with open(_MARCA_PYTHON_STORE, "w", encoding="utf-8") as f:
            f.write("ok")
    except OSError as e:
        print(f"⚠️ Não foi possível trazer os dados da versão antiga: {e}")


if "--testar" not in sys.argv:  # a conferência do programa montado não mexe nos dados
    _migrar_dados_antigos()
    _migrar_python_store()

LOGIN_FILE = os.path.join(DATA_DIR, "login.txt")
SESSION_FILE = os.path.join(DATA_DIR, "session")
# Cópia da sessão deixada pela versão antiga (também é apagada ao sair)
SESSION_FILE_ANTIGA = os.path.join(_PASTA_DATA_ANTIGA, "session")


def arquivos_de_acesso():
    """Tudo o que dá acesso à conta neste computador. É o que o botão Sair apaga."""
    arquivos = [SESSION_FILE + ".session", SESSION_FILE + ".session-journal",
                SESSION_FILE_ANTIGA + ".session", LOGIN_FILE]
    if INSTALADO:  # as cópias que ficaram na pasta do Python da Store
        arquivos += [os.path.join(pasta, nome) for pasta in _pastas_python_store() for nome in _SESSAO]
    return arquivos


def copias_da_sessao():
    """Cópias da sessão deixadas por versões antigas, fora da pasta de dados do app"""
    return [c for c in arquivos_de_acesso()
            if c.endswith(".session") and os.path.normcase(c) != os.path.normcase(SESSION_FILE + ".session")]


# Arquivos com os textos, o histórico e as preferências de quem usa o app (não inclui o login)
_DADOS = ("historico.json", "modelos.json", "preferencias.json", "dicionario.txt", "equipe.json",
          "equipe_github.json", "ultimo_disparo.json",
          "erros.log", "instalacao.log")


def apagar_dados_pessoais():
    """Apaga deste computador os modelos, o histórico, o rascunho e as preferências, inclusive as
    cópias deixadas por versões antigas. Retorna os caminhos que não puderam ser apagados."""
    pastas = [DATA_DIR, _PASTA_DATA_ANTIGA] + (_pastas_python_store() if INSTALADO else [])
    restaram = []
    for pasta in pastas:
        for nome in _DADOS:
            for sufixo in ("", ".corrompido", ".antigo", ".tmp"):
                caminho = os.path.join(pasta, nome + sufixo)
                try:
                    os.remove(caminho)
                except FileNotFoundError:
                    pass
                except OSError as e:
                    print(f"⚠️ Erro ao remover {caminho}: {e}")
                    restaram.append(caminho)
        anexos = os.path.join(pasta, "anexos_modelos")
        shutil.rmtree(anexos, ignore_errors=True)
        if os.path.exists(anexos):
            restaram.append(anexos)
    return restaram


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

# Envio na hora fora deste horário pergunta se não é melhor agendar para o início dele
HORARIO_INICIO = 7   # 7h
HORARIO_FIM = 22     # 22h


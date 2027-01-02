"""
Equipe da escola (equipe.json, em %APPDATA%/AutomacaoEstudita): quem trabalha na escola, a tag que marca a
pessoa na mensagem e o @ dela no Telegram.

Formato: [{"tag": "maria", "usuario": "maria_da_escola"}]

As tags são trocadas pelo @ na hora de enviar, e o histórico guarda o texto já trocado: mudar a equipe depois
não altera o que foi enviado.

A lista da escola fica no equipe.json do repositório. A cada abertura, o app a busca no GitHub e aplica só o que
mudou nela desde a última vez (guardada em equipe_github.json): o que foi mudado neste computador continua.
"""
import copy
import json
import os
import re
import threading
import unicodedata
import urllib.request

from config import REPOSITORIO
from utils import erros, preferencias
from utils.group_manager import REGEX_SAUDACAO

ARQUIVO = os.path.join(preferencias.PASTA_DATA, "equipe.json")
ARQUIVO_GITHUB = os.path.join(preferencias.PASTA_DATA, "equipe_github.json")  # a última lista recebida
URL_GITHUB = f"https://raw.githubusercontent.com/{REPOSITORIO}/main/equipe.json"
TAMANHO_MAX = 64 * 1024

# A lista que veio com a 4.0. Vale até a primeira busca no GitHub. NÃO mude aqui: para mudar a equipe, edite o
# equipe.json do repositório. Esta é a base para saber o que mudou em quem ainda não recebeu nenhuma lista.
EQUIPE_INICIAL = [
    {"tag": "grigolato", "usuario": "joaovictorgn"},
    {"tag": "danizia", "usuario": "estuditadel_secretaria"},
    {"tag": "gabriel", "usuario": "estudita_del"},
    {"tag": "marina", "usuario": "Estuditadel_Marina"},
    {"tag": "samuel", "usuario": "samuelbdasmdesa"},
    {"tag": "bruno", "usuario": "laginho"},
]
RESERVADAS = {"nome", "aluno", "saudacao"}  # já usadas pelo app

_TAG = re.compile(r"\{([^{}\n]{1,40})\}")
_TAG_VALIDA = re.compile(r"[^\W_][\w-]{0,29}")
_USUARIO_VALIDO = re.compile(r"[A-Za-z](?:_?[A-Za-z0-9]){3,31}")


def _chave(tag):
    """{Danízia}, {danizia} e {DANIZIA} são a mesma tag"""
    sem_acento = unicodedata.normalize("NFKD", tag.strip().casefold())
    return "".join(c for c in sem_acento if not unicodedata.combining(c))


def limpar_tag(texto):
    return texto.strip().strip("{}").strip()


def limpar_usuario(texto):
    """Aceita maria, @maria, t.me/maria e https://t.me/maria"""
    return re.sub(r"^(?:(?:https?://)?(?:www\.)?(?:t|telegram)\.me/|@)", "", texto.strip(), flags=re.I).rstrip("/")


def problema(pessoas):
    """O que impede a lista de ser usada, ou None"""
    tags, usuarios = set(), set()
    for p in pessoas:
        tag, usuario = p["tag"], p["usuario"]
        if not _TAG_VALIDA.fullmatch(tag):
            return (f"A tag \"{tag}\" não é válida. Use só letras, números, hífen ou underline, sem espaços."
                    if tag else f"Falta a tag de @{usuario}.")
        if _chave(tag) in RESERVADAS:
            return f"A tag {{{tag}}} já é usada pelo app. Escolha outra."
        if not _USUARIO_VALIDO.fullmatch(usuario):
            return (f"\"@{usuario}\" não é um @ válido do Telegram." if usuario else f"Falta o @ de {{{tag}}}.")
        if _chave(tag) in tags:
            return f"A tag {{{tag}}} está repetida."
        if usuario.casefold() in usuarios:
            return f"@{usuario} está na lista mais de uma vez."
        tags.add(_chave(tag))
        usuarios.add(usuario.casefold())
    return None


def juntar(atuais, recebidos):
    """Soma à lista as pessoas válidas que ainda não estão nela. Retorna (lista nova, quantas entraram)."""
    resultado = list(atuais)
    for p in recebidos if isinstance(recebidos, list) else []:
        if not (isinstance(p, dict) and isinstance(p.get("tag"), str) and isinstance(p.get("usuario"), str)):
            continue
        nova = {"tag": limpar_tag(p["tag"]), "usuario": limpar_usuario(p["usuario"])}
        if problema(resultado + [nova]) is None:
            resultado.append(nova)
    return resultado, len(resultado) - len(atuais)


def carregar():
    """Pessoas da equipe (a inicial, se não houver arquivo ou se ele não puder ser lido)"""
    try:
        with open(ARQUIVO, "r", encoding="utf-8") as f:
            return juntar([], json.load(f))[0]
    except FileNotFoundError:
        return copy.deepcopy(EQUIPE_INICIAL)
    except (OSError, ValueError) as e:
        preferencias.guardar_ilegivel(ARQUIVO, "O arquivo com a equipe da escola", e)
        return copy.deepcopy(EQUIPE_INICIAL)


def salvar(pessoas):
    preferencias._gravar_json(ARQUIVO, pessoas)


# =============================================================================
# LISTA DO GITHUB
# =============================================================================

def buscar_no_github():
    """A lista da escola publicada no repositório. Se algo nela estiver errado, ValueError: usar só uma parte
    tiraria gente da equipe."""
    pedido = urllib.request.Request(URL_GITHUB, headers={"User-Agent": "AutomacaoEstudita"})
    with urllib.request.urlopen(pedido, timeout=8) as resposta:
        conteudo = resposta.read(TAMANHO_MAX + 1)
    if len(conteudo) > TAMANHO_MAX:
        raise ValueError("o equipe.json do GitHub é grande demais")
    dados = json.loads(conteudo.decode("utf-8-sig"))
    pessoas = juntar([], dados)[0]
    if not pessoas or len(pessoas) != len(dados):
        raise ValueError("o equipe.json do GitHub está vazio ou tem alguém com a tag ou o @ inválido ou repetido")
    return pessoas


def buscar_em_segundo_plano(ao_receber):
    """Chama ao_receber(lista) fora da thread da interface: passe o emit de um sinal do Qt. Sem internet ou com
    erro, continua valendo a lista deste computador."""
    def buscar():
        try:
            ao_receber(buscar_no_github())
        except ValueError as e:  # o arquivo publicado precisa ser corrigido
            erros.registrar("A lista da equipe no GitHub não pôde ser usada", e)
        except Exception as e:  # inclui a janela já ter sido fechada
            print(f"Não foi possível buscar a equipe no GitHub: {e}")

    threading.Thread(target=buscar, daemon=True).start()


def combinar(locais, anterior, nova):
    """Aplica à lista deste computador o que mudou da lista anterior da escola para a nova"""
    resultado = [p for p in locais if p not in anterior or p in nova]  # quem saiu da escola ou mudou de @
    for p in nova:
        if p in anterior or p in resultado:
            continue  # não mudou: se foi alterado ou removido neste computador, fica assim
        resultado = [r for r in resultado if _chave(r["tag"]) != _chave(p["tag"])
                     and r["usuario"].casefold() != p["usuario"].casefold()]
        resultado.append(p)
    return resultado


def _anterior():
    """A última lista recebida. Sem o equipe.json, a lista em uso é a inicial, e é dela que se parte."""
    if os.path.exists(ARQUIVO):
        try:
            with open(ARQUIVO_GITHUB, "r", encoding="utf-8") as f:
                return juntar([], json.load(f))[0]
        except (OSError, ValueError):
            pass
    return copy.deepcopy(EQUIPE_INICIAL)


def aplicar(nova):
    """Atualiza a equipe deste computador com a lista do GitHub. Retorna a equipe que passa a valer."""
    anterior, locais = _anterior(), carregar()
    pessoas = combinar(locais, anterior, nova)
    # A equipe é gravada antes: se o app fechar no meio, a mudança é aplicada de novo na próxima vez
    if pessoas != locais or not os.path.exists(ARQUIVO):
        salvar(pessoas)
    if nova != anterior or not os.path.exists(ARQUIVO_GITHUB):
        preferencias._gravar_json(ARQUIVO_GITHUB, nova)
    return pessoas


def trocar_tags(texto, pessoas):
    """Troca {tag} pelo @ da pessoa. O que não for da equipe ({nome}, por exemplo) fica como está."""
    usuarios = {_chave(p["tag"]): p["usuario"] for p in pessoas}
    return _TAG.sub(lambda m: f"@{usuarios[_chave(m[1])]}" if _chave(m[1]) in usuarios else m[0], texto)


def tags_desconhecidas(texto):
    """Tags que sobraram depois da troca e chegariam ao grupo como estão, sem repetir"""
    conhecidas = {"{nome}", "{aluno}", "{NOME}", "{ALUNO}"}
    return list(dict.fromkeys(m[0] for m in _TAG.finditer(texto)
                              if m[0] not in conhecidas and not REGEX_SAUDACAO.fullmatch(m[0])))


def eh_da_equipe(pessoa, pessoas):
    """Se o usuário do Telegram é alguém da lista"""
    nomes = {getattr(pessoa, "username", None)}
    nomes |= {getattr(u, "username", None) for u in getattr(pessoa, "usernames", None) or []}
    return not {n.casefold() for n in nomes if n}.isdisjoint(p["usuario"].casefold() for p in pessoas)

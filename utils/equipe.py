"""
Equipe da escola (equipe.json, em %APPDATA%/AutomacaoEstudita): quem trabalha na escola, a tag que marca a
pessoa na mensagem e o @ dela no Telegram.

Formato: [{"tag": "maria", "usuario": "maria_da_escola"}]

As tags são trocadas pelo @ na hora de enviar, e o histórico guarda o texto já trocado: mudar a equipe depois
não altera o que foi enviado. Enquanto a lista não for alterada neste computador, vale a EQUIPE_INICIAL.
"""
import copy
import json
import os
import re
import unicodedata

from utils import preferencias

ARQUIVO = os.path.join(preferencias.PASTA_DATA, "equipe.json")
EQUIPE_INICIAL = [
    {"tag": "grigolato", "usuario": "joaovictorgn"},
    {"tag": "danizia", "usuario": "estuditadel_secretaria"},
    {"tag": "gabriel", "usuario": "estudita_del"},
    {"tag": "marina", "usuario": "Estuditadel_Marina"},
    {"tag": "samuel", "usuario": "samuelbdasmdesa"},
    {"tag": "bruno", "usuario": "laginho"},
]
RESERVADAS = {"nome", "aluno"}  # já trocadas pelo nome do aluno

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
            return f"A tag {{{tag}}} já é usada para o nome do aluno. Escolha outra."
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


def trocar_tags(texto, pessoas):
    """Troca {tag} pelo @ da pessoa. O que não for da equipe ({nome}, por exemplo) fica como está."""
    usuarios = {_chave(p["tag"]): p["usuario"] for p in pessoas}
    return _TAG.sub(lambda m: f"@{usuarios[_chave(m[1])]}" if _chave(m[1]) in usuarios else m[0], texto)


def tags_desconhecidas(texto):
    """Tags que sobraram depois da troca e chegariam ao grupo como estão, sem repetir"""
    conhecidas = {"{nome}", "{aluno}", "{NOME}", "{ALUNO}"}
    return list(dict.fromkeys(m[0] for m in _TAG.finditer(texto) if m[0] not in conhecidas))


def eh_da_equipe(pessoa, pessoas):
    """Se o usuário do Telegram é alguém da lista"""
    nomes = {getattr(pessoa, "username", None)}
    nomes |= {getattr(u, "username", None) for u in getattr(pessoa, "usernames", None) or []}
    return not {n.casefold() for n in nomes if n}.isdisjoint(p["usuario"].casefold() for p in pessoas)

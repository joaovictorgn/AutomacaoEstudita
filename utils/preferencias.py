"""
Preferências do usuário, salvas em preferencias.json dentro de %APPDATA%/AutomacaoEstudita
(ver config.DATA_DIR).

Formato do arquivo:
{
    "manter_grupos_selecionados": true,
    "grupos_selecionados": [123456789, 987654321],
    "filtros": {"tipo": "Todos", "modalidade": "Todos", "ano": "Todos", "nome": "", "ordenacao": 0},
    "rascunho_mensagem": "texto que estava na caixa de mensagem"
}

Também neste módulo: último disparo (ultimo_disparo.json) e modelos de mensagem
(modelos.json), na mesma pasta.
"""
import copy
import json
import os

from config import DATA_DIR

PASTA_DATA = DATA_DIR
ARQUIVO_PREFERENCIAS = os.path.join(PASTA_DATA, "preferencias.json")

PADRAO = {
    "manter_grupos_selecionados": False,  # lembrar a seleção de grupos ao fechar o app
    "grupos_selecionados": [],            # IDs dos grupos marcados (só usado se a opção acima estiver ligada)
    "filtros": {},                        # filtros e ordenação (só usado se a opção acima estiver ligada)
    "rascunho_mensagem": "",              # texto da caixa de mensagem ao fechar o app
}


def carregar():
    """Lê as preferências. Arquivo ausente ou corrompido volta ao padrão."""
    prefs = copy.deepcopy(PADRAO)
    try:
        with open(ARQUIVO_PREFERENCIAS, "r", encoding="utf-8") as f:
            dados = json.load(f)
        if isinstance(dados, dict):
            prefs["manter_grupos_selecionados"] = bool(dados.get("manter_grupos_selecionados", False))
            ids = dados.get("grupos_selecionados", [])
            prefs["grupos_selecionados"] = ids if isinstance(ids, list) else []
            filtros = dados.get("filtros", {})
            prefs["filtros"] = filtros if isinstance(filtros, dict) else {}
            rascunho = dados.get("rascunho_mensagem", "")
            prefs["rascunho_mensagem"] = rascunho if isinstance(rascunho, str) else ""
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        print(f"⚠️ Não foi possível ler {ARQUIVO_PREFERENCIAS}: {e}")
    return prefs


def _gravar_json(caminho, dados):
    """Escreve num temporário e troca, para não corromper o arquivo."""
    os.makedirs(PASTA_DATA, exist_ok=True)
    temporario = caminho + ".tmp"
    with open(temporario, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    os.replace(temporario, caminho)


def salvar(prefs):
    """Grava as preferências."""
    _gravar_json(ARQUIVO_PREFERENCIAS, prefs)


# =============================================================================
# ÚLTIMO DISPARO (IDs das mensagens enviadas, para poder apagá-las depois)
# =============================================================================
# Formato de ultimo_disparo.json:
# {
#     "data": "11/12/2026 18:20",
#     "agendado": false,
#     "mensagem": "Olá {nome}! ...",      # modelo digitado (usado para editar o disparo)
#     "com_imagens": false,               # True: a mensagem é legenda de imagem(ns)
#     "envios": [
#         {"grupo_id": 123, "grupo_nome": "Grupo X",
#          "ids": [4501, 4502],           # todas as mensagens (apagar)
#          "ids_edicao": [4501]}          # as que levam o texto/legenda (editar)
#     ]
# }
ARQUIVO_ULTIMO_DISPARO = os.path.join(PASTA_DATA, "ultimo_disparo.json")


def carregar_ultimo_disparo():
    """Retorna o dict do último disparo, ou None se não houver (ou estiver inválido)."""
    try:
        with open(ARQUIVO_ULTIMO_DISPARO, "r", encoding="utf-8") as f:
            dados = json.load(f)
        envios = dados.get("envios") if isinstance(dados, dict) else None
        if not isinstance(envios, list) or not envios:
            return None
        return dados
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        print(f"⚠️ Não foi possível ler {ARQUIVO_ULTIMO_DISPARO}: {e}")
        return None


def salvar_ultimo_disparo(dados):
    """Grava o último disparo (substitui o anterior)."""
    _gravar_json(ARQUIVO_ULTIMO_DISPARO, dados)


def apagar_registro_ultimo_disparo():
    """Remove o registro do último disparo."""
    try:
        os.remove(ARQUIVO_ULTIMO_DISPARO)
    except FileNotFoundError:
        pass


# =============================================================================
# MODELOS DE MENSAGEM
# =============================================================================
# Formato de modelos.json:
# [
#     {"nome": "Lembrete semanal", "texto": "Olá {nome}! **Lembrete:** ..."}
# ]
ARQUIVO_MODELOS = os.path.join(PASTA_DATA, "modelos.json")


def carregar_modelos():
    """Lista de modelos salvos ([] se não houver ou se o arquivo estiver inválido)."""
    try:
        with open(ARQUIVO_MODELOS, "r", encoding="utf-8") as f:
            dados = json.load(f)
        if not isinstance(dados, list):
            return []
        return [
            {"nome": m["nome"], "texto": m["texto"]}
            for m in dados
            if isinstance(m, dict) and isinstance(m.get("nome"), str) and isinstance(m.get("texto"), str)
        ]
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        print(f"⚠️ Não foi possível ler {ARQUIVO_MODELOS}: {e}")
        return []


def salvar_modelos(modelos):
    """Grava a lista de modelos."""
    _gravar_json(ARQUIVO_MODELOS, modelos)
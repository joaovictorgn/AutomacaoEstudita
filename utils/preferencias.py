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

Também neste módulo: modelos de mensagem (modelos.json), na mesma pasta.
"""
import copy
import json
import os
import shutil
import uuid

from config import DATA_DIR
from utils import erros

PASTA_DATA = DATA_DIR
ARQUIVO_PREFERENCIAS = os.path.join(PASTA_DATA, "preferencias.json")

PADRAO = {
    "manter_grupos_selecionados": False,  # lembrar a seleção de grupos ao fechar o app
    "grupos_selecionados": [],            # IDs dos grupos marcados (só usado se a opção acima estiver ligada)
    "filtros": {},                        # filtros e ordenação (só usado se a opção acima estiver ligada)
    "rascunho_mensagem": "",              # texto da caixa de mensagem ao fechar o app
    # Cópia semanal dos dados: pasta escolhida ("" = desligada), data da última cópia e o último erro
    "copia_automatica": {"pasta": "", "ultima": "", "erro": ""},
    "barra": {"lateral": False, "recolhida": False},  # posição da barra de navegação
    # Grupos dispensados do painel "Esperando resposta": {id do grupo: id da última mensagem de então}.
    # Uma mensagem nova da família põe o grupo de volta no painel
    "respostas_dispensadas": {},
    # Aviso do Windows quando alguém espera resposta há muito tempo, e os grupos já avisados
    # ({id do grupo: id da última mensagem de então}), para não avisar duas vezes da mesma espera
    "aviso_respostas": {"ligado": True, "horas": 24},
    "respostas_avisadas": {},
}
HORAS_AVISO_MAX = 720  # 30 dias, o período que o app confere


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
            copia = dados.get("copia_automatica", {})
            if isinstance(copia, dict):
                for chave in prefs["copia_automatica"]:
                    if isinstance(copia.get(chave), str):
                        prefs["copia_automatica"][chave] = copia[chave]
            barra = dados.get("barra", {})
            if isinstance(barra, dict):
                for chave in prefs["barra"]:
                    prefs["barra"][chave] = barra.get(chave) is True
            for chave in ("respostas_dispensadas", "respostas_avisadas"):
                ids = dados.get(chave, {})
                if isinstance(ids, dict):
                    prefs[chave] = {g: i for g, i in ids.items() if type(i) is int}
            aviso = dados.get("aviso_respostas", {})
            if isinstance(aviso, dict):
                prefs["aviso_respostas"]["ligado"] = aviso.get("ligado") is not False
                if type(aviso.get("horas")) is int and 1 <= aviso["horas"] <= HORAS_AVISO_MAX:
                    prefs["aviso_respostas"]["horas"] = aviso["horas"]
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        guardar_ilegivel(ARQUIVO_PREFERENCIAS, "O arquivo com o rascunho e as preferências", e)
    return prefs


def guardar_ilegivel(caminho, descricao, erro):
    """Põe de lado um arquivo que não pôde ser lido, para o próximo salvamento não gravar por cima
    dele, e avisa o usuário"""
    erros.registrar(f"Não foi possível ler {caminho}", erro)
    copia = caminho + ".corrompido"
    try:
        os.replace(caminho, copia)
    except OSError:
        erros.avisar(f"{descricao} não pôde ser lido. Feche o app e tente de novo.")
        return
    erros.avisar(f"{descricao} não pôde ser lido, e o app começou um novo. O anterior foi guardado em:\n{copia}")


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
# ÚLTIMO DISPARO (arquivo das versões até a 3.1; hoje tudo fica no histórico)
# =============================================================================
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
#     {"nome": "Lembrete semanal", "texto": "Olá {nome}! **Lembrete:** ...",
#      "anexos": ["3f2a.../0/calendario.pdf"]}      # dentro de anexos_modelos/
# ]
# Os anexos são copiados para a pasta de dados: o modelo continua valendo mesmo que o arquivo
# original seja movido ou apagado.
ARQUIVO_MODELOS = os.path.join(PASTA_DATA, "modelos.json")
PASTA_ANEXOS_MODELOS = os.path.join(PASTA_DATA, "anexos_modelos")


def carregar_modelos():
    """Lista de modelos salvos ([] se não houver ou se o arquivo estiver inválido).
    Em memória, "anexos" traz os caminhos completos."""
    try:
        with open(ARQUIVO_MODELOS, "r", encoding="utf-8") as f:
            dados = json.load(f)
        if not isinstance(dados, list):
            return []
        modelos = []
        for m in dados:
            if isinstance(m, dict) and isinstance(m.get("nome"), str) and isinstance(m.get("texto"), str):
                anexos = m.get("anexos")
                anexos = [a for a in anexos if isinstance(a, str)] if isinstance(anexos, list) else []
                modelos.append({"nome": m["nome"], "texto": m["texto"],
                                "anexos": [os.path.join(PASTA_ANEXOS_MODELOS, *a.split("/")) for a in anexos]})
        if not os.path.exists(ARQUIVO_MODELOS + ".corrompido"):  # os anexos ainda podem ser recuperados
            _limpar_anexos_sem_modelo(modelos)
        return modelos
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        guardar_ilegivel(ARQUIVO_MODELOS, "O arquivo de modelos", e)
        return []


def salvar_modelos(modelos):
    """Grava a lista de modelos."""
    _gravar_json(ARQUIVO_MODELOS, [
        {"nome": m["nome"], "texto": m["texto"],
         "anexos": [os.path.relpath(a, PASTA_ANEXOS_MODELOS).replace(os.sep, "/") for a in m["anexos"]]}
        for m in modelos
    ])


def copiar_anexos_modelo(caminhos):
    """Copia os anexos para uma pasta nova do modelo e retorna os caminhos das cópias"""
    if not caminhos:
        return []
    pasta = os.path.join(PASTA_ANEXOS_MODELOS, uuid.uuid4().hex)
    copias = []
    try:
        for i, caminho in enumerate(caminhos):
            destino = os.path.join(pasta, str(i), os.path.basename(caminho))  # mantém o nome do arquivo
            os.makedirs(os.path.dirname(destino))
            shutil.copyfile(caminho, destino)
            copias.append(destino)
    except OSError:
        shutil.rmtree(pasta, ignore_errors=True)
        raise
    return copias


def eh_anexo_de_modelo(caminho):
    return os.path.normcase(os.path.abspath(caminho)).startswith(
        os.path.normcase(os.path.abspath(PASTA_ANEXOS_MODELOS)) + os.sep)


def _limpar_anexos_sem_modelo(modelos):
    """Apaga as cópias de modelos excluídos ou substituídos. Só ao abrir o app: durante o uso,
    elas ainda podem estar anexadas à mensagem ou num disparo em andamento."""
    em_uso = {os.path.relpath(a, PASTA_ANEXOS_MODELOS).split(os.sep)[0] for m in modelos for a in m["anexos"]}
    try:
        pastas = os.listdir(PASTA_ANEXOS_MODELOS)
    except OSError:
        return
    for nome in pastas:
        if nome not in em_uso:
            shutil.rmtree(os.path.join(PASTA_ANEXOS_MODELOS, nome), ignore_errors=True)

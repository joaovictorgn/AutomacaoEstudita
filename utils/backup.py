"""
Cópia dos dados do app num arquivo .zip, para levar a outro computador.

Vão no arquivo: os modelos de mensagem (com os anexos), o histórico de disparos e as palavras
acrescentadas ao corretor ortográfico.
Não vão: o login e a sessão do Telegram (no outro computador, entra-se de novo), as preferências
(seleção de grupos, filtros e rascunho, que são deste computador) e o erros.log.

Ao importar, nada do que já existe é apagado ou substituído: os modelos e os disparos do arquivo
são somados aos deste computador.

A cópia automática grava o mesmo arquivo, uma vez por semana, numa pasta escolhida pelo usuário
(de preferência uma pasta do Google Drive ou do OneDrive), e guarda só as últimas cópias.
"""
import json
import os
import re
import shutil
import uuid
import zipfile
from datetime import datetime, timedelta

from config import VERSAO
from utils import historico, ortografia, preferencias

IDENTIFICACAO = "automacao_estudita_dados.json"  # mostra que o .zip foi feito pelo app
_MODELOS = "modelos.json"
_HISTORICO = "historico.json"
_ANEXOS = "anexos_modelos/"
_DICIONARIO = "dicionario.txt"


class ArquivoInvalido(Exception):
    """O arquivo escolhido não é uma cópia dos dados feita pelo app"""


def nome_sugerido():
    return f"Dados_Automacao_Estudita_{datetime.now():%Y-%m-%d}.zip"


PREFIXO_COPIA = "Copia_Automatica_Estudita_"
_NOME_COPIA = re.compile(re.escape(PREFIXO_COPIA) + r"\d{4}-\d{2}-\d{2}\.zip$")
COPIAS_GUARDADAS = 4
DIAS_ENTRE_COPIAS = 7


def copia_vencida(ultima, agora=None):
    """True se já passou uma semana desde a última cópia automática (ou se nunca houve)"""
    try:
        data = datetime.fromisoformat(ultima)
    except (TypeError, ValueError):
        return True
    return (agora or datetime.now()) - data >= timedelta(days=DIAS_ENTRE_COPIAS)


def fazer_copia(pasta, modelos):
    """Grava a cópia automática do dia na pasta e apaga as mais antigas. Retorna o caminho."""
    if not os.path.isdir(pasta):
        raise FileNotFoundError(f"a pasta {pasta} não foi encontrada")
    caminho = os.path.join(pasta, f"{PREFIXO_COPIA}{datetime.now():%Y-%m-%d}.zip")
    exportar(caminho, modelos)
    apagar_copias_antigas(pasta)
    return caminho


def apagar_copias_antigas(pasta, guardar=COPIAS_GUARDADAS):
    """Mantém só as cópias automáticas mais recentes. Não toca em nenhum outro arquivo da pasta."""
    copias = sorted((n for n in os.listdir(pasta) if _NOME_COPIA.fullmatch(n)), reverse=True)
    for nome in copias[guardar:]:
        try:
            os.remove(os.path.join(pasta, nome))
        except OSError as e:
            print(f"⚠️ Não foi possível apagar a cópia antiga {nome}: {e!r}")


def _ler_json(caminho):
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def exportar(caminho, modelos):
    """Grava o .zip. "modelos" é a lista em uso (com os caminhos completos dos anexos).
    Retorna (quantos modelos, quantos disparos)."""
    disparos = historico.carregar()
    temporario = caminho + ".parcial"
    try:
        with zipfile.ZipFile(temporario, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(IDENTIFICACAO, json.dumps(
                {"versao": VERSAO, "data": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False))
            registros = []
            for m in modelos:
                anexos = []
                for a in m["anexos"]:
                    relativo = os.path.relpath(a, preferencias.PASTA_ANEXOS_MODELOS).replace(os.sep, "/")
                    z.write(a, _ANEXOS + relativo)
                    anexos.append(relativo)
                registros.append({"nome": m["nome"], "texto": m["texto"], "anexos": anexos})
            z.writestr(_MODELOS, json.dumps(registros, ensure_ascii=False, indent=2))
            z.writestr(_HISTORICO, json.dumps(disparos, ensure_ascii=False, indent=2))
            z.writestr(_DICIONARIO, "\n".join(sorted(set(ortografia._ler_pessoais()))))
        os.replace(temporario, caminho)
    except BaseException:
        try:
            os.remove(temporario)
        except OSError:
            pass
        raise
    return len(modelos), len(disparos)


def _ler_do_zip(z, nome):
    try:
        return json.loads(z.read(nome).decode("utf-8"))
    except KeyError:
        return None
    except ValueError as e:
        raise ArquivoInvalido(f"A parte \"{nome}\" do arquivo está danificada.") from e


def _relativo_seguro(texto):
    """Caminho de anexo vindo do arquivo: só aceita algo como "pasta/0/arquivo.pdf", sem subir pastas"""
    partes = texto.split("/") if isinstance(texto, str) else []
    if len(partes) != 3 or any(p in ("", ".", "..") or "\\" in p or ":" in p for p in partes):
        return None
    return partes


def _nome_livre(nome, usados):
    if nome.casefold() not in usados:
        return nome
    n = 1
    while True:
        candidato = f"{nome} (importado)" if n == 1 else f"{nome} (importado {n})"
        if candidato.casefold() not in usados:
            return candidato
        n += 1


def _mesmo_modelo(atual, recebido, anexos):
    nome, base = atual["nome"].casefold(), recebido["nome"].strip().casefold()
    return ((nome == base or nome.startswith(base + " (importado"))
            and atual["texto"] == recebido["texto"] and len(atual["anexos"]) == len(anexos))


def _importar_modelos(z, recebidos, modelos, pastas_novas):
    """Soma os modelos do arquivo aos atuais. Retorna (lista nova, quantos entraram, anexos faltando)."""
    resultado = list(modelos)
    usados = {m["nome"].casefold() for m in modelos}
    entraram = faltando = 0
    for m in recebidos if isinstance(recebidos, list) else []:
        if not (isinstance(m, dict) and isinstance(m.get("nome"), str) and isinstance(m.get("texto"), str)):
            continue
        anexos = m.get("anexos") if isinstance(m.get("anexos"), list) else []
        if any(_mesmo_modelo(a, m, anexos) for a in modelos):
            continue  # o mesmo modelo já está aqui (talvez de uma importação anterior)
        pasta = os.path.join(preferencias.PASTA_ANEXOS_MODELOS, uuid.uuid4().hex)
        copias = []
        for i, relativo in enumerate(anexos):
            partes = _relativo_seguro(relativo)
            try:
                dados = z.open(_ANEXOS + relativo) if partes else None
            except KeyError:
                dados = None
            if dados is None:
                faltando += 1
                continue
            destino = os.path.join(pasta, str(i), partes[-1])
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            pastas_novas.append(pasta)
            with dados, open(destino, "wb") as f:
                shutil.copyfileobj(dados, f)
            copias.append(destino)
        nome = _nome_livre(m["nome"].strip() or "Modelo", usados)
        usados.add(nome.casefold())
        resultado.append({"nome": nome, "texto": m["texto"], "anexos": copias})
        entraram += 1
    return resultado, entraram, faltando


def _importar_historico(recebidos):
    """Junta os disparos do arquivo aos atuais, sem repetir. Retorna (lista nova, quantos entraram)."""
    atuais = historico.carregar()
    conhecidos = {d.get("id") for d in atuais}
    novos = []
    for d in recebidos if isinstance(recebidos, list) else []:
        try:
            if d["id"] in conhecidos or not isinstance(d["data"], str):
                continue
            # sem estas informações o disparo não pode ser mostrado
            if not (isinstance(d["mensagem"], str) and isinstance(d["agendado_para"], list)
                    and isinstance(d["imagens"], int) and isinstance(d["grupos"], list)):
                continue
            for g in d["grupos"]:
                g["grupo_id"], g["nome"], g["enviados"] + g["total"]
            d = historico._atualizar_formato(d)
        except (KeyError, TypeError, AttributeError, ValueError, ZeroDivisionError):
            continue
        conhecidos.add(d["id"])
        novos.append(d)
    juntos = sorted(atuais + novos, key=lambda d: d["data"], reverse=True)
    return juntos, len(novos)


def importar(caminho, modelos):
    """Soma ao app os modelos e o histórico do .zip. "modelos" é a lista em uso.
    Retorna (lista de modelos atualizada, resumo em texto)."""
    try:
        z = zipfile.ZipFile(caminho)
    except (zipfile.BadZipFile, OSError) as e:
        raise ArquivoInvalido("O arquivo não pôde ser aberto. Ele não é um .zip ou está danificado.") from e
    pastas_novas = []
    with z:
        if IDENTIFICACAO not in z.namelist():
            raise ArquivoInvalido("Este arquivo não é uma cópia dos dados feita pelo app "
                                  "(botão \"Dados\" > \"Exportar dados\").")
        recebidos_modelos = _ler_do_zip(z, _MODELOS)
        recebidos_historico = _ler_do_zip(z, _HISTORICO)
        try:
            palavras = z.read(_DICIONARIO).decode("utf-8").split()
        except KeyError:
            palavras = []
        disparos, n_disparos = _importar_historico(recebidos_historico)
        if n_disparos:  # se os modelos falharem depois, eles voltam a ser como eram
            historico._salvar(disparos)
        try:
            novos_modelos, n_modelos, faltando = _importar_modelos(z, recebidos_modelos, modelos, pastas_novas)
            if n_modelos:
                preferencias.salvar_modelos(novos_modelos)
        except BaseException:
            for pasta in set(pastas_novas):
                shutil.rmtree(pasta, ignore_errors=True)
            raise
    conhecidas = set(ortografia._ler_pessoais())
    novas_palavras = sorted({p.casefold() for p in palavras if len(p) <= 60} - conhecidas)
    for palavra in novas_palavras:
        ortografia.corretor.adicionar(palavra)

    linhas = [f"Modelos adicionados: {n_modelos}", f"Disparos adicionados ao histórico: {n_disparos}"]
    if novas_palavras:
        linhas.append(f"Palavras adicionadas ao corretor ortográfico: {len(novas_palavras)}")
    if faltando:
        linhas.append(f"{faltando} anexo(s) de modelos não estavam no arquivo e ficaram de fora.")
    if not n_modelos and not n_disparos and not novas_palavras:
        linhas.append("Tudo o que havia no arquivo já estava neste computador.")
    return novos_modelos, "\n".join(linhas)

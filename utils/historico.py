"""
Histórico de disparos (historico.json, em %APPDATA%/AutomacaoEstudita) e exportação para Excel.

Formato: lista de disparos, do mais recente para o mais antigo:
{
    "id": "20261214182000123456",
    "data": "2026-12-14T18:20:00",
    "cancelado": false,
    "mensagem": "Olá {nome}! ...",
    "imagens": 0,
    "agendado_para": ["2026-12-20T09:00:00"],     # [] = envio imediato
    "grupos": [
        {"grupo_id": 123, "nome": "Grupo X", "aluno": "Maria",
         "enviados": 1, "total": 1, "erro": "", "ids": [4501]}
    ],
    "observacoes": ["14/12/2026 18:40: mensagens apagadas em 10 grupo(s)"]
}
"""
import json
import os
from datetime import datetime

from config import DATA_DIR
from utils.preferencias import _gravar_json

ARQUIVO_HISTORICO = os.path.join(DATA_DIR, "historico.json")
LIMITE_DISPAROS = 1000  # os mais antigos saem do arquivo


def carregar():
    """Lista de disparos ([] se não houver histórico)"""
    try:
        with open(ARQUIVO_HISTORICO, "r", encoding="utf-8") as f:
            dados = json.load(f)
        return dados if isinstance(dados, list) else []
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as e:
        print(f"⚠️ Não foi possível ler {ARQUIVO_HISTORICO}: {e}")
        # Guarda o arquivo ilegível, para o próximo disparo não gravar por cima dele
        try:
            os.replace(ARQUIVO_HISTORICO, ARQUIVO_HISTORICO + ".corrompido")
        except OSError:
            pass
        return []


def _salvar(disparos):
    _gravar_json(ARQUIVO_HISTORICO, disparos[:LIMITE_DISPAROS])


def registrar(mensagem, n_imagens, agendado_para, grupos, cancelado):
    """Acrescenta um disparo e retorna o id dele"""
    agora = datetime.now()
    disparo = {
        "id": agora.strftime("%Y%m%d%H%M%S%f"),
        "data": agora.isoformat(timespec="seconds"),
        "cancelado": cancelado,
        "mensagem": mensagem,
        "imagens": n_imagens,
        "agendado_para": agendado_para,
        "grupos": grupos,
        "observacoes": [],
    }
    _salvar([disparo] + carregar())
    return disparo["id"]


def somar_reenvio(id_disparo, grupos):
    """Atualiza o disparo original com o resultado de um reenvio. Retorna False se ele não existe."""
    disparos = carregar()
    disparo = next((d for d in disparos if d["id"] == id_disparo), None)
    if disparo is None:
        return False
    por_id = {g["grupo_id"]: g for g in disparo["grupos"]}
    for novo in grupos:
        original = por_id.get(novo["grupo_id"])
        if original:
            original["enviados"] += novo["enviados"]
            original["erro"] = novo["erro"]
            original["ids"].extend(novo["ids"])
    disparo["observacoes"].append(f"{_agora()}: reenvio para {len(grupos)} grupo(s)")
    _salvar(disparos)
    return True


def anotar(id_disparo, texto):
    """Acrescenta uma observação a um disparo (editado, apagado...)"""
    disparos = carregar()
    for d in disparos:
        if d["id"] == id_disparo:
            d["observacoes"].append(f"{_agora()}: {texto}")
            _salvar(disparos)
            return


def anotar_cancelamentos(ids_por_grupo):
    """Anota, nos disparos agendados, os agendamentos cancelados. ids_por_grupo: {grupo_id: set(ids)}"""
    disparos = carregar()
    agora = datetime.now().isoformat()
    alterou = False
    for d in disparos:
        if not d["agendado_para"] or max(d["agendado_para"]) < agora:
            continue
        n = sum(1 for g in d["grupos"] if ids_por_grupo.get(g["grupo_id"], set()) & set(g["ids"]))
        if n:
            d["observacoes"].append(f"{_agora()}: agendamentos cancelados em {n} grupo(s)")
            alterou = True
    if alterou:
        _salvar(disparos)


def grupos_com_agendamento():
    """Ids dos grupos que têm, pelo histórico, agendamentos futuros"""
    agora = datetime.now().isoformat()
    return {g["grupo_id"] for d in carregar() if d["agendado_para"] and max(d["agendado_para"]) >= agora
            for g in d["grupos"] if g["enviados"]}


def _agora():
    return datetime.now().strftime("%d/%m/%Y %H:%M")


def situacao(grupo, agendado):
    """Texto da situação de um grupo num disparo"""
    if grupo["enviados"] >= grupo["total"]:
        return "Agendado" if agendado else "Recebeu"
    if grupo["enviados"]:
        return f"Parcial ({grupo['enviados']} de {grupo['total']})"
    return "Não agendado" if agendado else "Não recebeu"


def contar(disparo):
    """(grupos que receberam tudo, total de grupos)"""
    return sum(1 for g in disparo["grupos"] if g["enviados"] >= g["total"]), len(disparo["grupos"])


def exportar_excel(disparos, caminho):
    """Planilha com uma linha por grupo de cada disparo"""
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font

    livro = Workbook()
    aba = livro.active
    aba.title = "Disparos"
    colunas = [("Data do disparo", 18), ("Tipo", 11), ("Agendado para", 28), ("Grupo", 45), ("Aluno", 16),
               ("Situação", 18), ("Motivo da falha", 35), ("Mensagem", 60), ("Imagens", 9),
               ("Observações", 45)]
    aba.append([nome for nome, _ in colunas])
    for i, (_, largura) in enumerate(colunas):
        aba.cell(1, i + 1).font = Font(bold=True)
        aba.column_dimensions[aba.cell(1, i + 1).column_letter].width = largura

    for d in disparos:
        agendado = bool(d["agendado_para"])
        datas = ", ".join(datetime.fromisoformat(x).strftime("%d/%m/%Y %H:%M") for x in d["agendado_para"])
        for g in d["grupos"]:
            valores = [datetime.fromisoformat(d["data"]), "Agendado" if agendado else "Imediato", datas,
                       g["nome"], g["aluno"], situacao(g, agendado), g["erro"], d["mensagem"], d["imagens"],
                       "\n".join(d["observacoes"])]
            linha = aba.max_row + 1
            for coluna, valor in enumerate(valores, 1):
                if isinstance(valor, str):
                    valor = ILLEGAL_CHARACTERS_RE.sub("", valor)
                celula = aba.cell(linha, coluna, valor)
                if isinstance(valor, str):
                    celula.data_type = "s"  # texto que começa com "=" não vira fórmula
                celula.alignment = Alignment(vertical="top", wrap_text=True)
            aba.cell(linha, 1).number_format = "dd/mm/yyyy hh:mm"

    aba.freeze_panes = "A2"
    aba.auto_filter.ref = aba.dimensions
    livro.save(caminho)

"""
Histórico de disparos (historico.json, em %APPDATA%/AutomacaoEstudita) e exportação para Excel.

Formato: lista de disparos, do mais recente para o mais antigo:
{
    "id": "20261214182000123456",
    "data": "2026-12-14T18:20:00",
    "cancelado": false,
    "mensagem": "Olá {nome}! ...",                # texto atual (muda quando o disparo é editado)
    "imagens": 1,                                 # quantidade de anexos (de qualquer tipo)
    "anexos": ["C:/.../calendario.pdf"],          # não existe nos disparos feitos até a 3.1
                                                  # (nos importados, só o nome do arquivo)
    "agendado_para": ["2026-12-20T09:00:00"],     # [] = envio imediato
    "grupos": [
        {"grupo_id": 123, "nome": "Grupo X", "aluno": "Maria",
         "enviados": 1, "total": 1, "erro": "",
         "envios": [                              # o que ainda existe no Telegram (um por data)
             {"data": "2026-12-20T09:00:00", "agendado": true, "ids": [4501], "edicao": 4501,
              "texto": "..."}                     # "texto" só existe se for diferente de "mensagem"
         ],
         "apagado": false}                        # true: tudo que havia foi apagado ou cancelado
    ],
    "observacoes": ["14/12/2026 18:40: mensagens apagadas em 10 grupo(s)"],
    "fixar": true,                                # opções do envio (não existem até a 3.5)
    "sem_previa": false
}
Num grupo, "aviso" (opcional) diz o que não deu certo além do envio, como "não foi fixada: ...".
Num envio, "fixada": true marca a mensagem que foi fixada no grupo.
"""
import copy
import json
import ntpath
import os
from datetime import datetime, timedelta

from config import DATA_DIR
from utils import preferencias
from utils.group_manager import GroupManager
from utils.preferencias import _gravar_json

ARQUIVO_HISTORICO = os.path.join(DATA_DIR, "historico.json")
LIMITE_DISPAROS = 1000  # os mais antigos saem do arquivo


def carregar():
    """Lista de disparos ([] se não houver histórico)"""
    try:
        with open(ARQUIVO_HISTORICO, "r", encoding="utf-8") as f:
            dados = json.load(f)
        return [_atualizar_formato(d) for d in dados] if isinstance(dados, list) else []
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        preferencias.guardar_ilegivel(ARQUIVO_HISTORICO, "O histórico de disparos", e)
        return []


def _atualizar_formato(disparo):
    """Até a 3.1, cada grupo tinha só a lista de ids. Separa os ids por envio."""
    datas = disparo["agendado_para"]
    for g in disparo["grupos"]:
        if "envios" in g:
            continue
        ids = g.pop("ids", [])
        n = g["enviados"]
        if not n or len(ids) % n:
            n = 1 if ids else 0
        por_envio = len(ids) // n if n else 0
        g["envios"] = [
            {"data": datas[k] if k < len(datas) else disparo["data"], "agendado": bool(datas),
             "ids": ids[k * por_envio:(k + 1) * por_envio], "edicao": ids[k * por_envio]}
            for k in range(n)
        ]
        g["apagado"] = False
    return disparo


def validar(disparo):
    """Confere um disparo vindo de fora do app (arquivo importado). Retorna uma cópia só com o que o
    app usa, ou None se algo estiver errado: um dado inválido impediria de abrir o histórico."""
    try:
        d = _atualizar_formato(copy.deepcopy(disparo))
        limpo = {
            "id": _tipo(d["id"], str), "data": _data(d["data"]),
            "cancelado": _tipo(d.get("cancelado", False), bool),
            "mensagem": _tipo(d["mensagem"], str), "imagens": _numero(d["imagens"]),
            "agendado_para": [_data(x) for x in _tipo(d["agendado_para"], list)],
            "grupos": [_validar_grupo(g) for g in _tipo(d["grupos"], list)],
            "observacoes": [_tipo(o, str) for o in _tipo(d.get("observacoes", []), list)],
        }
        if "anexos" in d:
            # Só os nomes: com o caminho, um arquivo adulterado faria "Usar de novo" anexar um documento
            # particular deste computador
            limpo["anexos"] = [ntpath.basename(_tipo(a, str)) for a in _tipo(d["anexos"], list)]
        for opcao in ("fixar", "sem_previa"):
            if opcao in d:
                limpo[opcao] = _tipo(d[opcao], bool)
        return limpo
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, ArithmeticError, RecursionError):
        return None


def _validar_grupo(g):
    limpo = {
        "grupo_id": _tipo(g["grupo_id"], int), "nome": _tipo(g["nome"], str), "aluno": _tipo(g.get("aluno", ""), str),
        "enviados": _numero(g["enviados"]), "total": _numero(g["total"]), "erro": _tipo(g.get("erro", ""), str),
        "envios": [_validar_envio(e) for e in _tipo(g["envios"], list)],
        "apagado": _tipo(g.get("apagado", False), bool),
    }
    if "aviso" in g:
        limpo["aviso"] = _tipo(g["aviso"], str)
    return limpo


def _validar_envio(e):
    ids = [_tipo(i, int) for i in _tipo(e["ids"], list)]
    if not ids or e["edicao"] not in ids:
        raise ValueError("envio sem mensagens")
    limpo = {"data": _data(e["data"]), "agendado": _tipo(e["agendado"], bool), "ids": ids, "edicao": e["edicao"]}
    if "texto" in e:
        limpo["texto"] = _tipo(e["texto"], str)
    if "fixada" in e:
        limpo["fixada"] = _tipo(e["fixada"], bool)
    return limpo


def _tipo(valor, tipo):
    if type(valor) is not tipo:  # isinstance aceitaria True como número
        raise TypeError(f"esperava {tipo.__name__}")
    return valor


def _numero(valor):
    if not 0 <= _tipo(valor, int) <= 1_000_000:
        raise ValueError("número fora do limite")
    return valor


def _data(texto):
    """Data no formato do app, sem fuso (com fuso, não daria para comparar com as demais)"""
    data = datetime.fromisoformat(_tipo(texto, str))
    if data.tzinfo is not None or not 2000 <= data.year <= 2200:
        raise ValueError("data inválida")
    return texto


def _salvar(disparos):
    _gravar_json(ARQUIVO_HISTORICO, disparos[:LIMITE_DISPAROS])


def registrar(mensagem, anexos, agendado_para, grupos, cancelado, fixar=False, sem_previa=False):
    """Acrescenta um disparo e retorna o id dele"""
    agora = datetime.now()
    disparo = {
        "id": agora.strftime("%Y%m%d%H%M%S%f"),
        "data": agora.isoformat(timespec="seconds"),
        "cancelado": cancelado,
        "mensagem": mensagem,
        "imagens": len(anexos),
        "anexos": list(anexos),
        "agendado_para": agendado_para,
        "grupos": grupos,
        "observacoes": [],
        "fixar": fixar,
        "sem_previa": sem_previa,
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
            original["envios"].extend(novo["envios"])
            original["apagado"] = original["apagado"] and not novo["envios"]
            if "aviso" in novo:
                original["aviso"] = novo["aviso"]
    disparo["observacoes"].append(f"{_agora()}: reenvio para {len(grupos)} grupo(s)")
    _salvar(disparos)
    return True


def atualizar_grupos(id_disparo, grupos, observacao, mensagem=None):
    """Grava os grupos alterados por uma edição ou exclusão (e o novo texto, se mudou)"""
    disparos = carregar()
    disparo = next((d for d in disparos if d["id"] == id_disparo), None)
    if disparo is None:
        return
    novos = {g["grupo_id"]: g for g in grupos}
    disparo["grupos"] = [novos.get(g["grupo_id"], g) for g in disparo["grupos"]]
    if mensagem is not None:
        disparo["mensagem"] = mensagem
    disparo["observacoes"].append(f"{_agora()}: {observacao}")
    _salvar(disparos)


def remover_envio(grupo, envio):
    """Tira do grupo um envio que não existe mais no Telegram"""
    grupo["envios"].remove(envio)
    grupo["apagado"] = not grupo["envios"]


def anotar_cancelamentos(ids_por_grupo):
    """Tira do histórico os agendamentos cancelados no painel. ids_por_grupo: {grupo_id: set(ids)}"""
    disparos = carregar()
    alterou = False
    for d in disparos:
        n = 0
        for g in d["grupos"]:
            cancelados = ids_por_grupo.get(g["grupo_id"], set())
            atingidos = [e for e in g["envios"] if _pendente(e) and cancelados & set(e["ids"])]
            for e in atingidos:
                e["ids"] = [i for i in e["ids"] if i not in cancelados]
                if not e["ids"]:
                    remover_envio(g, e)
                elif e["edicao"] not in e["ids"]:
                    e["edicao"] = e["ids"][0]
            n += bool(atingidos)
        if n:
            d["observacoes"].append(f"{_agora()}: agendamentos cancelados em {n} grupo(s)")
            alterou = True
    if alterou:
        _salvar(disparos)


def _pendente(envio):
    return envio["agendado"] and datetime.fromisoformat(envio["data"]) > datetime.now()


def grupos_com_agendamento():
    """Ids dos grupos que têm, pelo histórico, agendamentos futuros"""
    return {g["grupo_id"] for d in carregar() for g in d["grupos"] if any(map(_pendente, g["envios"]))}


def grupos_com_mensagem(mensagem, anexos, horas=48):
    """
    Grupos que receberam esta mesma mensagem (texto e anexos) há poucas horas, ou que já a têm
    agendada. O que foi apagado ou cancelado não conta.
    """
    texto = _comparavel(mensagem)
    nomes = sorted(os.path.basename(a) for a in anexos)
    limite = datetime.now() - timedelta(hours=horas)
    repetidos = set()
    for d in carregar():
        if "anexos" in d:
            mesmos_anexos = sorted(os.path.basename(a) for a in d["anexos"]) == nomes
        else:
            mesmos_anexos = d["imagens"] == len(nomes)
        # Sem texto nem nome dos anexos (disparo antigo, só de imagem) não há como comparar
        if not mesmos_anexos or (not texto and "anexos" not in d):
            continue
        for g in d["grupos"]:
            if any(datetime.fromisoformat(e["data"]) >= limite
                   and _comparavel(e.get("texto", d["mensagem"])) == texto for e in g["envios"]):
                repetidos.add(g["grupo_id"])
    return repetidos


def _comparavel(texto):
    return " ".join(texto.split())


def importar_ultimo_disparo():
    """Até a 3.1, só o último disparo podia ser editado ou apagado, e ficava num arquivo à parte.
    Passa o que há nele para o histórico (uma única vez)."""
    ultimo = preferencias.carregar_ultimo_disparo()
    if not ultimo:
        return
    disparos = carregar()
    disparo = next((d for d in disparos if d["id"] == ultimo.get("historico_id")), None)
    por_grupo = {e["grupo_id"]: set(e["ids"]) for e in ultimo["envios"]}
    if disparo:
        # O arquivo antigo já não tinha o que foi apagado ou cancelado
        for g in disparo["grupos"]:
            restantes = por_grupo.get(g["grupo_id"], set())
            for e in list(g["envios"]):
                if not restantes & set(e["ids"]):
                    remover_envio(g, e)
        disparo["mensagem"] = ultimo.get("mensagem", disparo["mensagem"])
    elif ultimo.get("agendado"):
        return  # da 2.0, sem as datas: continua disponível no painel de agendamentos
    else:
        try:
            data = datetime.strptime(ultimo.get("data", ""), "%d/%m/%Y %H:%M").isoformat()
        except ValueError:
            data = datetime.now().isoformat(timespec="seconds")
        disparos.append({
            "id": f"importado-{data}", "data": data, "cancelado": False,
            "mensagem": ultimo.get("mensagem", ""), "imagens": int(bool(ultimo.get("com_imagens"))),
            "agendado_para": [], "observacoes": [],
            "grupos": [{"grupo_id": e["grupo_id"], "nome": e["grupo_nome"],
                        "aluno": e.get("nome_aluno") or GroupManager.extrair_nome_aluno(e["grupo_nome"]),
                        "enviados": 1, "total": 1, "erro": "", "apagado": False,
                        "envios": [{"data": data, "agendado": False, "ids": e["ids"],
                                    "edicao": (e.get("ids_edicao") or e["ids"])[0]}]}
                       for e in ultimo["envios"] if e["ids"]],
        })
        disparos.sort(key=lambda d: d["data"], reverse=True)
    _salvar(disparos)
    preferencias.apagar_registro_ultimo_disparo()


def _agora():
    return datetime.now().strftime("%d/%m/%Y %H:%M")


def situacao(grupo, agendado):
    """Texto da situação de um grupo num disparo"""
    if grupo.get("apagado"):
        return "Cancelado" if agendado else "Apagado"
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
               ("Situação", 18), ("Motivo da falha / aviso", 35), ("Mensagem", 60), ("Anexos", 9),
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
                       g["nome"], g["aluno"], situacao(g, agendado), g["erro"] or g.get("aviso", ""),
                       d["mensagem"], d["imagens"],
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

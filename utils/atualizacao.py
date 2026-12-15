"""
Verificação de atualização: compara a versão do app com a última publicada no GitHub.

No app instalado, o botão "Atualizar agora" baixa o instalador novo, confere se ele é idêntico ao
publicado (SHA-256 informado pelo GitHub), fecha o app e instala em segundo plano. O instalador abre o
app de novo no final. Nada é baixado nem instalado sem o usuário clicar.
"""
import ctypes
import hashlib
import json
import msvcrt
import os
import re
import subprocess
import tempfile
import threading
import urllib.request
from ctypes import wintypes

from config import DATA_DIR, INSTALADO, REPOSITORIO, VERSAO

URL_API = f"https://api.github.com/repos/{REPOSITORIO}/releases/latest"
URL_REPOSITORIO = f"https://github.com/{REPOSITORIO}/"
TEMPO_LIMITE = 8  # segundos


def numero_versao(texto):
    """"v3.10" -> (3, 10). Retorna None se o texto não for uma versão."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(texto or "").strip())
    if not m:
        return None
    partes = [int(p) for p in m.group(1).split(".")]
    while len(partes) > 1 and partes[-1] == 0:  # 3.1.0 é igual a 3.1
        partes.pop()
    return tuple(partes)


def buscar_atualizacao(versao_atual=VERSAO):
    """Retorna {"versao", "novidades", "url"} se houver versão mais nova; senão, None"""
    pedido = urllib.request.Request(URL_API, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "AutomacaoEstudita",
    })
    with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE) as resposta:
        dados = json.load(resposta)

    nova, atual = numero_versao(dados.get("tag_name")), numero_versao(versao_atual)
    if not nova or not atual or nova <= atual:
        return None

    # Quem instalou recebe o instalador; quem usa pelo Python, o .zip. Sem eles, a página da versão.
    # Só aceita endereços do repositório
    extensao = ".exe" if INSTALADO else ".zip"
    links = [a.get("browser_download_url") for a in dados.get("assets") or []
             if str(a.get("name", "")).lower().endswith(extensao)]
    links.append(dados.get("html_url"))
    url = next((u for u in links if str(u or "").startswith(URL_REPOSITORIO)), None)
    if not url:
        return None
    return {
        "versao": dados["tag_name"].strip().lstrip("v"),
        "novidades": (dados.get("body") or "").strip(),
        "url": url,
        "instalador": _instalador(dados.get("assets") or []) if INSTALADO else None,
    }


_NOME_INSTALADOR = re.compile(r"Instalar_Automacao_Estudita_v[0-9.]+\.exe")


def _instalador(arquivos):
    """Dados do instalador para "Atualizar agora". Sem a soma SHA-256 do GitHub, não há como conferir
    o arquivo baixado, e a atualização fica só pelo navegador (None)."""
    for a in arquivos:
        nome, url, digest = a.get("name", ""), str(a.get("browser_download_url") or ""), str(a.get("digest") or "")
        soma = digest[7:].lower() if digest.startswith("sha256:") else ""
        if (_NOME_INSTALADOR.fullmatch(nome) and url.startswith(URL_REPOSITORIO)
                and re.fullmatch(r"[0-9a-f]{64}", soma) and isinstance(a.get("size"), int) and a["size"] > 0):
            return {"nome": nome, "url": url, "sha256": soma, "tamanho": a["size"]}
    return None


# =============================================================================
# ATUALIZAR AGORA (app instalado)
# =============================================================================
# Cada download fica numa pasta nova, de nome imprevisível: outro programa não tem como deixar
# arquivos preparados nela
PREFIXO_PASTA = "AutomacaoEstudita_"
_PASTA_ANTIGA = "AutomacaoEstudita"  # a pasta fixa usada até a 3.7
ARQUIVO_LOG = os.path.join(DATA_DIR, "instalacao.log")  # para entender uma atualização que deu errado


class AtualizacaoCancelada(Exception):
    pass


class ArquivoDiferente(Exception):
    """O arquivo baixado não é igual ao publicado (download corrompido ou trocado)"""


def limpar_downloads():
    """Apaga instaladores baixados antes (o que estiver em uso fica para a próxima vez)"""
    temporaria = tempfile.gettempdir()
    try:
        pastas = [n for n in os.listdir(temporaria)
                  if n == _PASTA_ANTIGA or re.fullmatch(re.escape(PREFIXO_PASTA) + r"[a-z0-9_]{8}", n)]
    except OSError:
        return
    for pasta in (os.path.join(temporaria, n) for n in pastas):
        try:
            for nome in os.listdir(pasta):
                if nome.lower().endswith((".exe", ".parcial")) or nome == "instalacao.log":
                    os.remove(os.path.join(pasta, nome))
            os.rmdir(pasta)  # só apaga se estiver vazia
        except OSError:
            pass


def baixar(instalador, progresso=None, cancelado=lambda: False, tentativas=2):
    """Baixa o instalador e confere tamanho e SHA-256. Retorna o caminho do arquivo pronto.
    progresso(baixados, total) é chamado durante o download. Se a conexão cair no meio, tenta de novo."""
    for tentativa in range(1, tentativas + 1):
        try:
            return _baixar(instalador, progresso, cancelado)
        except OSError as e:
            if tentativa == tentativas or cancelado():
                raise
            print(f"⚠️ O download da atualização caiu ({e!r}); tentando de novo")


def _baixar(instalador, progresso, cancelado):
    limpar_downloads()
    destino = os.path.join(tempfile.mkdtemp(prefix=PREFIXO_PASTA), os.path.basename(instalador["nome"]))
    parcial = destino + ".parcial"
    total, baixados, soma = instalador["tamanho"], 0, hashlib.sha256()
    pedido = urllib.request.Request(instalador["url"], headers={"User-Agent": "AutomacaoEstudita"})
    try:
        with urllib.request.urlopen(pedido, timeout=30) as resposta, open(parcial, "wb") as f:
            while True:
                if cancelado():
                    raise AtualizacaoCancelada()
                bloco = resposta.read(256 * 1024)
                if not bloco:
                    break
                baixados += len(bloco)
                if baixados > total:
                    raise ArquivoDiferente("o arquivo baixado é maior que o publicado")
                soma.update(bloco)
                f.write(bloco)
                if progresso:
                    progresso(baixados, total)
        if baixados != total:
            raise ArquivoDiferente("o download terminou antes da hora")
        if soma.hexdigest() != instalador["sha256"]:
            raise ArquivoDiferente("o arquivo baixado não é igual ao publicado")
        os.replace(parcial, destino)
    except BaseException:
        try:
            os.remove(parcial)
        except OSError:
            pass
        raise
    return destino


def _abrir_travado(caminho):
    """Abre para leitura sem deixar que outro programa altere, troque ou apague o arquivo enquanto isso"""
    criar = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    criar.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                      wintypes.DWORD, wintypes.HANDLE]
    criar.restype = wintypes.HANDLE
    LER, COMPARTILHAR_LEITURA, JA_EXISTE = 0x80000000, 1, 3
    alca = criar(caminho, LER, COMPARTILHAR_LEITURA, None, JA_EXISTE, 0, None)
    if alca == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return open(msvcrt.open_osfhandle(alca, os.O_RDONLY | os.O_BINARY), "rb")


def instalar(caminho, sha256):
    """Confere o instalador de novo e o abre sem perguntas. Ele espera o app fechar, instala e o abre
    outra vez (opção /ATUALIZAR=1, em instalador/instalador.iss). Quem chama deve fechar o app em seguida."""
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    with _abrir_travado(caminho) as f:  # continua travado até o instalador abrir
        if hashlib.file_digest(f, "sha256").hexdigest() != sha256:
            raise ArquivoDiferente("o instalador foi alterado depois de baixado")
        subprocess.Popen([caminho, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/ATUALIZAR=1",
                          f"/LOG={ARQUIVO_LOG}"], close_fds=True, creationflags=flags,
                         cwd=os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32"))


def verificar_em_segundo_plano(ao_encontrar):
    """Chama ao_encontrar(dados) se houver versão nova. Sem internet ou com erro, não avisa nada.
    ao_encontrar roda fora da thread da interface: passe o emit de um sinal do Qt."""
    def verificar():
        try:
            dados = buscar_atualizacao()
            if dados:
                ao_encontrar(dados)
        except Exception as e:  # inclui a janela já ter sido fechada
            print(f"Não foi possível verificar atualizações: {e}")

    threading.Thread(target=verificar, daemon=True).start()

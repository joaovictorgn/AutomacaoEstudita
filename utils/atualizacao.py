"""
Verificação de atualização: compara a versão do app com a última publicada no GitHub.
Só avisa e abre a página de download no navegador; nada é baixado nem instalado sozinho.
"""
import json
import re
import threading
import urllib.request

from config import INSTALADO, REPOSITORIO, VERSAO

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
    }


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

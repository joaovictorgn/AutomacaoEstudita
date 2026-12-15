"""
Gera as listas de componentes do app, inclusive os indiretos, com a versão e a soma SHA-256 de cada
arquivo. A publicação só instala o que estiver nelas, sem surpresas:

    travado.txt        componentes prontos (a maioria)
    travado-fonte.txt  os que só existem como código-fonte (o pyaes, usado pelo Telethon)

Rode no Windows, com Python 3.13 de 64 bits, sempre que mudar um dos requirements.txt:

    python instalador/travar.py
"""
import json
import os
import subprocess
import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent
SO_FONTE = "pyaes"

relatorio = json.loads(subprocess.run(
    [sys.executable, "-m", "pip", "install", "--dry-run", "--ignore-installed", "--quiet", "--no-cache-dir",
     "--only-binary", ":all:", "--no-binary", SO_FONTE, "--report", "-",
     "-r", str(PASTA.parent / "requirements.txt"), "-r", str(PASTA / "requirements.txt")],
    check=True, stdout=subprocess.PIPE, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"}).stdout)
prontos, fontes = [], []
for p in sorted(relatorio["install"], key=lambda p: p["metadata"]["name"].lower()):
    lista = prontos if p["download_info"]["url"].endswith(".whl") else fontes
    lista.append(f"{p['metadata']['name'].lower()}=={p['metadata']['version']} "
                 f"--hash=sha256:{p['download_info']['archive_info']['hashes']['sha256']}\n")
for nome, linhas in (("travado.txt", prontos), ("travado-fonte.txt", fontes)):
    (PASTA / nome).write_text("# Gerado por instalador/travar.py. Não edite à mão.\n" + "".join(linhas),
                              encoding="utf-8", newline="\n")
print(f"{len(prontos)} componentes prontos e {len(fontes)} de código-fonte travados")

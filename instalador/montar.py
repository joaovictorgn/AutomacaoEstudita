"""
Monta o app que não precisa do Python e o instalador.

    pip install --no-deps --require-hashes --only-binary :all: -r instalador/travado.txt
    pip install --no-deps --require-hashes --no-build-isolation -r instalador/travado-fonte.txt
    python instalador/montar.py

Precisa do Inno Setup 6 (https://jrsoftware.org/isdl.php). Se ele não estiver na pasta padrão, informe
o caminho do ISCC.exe na variável de ambiente ISCC. Com --so-app, monta só a pasta do programa.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
MONTAGEM = RAIZ / "build"
SAIDA = RAIZ / "dist"
NOME = "AutomacaoEstudita"

# O openpyxl usa estes pacotes se existirem no computador, mas o app não precisa deles
DISPENSAVEIS = ["numpy", "PIL", "pandas", "lxml", "matplotlib", "scipy", "tkinter"]


def ler_versao():
    for linha in (RAIZ / "config.py").read_text(encoding="utf-8").splitlines():
        if linha.startswith("VERSAO = "):
            return linha.split('"')[1]
    raise SystemExit("VERSAO não encontrada em config.py")


def criar_dados_do_exe(versao):
    """Nome e versão que aparecem nas propriedades do arquivo, no Windows"""
    numeros = tuple(([int(p) for p in versao.split(".")] + [0, 0, 0, 0])[:4])
    campos = {"CompanyName": "Escola Estudita", "FileDescription": "Automação Estudita", "FileVersion": versao,
              "InternalName": NOME, "OriginalFilename": f"{NOME}.exe", "ProductName": "Automação Estudita",
              "ProductVersion": versao}
    textos = ", ".join(f"StringStruct({c!r}, {v!r})" for c, v in campos.items())
    arquivo = MONTAGEM / "versao.txt"
    arquivo.write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={numeros}, prodvers={numeros}), kids=["
        f"StringFileInfo([StringTable('041604B0', [{textos}])]), "
        "VarFileInfo([VarStruct('Translation', [0x0416, 1200])])])", encoding="utf-8")
    return arquivo


def dicionario_portugues():
    import spellchecker
    return Path(spellchecker.__file__).parent / "resources" / "pt.json.gz"


def montar_app(versao):
    MONTAGEM.mkdir(exist_ok=True)
    shutil.rmtree(SAIDA / NOME, ignore_errors=True)  # só o que este script cria; o resto de dist/ fica
    comando = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
               "--name", NOME, "--icon", RAIZ / "ui/icons/logo_app.ico",
               "--version-file", criar_dados_do_exe(versao),
               "--add-data", f"{RAIZ / 'ui/icons'}{os.pathsep}ui/icons",
               "--add-data", f"{RAIZ / 'fonts'}{os.pathsep}fonts",
               # Só o dicionário de português do corretor (o pacote traz outros idiomas)
               "--add-data", f"{dicionario_portugues()}{os.pathsep}spellchecker/resources",
               "--distpath", SAIDA, "--workpath", MONTAGEM, "--specpath", MONTAGEM]
    for pacote in DISPENSAVEIS:
        comando += ["--exclude-module", pacote]
    subprocess.run([*map(str, comando), str(RAIZ / "main.py")], check=True, cwd=RAIZ)

    programa = SAIDA / NOME / f"{NOME}.exe"
    codigo = subprocess.run([str(programa), "--testar"], timeout=120).returncode
    if codigo:
        raise SystemExit(f"O programa montado não passou na conferência (código {codigo})")


def montar_instalador(versao):
    candidatos = [os.environ.get("ISCC"), shutil.which("ISCC")]
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        candidatos.append(os.path.join(base or "", "Inno Setup 6", "ISCC.exe"))
    iscc = next((c for c in candidatos if c and os.path.isfile(c)), None)
    if not iscc:
        raise SystemExit("Inno Setup 6 não encontrado")
    subprocess.run([iscc, "/Q", f"/DVersao={versao}", str(RAIZ / "instalador/instalador.iss")], check=True)


if __name__ == "__main__":
    versao = ler_versao()
    montar_app(versao)
    if "--so-app" not in sys.argv:
        montar_instalador(versao)
    print(f"Pronto: {SAIDA}")

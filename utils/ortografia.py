"""
Corretor ortográfico da caixa de mensagem: sublinha em vermelho as palavras que não estão no
dicionário de português (pyspellchecker, que funciona sem internet) e sugere correções no botão
direito do mouse.

Palavras que o usuário acrescentar ficam em dicionario.txt, em %APPDATA%/AutomacaoEstudita.
"""
import os
import re
import threading

from config import DATA_DIR
from utils.erros import registrar as registrar_erro

ARQUIVO_DICIONARIO = os.path.join(DATA_DIR, "dicionario.txt")

# Palavras da escola que o dicionário geral não traz
PALAVRAS_DA_ESCOLA = """
    estudita enem fuvest unicamp unesp vunesp uerj ufrj ufmg enade sisu prouni fies encceja
    pix boleto boletos devolutiva devolutivas dissertativo dissertativa dissertativos dissertativas
    argumentativo argumentativa argumentativos argumentativas repertório repertórios
    redação redações online whatsapp telegram instagram youtube zoom meet drive gmail email emails
    e-mail e-mails link links site sites app apps login
""".split()

# Pedaços de texto que não são palavras para corrigir: {nome}, links, e-mails, @menções e #hashtags
_IGNORAR = re.compile(r"\{[^}]*\}|https?://\S+|www\.\S+|\S+@\S+\.\S+|[@#]\w+")
# Palavra: letras (com acento), podendo ter hífen ou apóstrofo no meio (segunda-feira, d'água)
_PALAVRA = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")


class Corretor:
    def __init__(self):
        self._sp = None
        self._pessoais = set()
        self._cache = {}
        self._trava = threading.Lock()
        self.ao_carregar = None  # chamado (na thread de carga) quando o dicionário fica pronto

    @property
    def pronto(self):
        return self._sp is not None

    def carregar_em_segundo_plano(self):
        threading.Thread(target=self._carregar, daemon=True).start()

    def _carregar(self):
        try:
            from spellchecker import SpellChecker
            sp = SpellChecker(language="pt", case_sensitive=False)
            sp.word_frequency.load_words(PALAVRAS_DA_ESCOLA)
        except Exception as e:  # sem corretor o app funciona normalmente
            registrar_erro("Não foi possível carregar o corretor ortográfico", e)
            return
        self._pessoais = set(_ler_pessoais())
        with self._trava:
            self._sp = sp
            self._cache.clear()
        if self.ao_carregar:
            self.ao_carregar()

    def _conhece(self, palavra):
        chave = palavra.casefold()
        if chave in self._cache:
            return self._cache[chave]
        if chave in self._pessoais:
            certa = True
        elif "-" in chave or "'" in chave or "’" in chave:  # segunda-feira: confere cada parte
            certa = chave in self._sp or all(p in self._sp for p in re.split(r"[-'’]", chave) if len(p) > 1)
        else:
            certa = chave in self._sp
        self._cache[chave] = certa
        return certa

    def erros(self, texto):
        """[(início, tamanho)] das palavras que não estão no dicionário"""
        if not self.pronto:
            return []
        ignorados = [(m.start(), m.end()) for m in _IGNORAR.finditer(texto)]
        resultado = []
        with self._trava:
            for m in _PALAVRA.finditer(texto):
                palavra = m.group()
                if len(palavra) < 2 or (palavra.isupper() and len(palavra) <= 6):  # siglas: ENEM, USP
                    continue
                if any(a <= m.start() < b for a, b in ignorados):
                    continue
                if not self._conhece(palavra):
                    resultado.append((m.start(), len(palavra)))
        return resultado

    def sugestoes(self, palavra, limite=5):
        """Correções mais prováveis, com a mesma maiúscula inicial da palavra digitada"""
        if not self.pronto:
            return []
        with self._trava:
            candidatas = self._sp.candidates(palavra.casefold()) or set()
            candidatas = sorted((c for c in candidatas if c != palavra.casefold()),
                                key=lambda c: -self._sp.word_usage_frequency(c))[:limite]
        if palavra[:1].isupper():
            candidatas = [c[:1].upper() + c[1:] for c in candidatas]
        return candidatas

    def adicionar(self, palavra):
        """Passa a aceitar a palavra (e guarda no dicionário pessoal)"""
        chave = palavra.casefold()
        with self._trava:
            self._pessoais.add(chave)
            self._cache[chave] = True
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(ARQUIVO_DICIONARIO, "a", encoding="utf-8") as f:
                f.write(chave + "\n")
        except OSError as e:
            registrar_erro("Não foi possível guardar a palavra no dicionário", e)

    def esquecer_pessoais(self):
        """Deixa de aceitar as palavras acrescentadas (o arquivo é apagado por quem chama)"""
        with self._trava:
            self._pessoais.clear()
            self._cache.clear()

    def palavra_em(self, texto, posicao):
        """(início, palavra) da palavra que contém a posição, ou None"""
        for m in _PALAVRA.finditer(texto):
            if m.start() <= posicao <= m.end():
                return m.start(), m.group()
        return None


def _ler_pessoais():
    try:
        with open(ARQUIVO_DICIONARIO, encoding="utf-8") as f:
            return [linha.strip() for linha in f if linha.strip()]
    except FileNotFoundError:
        return []
    except OSError as e:
        registrar_erro("Não foi possível ler o dicionário pessoal", e)
        return []


corretor = Corretor()

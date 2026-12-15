"""
Arquivo da sessão (session.session) com a chave da conta cifrada pelo Windows.

Quem tem essa chave entra na conta sem código nem senha. O Telethon a grava como texto comum na tabela
"sessions"; aqui, esse campo fica vazio e a chave vai cifrada para a tabela "protegida". Uma versão antiga
do app que abra o arquivo só não encontra a chave e pede o login. O resto do arquivo não muda.
"""
import os
import sqlite3

from telethon.crypto import AuthKey
from telethon.sessions import SQLiteSession

from utils import erros, protecao


class SessaoProtegida(SQLiteSession):
    def __init__(self, nome=None):
        self.ilegivel = False  # havia uma chave, mas este usuário do Windows não consegue abri-la
        self._cifrada = (None, None)  # (chave, chave cifrada), para não cifrar a mesma de novo
        super().__init__(nome)
        if self._auth_key:  # arquivo de uma versão anterior à 3.9
            self._converter()
        else:
            self._auth_key = self._ler_chave()

    def _cursor(self):
        nova = self._conn is None
        cursor = super()._cursor()
        if nova:
            cursor.execute("pragma secure_delete = on")  # o que sai do arquivo é zerado, não só desligado
        return cursor

    def _converter(self):
        self._update_session_table()
        self.save()
        if self.filename != ":memory:":
            try:
                self._conn.execute("vacuum")  # refaz o arquivo, sem restos da chave antiga
            except sqlite3.Error as e:
                erros.registrar("Erro ao compactar o arquivo da sessão", e)

    def _ler_chave(self):
        if not self._execute("select name from sqlite_master where type='table' and name='protegida'"):
            return None
        linha = self._execute("select chave from protegida")
        if not linha:
            return None
        try:
            chave = protecao.decifrar(linha[0])
        except OSError as e:
            self.ilegivel = True
            erros.registrar("A sessão foi protegida por outro usuário ou computador", e)
            return None
        self._cifrada = (chave, linha[0])
        return AuthKey(data=chave)

    def set_dc(self, dc_id, server_address, port):
        chave = self._auth_key
        super().set_dc(dc_id, server_address, port)  # relê a chave da tabela original, que fica vazia
        self._auth_key = chave

    def _cifrar(self, chave):
        if self._cifrada[0] != chave:
            self._cifrada = (chave, protecao.cifrar(chave))
        return self._cifrada[1]

    def _update_session_table(self):
        chave = self._auth_key.key if self._auth_key else b""
        cifrada = None
        if chave and protecao.DISPONIVEL:
            try:
                cifrada = self._cifrar(chave)
            except OSError as e:  # melhor guardar como antes do que pedir o login a cada abertura
                erros.registrar("O Windows não conseguiu proteger a sessão", e)
        c = self._cursor()
        c.execute("create table if not exists protegida (chave blob)")
        c.execute("delete from protegida")
        c.execute("delete from sessions")
        c.execute("insert into sessions values (?,?,?,?,?)",
                  (self._dc_id, self._server_address, self._port, b"" if cifrada else chave, self._takeout_id))
        if cifrada:
            c.execute("insert into protegida values (?)", (cifrada,))
        c.close()


def proteger_copias(caminhos):
    """Cifra também as cópias da sessão deixadas por versões antigas, que abririam a mesma conta"""
    for caminho in caminhos:
        if not os.path.isfile(caminho):
            continue
        sessao = None
        try:
            sessao = SessaoProtegida(caminho)
        except (sqlite3.Error, OSError, ValueError, TypeError) as e:  # em uso ou danificada: fica como está
            erros.registrar(f"Não foi possível proteger a cópia da sessão {caminho}", e)
        finally:
            if sessao is not None:
                sessao.close()

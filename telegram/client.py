"""
Cliente Telegram com Telethon
"""
import threading

from telethon import TelegramClient
from telethon import errors
from telethon.errors import SessionPasswordNeededError
from config import SESSION_FILE, copias_da_sessao
from telegram import conexao
from telegram.mensagens import explicar_erro
from telegram.sessao import SessaoProtegida, proteger_copias
from utils import erros


# Erros comuns do login, em português: (tipo do erro, mensagem)
ERROS_LOGIN = (
    (errors.PhoneCodeInvalidError, "Código incorreto. Confira e tente de novo."),
    (errors.PhoneCodeExpiredError, "O código expirou. Volte e peça um novo."),
    (errors.PasswordHashInvalidError, "Senha incorreta. Tente de novo."),
    (errors.PhoneNumberInvalidError, "Telefone inválido. Confira o país e o número."),
    (errors.ApiIdInvalidError, "API ID ou API Hash incorretos."),
    (errors.PhoneNumberBannedError, "Este telefone foi bloqueado pelo Telegram."),
    (errors.PhoneNumberFloodError, "Muitas tentativas com este telefone. Espere algumas horas."),
    (errors.PhonePasswordFloodError, "Muitas tentativas de senha. Espere algumas horas."),
    (TimeoutError, "O Telegram demorou a responder. Tente de novo."),
    (ConnectionError, "Sem conexão com o Telegram. Verifique a internet."),
)


def traduzir_erro(erro):
    """Mensagem amigável para um erro de login"""
    if isinstance(erro, errors.FloodWaitError):
        minutos = -(-erro.seconds // 60)
        return f"Muitas tentativas. O Telegram pediu para esperar {minutos} min."
    if isinstance(erro, conexao.SemConexao):
        return str(erro)  # já diz se o problema é a internet ou o Telegram
    for tipo, texto in ERROS_LOGIN:
        if isinstance(erro, tipo):
            return texto
    erros.registrar("Erro no login", erro)
    return f"Erro: {explicar_erro(erro)}"


class TelegramClientManager:
    """Gerencia conexão e autenticação com Telegram"""
    
    def __init__(self):
        self.client = None
        self.telefone_atual = None
        self.api_id = None
        self.api_hash = None
        self.sessao_ilegivel = False  # a sessão salva é de outro usuário do Windows ou computador
        self.monitor = None  # MonitorConexao, criado pela janela principal
        
    async def conectar(self, api_id, api_hash):
        """Conecta ao Telegram"""
        novas = (int(api_id), str(api_hash))

        # Credenciais corrigidas depois de um erro: o cliente antigo não serve mais
        if self.client and novas != (self.api_id, self.api_hash):
            await self.client.disconnect()
            self.client = None

        self.api_id, self.api_hash = novas

        if not self.client:
            # Sem limite de tentativas: com o padrão (5), uma queda de poucos segundos deixava o
            # cliente desconectado até o app ser reaberto
            sessao = SessaoProtegida(SESSION_FILE)
            self.sessao_ilegivel = sessao.ilegivel
            self.client = TelegramClient(sessao, self.api_id, self.api_hash, connection_retries=None)
            threading.Thread(target=proteger_copias, args=(copias_da_sessao(),), daemon=True).start()
        if not self.client.is_connected():
            await self.client.connect()
        print("[TelegramClient] Cliente conectado!")
    
    def obter_client_novo(self):
        """
        Cria um novo cliente com as mesmas credenciais
        Útil para usar em threads diferentes
        """
        if not self.api_id or not self.api_hash:
            raise Exception("Cliente não foi inicializado. Faça login primeiro.")
        
        return TelegramClient(SessaoProtegida(SESSION_FILE), self.api_id, self.api_hash)
        
    async def esta_autorizado(self):
        """Verifica se usuário já está logado"""
        if not self.client:
            return False
        return await self.client.is_user_authorized()
        
    async def enviar_codigo(self, telefone):
        """
        Envia código de verificação para o telefone
        
        Args:
            telefone: número de telefone com código do país
            
        Returns:
            bool: True se código enviado com sucesso
        """
        self.telefone_atual = telefone
        await self.client.send_code_request(telefone)
        print("[TelegramClient] Código enviado!")
        return True
        
    async def fazer_login(self, codigo):
        """
        Faz login com código recebido
        
        Args:
            codigo: código de verificação
            
        Returns:
            tuple: (sucesso: bool, requer_2fa: bool, mensagem: str)
        """
        if not self.telefone_atual:
            return False, False, "Erro: telefone não foi definido. Envie o código primeiro."
        
        try:
            # CORREÇÃO: precisa passar o telefone também!
            await self.client.sign_in(self.telefone_atual, codigo)
            
            print(f"[TelegramClient] Login realizado com sucesso!")
            return True, False, "Login realizado com sucesso 🎉"
        except SessionPasswordNeededError:
            print(f"[TelegramClient] 2FA necessário")
            return False, True, "Conta com 2FA — digite a senha"
        except Exception as e:
            print(f"[TelegramClient] Erro ao fazer login: {e!r}")
            return False, False, traduzir_erro(e)
            
    async def fazer_login_2fa(self, senha):
        """
        Completa login com senha 2FA
        
        Args:
            senha: senha de dois fatores
            
        Returns:
            tuple: (sucesso: bool, mensagem: str)
        """
        try:
            print(f"[TelegramClient] Fazendo login 2FA")
            await self.client.sign_in(password=senha)
            print(f"[TelegramClient] Login 2FA realizado com sucesso!")
            return True, "Login realizado com sucesso 🎉"
        except Exception as e:
            print(f"[TelegramClient] Erro no login 2FA: {e!r}")
            return False, traduzir_erro(e)
            
    async def enviar_mensagem(self, destinatario, mensagem):
        """
        Envia mensagem para um destinatário
        
        Args:
            destinatario: username, ID ou número de telefone
            mensagem: texto da mensagem
            
        Returns:
            tuple: (sucesso: bool, mensagem_erro: str ou None)
        """
        try:
            await self.client.send_message(destinatario, mensagem)
            return True, None
        except Exception as e:
            return False, str(e)
            
    async def obter_dialogs(self, limit=100):
        """
        Obtém lista de conversas/contatos
        
        Args:
            limit: número máximo de conversas
            
        Returns:
            list: lista de diálogos
        """
        try:
            dialogs = await self.client.get_dialogs(limit=limit)
            return dialogs
        except Exception as e:
            print(f"Erro ao obter diálogos: {e}")
            return []
    
    async def obter_grupos(self, limit=200):
        """
        Obtém apenas grupos (não canais individuais)
        
        Args:
            limit: número máximo de grupos
            
        Returns:
            list: lista de grupos
        """
        try:
            dialogs = await self.client.get_dialogs(limit=limit)
            grupos = [d for d in dialogs if d.is_group]
            return grupos
        except Exception as e:
            print(f"Erro ao obter grupos: {e}")
            return []
            
    async def encerrar_sessao(self):
        """
        Sai da conta: encerra a sessão no Telegram (some de "Dispositivos") e desconecta.

        Returns:
            bool: True se o Telegram confirmou o encerramento
        """
        try:
            if not self.client.is_connected():
                await self.client.connect()
            if await self.client.log_out():
                return True
        except Exception as e:
            print(f"[TelegramClient] Erro ao encerrar sessão: {e}")
        await self.client.disconnect()
        return False

    async def desconectar(self):
        """Desconecta do Telegram"""
        if self.client:
            await self.client.disconnect()
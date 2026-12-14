"""
Gerenciador de credenciais e arquivo de login
"""
import os
from config import LOGIN_FILE


class LoginManager:
    """Gerencia o carregamento e salvamento de credenciais"""
    
    @staticmethod
    def carregar_credenciais(caminho=LOGIN_FILE):
        """
        Carrega API ID e API Hash do arquivo
        
        Args:
            caminho: caminho do arquivo de login (padrão: login.txt)
            
        Returns:
            tuple: (api_id, api_hash) ou (None, None) se não encontrado
        """
        # Caso 1: arquivo não existe → cria
        if not os.path.exists(caminho):
            with open(caminho, "w", encoding="utf-8") as f:
                f.write("api_id=\napi_hash=\n")
            return None, None

        api_id = None
        api_hash = None

        # Caso 2: arquivo existe → lê valores
        with open(caminho, "r", encoding="utf-8") as f:
            for linha in f:
                linha = linha.strip()

                if linha.startswith("api_id="):
                    valor = linha.split("=", 1)[1]
                    if valor:
                        try:
                            api_id = int(valor)
                        except ValueError:
                            pass

                elif linha.startswith("api_hash="):
                    valor = linha.split("=", 1)[1]
                    if valor:
                        api_hash = valor

        # Caso 3: dados incompletos
        if api_id is None or api_hash is None:
            return None, None

        return api_id, api_hash

    @staticmethod
    def salvar_credenciais(api_id_texto, api_hash_texto, caminho=LOGIN_FILE):
        """
        Salva credenciais no arquivo
        
        Args:
            api_id_texto: API ID em formato texto
            api_hash_texto: API Hash
            caminho: caminho do arquivo (padrão: login.txt)
            
        Returns:
            tuple: (sucesso: bool, mensagem: str)
        """
        # Validação básica
        if not api_id_texto or not api_hash_texto:
            return False, "Preencha API ID e API HASH"

        if not api_id_texto.isdigit():
            return False, "API ID inválido!"

        # Cria arquivo se não existir
        if not os.path.exists(caminho):
            with open(caminho, "w", encoding="utf-8") as f:
                f.write("api_id=\napi_hash=\n")

        # Lê o arquivo atual
        with open(caminho, "r", encoding="utf-8") as f:
            linhas = f.readlines()

        # Reescreve apenas os valores
        with open(caminho, "w", encoding="utf-8") as f:
            for linha in linhas:
                if linha.startswith("api_id="):
                    f.write(f"api_id={api_id_texto}\n")
                elif linha.startswith("api_hash="):
                    f.write(f"api_hash={api_hash_texto}\n")
                else:
                    f.write(linha)

        return True, "Login salvo com sucesso"
    
    @staticmethod
    def limpar_credenciais(caminho=LOGIN_FILE):
        """
        Limpa as credenciais do arquivo
        
        Args:
            caminho: caminho do arquivo
            
        Returns:
            bool: True se limpou com sucesso
        """
        try:
            with open(caminho, "w", encoding="utf-8") as f:
                f.write("api_id=\napi_hash=\n")
            return True
        except Exception:
            return False
    
    @staticmethod
    def verificar_credenciais_validas(caminho=LOGIN_FILE):
        """
        Verifica se existem credenciais válidas salvas
        
        Args:
            caminho: caminho do arquivo
            
        Returns:
            bool: True se credenciais existem e são válidas
        """
        api_id, api_hash = LoginManager.carregar_credenciais(caminho)
        return api_id is not None and api_hash is not None
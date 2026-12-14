"""
Controlador para lógica de disparo de mensagens
Útil para expandir funcionalidades futuras
"""
import re
from datetime import datetime


class MessageController:
    """Controlador para gerenciar lógica de mensagens"""
    
    @staticmethod
    def validar_telefone(telefone):
        """
        Valida formato de número de telefone
        
        Args:
            telefone: string com número
            
        Returns:
            bool: True se válido
        """
        # Remove espaços e caracteres especiais
        telefone_limpo = re.sub(r'[^\d+]', '', telefone)
        
        # Verifica se começa com + e tem pelo menos 10 dígitos
        if telefone_limpo.startswith('+') and len(telefone_limpo) >= 11:
            return True
            
        return False
        
    @staticmethod
    def validar_username(username):
        """
        Valida formato de username do Telegram
        
        Args:
            username: string com username
            
        Returns:
            bool: True se válido
        """
        # Username deve começar com @ e ter entre 5-32 caracteres
        if username.startswith('@') and 5 <= len(username) <= 33:
            # Apenas letras, números e underscore
            username_limpo = username[1:]  # Remove @
            if re.match(r'^[a-zA-Z0-9_]+$', username_limpo):
                return True
                
        return False
        
    @staticmethod
    def validar_destinatario(destinatario):
        """
        Valida se destinatário é telefone ou username válido
        
        Args:
            destinatario: string com telefone ou username
            
        Returns:
            tuple: (valido: bool, tipo: str, mensagem_erro: str)
        """
        destinatario = destinatario.strip()
        
        if not destinatario:
            return False, None, "Destinatário vazio"
            
        if MessageController.validar_telefone(destinatario):
            return True, "telefone", ""
            
        if MessageController.validar_username(destinatario):
            return True, "username", ""
            
        # Pode ser ID numérico
        if destinatario.isdigit():
            return True, "id", ""
            
        return False, None, "Formato inválido (use +5511999999999 ou @username)"
        
    @staticmethod
    def processar_lista_destinatarios(texto):
        """
        Processa lista de destinatários, validando cada um
        
        Args:
            texto: string com destinatários (um por linha)
            
        Returns:
            tuple: (validos: list, invalidos: list com motivos)
        """
        linhas = texto.strip().split('\n')
        validos = []
        invalidos = []
        
        for i, linha in enumerate(linhas, 1):
            linha = linha.strip()
            
            if not linha:  # Ignora linhas vazias
                continue
                
            valido, tipo, erro = MessageController.validar_destinatario(linha)
            
            if valido:
                validos.append({
                    'destinatario': linha,
                    'tipo': tipo,
                    'linha': i
                })
            else:
                invalidos.append({
                    'destinatario': linha,
                    'erro': erro,
                    'linha': i
                })
                
        return validos, invalidos
        
    @staticmethod
    def personalizar_mensagem(template, dados):
        """
        Personaliza mensagem com dados do destinatário
        
        Args:
            template: string com template da mensagem
            dados: dict com dados para substituição
            
        Returns:
            str: mensagem personalizada
        
        Exemplo:
            template = "Olá {nome}, sua aula é às {horario}"
            dados = {"nome": "João", "horario": "14h"}
            retorna: "Olá João, sua aula é às 14h"
        """
        mensagem = template
        
        for chave, valor in dados.items():
            placeholder = f"{{{chave}}}"
            mensagem = mensagem.replace(placeholder, str(valor))
            
        return mensagem
        
    @staticmethod
    def extrair_variaveis(template):
        """
        Extrai nomes de variáveis de um template
        
        Args:
            template: string com template
            
        Returns:
            list: lista de variáveis encontradas
            
        Exemplo:
            template = "Olá {nome}, sua aula é {horario}"
            retorna: ["nome", "horario"]
        """
        return re.findall(r'\{([^}]+)\}', template)
        
    @staticmethod
    def gerar_relatorio_envio(logs):
        """
        Gera relatório de envios
        
        Args:
            logs: lista de dicts com logs de envio
            
        Returns:
            dict: estatísticas do envio
        """
        total = len(logs)
        sucesso = sum(1 for log in logs if log.get('sucesso'))
        falhas = total - sucesso
        
        return {
            'total': total,
            'sucesso': sucesso,
            'falhas': falhas,
            'taxa_sucesso': (sucesso / total * 100) if total > 0 else 0,
            'timestamp': datetime.now().isoformat()
        }
        
    @staticmethod
    def carregar_csv(caminho):
        """
        Carrega destinatários de arquivo CSV
        
        Args:
            caminho: caminho do arquivo CSV
            
        Returns:
            tuple: (dados: list, erro: str ou None)
            
        Formato esperado do CSV:
        telefone,nome,horario
        +5511999999999,João,14h
        """
        try:
            import csv
            
            with open(caminho, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                dados = list(reader)
                
            return dados, None
            
        except Exception as e:
            return None, str(e)
            
    @staticmethod
    def calcular_tempo_estimado(num_destinatarios, delay=1):
        """
        Calcula tempo estimado de envio
        
        Args:
            num_destinatarios: número de destinatários
            delay: delay entre envios em segundos
            
        Returns:
            str: tempo estimado formatado
        """
        segundos_totais = num_destinatarios * delay
        
        minutos = segundos_totais // 60
        segundos = segundos_totais % 60
        
        if minutos > 0:
            return f"{int(minutos)}min {int(segundos)}s"
        else:
            return f"{int(segundos)}s"

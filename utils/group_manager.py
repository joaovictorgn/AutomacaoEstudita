"""
Gerenciador de grupos e filtros
"""
import re


# Tag de plano combinado no nome do grupo: [AE + AR] (tolera espaços e maiúsculas/minúsculas)
REGEX_AE_AR = re.compile(r'\[\s*AE\s*\+\s*AR\s*\]', re.IGNORECASE)
# Ano no nome do grupo (ex.: 2026), sem pegar pedaços de números maiores
REGEX_ANO = re.compile(r'(?<!\d)(20\d{2})(?!\d)')
# {saudacao}, com ou sem acentos e em qualquer combinação de maiúsculas
REGEX_SAUDACAO = re.compile(r"\{(sauda[cç][aã]o)\}", re.IGNORECASE)


def saudacao(quando):
    """"bom dia" (das 5h ao meio-dia), "boa tarde" (até as 18h) ou "boa noite" """
    if 5 <= quando.hour < 12:
        return "bom dia"
    return "boa tarde" if 12 <= quando.hour < 18 else "boa noite"


def _comeca_frase(antes):
    """Se o que vem depois de "antes" começa uma frase, sem contar espaços, formatação e emojis"""
    linha = antes.rsplit("\n", 1)[-1]
    while linha and not linha[-1].isalnum() and linha[-1] not in ".!?…,;:)}]-–—":
        linha = linha[:-1]
    return not linha or linha[-1] in ".!?…"


def trocar_saudacao(texto, quando):
    """Troca {saudacao} pela saudação do horário. {SAUDACAO} sai toda em maiúsculas; {Saudacao}, e qualquer uma
    no começo de uma frase, com a primeira letra maiúscula."""
    frase = saudacao(quando)

    def trocar(m):
        if m[1].isupper():
            return frase.upper()
        if m[1][0].isupper() or _comeca_frase(m.string[:m.start()]):
            return frase.capitalize()
        return frase

    return REGEX_SAUDACAO.sub(trocar, texto)


class GroupManager:
    """Gerencia operações com grupos do Telegram"""
    
    @staticmethod
    def extrair_nome_aluno(nome_grupo):
        """
        Extrai o nome do aluno (2ª palavra) do nome do grupo
        
        Args:
            nome_grupo: nome completo do grupo
            
        Returns:
            str: nome do aluno ou string vazia se não encontrado
            
        Exemplo:
            "Grupo Maria Silva [AE] - Administrativo" -> "Maria"
        """
        # Tags entre colchetes contam como UMA palavra ("[AE + AR]" tem espaços dentro)
        palavras = re.findall(r'\[[^\]]*\]|\S+', nome_grupo)
        if len(palavras) >= 2:
            return palavras[1]
        return ""
    
    @staticmethod
    def eh_administrativo(nome_grupo):
        """Grupo administrativo: tem "Administrativo" ou a palavra "Adm" no nome."""
        return bool(re.search(r"administrativo|\badm\b", nome_grupo or "", re.IGNORECASE))

    @staticmethod
    def identificar_tipo_grupo(nome_grupo):
        """
        Identifica se grupo é Administrativo ou Pedagógico
        
        Args:
            nome_grupo: nome do grupo
            
        Returns:
            str: "Administrativo", "Pedagógico" ou "Outro"
        """
        nome_lower = nome_grupo.lower()
        
        if GroupManager.eh_administrativo(nome_grupo):
            return "Administrativo"
        elif "pedagógico" in nome_lower or "pedagogico" in nome_lower:
            return "Pedagógico"
        elif (
        ("estrategia" in nome_lower or "estratégia" in nome_lower)
        and "ari de sá" not in nome_lower
        ):
            return "Estratégia"
        elif ("redação" in nome_lower or "redacao" in nome_lower
              or "português" in nome_lower or "portugues" in nome_lower):
           return "Redação e Português"
        return "Outro"
    
    @staticmethod
    def identificar_modalidade(nome_grupo):
        """
        Identifica se grupo é [AE], [AR] ou [AE + AR]
        
        Args:
            nome_grupo: nome do grupo
            
        Returns:
            str: "AE + AR", "AE", "AR" ou "Outro"
        """
        if REGEX_AE_AR.search(nome_grupo):
            return "AE + AR"
        elif "[AE]" in nome_grupo or "[ae]" in nome_grupo.lower():
            return "AE"
        elif "[AR]" in nome_grupo or "[ar]" in nome_grupo.lower():
            return "AR"
        
        return "Outro"
    
    @staticmethod
    def passa_modalidade(grupo, filtro_modalidade):
        """
        Regra do filtro de modalidade:
        - "AE"      -> grupos [AE] e [AE + AR]
        - "AR"      -> grupos [AR] e [AE + AR]
        - "AE + AR" -> apenas grupos [AE + AR]
        """
        if not filtro_modalidade or filtro_modalidade == "Todos":
            return True
        modalidade = grupo.get('modalidade')
        if filtro_modalidade == "AE + AR":
            return modalidade == "AE + AR"
        return modalidade == filtro_modalidade or modalidade == "AE + AR"
    
    @staticmethod
    def passa_ano(grupo, filtro_ano):
        """Verifica se o ano escolhido está no nome do grupo"""
        if not filtro_ano or filtro_ano == "Todos":
            return True
        return str(filtro_ano) in grupo.get('nome', '')
    
    @staticmethod
    def extrair_anos(grupos):
        """
        Lista os anos que aparecem nos nomes dos grupos
        
        Returns:
            list: anos como string, do mais recente para o mais antigo
        """
        anos = set()
        for g in grupos:
            anos.update(REGEX_ANO.findall(g.get('nome', '')))
        return sorted(anos, reverse=True)
    
    @staticmethod
    def filtrar_grupos(grupos, filtro_tipo=None, filtro_modalidade=None, filtro_nome=None,
                       filtro_ano=None):
        """
        Filtra lista de grupos baseado nos critérios
        
        Args:
            grupos: lista de dicts com informações dos grupos
            filtro_tipo: "Administrativo", "Pedagógico" ou None
            filtro_modalidade: "AE", "AR", "AE + AR" ou None
            filtro_nome: string para buscar no nome ou None
            filtro_ano: ano (ex.: "2026") que deve estar no nome, ou None
            
        Returns:
            list: grupos filtrados
        """
        grupos_filtrados = grupos.copy()
        
        # Filtro por tipo
        if filtro_tipo and filtro_tipo != "Todos":
            grupos_filtrados = [
                g for g in grupos_filtrados 
                if g.get('tipo') == filtro_tipo
            ]
        
        # Filtro por modalidade
        if filtro_modalidade and filtro_modalidade != "Todos":
            grupos_filtrados = [
                g for g in grupos_filtrados 
                if GroupManager.passa_modalidade(g, filtro_modalidade)
            ]
        
        # Filtro por ano (ano contido no nome do grupo)
        if filtro_ano and filtro_ano != "Todos":
            grupos_filtrados = [
                g for g in grupos_filtrados
                if GroupManager.passa_ano(g, filtro_ano)
            ]
        
        # Filtro por nome (busca case-insensitive)
        if filtro_nome:
            filtro_nome_lower = filtro_nome.lower()
            grupos_filtrados = [
                g for g in grupos_filtrados 
                if filtro_nome_lower in g.get('nome', '').lower()
            ]
        
        return grupos_filtrados
    
    @staticmethod
    def remover_duplicados(grupos):
        """
        Remove grupos repetidos (mesmo id ou mesmo nome), mantendo o primeiro.
        Grupos antigos migrados para supergrupo ('deactivated') perdem a vez
        para a versão ativa, que tem o mesmo nome.
        
        Returns:
            tuple: (lista sem duplicados, lista dos removidos)
        """
        def desativado(g):
            return bool(getattr(g.get('entity'), 'deactivated', False)
                        or getattr(g.get('entity'), 'migrated_to', None))
        
        # Ativos primeiro, para que sejam eles os mantidos
        ordenados = sorted(grupos, key=desativado)
        vistos_id, vistos_nome = set(), set()
        mantidos, removidos = [], []
        for g in ordenados:
            chave_nome = ' '.join(g.get('nome', '').lower().split())
            if g['id'] in vistos_id or chave_nome in vistos_nome:
                removidos.append(g)
                continue
            vistos_id.add(g['id'])
            vistos_nome.add(chave_nome)
            mantidos.append(g)
        
        # Preserva a ordem original dos mantidos
        ids = {g['id'] for g in mantidos}
        return [g for g in grupos if g['id'] in ids and g in mantidos], removidos
    
    @staticmethod
    def ainda_participa(dialog):
        """
        Verifica se o usuário ainda faz parte do grupo.
        Grupos que saíram, em que o usuário foi removido/banido ou que ficaram inacessíveis
        continuam aparecendo no histórico do Telegram, mas não devem entrar na lista.

        Args:
            dialog: objeto Dialog do Telethon

        Returns:
            bool: False se saiu, foi removido ou perdeu acesso ao grupo
        """
        entity = dialog.entity

        # ChatForbidden / ChannelForbidden: o Telegram bloqueou o acesso (removido/banido)
        if type(entity).__name__ in ('ChatForbidden', 'ChannelForbidden'):
            return False

        # Chat/Channel com flag de saída ou de remoção
        if getattr(entity, 'left', False) or getattr(entity, 'kicked', False):
            return False

        return True

    @staticmethod
    def foi_desativado(dialog):
        """
        Verifica se o Telegram baniu ou desativou o grupo para todos ("este grupo não pode ser exibido porque
        violou os Termos de Serviço"). Ele continua na conta, mas ninguém mais consegue usá-lo.

        Uma restrição que vale só para alguns aparelhos (como o iPhone) não conta, nem a de conteúdo sensível
        ("sensitive"), que só pede a confirmação da idade: nos dois casos o grupo continua funcionando.
        Ver https://core.telegram.org/constructor/restrictionReason
        """
        entity = dialog.entity
        if getattr(entity, 'deactivated', False):  # grupo básico desativado (ou que virou supergrupo)
            return True
        return bool(getattr(entity, 'restricted', False)) and any(
            'all' in r.platform.split('-') and r.reason != 'sensitive'
            for r in getattr(entity, 'restriction_reason', None) or [])

    @staticmethod
    def processar_grupo(dialog):
        """
        Processa um diálogo do Telegram e extrai informações
        
        Args:
            dialog: objeto Dialog do Telethon
            
        Returns:
            dict: informações processadas do grupo
        """
        nome = dialog.name or "Sem nome"
        
        return {
            'id': dialog.id,
            'nome': nome,
            'tipo': GroupManager.identificar_tipo_grupo(nome),
            'modalidade': GroupManager.identificar_modalidade(nome),
            'nome_aluno': GroupManager.extrair_nome_aluno(nome),
            'is_group': dialog.is_group,
            'is_channel': dialog.is_channel,
            'entity': dialog.entity
        }
    
    @staticmethod
    def personalizar_mensagem_grupo(mensagem_template, nome_aluno, quando):
        """
        Personaliza mensagem substituindo variáveis
        
        Args:
            mensagem_template: template da mensagem
            nome_aluno: nome do aluno extraído do grupo
            quando: data e hora (locais) em que a mensagem chega ao grupo
            
        Returns:
            str: mensagem personalizada
            
        Variáveis suportadas:
            {nome} ou {aluno} -> nome do aluno
            {saudacao} -> bom dia, boa tarde ou boa noite, conforme a hora
        """
        mensagem = trocar_saudacao(mensagem_template, quando)
        
        # Substituir variáveis
        mensagem = mensagem.replace("{nome}", nome_aluno)
        mensagem = mensagem.replace("{aluno}", nome_aluno)
        mensagem = mensagem.replace("{NOME}", nome_aluno.upper())
        mensagem = mensagem.replace("{ALUNO}", nome_aluno.upper())
        
        return mensagem
    
    @staticmethod
    def formatar_resumo_grupos(grupos):
        """
        Cria resumo estatístico dos grupos
        
        Args:
            grupos: lista de grupos
            
        Returns:
            dict: estatísticas
        """
        if not grupos:
            return {
                'total': 0,
                'administrativo': 0,
                'pedagogico': 0,
                'estrategia': 0,
                'redacao': 0,
                'ae': 0,
                'ar': 0,
                'ae_ar': 0,
                'outro': 0
            }
        
        return {
            'total': len(grupos),
            'administrativo': sum(1 for g in grupos if g['tipo'] == 'Administrativo'),
            'estrategia': sum(1 for g in grupos if g['tipo'] == 'Estratégia'),
            'pedagogico': sum(1 for g in grupos if g['tipo'] == 'Pedagógico'),
            'redacao': sum(1 for g in grupos if g['tipo'] == 'Redação e Português'),
            'ae': sum(1 for g in grupos if g['modalidade'] == 'AE'),
            'ar': sum(1 for g in grupos if g['modalidade'] == 'AR'),
            'ae_ar': sum(1 for g in grupos if g['modalidade'] == 'AE + AR'),
            'outro': sum(1 for g in grupos if g['tipo'] == 'Outro')
        }
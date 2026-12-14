# Automação Estudita

App de disparo e agendamento de mensagens em grupos do Telegram, usado na Escola Estudita.

## Instalar

1. Instale o [Python 3.13](https://www.python.org/downloads/).
2. Baixe o .zip da [última versão](https://github.com/joaovictorgn/AutomacaoEstudita/releases/latest) e descompacte.
3. Na pasta do programa, execute `pip install -r requirements.txt`.
4. Abra `AutomacaoEstudita.vbs`.

Login, sessão, modelos (com uma cópia dos anexos) e histórico ficam em `%APPDATA%\AutomacaoEstudita`, fora da pasta do programa. Erros inesperados são gravados em `erros.log`, na mesma pasta.

## Publicar uma versão

1. Mude `VERSAO` em `config.py` (ex.: `3.2`).
2. Escreva as mudanças em `NOVIDADES.md`. Esse texto aparece no aviso do app.
3. Faça o commit e envie a tag com o mesmo número:

```bash
git tag v3.2
git push origin main v3.2
```

O GitHub monta o .zip e publica a versão. Quem usa o app vê o aviso na próxima vez que abrir.

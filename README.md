# Automação Estudita

App de disparo e agendamento de mensagens em grupos do Telegram, usado na Escola Estudita.

## Como usar

- [Tutorial](https://skillful-whale-2fa.notion.site/436c1738173781eb9124ed32ab6d92c8): instalação, login, disparos, agendamentos, histórico e solução de problemas.
- [O que mudou desde a versão 2.0](https://skillful-whale-2fa.notion.site/437c17381737815c8e57d6f91edee789): todos os recursos novos, por assunto.

## Instalar

Baixe o arquivo `Instalar_Automacao_Estudita` da [última versão](https://github.com/joaovictorgn/AutomacaoEstudita/releases/latest) e abra-o. Não é preciso ter o Python nem senha de administrador.

O instalador não tem assinatura digital, então o Windows pode mostrar "O Windows protegeu o computador". Nesse caso, clique em **Mais informações** e em **Executar assim mesmo**.

### Usar pelo Python

1. Instale o [Python 3.13](https://www.python.org/downloads/).
2. Baixe o .zip da [última versão](https://github.com/joaovictorgn/AutomacaoEstudita/releases/latest) e descompacte.
3. Na pasta do programa, execute `pip install -r requirements.txt`.
4. Abra `AutomacaoEstudita.vbs`.

Login, sessão, modelos (com uma cópia dos anexos), histórico e as palavras acrescentadas ao corretor ficam em `%APPDATA%\AutomacaoEstudita`, fora da pasta do programa. Com o Python da Microsoft Store, o Windows desvia essa pasta para `%LOCALAPPDATA%\Packages\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0\LocalCache\Roaming\AutomacaoEstudita`; na primeira abertura, o app instalado copia os dados de lá. Erros inesperados são gravados em `erros.log`, na mesma pasta.

## Mudar a equipe da escola

Edite o [`equipe.json`](equipe.json) na branch `main`: cada pessoa tem uma `tag` (sem chaves) e um `usuario` (sem @). Não é preciso publicar uma versão. A partir da 4.0.2, o app busca esse arquivo a cada abertura e aplica o que mudou, sem mexer no que cada um alterou na tela **Equipe** do próprio computador. Se houver uma tag ou um @ inválido ou repetido, a lista inteira é ignorada até ser corrigida, e o motivo vai para o `erros.log`. O GitHub pode levar alguns minutos para entregar a versão nova do arquivo.

## Testes

Na pasta do programa, execute `python -m unittest`. Os testes usam um Telegram de mentira e uma pasta temporária: não enviam nada nem mexem nos seus dados. O GitHub também os roda a cada pull request, a cada mudança na `main` e antes de publicar uma versão.

## Publicar uma versão

1. Mude `VERSAO` em `config.py` (ex.: `3.4`).
2. Escreva as mudanças em `NOVIDADES.md`. Esse texto aparece no aviso do app.
3. Faça o commit e envie a tag com o mesmo número:

```bash
git tag v3.4
git push origin main v3.4
```

O GitHub roda os testes, monta o instalador e o .zip e publica a versão. Se um teste falhar, nada é publicado. Para montar o instalador no seu computador, veja `instalador/montar.py`. Quem usa o app vê o aviso na próxima vez que abrir. A partir da 3.5, o app instalado se atualiza pelo botão "Atualizar agora": ele baixa o instalador, confere a soma SHA-256 informada pelo GitHub e instala em segundo plano.

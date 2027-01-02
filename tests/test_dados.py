"""O que fica gravado no computador: preferências, equipe, histórico e cópia dos dados"""
import json
import os
import unittest

from tests.apoio import limpar_dados
from utils import atualizacao, backup, equipe, erros, historico, preferencias


class ComDados(unittest.TestCase):
    def setUp(self):
        limpar_dados()
        erros.retirar_avisos()


class Preferencias(ComDados):
    def gravar(self, dados):
        with open(preferencias.ARQUIVO_PREFERENCIAS, "w", encoding="utf-8") as f:
            f.write(dados if isinstance(dados, str) else json.dumps(dados))
        return preferencias.carregar()

    def test_padrao_de_quem_vem_da_404(self):
        prefs = self.gravar({"rascunho_mensagem": "oi", "respostas_dispensadas": {"1": 5}})
        self.assertEqual(prefs["aviso_respostas"], {"ligado": True, "horas": 24})
        self.assertEqual((prefs["respostas_avisadas"], prefs["respostas_dispensadas"]), ({}, {"1": 5}))

    def test_aviso_gravado_volta(self):
        prefs = preferencias.carregar()
        prefs["aviso_respostas"] = {"ligado": False, "horas": 48}
        prefs["respostas_avisadas"] = {"7": 70}
        preferencias.salvar(prefs)
        self.assertEqual(preferencias.carregar(), prefs)

    def test_valores_invalidos(self):
        for horas in (0, 721, "24", True, 1.5, None):
            self.assertEqual(self.gravar({"aviso_respostas": {"horas": horas}})["aviso_respostas"]["horas"], 24, horas)
        self.assertEqual(self.gravar({"respostas_avisadas": {"1": "x", "2": 3}})["respostas_avisadas"], {"2": 3})

    def test_arquivo_danificado_e_guardado(self):
        self.assertEqual(self.gravar("{estragado"), preferencias.PADRAO)
        self.assertTrue(os.path.exists(preferencias.ARQUIVO_PREFERENCIAS + ".corrompido"))
        self.assertEqual(len(erros.retirar_avisos()), 1)


class Equipe(ComDados):
    ANA, BIA = {"tag": "ana", "usuario": "ana_teste"}, {"tag": "bia", "usuario": "bia_teste"}

    def test_trocar_tags(self):
        self.assertEqual(equipe.trocar_tags("Fale com {ANA}, {nome}", [self.ANA]), "Fale com @ana_teste, {nome}")
        self.assertEqual(equipe.tags_desconhecidas("{anna} {nome} {saudação}"), ["{anna}"])

    def test_lista_do_github(self):
        local = {"tag": "caio", "usuario": "caio_teste"}
        nova_ana = {"tag": "ana", "usuario": "ana_nova"}
        self.assertEqual(equipe.combinar([self.ANA, self.BIA, local], [self.ANA, self.BIA], [nova_ana]), [local, nova_ana])

    def test_problemas(self):
        self.assertIsNone(equipe.problema([self.ANA, self.BIA]))
        for ruim in ({"tag": "nome", "usuario": "caio_teste"}, {"tag": "a b", "usuario": "caio_teste"},
                     {"tag": "caio", "usuario": "x"}, {"tag": "Ána", "usuario": "caio_teste"}):
            self.assertIsNotNone(equipe.problema([self.ANA, ruim]), ruim)

    def test_equipe_json_do_repositorio(self):
        """O arquivo que os computadores da escola buscam precisa estar sempre válido"""
        with open("equipe.json", encoding="utf-8-sig") as f:
            dados = json.load(f)
        self.assertEqual(len(equipe.juntar([], dados)[0]), len(dados))


class HistoricoECopia(ComDados):
    GRUPO = {"grupo_id": 1, "nome": "Aluno Ana Adm", "aluno": "Ana", "enviados": 1, "total": 1, "erro": "",
             "envios": [{"data": "2026-12-01T10:00:00", "agendado": False, "ids": [5], "edicao": 5}], "apagado": False}

    def test_registrar_e_ler(self):
        id_ = historico.registrar("Oi {nome}", [], [], [self.GRUPO], False)
        d, = historico.carregar()
        self.assertEqual((d["id"], d["grupos"]), (id_, [self.GRUPO]))
        self.assertIsNotNone(historico.validar(d))
        self.assertIsNone(historico.validar({**d, "grupos": [{"grupo_id": "1"}]}))

    def test_exportar_e_importar(self):
        anexo = os.path.join(preferencias.PASTA_DATA, "lista.pdf")
        with open(anexo, "wb") as f:
            f.write(b"pdf")
        modelos = [{"nome": "Aviso", "texto": "Oi", "anexos": preferencias.copiar_anexos_modelo([anexo])}]
        historico.registrar("Oi", [], [], [self.GRUPO], False)
        zip_ = os.path.join(preferencias.PASTA_DATA, "..", "copia.zip")
        self.assertEqual(backup.exportar(zip_, modelos), (1, 1))
        limpar_dados()
        novos, _ = backup.importar(zip_, [])
        self.assertEqual((novos[0]["nome"], os.path.basename(novos[0]["anexos"][0])), ("Aviso", "lista.pdf"))
        self.assertEqual(len(historico.carregar()), 1)
        self.assertEqual(len(backup.importar(zip_, novos)[0]), 1, "importar duas vezes não repete")

    def test_arquivo_de_fora_e_recusado(self):
        caminho = os.path.join(preferencias.PASTA_DATA, "x.zip")
        with open(caminho, "wb") as f:
            f.write(b"nada")
        with self.assertRaises(backup.ArquivoInvalido):
            backup.importar(caminho, [])


class Versao(unittest.TestCase):
    def test_comparar(self):
        n = atualizacao.numero_versao
        self.assertTrue(n("v3.9") < n("4.0") < n("4.0.4") < n("4.1") < n("4.10"))
        self.assertEqual(n("4.1.0"), n("4.1"))
        self.assertIsNone(n("teste"))

    def test_novidades_cabem_no_aviso(self):
        with open("NOVIDADES.md", encoding="utf-8") as f:
            self.assertLessEqual(len(f.read().strip()), 1500, "o app corta as novidades acima disso")


if __name__ == "__main__":
    unittest.main()

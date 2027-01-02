import asyncio
import unittest
from datetime import datetime
from types import SimpleNamespace

from telethon.tl.types import ChannelForbidden, RestrictionReason

from tests.apoio import canal, cliente, grupo_basico
from ui.main_window import CarregarGruposThread
from utils.group_manager import GroupManager, trocar_saudacao


def banido(plataforma="all", motivo="terms"):
    return {"restricted": True, "restriction_reason": [RestrictionReason(
        plataforma, motivo, "This group can't be displayed because it violated Telegram's Terms of Service.")]}


class GruposDaLista(unittest.TestCase):
    def nomes(self, *entidades):
        manager = SimpleNamespace(client=cliente(*((e, []) for e in entidades)))
        return [g["nome"] for g in asyncio.run(CarregarGruposThread(manager, None)._carregar())]

    def test_banido_sai_da_lista(self):
        self.assertEqual(self.nomes(canal(1, "Aluno Ana Adm"), canal(2, "Aluno Davi Adm", **banido()),
                                    canal(3, "Aluno Eva Adm", **banido("ios-all", "porno")),
                                    grupo_basico(4, "Aluno Gil Adm", deactivated=True)), ["Aluno Ana Adm"])

    def test_restricao_que_nao_impede_o_uso_continua(self):
        nomes = ["Aluno Ana Adm", "Aluno Davi Adm", "Aluno Eva Adm"]
        self.assertEqual(self.nomes(canal(1, nomes[0], **banido("ios")), canal(2, nomes[1], **banido(motivo="sensitive")),
                                    grupo_basico(3, nomes[2])), nomes)

    def test_saiu_ou_foi_removido(self):
        proibido = ChannelForbidden(id=1, access_hash=1, title="Aluno Ana Adm", megagroup=True)
        self.assertEqual(self.nomes(proibido, canal(2, "Aluno Davi Adm", left=True)), [])

    def test_so_grupos_da_escola(self):
        self.assertEqual(self.nomes(canal(1, "Futebol"), canal(2, "Aluno Ana Pedagógico")), ["Aluno Ana Pedagógico"])

    def test_virou_supergrupo(self):
        self.assertEqual(len(self.nomes(grupo_basico(1, "Aluno Ana Adm", deactivated=True), canal(2, "Aluno Ana Adm"))), 1)


class Nomes(unittest.TestCase):
    def test_administrativo(self):
        for nome in ("Ana Adm 2026", "ANA ADM.", "Ana - Administrativo"):
            self.assertTrue(GroupManager.eh_administrativo(nome), nome)
        for nome in ("Admir Lima", "Admissão", "Admin"):
            self.assertFalse(GroupManager.eh_administrativo(nome), nome)

    def test_aluno_e_modalidade(self):
        self.assertEqual(GroupManager.extrair_nome_aluno("[AE + AR] Maria Silva"), "Maria")
        self.assertEqual(GroupManager.identificar_modalidade("Ana [ae + ar]"), "AE + AR")
        self.assertEqual(GroupManager.identificar_modalidade("Ana [AR]"), "AR")

    def test_personalizar(self):
        manha, noite = datetime(2026, 12, 1, 11, 59), datetime(2026, 12, 1, 3)
        self.assertEqual(GroupManager.personalizar_mensagem_grupo("{saudacao}, {nome}! {ALUNO}", "Ana", manha),
                         "Bom dia, Ana! ANA")
        self.assertEqual(trocar_saudacao("Olá, {saudação}", noite), "Olá, boa noite")
        self.assertEqual(trocar_saudacao("{SAUDACAO}", datetime(2026, 12, 1, 12)), "BOA TARDE")


if __name__ == "__main__":
    unittest.main()

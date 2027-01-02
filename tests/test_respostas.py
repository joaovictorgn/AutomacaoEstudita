import asyncio
import unittest
from datetime import datetime, timedelta, timezone

from telethon import errors

from telegram import respostas
from tests.apoio import EQUIPE, MAE, ROBO, SECRETARIA, canal, cliente, grupos_de, mensagem
from utils import equipe

NADA = respostas.Disparos([])


def disparo(grupos, texto="Aviso geral", ids=(900,)):
    return {"mensagem": texto, "grupos": [
        {"grupo_id": g["id"], "aluno": "Maria", "envios": [{"data": "2026-12-01T10:00:00", "ids": list(ids)}]}
        for g in grupos]}


class Procurar(unittest.TestCase):
    def setUp(self):
        self.lidos = {}

    def procurar(self, c, disparos=NADA, ignorados=None, dias=30):
        return asyncio.run(respostas.procurar(c, grupos_de(c), dias, lambda p: equipe.eh_da_equipe(p, EQUIPE),
                                              disparos, ignorados or {}, self.lidos, pausa=0))

    def um(self, *mensagens, **opcoes):
        c = cliente((canal(1, "Aluno Maria Adm"), list(mensagens)))
        achados = self.procurar(c, **opcoes)
        return next(iter(achados.values()), None)

    def test_familia_sem_resposta(self):
        a = self.um(mensagem(12, MAE, "alguém?", 2), mensagem(11, MAE, "tem aula?", 5), mensagem(10, None, "ok", 9))
        self.assertEqual((a["primeiro_id"], a["ultimo_id"], a["quem"]), (11, 12, ["Ana Lima"]))
        self.assertEqual(a["texto"], "tem aula? / alguém?")
        self.assertTrue(a["supergrupo"])

    def test_resposta_da_escola_encerra_a_espera(self):
        self.assertIsNone(self.um(mensagem(12, None), mensagem(11, MAE)))
        self.assertIsNone(self.um(mensagem(12, SECRETARIA), mensagem(11, MAE)))

    def test_bot_e_aviso_do_grupo_nao_sao_resposta(self):
        self.assertEqual(self.um(mensagem(13, ROBO), mensagem(12, MAE, acao="entrou"), mensagem(11, MAE))
                         ["ultimo_id"], 11)

    def test_disparo_geral_nao_e_resposta(self):
        outros = [{"id": -1000000000001}, {"id": 2}]
        ms = mensagem(900, None, "Aviso geral"), mensagem(11, MAE)
        self.assertEqual(self.um(*ms, disparos=respostas.Disparos([disparo(outros)]))["ultimo_id"], 11)
        self.lidos = {}
        self.assertIsNone(self.um(*ms, disparos=respostas.Disparos([disparo(outros[:1])])), "um grupo só é resposta")

    def test_agendada_de_disparo_e_reconhecida_pelo_texto(self):
        d = respostas.Disparos([disparo([{"id": -1000000000001}, {"id": 2}], "Olá, **{nome}**!", ids=(3,))])
        self.assertEqual(self.um(mensagem(900, None, "Olá, Maria!"), mensagem(11, MAE), disparos=d)["ultimo_id"], 11)

    def test_dispensado_so_volta_com_mensagem_nova(self):
        gid = -1000000000001
        self.assertIsNone(self.um(mensagem(11, MAE), ignorados={gid: 11}))
        self.assertEqual(self.um(mensagem(12, MAE), mensagem(11, MAE), ignorados={gid: 11})["primeiro_id"], 12)

    def test_fora_do_periodo(self):
        self.assertIsNone(self.um(mensagem(11, MAE, horas=31 * 24)))

    def test_so_le_de_novo_quem_tem_mensagem_nova(self):
        a, b = canal(1, "Aluno Maria Adm"), canal(2, "Aluno Davi Adm")
        conversas = [(a, [mensagem(11, MAE)]), (b, [mensagem(21, MAE)])]
        c = cliente(*conversas)
        self.assertEqual(len(self.procurar(c)), 2)
        self.assertEqual(len(self.procurar(c)), 2)
        self.assertEqual(c.lidas, ["Aluno Maria Adm", "Aluno Davi Adm"])
        conversas[1][1].insert(0, mensagem(22, None, "respondido"))
        self.assertEqual(len(self.procurar(c)), 1)
        self.assertEqual(len(c.lidas), 2)
        conversas[0][1].insert(0, mensagem(12, MAE))
        self.assertEqual(next(iter(self.procurar(c).values()))["ultimo_id"], 12)
        self.assertEqual(c.lidas[2:], ["Aluno Maria Adm"])

    def test_erro_num_grupo_nao_para_os_outros(self):
        c = cliente((canal(1, "Aluno Maria Adm"), [mensagem(11, MAE)]), (canal(2, "Aluno Davi Adm"), [mensagem(21, MAE)]))
        c.erros["Aluno Maria Adm"] = errors.ChannelPrivateError(None)
        self.assertEqual([a["ultimo_id"] for a in self.procurar(c).values()], [21])
        c.erros["Aluno Maria Adm"] = errors.AuthKeyUnregisteredError(None)
        with self.assertRaises(errors.AuthKeyUnregisteredError):
            self.procurar(c)


class Prazo(unittest.TestCase):
    AGORA = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)

    def achado(self, horas, primeiro=10):
        return {"desde": self.AGORA - timedelta(hours=horas), "primeiro_id": primeiro, "ultimo_id": primeiro + 5}

    def test_atrasados_em_ordem(self):
        achados = {1: self.achado(24), 2: self.achado(23.9), 3: self.achado(50)}
        self.assertEqual(respostas.atrasados(achados, 24, self.AGORA), [3, 1])
        self.assertEqual(respostas.atrasados(achados, 72, self.AGORA), [])

    def test_um_aviso_por_espera(self):
        self.assertEqual(respostas.sem_aviso([1], {1: self.achado(30)}, {}), [1])
        self.assertEqual(respostas.sem_aviso([1], {1: self.achado(30)}, {"1": 15}), [])
        self.assertEqual(respostas.sem_aviso([1], {1: self.achado(30, primeiro=16)}, {"1": 15}), [1], "outra espera")

    def test_texto_do_prazo(self):
        self.assertEqual([respostas.texto_prazo(h) for h in (1, 24, 36, 48)],
                         ["1 hora", "24 horas", "36 horas", "2 dias"])


if __name__ == "__main__":
    unittest.main()

"""A tela principal com um Telegram de mentira: contador e aviso de quem espera resposta"""
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

from PyQt6.QtWidgets import QApplication

from tests.apoio import (EQUIPE, MAE, LoopEmThread, canal, cliente, esperar, grupos_de, limpar_dados, mensagem)
from ui import dialogos, main_window
from ui.main_window import DisparoGruposThread, MainWindow
from ui.styles import STYLE_MAIN
from ui.vigia import VigiaRespostas
from utils import equipe, preferencias

app = QApplication.instance() or QApplication([])
app.setStyleSheet(STYLE_MAIN)
DIA = datetime(2026, 12, 10, 12)
ANA, DAVI = canal(1, "Aluno Ana Adm"), canal(2, "Aluno Davi Adm")
ID_ANA, ID_DAVI = -1000000000001, -1000000000002


class Tela(unittest.TestCase):
    def setUp(self):
        limpar_dados()
        equipe.salvar(EQUIPE)
        self.conversa_ana = [mensagem(12, MAE, "alguém?", horas=30)]
        self.conversa_davi = [mensagem(22, MAE, "oi", horas=2)]
        self.cliente = cliente((ANA, self.conversa_ana), (DAVI, self.conversa_davi))
        self.telegram = LoopEmThread()
        self.addCleanup(self.telegram.fechar)
        for alvo, nome, valor in (
                (MainWindow, "iniciar_monitor", lambda s: None), (MainWindow, "carregar_grupos_se_faltam", lambda s: None),
                (MainWindow, "_confirmar_fechar", lambda s: True), (VigiaRespostas, "agendar", lambda s, ms: None),
                (main_window, "datetime", mock.Mock(wraps=datetime, now=lambda *a: DIA))):
            remendo = mock.patch.object(alvo, nome, valor)
            remendo.start()
            self.addCleanup(remendo.stop)
        self.abrir()

    def abrir(self):
        self.janela = MainWindow(SimpleNamespace(client=self.cliente, monitor=None), self.telegram.loop)
        self.avisos = []
        self.janela._avisar_no_windows = lambda titulo, texto, clique: self.avisos.append((titulo, texto))
        self.janela.todos_grupos = grupos_de(self.cliente)
        self.addCleanup(self.janela.fechar_sem_confirmar)

    def conferir(self):
        terminou = []
        self.janela.vigia.conferido.connect(terminou.append)
        self.janela.vigia._conferir()
        esperar(lambda: terminou)
        self.janela.vigia.conferido.disconnect(terminou.append)

    def contador(self):
        c = self.janela.barra._contador
        return c.text() if not c.isHidden() else None

    def test_contador_e_aviso(self):
        self.assertIsNone(self.contador())
        self.conferir()
        self.assertEqual(self.contador(), "2")
        self.assertIn("2 grupos esperando resposta, 1 há mais de 24 horas", self.janela.botao_respostas.toolTip())
        self.assertEqual(self.avisos, [("1 grupo espera resposta há mais de 24 horas", "Aluno Ana Adm")])
        self.conferir()
        self.assertEqual(len(self.avisos), 1, "avisa uma vez só por espera")

        self.conversa_ana.insert(0, mensagem(13, None, "respondido", horas=0))
        self.conversa_davi.insert(0, mensagem(23, None, "respondido", horas=0))
        self.conferir()
        self.assertIsNone(self.contador())

    def test_nao_repete_ao_reabrir_o_app(self):
        self.conferir()
        self.janela.fechar_sem_confirmar()
        self.abrir()
        self.conferir()
        self.assertEqual((self.contador(), self.avisos), ("2", []))

    def test_prazo_configurado(self):
        self.janela.prefs["aviso_respostas"]["horas"] = 1
        self.conferir()
        self.assertEqual(self.avisos, [("2 grupos esperam resposta há mais de 1 hora", "Aluno Ana Adm\nAluno Davi Adm")])

    def test_aviso_desligado_mantem_o_contador(self):
        self.janela.prefs["aviso_respostas"]["ligado"] = False
        self.conferir()
        self.assertEqual((self.contador(), self.avisos), ("2", []))
        self.assertNotIn("há mais de", self.janela.botao_respostas.toolTip())

    def test_de_madrugada_espera_o_dia(self):
        self.janela._esperando = {ID_ANA: {"desde": self.conversa_ana[0].date, "primeiro_id": 12, "ultimo_id": 12}}
        self.janela._avisar_atrasados(datetime(2026, 12, 10, 3))
        self.assertEqual(self.avisos, [])
        self.janela._avisar_atrasados(datetime(2026, 12, 10, 7))
        self.assertEqual(len(self.avisos), 1)

    def test_disparo_interrompe_a_conferencia(self):
        """As mensagens de um disparo em andamento ainda não estão no histórico e pareceriam respostas"""
        recebidos = []
        self.janela.vigia.conferido.connect(recebidos.append)
        self.cliente.demora = 0.3
        self.janela.vigia._conferir()
        thread = self.janela.vigia._thread
        esperar(lambda: self.cliente.lidas)
        self.janela.vigia.interromper()
        esperar(lambda: thread.isFinished())
        app.processEvents()
        self.assertEqual((recebidos, self.janela.vigia._lidos, len(self.cliente.lidas)), ([], {}, 1))
        self.cliente.demora = 0
        self.conferir()
        self.assertEqual(self.contador(), "2")

    def test_disparo_geral_nao_zera_o_contador(self):
        self.conferir()
        thread = self.janela.thread_disparo = DisparoGruposThread(
            self.janela.telegram_client, self.janela.todos_grupos, "Aviso para {nome}", self.telegram.loop)
        with mock.patch.object(main_window, "INTERVALO_MIN", 0), mock.patch.object(main_window, "INTERVALO_MAX", 0), \
                mock.patch.object(dialogos.ResultadoDialog, "exec", lambda s: 0):
            self.janela._iniciar_thread_disparo()
            self.assertIsNone(self.janela._dados_do_vigia(), "não confere durante o disparo")
            esperar(lambda: thread.isFinished() and self.janela.botao_iniciar.isEnabled())
        self.assertEqual([t for _, t in self.cliente.enviadas], ["Aviso para Ana", "Aviso para Davi"])
        self.conferir()
        self.assertEqual(self.contador(), "2")

    def test_erro_mantem_o_contador(self):
        self.conferir()
        with mock.patch.object(self.cliente, "get_dialogs", side_effect=OSError("queda")):
            self.janela.vigia._conferir()
            esperar(lambda: self.janela.vigia._thread is None)
        self.assertEqual(self.contador(), "2")

    def abrir_painel(self, acao):
        """Abre o painel pelo botão, espera a lista e executa acao(painel) antes de fechar"""
        def exec_(painel):
            painel.show()
            esperar(lambda: painel._thread is None)
            acao(painel)
            painel.reject()

        with mock.patch.object(dialogos.RespostasDialog, "exec", exec_):
            self.janela.botao_respostas.click()

    def test_painel_muda_o_prazo_e_nao_avisa_o_que_ja_foi_visto(self):
        def acao(painel):
            self.assertEqual(painel.linhas, [ID_ANA, ID_DAVI])
            self.assertIsNone(self.janela._dados_do_vigia())
            painel.campo_horas.setValue(48)
            self.assertEqual(painel.campo_horas.text(), "48 horas")
            painel.campo_horas.setValue(1)
            self.assertEqual(painel.campo_horas.text(), "1 hora")

        self.abrir_painel(acao)
        self.assertEqual(preferencias.carregar()["aviso_respostas"], {"ligado": True, "horas": 1})
        self.conferir()
        self.assertEqual((self.contador(), self.avisos), ("2", []))

    def test_dispensar_no_painel_diminui_o_contador(self):
        self.conferir()
        self.abrir_painel(lambda p: (p.tabela.selectRow(0), p.botao_dispensar.click()))
        self.conferir()
        self.assertEqual(self.contador(), "1")

    def test_barra_cabe_em_1366_com_o_contador(self):
        barra = self.janela.barra
        barra.mostrar_usuario("João Exemplo • 📱 +55 (11) 99999-9999")
        barra.mostrar_atualizacao("4.10.10")
        barra.mostrar_conexao("Conectado", "#fff", "#000", "")
        barra.mostrar_esperando(120, 3, "24 horas")
        barra.mudar(lateral=False)
        self.assertLessEqual(barra.minimumSizeHint().width(), 1366 - 22)
        for recolhida in (False, True):
            barra.mudar(lateral=True, recolhida=recolhida)
            app.processEvents()
            self.assertTrue(barra.botao_respostas.rect().contains(barra._contador.geometry()), recolhida)


if __name__ == "__main__":
    unittest.main()

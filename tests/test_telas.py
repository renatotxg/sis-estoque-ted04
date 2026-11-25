"""Caminhos percorridos no balcão, com formulários enviando valores como texto."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sistema.acesso import Acesso, Usuario
from sistema.estoque import Estoque
from sistema.telas import MENU, acao, pagina


class TestTelas(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        banco = Path(pasta.name) / "loja.db"
        self.estoque = Estoque(banco)
        self.acesso = Acesso(banco)
        self.admin = Usuario("ana", "Ana", "admin")
        self.vendas = Usuario("bia", "Bia", "vendas")
        self.caixa = Usuario("ivo", "Ivo", "caixa")
        self.enviar("catalogo", {"nome": "Vestido", "categoria": "roupa", "sku": "V-M",
                                 "preco": "79,90", "quantidade": "5", "minimo": "2",
                                 "cor": "Azul", "tamanho": "M"})

    def enviar(self, nome, campos, usuario=None):
        return acao(nome, campos, usuario or self.admin, self.estoque, self.acesso)

    def exibir(self, tela, campos=None, usuario=None):
        return pagina(tela, campos or {}, usuario or self.admin, self.estoque, self.acesso)

    def test_telas_do_painel_tem_destino(self):
        painel = self.exibir("inicio")
        for tela, (rotulo, _) in MENU.items():
            with self.subTest(tela=tela):
                self.assertIn(rotulo, painel)
                self.assertIn("<h2>", self.exibir(tela))

    def test_leitor_repetido_e_conciliacao_no_caixa(self):
        campos = {"itens": "V-M\nV-M;2", "cpf": "52998224725",
                  "nome": "Cliente de teste", "telefone": "9999"}
        self.enviar("abrir_sacola", campos, self.vendas)
        self.assertEqual(self.estoque.consultar()[0]["transitorio"], 3)
        self.assertIn("ret_V-M", self.exibir("sacolas", {"id": "1"}, self.caixa))
        self.assertNotIn("/acao/conciliar", self.exibir("sacolas", {"id": "1"}, self.vendas))
        self.enviar("conciliar", {"id": "1", "ret_V-M": "1"}, self.caixa)
        self.assertEqual(self.estoque.consultar()[0]["disponivel"], 3)
        self.assertEqual(self.estoque.itens_venda(1)[0]["quantidade"], 2)

    def test_reposicao_e_preco_com_virgula(self):
        self.enviar("entrada", {"sku": "v-m", "quantidade": "2"})
        self.assertIn("V-M", self.exibir("entrada", {"sku": "v-m"}))
        self.assertIn("79,90", self.exibir("consulta", {"termo": "Vestido"}))
        self.assertEqual(self.estoque.consultar()[0]["disponivel"], 7)

    def test_permissao_se_aplica_a_url_e_ao_envio_direto(self):
        with self.assertRaises(PermissionError):
            self.exibir("auditoria", usuario=self.vendas)
        with self.assertRaises(PermissionError):
            self.enviar("conciliar", {"id": "1"}, self.vendas)
        self.assertNotIn("Registrar venda", self.exibir("inicio", usuario=self.vendas))

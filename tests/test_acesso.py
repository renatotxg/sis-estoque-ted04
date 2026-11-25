"""RNF-06: credenciais individuais, persistência e restrições por função."""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from sistema.acesso import Acesso, Usuario


class TestAcesso(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.banco = Path(pasta.name) / "loja.sqlite3"
        self.acesso = Acesso(self.banco)
        self.acesso.inicializar_admin("Ana", "Ana Silva", "loja-teste")
        self.ana = self.acesso.autenticar(" ana ", "loja-teste")

    def test_primeiro_acesso_e_reinicio_preservam_a_conta(self):
        reaberto = Acesso(self.banco)
        self.assertFalse(reaberto.inicializar_admin("outra", "Outra", "diferente"))
        self.assertEqual(reaberto.autenticar("ANA", "loja-teste"), self.ana)
        self.assertEqual(reaberto.listar_usuarios(self.ana), [self.ana])

    def test_login_invalido_ou_senha_incorreta(self):
        for login, senha in [("ausente", "loja-teste"), ("ana", "errada")]:
            with self.subTest(login=login), self.assertRaisesRegex(ValueError, "Login ou senha"):
                self.acesso.autenticar(login, senha)

    def test_login_duplicado_e_campos_invalidos(self):
        for login, nome, perfil, senha in [
            (" ANA ", "Outra", "admin", "teste-senha"),
            ("", "João", "vendas", "teste-senha"),
            ("joao", " ", "vendas", "teste-senha"),
            ("joao", "João", "diretor", "teste-senha"),
            ("joao", "João", "caixa", "curta"),
        ]:
            with self.subTest(login=login, nome=nome, perfil=perfil), self.assertRaises(ValueError):
                self.acesso.cadastrar_usuario(self.ana, login, nome, perfil, senha)
        self.assertEqual(self.acesso.listar_usuarios(self.ana), [self.ana])

    def test_administracao_restrita(self):
        joao = self.acesso.cadastrar_usuario(self.ana, "joao", "João", "caixa", "teste-senha")
        self.assertEqual(self.acesso.autenticar("joao", "teste-senha"), joao)
        with self.assertRaises(PermissionError):
            self.acesso.cadastrar_usuario(joao, "outro", "Outro", "admin", "teste-senha")
        with self.assertRaises(PermissionError):
            self.acesso.listar_usuarios(joao)

    def test_senhas_iguais_tem_derivados_distintos(self):
        self.acesso.cadastrar_usuario(self.ana, "bia", "Bia", "vendas", "loja-teste")
        with closing(sqlite3.connect(self.banco)) as conn:
            primeira, segunda = conn.execute("SELECT sal, derivado FROM usuarios ORDER BY login")
        self.assertNotEqual(primeira[0], segunda[0])
        self.assertNotEqual(primeira[1], segunda[1])
        self.assertNotIn(b"loja-teste", self.banco.read_bytes())

    def test_separacao_das_responsabilidades(self):
        for perfil, permitida, negada in [
            ("admin", "usuarios", "acao_desconhecida"),
            ("compras", "reposicao", "entrada"),
            ("estoque", "entrada", "venda"),
            ("vendas", "abrir_sacola", "conciliar"),
            ("caixa", "conciliar", "catalogo"),
        ]:
            pessoa = Usuario("teste", "Teste", perfil)
            with self.subTest(perfil=perfil):
                pessoa.exigir(permitida)
                self.assertTrue(pessoa.pode("consulta"))
                with self.assertRaises(PermissionError):
                    pessoa.exigir(negada)

"""Envia requisições HTTP em memória ao mesmo manipulador usado no servidor."""

from http.client import HTTPResponse
from io import BytesIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode

from app import Atendimento, Servidor


class CanalEmMemoria:
    def __init__(self, entrada):
        self.entrada = entrada
        self.saida = bytearray()

    def makefile(self, mode, buffering=-1):
        return BytesIO(self.entrada)

    def sendall(self, dados):
        self.saida.extend(dados)


class TestServidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pasta = TemporaryDirectory()
        cls.addClassCleanup(pasta.cleanup)
        cls.servidor = Servidor(("127.0.0.1", 0), Path(pasta.name) / "teste.db")
        cls.addClassCleanup(cls.servidor.server_close)
        acesso = cls.servidor.acesso
        acesso.inicializar_admin("ana", "Ana & Cia", "minha-senha")
        admin = acesso.autenticar("ana", "minha-senha")
        acesso.cadastrar_usuario(admin, "vendas", "Vendas", "vendas", "minha-senha")
        cls.servidor.estoque.cadastrar("CAL", "=Saia <azul>", "roupa", "10", 1, 1,
                                      {"cor": "azul", "tamanho": "M"}, "ana")

    def setUp(self):
        self.cookie = ""

    def requisicao(self, caminho="/", dados=None):
        metodo = "GET" if dados is None else "POST"
        cabecalhos = {"Cookie": self.cookie}
        corpo = ""
        if dados is not None:
            corpo = urlencode(dados)
            cabecalhos["Content-Type"] = "application/x-www-form-urlencoded"
            cabecalhos["Content-Length"] = str(len(corpo))
        linhas = [f"{metodo} {caminho} HTTP/1.0", *(f"{k}: {v}" for k, v in cabecalhos.items()), "", corpo]
        canal = CanalEmMemoria("\r\n".join(linhas).encode("ascii"))
        Atendimento(canal, ("127.0.0.1", 1234), self.servidor)
        with HTTPResponse(CanalEmMemoria(canal.saida)) as resposta:
            resposta.begin()
            self.cookie = resposta.getheader("Set-Cookie").split(";", 1)[0]
            return resposta.status, resposta.getheader("Location"), resposta.read().decode("utf-8-sig")

    def entrar(self, login):
        _, _, html = self.requisicao()
        token = re.search(r'name="_csrf" value="([^"]+)"', html).group(1)
        anterior = self.cookie
        status, local, _ = self.requisicao("/acao/login", {
            "_csrf": token, "login": login, "senha": "minha-senha",
        })
        self.assertEqual(status, 303)
        self.assertNotEqual(self.cookie, anterior)
        status, _, html = self.requisicao(local)
        self.assertEqual(status, 200)
        return re.search(r'name="_csrf" value="([^"]+)"', html).group(1)

    def test_login_protegido_e_rotas_restritas(self):
        status, _, _ = self.requisicao("/acao/login", {"login": "ana", "senha": "minha-senha"})
        self.assertEqual(status, 403)
        self.assertEqual(self.requisicao("/reposicao.csv")[0], 403)
        token = self.entrar("vendas")
        self.assertEqual(self.requisicao("/?tela=usuarios")[0], 403)
        self.assertEqual(self.requisicao("/reposicao.csv")[0], 403)
        self.assertEqual(self.requisicao("/acao/usuarios", {"_csrf": token})[0], 403)
        self.assertEqual(self.requisicao("/acao/sair", {"_csrf": token})[0], 303)
        self.assertIn("Entrar no SIS Estoque", self.requisicao()[2])

    def test_consulta_escapada_e_exportacao_da_lista(self):
        self.entrar("ana")
        self.assertIn("Saia &lt;azul&gt;", self.requisicao("/?tela=consulta&termo=CAL")[2])
        status, _, csv = self.requisicao("/reposicao.csv")
        self.assertEqual(status, 200)
        self.assertIn("CAL;'=Saia <azul>;1;1", csv)

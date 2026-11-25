"""Servidor local de demonstração. Inicie com python app.py."""

import argparse
import csv
from dataclasses import dataclass, field
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import secrets
import sqlite3
from threading import Lock
from time import monotonic
from urllib.parse import parse_qsl, urlencode, urlsplit

from sistema import telas, webui
from sistema.acesso import Acesso, Usuario
from sistema.config import caminho_banco
from sistema.estoque import Estoque


@dataclass
class Sessao:
    usuario: Usuario | None = None
    csrf: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    ultimo_acesso: float = field(default_factory=monotonic)
    mensagem: str = ""


class Servidor(ThreadingHTTPServer):
    def __init__(self, endereco, banco):
        self.estoque = Estoque(banco)
        self.acesso = Acesso(banco)
        self.sessoes = {}
        self.trava = Lock()
        super().__init__(endereco, Atendimento)

    def sessao(self, chave):
        with self.trava:
            agora = monotonic()
            expiradas = [k for k, s in self.sessoes.items() if agora - s.ultimo_acesso > 3600]
            for k in expiradas:
                del self.sessoes[k]
            if chave not in self.sessoes:
                chave = secrets.token_urlsafe(32)
                self.sessoes[chave] = Sessao()
            self.sessoes[chave].ultimo_acesso = agora
            return chave, self.sessoes[chave]

    def trocar_sessao(self, chave, usuario=None):
        with self.trava:
            self.sessoes.pop(chave, None)
            nova = secrets.token_urlsafe(32)
            self.sessoes[nova] = Sessao(usuario=usuario)
            return nova, self.sessoes[nova]


def csv_reposicao(linhas):
    def celula(valor):
        s = str(valor)
        if s.lstrip().startswith(("=", "+", "-", "@")) or s.startswith(("\t", "\r", "\n")):
            return "'" + s
        return s

    arquivo = StringIO(newline="")
    saida = csv.writer(arquivo, delimiter=";")
    saida.writerow(["SKU", "Produto", "Disponível", "Estoque mínimo"])
    for linha in linhas:
        saida.writerow(celula(linha[k]) for k in ("sku", "nome", "disponivel", "minimo"))
    return arquivo.getvalue().encode("utf-8-sig")


def ler_campos(texto):
    return dict(parse_qsl(texto, keep_blank_values=True, max_num_fields=1000, errors="strict"))


class Atendimento(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        # A consulta de garantias pode conter o CPF na URL.
        self.log_message("%s %s", self.command, code)

    def carregar_sessao(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            cookies.clear()
        recebido = cookies.get("rm_sessao")
        self.chave, self.sessao = self.server.sessao(recebido.value if recebido else None)

    def responder(self, status, dados=b"", tipo="text/html; charset=utf-8", **extras):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Set-Cookie", f"rm_sessao={self.chave}; Path=/; HttpOnly; SameSite=Strict")
        for nome, valor in extras.items():
            self.send_header(nome, valor)
        self.end_headers()
        if dados:
            self.wfile.write(dados)

    def html(self, conteudo, status=200):
        html = webui.documento(conteudo, self.sessao.usuario, self.sessao.csrf)
        self.responder(status, html.encode("utf-8"))

    def login(self, aviso=""):
        campos = webui.campo("login", "Login individual", obrigatorio=True)
        campos += webui.campo("senha", "Senha", tipo="password", obrigatorio=True)
        conteudo = webui.titulo("Entrar no SIS Estoque")
        if aviso:
            conteudo += webui.alerta(aviso, "erro")
        self.html(conteudo + webui.formulario("login", campos, "Entrar"))

    def erro(self, status, mensagem):
        self.html(webui.alerta(mensagem, "erro") + webui.link("Voltar ao início", "inicio"), status)

    def do_GET(self):
        self.carregar_sessao()
        url = urlsplit(self.path)
        try:
            if url.path == "/reposicao.csv":
                if not self.sessao.usuario:
                    raise PermissionError("Entre para exportar a lista de reposição.")
                self.sessao.usuario.exigir("reposicao")
                dados = csv_reposicao(self.server.estoque.alertas()["minimo"])
                self.responder(200, dados, "text/csv; charset=utf-8",
                               **{"Content-Disposition": 'attachment; filename="reposicao.csv"'})
                return
            if url.path != "/":
                self.erro(404, "Página desconhecida.")
                return
            campos = ler_campos(url.query)
            mensagem, self.sessao.mensagem = self.sessao.mensagem, ""
            if not self.sessao.usuario:
                self.login(mensagem)
                return
            conteudo = telas.pagina(campos.get("tela", "inicio"), campos, self.sessao.usuario,
                                    self.server.estoque, self.server.acesso, mensagem)
            self.html(conteudo)
        except PermissionError as exc:
            self.erro(403, str(exc))
        except (ValueError, KeyError) as exc:
            self.erro(400, str(exc))
        except sqlite3.Error:
            self.erro(503, "O banco de dados está indisponível. Tente novamente.")

    def do_POST(self):
        self.carregar_sessao()
        prefixo = "/acao/"
        url = urlsplit(self.path)
        if not url.path.startswith(prefixo):
            self.erro(404, "Ação desconhecida.")
            return
        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
            if not 0 <= tamanho <= 128 * 1024:
                self.erro(413, "Formulário muito grande.")
                return
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                self.erro(415, "Envie os dados pelo formulário.")
                return
            campos = ler_campos(self.rfile.read(tamanho).decode("utf-8"))
            token = campos.pop("_csrf", "").encode("utf-8")
            if not secrets.compare_digest(self.sessao.csrf.encode("ascii"), token):
                raise PermissionError("Formulário expirado. Reabra a página e tente novamente.")
            nome = url.path[len(prefixo):]
            destino, mensagem = "inicio", ""
            if nome == "login":
                usuario = self.server.acesso.autenticar(campos.get("login", ""), campos.get("senha", ""))
                self.chave, self.sessao = self.server.trocar_sessao(self.chave, usuario)
            elif not self.sessao.usuario:
                raise PermissionError("Entre no sistema para continuar.")
            elif nome == "sair":
                self.chave, self.sessao = self.server.trocar_sessao(self.chave)
            else:
                destino, mensagem = telas.acao(nome, campos, self.sessao.usuario,
                                               self.server.estoque, self.server.acesso)
            self.sessao.mensagem = mensagem
            self.responder(303, Location="/?" + urlencode({"tela": destino}))
        except PermissionError as exc:
            self.erro(403, str(exc))
        except (ValueError, KeyError) as exc:
            self.erro(400, str(exc))
        except sqlite3.Error:
            self.erro(503, "O banco de dados está indisponível. Tente novamente.")


def main():
    parser = argparse.ArgumentParser(description="SIS Estoque da RM Store")
    parser.add_argument("--porta", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1", help="Endereço de escuta no computador do laboratório")
    args = parser.parse_args()
    banco = caminho_banco()
    if not banco.is_file():
        parser.exit(1, "Primeiro execute python preparar.py para criar a loja e as contas.\n")
    with Servidor((args.host, args.porta), banco) as servidor:
        print(f"SIS Estoque disponível em http://{args.host}:{servidor.server_port}", flush=True)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

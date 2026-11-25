"""Contas individuais e permissões da seção 6 da SRS da RM Store."""

from contextlib import closing
from dataclasses import dataclass
from hashlib import pbkdf2_hmac
from hmac import compare_digest
import secrets
import sqlite3


PERFIS = {
    "admin": "Administrador / Gestão",
    "compras": "Gerente de compras",
    "estoque": "Operador de estoque",
    "vendas": "Vendedora / Consultora",
    "caixa": "Operador de caixa",
}

PERMISSOES = {
    "compras": {"consulta", "reposicao"},
    "estoque": {"consulta", "catalogo", "entrada", "validade"},
    "vendas": {"consulta", "abrir_sacola", "devolver", "garantias"},
    "caixa": {"consulta", "venda", "conciliar", "devolver", "garantias"},
}
PERMISSOES["admin"] = set.union(*PERMISSOES.values()) | {"usuarios", "minimo", "auditoria"}

_ITERACOES = 600_000


@dataclass(frozen=True)
class Usuario:
    login: str
    nome: str
    perfil: str

    def pode(self, acao):
        return acao in PERMISSOES[self.perfil]

    def exigir(self, acao):
        if not self.pode(acao):
            raise PermissionError("Seu perfil não tem permissão para esta operação.")


class Acesso:
    """Armazena somente o sal e o derivado da senha no mesmo banco do estoque."""

    def __init__(self, caminho_db):
        self.caminho_db = caminho_db
        with closing(sqlite3.connect(self.caminho_db)) as conn, conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS usuarios (
                    login TEXT PRIMARY KEY,
                    nome TEXT NOT NULL,
                    perfil TEXT NOT NULL,
                    sal BLOB NOT NULL,
                    derivado BLOB NOT NULL,
                    iteracoes INTEGER NOT NULL
                )
            """)

    @staticmethod
    def _inserir(conn, login, nome, perfil, senha):
        login = login.strip().casefold()
        nome = nome.strip()
        if not login or not nome:
            raise ValueError("Informe o login e o nome da pessoa.")
        if perfil not in PERFIS:
            raise ValueError("Escolha um perfil de acesso válido.")
        if len(senha) < 8:
            raise ValueError("Use uma senha de pelo menos oito caracteres.")
        sal = secrets.token_bytes(16)
        derivado = pbkdf2_hmac("sha256", senha.encode(), sal, _ITERACOES)
        try:
            conn.execute(
                "INSERT INTO usuarios VALUES (?, ?, ?, ?, ?, ?)",
                (login, nome, perfil, sal, derivado, _ITERACOES),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Este login já está cadastrado.") from exc
        return Usuario(login, nome, perfil)

    def inicializar_admin(self, login, nome, senha):
        """Cria a primeira conta. Repetir a carga preserva as contas existentes."""
        with closing(sqlite3.connect(self.caminho_db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone():
                return False
            self._inserir(conn, login, nome, "admin", senha)
            return True

    def autenticar(self, login, senha):
        login = login.strip().casefold()
        with closing(sqlite3.connect(self.caminho_db)) as conn:
            linha = conn.execute(
                "SELECT nome, perfil, sal, derivado, iteracoes FROM usuarios WHERE login = ?",
                (login,),
            ).fetchone()
        if linha:
            nome, perfil, sal, esperado, iteracoes = linha
            recebido = pbkdf2_hmac("sha256", senha.encode(), sal, iteracoes)
            if compare_digest(recebido, esperado):
                return Usuario(login, nome, perfil)
        raise ValueError("Login ou senha incorretos.")

    def cadastrar_usuario(self, autor, login, nome, perfil, senha):
        autor.exigir("usuarios")
        with closing(sqlite3.connect(self.caminho_db)) as conn, conn:
            return self._inserir(conn, login, nome, perfil, senha)

    def listar_usuarios(self, autor):
        autor.exigir("usuarios")
        with closing(sqlite3.connect(self.caminho_db)) as conn:
            linhas = conn.execute("SELECT login, nome, perfil FROM usuarios ORDER BY login")
            return [Usuario(*linha) for linha in linhas]

"""Banco local da RM Store. Cada operação abre e encerra sua própria transação."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path


ESTRUTURA = """
CREATE TABLE IF NOT EXISTS produtos (
    id INTEGER PRIMARY KEY, nome TEXT NOT NULL, categoria TEXT NOT NULL,
    ativo INTEGER NOT NULL CHECK (ativo IN (0, 1))
);
CREATE TABLE IF NOT EXISTS variacoes (
    sku TEXT PRIMARY KEY, produto_id INTEGER NOT NULL REFERENCES produtos,
    preco TEXT NOT NULL, minimo INTEGER NOT NULL CHECK (minimo >= 0),
    disponivel INTEGER NOT NULL CHECK (disponivel >= 0),
    transitorio INTEGER NOT NULL CHECK (transitorio >= 0), atributos TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lotes (
    id INTEGER PRIMARY KEY, sku TEXT NOT NULL REFERENCES variacoes, lote TEXT NOT NULL,
    validade TEXT NOT NULL, disponivel INTEGER NOT NULL CHECK (disponivel >= 0),
    UNIQUE (sku, lote)
);
CREATE TABLE IF NOT EXISTS clientes (
    cpf TEXT PRIMARY KEY, nome TEXT NOT NULL, telefone TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sacolas (
    id INTEGER PRIMARY KEY, cpf TEXT NOT NULL REFERENCES clientes,
    abertura TEXT NOT NULL, fechamento TEXT, status TEXT NOT NULL,
    responsavel TEXT NOT NULL, observacao TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS itens_sacola (
    sacola_id INTEGER NOT NULL REFERENCES sacolas, sku TEXT NOT NULL REFERENCES variacoes,
    quantidade INTEGER NOT NULL CHECK (quantidade > 0), devolvidos INTEGER,
    preco TEXT NOT NULL, PRIMARY KEY (sacola_id, sku)
);
CREATE TABLE IF NOT EXISTS lotes_sacola (
    sacola_id INTEGER NOT NULL REFERENCES sacolas, lote_id INTEGER NOT NULL REFERENCES lotes,
    quantidade INTEGER NOT NULL CHECK (quantidade > 0), PRIMARY KEY(sacola_id, lote_id)
);
CREATE TABLE IF NOT EXISTS vendas (
    id INTEGER PRIMARY KEY, cpf TEXT, data TEXT NOT NULL, origem TEXT NOT NULL,
    sacola_id INTEGER UNIQUE REFERENCES sacolas, responsavel TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS itens_venda (
    venda_id INTEGER NOT NULL REFERENCES vendas, sku TEXT NOT NULL REFERENCES variacoes,
    quantidade INTEGER NOT NULL CHECK (quantidade > 0), preco TEXT NOT NULL,
    PRIMARY KEY(venda_id, sku)
);
CREATE TABLE IF NOT EXISTS garantias (
    id INTEGER PRIMARY KEY, venda_id INTEGER NOT NULL REFERENCES vendas,
    cpf TEXT NOT NULL, sku TEXT NOT NULL REFERENCES variacoes, descricao TEXT NOT NULL,
    banho TEXT NOT NULL, compra TEXT NOT NULL, validade TEXT NOT NULL,
    quantidade INTEGER NOT NULL CHECK (quantidade > 0)
);
CREATE TABLE IF NOT EXISTS movimentos (
    id INTEGER PRIMARY KEY, data TEXT NOT NULL, acao TEXT NOT NULL, sku TEXT NOT NULL
    REFERENCES variacoes, quantidade INTEGER NOT NULL, responsavel TEXT NOT NULL
);
"""


class Banco:
    def __init__(self, caminho):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        with self.transacao(escrita=True) as con:
            for comando in ESTRUTURA.split(";"):
                if comando.strip():
                    con.execute(comando)
            colunas = {campo["name"] for campo in con.execute("PRAGMA table_info(sacolas)")}
            if "observacao" not in colunas:
                con.execute("ALTER TABLE sacolas ADD COLUMN observacao TEXT NOT NULL DEFAULT ''")

    @contextmanager
    def transacao(self, escrita=False):
        con = sqlite3.connect(self.caminho, timeout=10, isolation_level=None)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("BEGIN IMMEDIATE" if escrita else "BEGIN")
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

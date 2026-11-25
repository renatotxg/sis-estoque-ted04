"""Cria uma base fictícia para o laboratório. Execute com python preparar.py."""

from datetime import date, timedelta
from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import tempfile

from sistema.acesso import Acesso
from sistema.config import caminho_banco
from sistema.estoque import Estoque


def preparar(destino):
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        raise FileExistsError("Já existe uma base nesse caminho. Os dados foram preservados.")

    with tempfile.TemporaryDirectory(dir=destino.parent) as diretorio:
        temporario = Path(diretorio) / "inicial.sqlite3"
        loja = Estoque(temporario)
        acesso = Acesso(temporario)
        senhas = {}
        for perfil in ("admin", "compras", "estoque", "vendas", "caixa"):
            senha = secrets.token_urlsafe(10)
            nome = f"Demonstração · {perfil}"
            if perfil == "admin":
                acesso.inicializar_admin(perfil, nome, senha)
                admin = acesso.autenticar(perfil, senha)
            else:
                acesso.cadastrar_usuario(admin, perfil, nome, perfil, senha)
            senhas[perfil] = senha

        loja.cadastrar("CAM-M", "Camisa de linho", "roupa", "89.90", 2, 5,
                       {"tamanho": "M", "cor": "Azul"}, "estoque")
        loja.adicionar_variacao("CAM-M", "CAM-G", "89.90", 2, 2,
                                {"tamanho": "G", "cor": "Verde"}, "estoque")
        loja.cadastrar("BR-01", "Brinco de argola", "semijoia", "59.90", 1, 4,
                       {"banho": "ouro 18k", "garantia_dias": 90}, "estoque")
        loja.cadastrar("BOL-01", "Bolsa transversal", "bolsa", "119.90", 1, 3,
                       {"tamanho": "M", "cor": "Caramelo"}, "estoque")
        validade = (date.today() + timedelta(days=35)).isoformat()
        loja.cadastrar("PER-50", "Perfume floral", "perfume", "149.90", 1, 3,
                       {"volumetria": 50, "validade": validade, "lote": "FL-01"}, "estoque")
        # Reserva um nome novo e transfere uma cópia consistente via SQLite.
        destino.touch(exist_ok=False)
        try:
            with closing(sqlite3.connect(temporario)) as origem, closing(sqlite3.connect(destino)) as copia:
                origem.backup(copia)
        except BaseException:
            destino.unlink(missing_ok=True)
            raise
    return senhas


if __name__ == "__main__":
    try:
        contas = preparar(caminho_banco())
    except FileExistsError as erro:
        print(erro)
    else:
        print("Base criada. Guarde as senhas individuais para a demonstração.")
        for login, senha in contas.items():
            print(f"{login:8}  {senha}")

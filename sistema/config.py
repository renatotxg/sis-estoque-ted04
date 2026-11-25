"""Local comum do arquivo de dados para o servidor e a carga inicial."""

import os
from pathlib import Path


def caminho_banco():
    padrao = Path(__file__).resolve().parent.parent / "data" / "estoque.sqlite3"
    caminho = Path(os.environ.get("SIS_ESTOQUE_DB") or padrao)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    return caminho

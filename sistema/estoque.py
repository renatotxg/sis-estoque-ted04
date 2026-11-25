"""Casos de uso da RM Store. As quantidades se referem sempre a um SKU."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import unicodedata

from .modelos import (
    CertificadoGarantia, Cliente, ItemSacola, ItemVenda, Produto,
    SacolaCondicional, VariacaoProduto, Venda, normalizar_cpf,
)
from .persistencia import Banco


CATALOGO = """
SELECT v.*, p.nome, p.categoria, p.ativo
FROM variacoes v JOIN produtos p ON p.id = v.produto_id
"""
SACOLAS = """
SELECT s.*, c.nome, c.telefone
FROM sacolas s JOIN clientes c ON c.cpf = s.cpf
"""


def _texto(valor, campo):
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError(f"Informe {campo}.")
    return valor.strip()


def _numero(valor, minimo=0):
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise ValueError(f"A quantidade precisa ser um inteiro maior ou igual a {minimo}.")
    return valor


def _sku(valor):
    return _texto(valor, "o SKU").upper()


def _busca(valor):
    return "".join(c for c in unicodedata.normalize("NFKD", valor.casefold())
                   if not unicodedata.combining(c))


def _itens(itens, minimo=1):
    if not isinstance(itens, dict) or (minimo and not itens):
        raise ValueError("Informe as quantidades por SKU.")
    resultado = {}
    for codigo, quantidade in itens.items():
        sku = _sku(codigo)
        resultado[sku] = resultado.get(sku, 0) + _numero(quantidade, minimo)
    return resultado


def _modelo(linha):
    produto = Produto(linha["nome"], linha["categoria"], linha["preco"], bool(linha["ativo"]))
    return VariacaoProduto.criar(produto, linha["sku"], json.loads(linha["atributos"]),
                          linha["minimo"], linha["disponivel"], linha["transitorio"])


def _registro(linha):
    registro = dict(linha)
    registro["atributos"] = json.loads(registro["atributos"])
    registro["ativo"] = bool(registro["ativo"])
    registro["preco"] = Decimal(registro["preco"])
    return registro


def _obter(con, sku):
    linha = con.execute(CATALOGO + " WHERE v.sku = ?", (_sku(sku),)).fetchone()
    if linha is None:
        raise ValueError(f"SKU não encontrado: {sku}.")
    return linha


def _gravar_saldo(con, variacao):
    con.execute("UPDATE variacoes SET disponivel=?, transitorio=? WHERE sku=?",
                (variacao.disponivel, variacao.transitorio, variacao.sku))


def _movimento(con, data, acao, sku, quantidade, responsavel):
    con.execute("INSERT INTO movimentos(data,acao,sku,quantidade,responsavel) VALUES(?,?,?,?,?)",
                (data.isoformat(), acao, sku, quantidade, _texto(responsavel, "o responsável")))


def _repor_lote(con, sku, lote, validade, quantidade):
    lote = _texto(lote, "o lote do perfume")
    try:
        validade = date.fromisoformat(str(validade)).isoformat()
    except ValueError:
        raise ValueError("Informe a validade do lote no formato AAAA-MM-DD.") from None
    anterior = con.execute("SELECT validade FROM lotes WHERE sku=? AND lote=?",
                           (sku, lote)).fetchone()
    if anterior and anterior["validade"] != validade:
        raise ValueError("A data difere da validade já cadastrada para este lote.")
    con.execute("""INSERT INTO lotes(sku,lote,validade,disponivel) VALUES(?,?,?,?)
                   ON CONFLICT(sku,lote) DO UPDATE SET disponivel=disponivel+excluded.disponivel""",
                (sku, lote, validade, quantidade))


def _baixar_lotes(con, sku, quantidade, sacola_id=None):
    # FEFO: as unidades com vencimento mais próximo saem primeiro.
    lotes = con.execute("SELECT * FROM lotes WHERE sku=? AND disponivel>0 ORDER BY validade,id",
                        (sku,)).fetchall()
    for lote in lotes:
        retirar = min(quantidade, lote["disponivel"])
        con.execute("UPDATE lotes SET disponivel=disponivel-? WHERE id=?", (retirar, lote["id"]))
        if sacola_id is not None:
            con.execute("INSERT INTO lotes_sacola VALUES(?,?,?)", (sacola_id, lote["id"], retirar))
        quantidade -= retirar
        if not quantidade:
            return
    raise ValueError("Saldo de lotes insuficiente para esta operação.")


def _devolver_lotes(con, sacola_id, sku, quantidade):
    # Quando uma retirada usa vários lotes, a venda consome primeiro o que vence antes.
    lotes = con.execute("""SELECT l.id, ls.quantidade FROM lotes_sacola ls
        JOIN lotes l ON l.id=ls.lote_id WHERE ls.sacola_id=? AND l.sku=?
        ORDER BY l.validade DESC, l.id DESC""", (sacola_id, sku))
    for lote in lotes:
        devolver = min(quantidade, lote["quantidade"])
        con.execute("UPDATE lotes SET disponivel=disponivel+? WHERE id=?", (devolver, lote["id"]))
        quantidade -= devolver
        if not quantidade:
            break


class Estoque:
    def __init__(self, caminho_db, relogio=None):
        self.banco = Banco(caminho_db)
        self.relogio = relogio or (lambda: datetime.now(timezone.utc))

    def _agora(self):
        data = self.relogio()
        if data.tzinfo is None:
            return data.replace(tzinfo=timezone.utc)
        return data.astimezone(timezone.utc)

    def cadastrar(self, sku, nome, categoria, preco, minimo, quantidade, atributos, responsavel):
        produto = Produto(nome, categoria, preco)
        with self.banco.transacao(True) as con:
            produto_id = con.execute("INSERT INTO produtos(nome,categoria,ativo) VALUES(?,?,1)",
                                     (produto.nome, produto.categoria)).lastrowid
            self._incluir(con, produto_id, produto, sku, minimo, quantidade, atributos, responsavel)
        return _sku(sku)

    def adicionar_variacao(self, sku_base, sku, preco, minimo, quantidade, atributos, responsavel):
        with self.banco.transacao(True) as con:
            base = _obter(con, sku_base)
            produto = Produto(base["nome"], base["categoria"], preco, bool(base["ativo"]))
            self._incluir(con, base["produto_id"], produto, sku, minimo, quantidade, atributos, responsavel)
        return _sku(sku)

    def _incluir(self, con, produto_id, produto, sku, minimo, quantidade, atributos, responsavel):
        sku = _sku(sku)
        if con.execute("SELECT 1 FROM variacoes WHERE sku=?", (sku,)).fetchone():
            raise ValueError("Este SKU já está cadastrado.")
        variacao = VariacaoProduto.criar(produto, sku, atributos, minimo, quantidade)
        con.execute("""INSERT INTO variacoes(sku,produto_id,preco,minimo,disponivel,transitorio,atributos)
                       VALUES(?,?,?,?,?,0,?)""",
                    (sku, produto_id, str(produto.preco), variacao.minimo, variacao.disponivel,
                     json.dumps(variacao.atributos, ensure_ascii=False, default=str)))
        if produto.categoria == "perfume" and quantidade:
            _repor_lote(con, sku, atributos.get("lote", "INICIAL"), variacao.atributos["validade"], quantidade)
        _movimento(con, self._agora(), "cadastro", sku, quantidade, responsavel)

    def editar(self, sku, nome, preco, minimo, ativo, responsavel, atributos=None):
        with self.banco.transacao(True) as con:
            linha = _obter(con, sku)
            if type(ativo) is not bool:
                raise ValueError("Informe o status ativo ou inativo.")
            produto = Produto(nome, linha["categoria"], preco, ativo)
            atuais = json.loads(linha["atributos"])
            if atributos is None:
                atributos = atuais
            if not isinstance(atributos, dict):
                raise ValueError("Informe os atributos da variação.")
            if produto.categoria == "perfume" and atributos.get("validade") != atuais["validade"]:
                raise ValueError("A validade original é vinculada ao lote de entrada.")
            limite = linha["minimo"] if minimo is None else _numero(minimo)
            variacao = VariacaoProduto.criar(produto, linha["sku"], atributos, limite)
            con.execute("UPDATE produtos SET nome=?, ativo=? WHERE id=?",
                        (produto.nome, ativo, linha["produto_id"]))
            con.execute("UPDATE variacoes SET preco=?,minimo=?,atributos=? WHERE sku=?",
                        (str(produto.preco), variacao.minimo,
                         json.dumps(variacao.atributos, ensure_ascii=False), linha["sku"]))
            _movimento(con, self._agora(), "edição", linha["sku"], 0, responsavel)

    def entrada(self, sku, quantidade, responsavel, lote="", validade=""):
        with self.banco.transacao(True) as con:
            linha = _obter(con, sku)
            variacao = _modelo(linha)
            variacao.entrar(_numero(quantidade, 1))
            if linha["categoria"] == "perfume":
                _repor_lote(con, variacao.sku, lote, validade, quantidade)
            _gravar_saldo(con, variacao)
            _movimento(con, self._agora(), "entrada", variacao.sku, quantidade, responsavel)

    def consultar(self, termo=""):
        with self.banco.transacao() as con:
            registros = [_registro(linha) for linha in con.execute(CATALOGO + " ORDER BY p.nome,v.sku")]
        filtro = _busca(termo.strip())
        return [r for r in registros if filtro in _busca(
            " ".join(map(str, (r["sku"], r["nome"], r["categoria"], *r["atributos"].values()))))]

    def abrir_sacola(self, itens, cpf, nome, telefone, responsavel, observacao=""):
        itens = _itens(itens)
        cliente = Cliente(cpf, nome, telefone)
        data = self._agora()
        with self.banco.transacao(True) as con:
            con.execute("""INSERT INTO clientes VALUES(?,?,?) ON CONFLICT(cpf)
                        DO UPDATE SET nome=excluded.nome,telefone=excluded.telefone""",
                        (cliente.cpf, cliente.nome, cliente.telefone))
            sacola_id = con.execute("""INSERT INTO sacolas(cpf,abertura,status,responsavel,observacao)
                    VALUES(?,?,'aberta',?,?)""",
                    (cliente.cpf, data.isoformat(), _texto(responsavel, "o responsável"),
                     observacao.strip())).lastrowid
            for sku, qtd in itens.items():
                linha = _obter(con, sku)
                variacao = _modelo(linha)
                variacao.reservar(qtd)
                _gravar_saldo(con, variacao)
                con.execute("""INSERT INTO itens_sacola(sacola_id,sku,quantidade,preco)
                               VALUES(?,?,?,?)""", (sacola_id, sku, qtd, linha["preco"]))
                if linha["categoria"] == "perfume":
                    _baixar_lotes(con, sku, qtd, sacola_id)
                _movimento(con, data, "reserva", sku, qtd, responsavel)
        return sacola_id

    def vender(self, itens, responsavel, cpf="", nome="", telefone=""):
        itens = _itens(itens)
        cpf = normalizar_cpf(cpf) if cpf else None
        data = self._agora()
        with self.banco.transacao(True) as con:
            if cpf and (nome or telefone):
                cliente = Cliente(cpf, nome, telefone)
                con.execute("""INSERT INTO clientes VALUES(?,?,?) ON CONFLICT(cpf)
                            DO UPDATE SET nome=excluded.nome,telefone=excluded.telefone""",
                            (cliente.cpf, cliente.nome, cliente.telefone))
            variacoes = {sku: _modelo(_obter(con, sku)) for sku in itens}
            linhas = tuple(ItemVenda(sku, qtd, variacoes[sku].produto.preco)
                           for sku, qtd in itens.items())
            venda = Venda(linhas, data, cpf)
            venda.confirmar_baixa(variacoes)
            venda_id = self._nova_venda(con, venda.cpf, venda.data, responsavel)
            for item in venda.itens:
                sku, quantidade = item.sku, item.quantidade
                variacao = variacoes[sku]
                _gravar_saldo(con, variacao)
                if variacao.produto.categoria == "perfume":
                    _baixar_lotes(con, sku, quantidade)
                self._vender_item(con, venda_id, variacao, str(item.preco_unitario), quantidade, cpf, data)
                _movimento(con, data, "venda", sku, quantidade, responsavel)
        return venda_id

    @staticmethod
    def _nova_venda(con, cpf, data, responsavel, sacola_id=None):
        return con.execute("""INSERT INTO vendas(cpf,data,origem,sacola_id,responsavel)
                              VALUES(?,?,?,?,?)""", (cpf, data.isoformat(),
            "condicional" if sacola_id else "direta", sacola_id,
            _texto(responsavel, "o responsável"))).lastrowid

    @staticmethod
    def _vender_item(con, venda, variacao, preco, quantidade, cpf, data):
        con.execute("INSERT INTO itens_venda VALUES(?,?,?,?)", (venda, variacao.sku, quantidade, preco))
        if variacao.produto.categoria == "semijoia":
            if not cpf:
                raise ValueError("A garantia de semijoia exige o CPF da cliente.")
            garantia = CertificadoGarantia.emitir(variacao, cpf, data.date())
            con.execute("""INSERT INTO garantias(venda_id,cpf,sku,descricao,banho,compra,validade,quantidade)
                           VALUES(?,?,?,?,?,?,?,?)""", (venda, garantia.cpf, variacao.sku,
                        garantia.descricao, garantia.banho, data.date().isoformat(),
                        garantia.validade.isoformat(), quantidade))

    def conciliar(self, sacola_id, devolvidos, responsavel):
        devolvidos = _itens(devolvidos, minimo=0)
        data = self._agora()
        with self.banco.transacao(True) as con:
            sacola = con.execute(SACOLAS + " WHERE s.id=?", (sacola_id,)).fetchone()
            if sacola is None or sacola["status"] != "aberta":
                raise ValueError("Sacola inexistente ou já encerrada.")
            itens = con.execute("SELECT * FROM itens_sacola WHERE sacola_id=?", (sacola_id,)).fetchall()
            condicional = SacolaCondicional(
                Cliente(sacola["cpf"], sacola["nome"], sacola["telefone"]),
                tuple(ItemSacola(i["sku"], i["quantidade"]) for i in itens),
                datetime.fromisoformat(sacola["abertura"]), observacao=sacola["observacao"], id=sacola_id,
            )
            retidos = condicional.conciliar_retorno(devolvidos)
            venda = None
            for item in itens:
                sku = item["sku"]
                total = item["quantidade"]
                retorno = devolvidos.get(sku, 0)
                variacao = _modelo(_obter(con, sku))
                variacao.conciliar(total, retorno)
                _gravar_saldo(con, variacao)
                con.execute("UPDATE itens_sacola SET devolvidos=? WHERE sacola_id=? AND sku=?",
                            (retorno, sacola_id, sku))
                if retorno:
                    if variacao.produto.categoria == "perfume":
                        _devolver_lotes(con, sacola_id, sku, retorno)
                    _movimento(con, data, "devolução", sku, retorno, responsavel)
                if retidos[sku]:
                    if venda is None:
                        venda = self._nova_venda(con, sacola["cpf"], data, responsavel, sacola_id)
                    self._vender_item(con, venda, variacao, item["preco"], retidos[sku], sacola["cpf"], data)
                    _movimento(con, data, "venda condicional", sku, retidos[sku], responsavel)
            con.execute("UPDATE sacolas SET status='fechada', fechamento=? WHERE id=?",
                        (data.isoformat(), sacola_id))
        return venda

    def _listar(self, consulta, parametros=()):
        with self.banco.transacao() as con:
            return [dict(linha) for linha in con.execute(consulta, parametros)]

    def sacolas(self):
        return self._listar(SACOLAS + " ORDER BY s.id DESC")

    def itens_sacola(self, sacola_id):
        return self._listar("SELECT * FROM itens_sacola WHERE sacola_id=? ORDER BY sku", (sacola_id,))

    def vendas(self):
        return self._listar("SELECT * FROM vendas ORDER BY id DESC")

    def itens_venda(self, venda_id):
        return self._listar("SELECT * FROM itens_venda WHERE venda_id=? ORDER BY sku", (venda_id,))

    def garantias(self, cpf):
        return self._listar("SELECT * FROM garantias WHERE cpf=? ORDER BY id DESC", (normalizar_cpf(cpf),))

    def historico(self):
        return self._listar("SELECT * FROM movimentos ORDER BY id DESC")

    def giro(self, dias=30):
        inicio = (self._agora() - timedelta(days=_numero(dias, 1))).isoformat()
        return self._listar("""SELECT v.sku,p.nome,COALESCE(SUM(CASE WHEN ve.data>=? THEN i.quantidade
            ELSE 0 END),0) AS vendido FROM variacoes v JOIN produtos p ON p.id=v.produto_id
            LEFT JOIN itens_venda i ON i.sku=v.sku LEFT JOIN vendas ve ON ve.id=i.venda_id
            GROUP BY v.sku ORDER BY vendido DESC,v.sku""", (inicio,))

    def alertas(self, dias=60):
        agora = self._agora()
        limite = (agora.date() + timedelta(days=_numero(dias))).isoformat()
        with self.banco.transacao() as con:
            baixo = [_registro(linha) for linha in con.execute(
                CATALOGO + " WHERE p.ativo=1 AND v.disponivel<=v.minimo ORDER BY v.sku")]
            atraso = [dict(linha) for linha in con.execute(SACOLAS +
                " WHERE s.status='aberta' AND s.abertura<? ORDER BY s.abertura",
                ((agora - timedelta(hours=48)).isoformat(),))]
            validades = [dict(linha) for linha in con.execute("""SELECT l.sku,p.nome,l.lote,l.validade,
                l.disponivel FROM lotes l JOIN variacoes v ON v.sku=l.sku
                JOIN produtos p ON p.id=v.produto_id WHERE l.disponivel>0 AND l.validade<=?
                ORDER BY l.validade,l.sku,l.lote""", (limite,))]
        return {"minimo": baixo, "atrasadas": atraso, "validade": validades}

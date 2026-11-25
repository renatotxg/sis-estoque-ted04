"""Objetos e regras de negócio do SIS Estoque. Nenhuma classe acessa o banco."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import re


def texto(valor, campo):
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError(f"Informe {campo}.")
    return valor.strip()


def inteiro(valor, campo, minimo=0):
    if isinstance(valor, bool) or not re.fullmatch(r"[0-9]+", str(valor).strip()):
        raise ValueError(f"{campo} deve ser um número inteiro.")
    numero = int(valor)
    if numero < minimo:
        raise ValueError(f"{campo} deve ser maior ou igual a {minimo}.")
    return numero


def dinheiro(valor):
    try:
        numero = Decimal(str(valor).replace(",", "."))
        if not numero.is_finite() or numero < 0 or numero != numero.quantize(Decimal("0.01")):
            raise ValueError("Informe um preço válido com até duas casas decimais.")
        return numero.quantize(Decimal("0.01"))
    except InvalidOperation as erro:
        raise ValueError("Informe um preço válido.") from erro


def normalizar_cpf(cpf):
    """Aceita a forma pontuada ou onze dígitos e confere os dois verificadores."""
    valor = texto(cpf, "o CPF")
    if not re.fullmatch(r"[0-9]{11}|[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}", valor):
        raise ValueError("CPF inválido.")
    digitos = re.sub(r"[.-]", "", valor)
    if len(set(digitos)) == 1:
        raise ValueError("CPF inválido.")
    for posicao in (9, 10):
        soma = sum(int(digitos[i]) * (posicao + 1 - i) for i in range(posicao))
        if (soma * 10 % 11) % 10 != int(digitos[posicao]):
            raise ValueError("CPF inválido.")
    return digitos


@dataclass(frozen=True)
class Cliente:
    cpf: str
    nome: str
    telefone: str

    def __post_init__(self):
        object.__setattr__(self, "cpf", normalizar_cpf(self.cpf))
        object.__setattr__(self, "nome", texto(self.nome, "o nome do cliente"))
        object.__setattr__(self, "telefone", texto(self.telefone, "o telefone"))

    def consultar_historico(self, vendas):
        return tuple(venda for venda in vendas if venda.cpf == self.cpf)


CATEGORIAS = {
    "roupa": "roupa", "roupas": "roupa", "vestuário": "roupa",
    "bolsa": "bolsa", "bolsas": "bolsa", "mochila": "bolsa", "bolsas/mochilas": "bolsa",
    "perfume": "perfume", "perfumes": "perfume",
    "semijoia": "semijoia", "semijoias": "semijoia",
}


@dataclass(frozen=True)
class Produto:
    nome: str
    categoria: str
    preco: Decimal
    ativo: bool = True
    estoque_minimo: int = 0
    id: int | None = None

    def __post_init__(self):
        object.__setattr__(self, "nome", texto(self.nome, "o nome do produto"))
        categoria = CATEGORIAS.get(texto(self.categoria, "a categoria").lower())
        if categoria is None:
            raise ValueError("Categoria desconhecida.")
        object.__setattr__(self, "categoria", categoria)
        object.__setattr__(self, "preco", dinheiro(self.preco))
        if not isinstance(self.ativo, bool):
            raise ValueError("O estado ativo deve ser verdadeiro ou falso.")
        object.__setattr__(self, "estoque_minimo", inteiro(self.estoque_minimo, "Estoque mínimo"))

    def verificar_alerta_minimo(self, disponivel, minimo=None):
        limite = self.estoque_minimo if minimo is None else minimo
        return self.ativo and disponivel <= limite

    def __str__(self):
        return self.nome


class VariacaoProduto(ABC):
    """Cada SKU tem uma categoria, um saldo disponível e um saldo em trânsito."""

    def __init__(self, produto, sku, atributos, minimo=None, disponivel=0, transitorio=0):
        self._produto = produto
        self._sku = texto(sku, "o SKU")
        self._minimo = produto.estoque_minimo if minimo is None else inteiro(minimo, "Estoque mínimo")
        self._disponivel = inteiro(disponivel, "Saldo disponível")
        self._transitorio = inteiro(transitorio, "Saldo transitório")
        if not isinstance(atributos, dict):
            raise ValueError("Informe os atributos da variação.")
        self._atributos = self.validar_atributos(atributos)

    @staticmethod
    def criar(produto, sku, atributos, minimo=None, disponivel=0, transitorio=0):
        classe = {"roupa": VariacaoGrade, "bolsa": VariacaoGrade,
                  "perfume": VariacaoPerfume, "semijoia": VariacaoSemijoia}[produto.categoria]
        return classe(produto, sku, atributos, minimo, disponivel, transitorio)

    @abstractmethod
    def validar_atributos(self, atributos):
        """Normaliza os campos específicos da categoria."""

    @property
    def produto(self):
        return self._produto

    @property
    def sku(self):
        return self._sku

    @property
    def atributos(self):
        return self._atributos.copy()

    @property
    def disponivel(self):
        return self._disponivel

    @property
    def transitorio(self):
        return self._transitorio

    @property
    def minimo(self):
        return self._minimo

    @property
    def alerta_minimo(self):
        return self.produto.verificar_alerta_minimo(self.disponivel, self.minimo)

    def atualizar_saldo(self, delta):
        if isinstance(delta, bool) or not isinstance(delta, int) or delta == 0:
            raise ValueError("Informe uma movimentação inteira diferente de zero.")
        if delta < 0:
            self.vender(-delta)
        else:
            self.entrar(delta)

    def verificar_validade(self, hoje, dias=60):
        """Apenas as variações de perfume possuem data de validade."""
        return False

    def entrar(self, quantidade):
        if not self.produto.ativo:
            raise ValueError("Produto inativo.")
        self._disponivel += inteiro(quantidade, "Quantidade", 1)

    def vender(self, quantidade):
        quantidade = inteiro(quantidade, "Quantidade", 1)
        if not self.produto.ativo:
            raise ValueError("Produto inativo.")
        if quantidade > self.disponivel:
            raise ValueError("Estoque disponível insuficiente.")
        self._disponivel -= quantidade

    def reservar(self, quantidade):
        quantidade = inteiro(quantidade, "Quantidade", 1)
        self.vender(quantidade)
        self._transitorio += quantidade

    def conciliar(self, retirados, devolvidos):
        retirados = inteiro(retirados, "Quantidade retirada", 1)
        devolvidos = inteiro(devolvidos, "Quantidade devolvida")
        if retirados > self.transitorio or devolvidos > retirados:
            raise ValueError("Quantidade de devolução incompatível com a reserva.")
        self._transitorio -= retirados
        self._disponivel += devolvidos
        return retirados - devolvidos

    def __str__(self):
        return f"{self.sku} — {self.produto.nome}"


class VariacaoGrade(VariacaoProduto):
    def validar_atributos(self, atributos):
        return {campo: texto(atributos.get(campo), campo) for campo in ("tamanho", "cor")}


class VariacaoPerfume(VariacaoProduto):
    def validar_atributos(self, atributos):
        ml = inteiro(atributos.get("volumetria"), "Volumetria em ml", 1)
        try:
            validade = date.fromisoformat(str(atributos.get("validade")))
        except ValueError as erro:
            raise ValueError("Informe a validade no formato AAAA-MM-DD.") from erro
        return {"volumetria": ml, "validade": validade.isoformat()}

    def verificar_validade(self, hoje, dias=60):
        dias_ate_vencimento = (date.fromisoformat(self._atributos["validade"]) - hoje).days
        return self.disponivel > 0 and dias_ate_vencimento <= inteiro(dias, "Antecedência")


class VariacaoSemijoia(VariacaoProduto):
    def validar_atributos(self, atributos):
        return {
            "banho": texto(atributos.get("banho"), "o tipo de banho"),
            "garantia_dias": inteiro(atributos.get("garantia_dias"), "Garantia em dias", 1),
        }


@dataclass(frozen=True)
class ItemSacola:
    sku: str
    quantidade: int

    def __post_init__(self):
        object.__setattr__(self, "sku", texto(self.sku, "o SKU"))
        object.__setattr__(self, "quantidade", inteiro(self.quantidade, "Quantidade", 1))


@dataclass(frozen=True)
class SacolaCondicional:
    cliente: Cliente
    itens: tuple[ItemSacola, ...]
    retirada: datetime
    fechada: bool = False
    observacao: str = ""
    id: int | None = None

    def __post_init__(self):
        if not isinstance(self.cliente, Cliente):
            raise ValueError("Informe o cliente da sacola.")
        itens = tuple(self.itens)
        if not itens or not all(isinstance(item, ItemSacola) for item in itens):
            raise ValueError("A sacola precisa de pelo menos um item válido.")
        if len({item.sku for item in itens}) != len(itens):
            raise ValueError("Agrupe as quantidades do mesmo SKU na sacola.")
        if not isinstance(self.retirada, datetime) or not isinstance(self.fechada, bool):
            raise ValueError("Data ou situação da sacola inválida.")
        object.__setattr__(self, "itens", itens)

    @property
    def prazo(self):
        return self.retirada + timedelta(hours=48)

    def atrasada(self, agora):
        return self.is_atrasada_48h(agora)

    def calcular_tempo_aberto(self, referencia):
        return referencia - self.retirada

    def is_atrasada_48h(self, agora):
        return not self.fechada and self.calcular_tempo_aberto(agora) > timedelta(hours=48)

    def conciliar_retorno(self, devolvidos):
        """Classifica o retorno. O serviço persiste a venda e o fechamento juntos."""
        if self.fechada:
            raise ValueError("Sacola já encerrada.")
        retirados = {item.sku: item.quantidade for item in self.itens}
        if not isinstance(devolvidos, dict) or devolvidos.keys() - retirados.keys():
            raise ValueError("A devolução deve indicar itens da sacola.")
        retidos = {}
        for sku, quantidade in retirados.items():
            retorno = inteiro(devolvidos.get(sku, 0), "Quantidade devolvida")
            if retorno > quantidade:
                raise ValueError("Devolução maior que a quantidade retirada.")
            retidos[sku] = quantidade - retorno
        return retidos

    def __len__(self):
        """Total de peças físicas retiradas, somando todas as variações."""
        return sum(item.quantidade for item in self.itens)


@dataclass(frozen=True)
class ItemVenda:
    sku: str
    quantidade: int
    preco_unitario: Decimal

    def __post_init__(self):
        object.__setattr__(self, "sku", texto(self.sku, "o SKU"))
        object.__setattr__(self, "quantidade", inteiro(self.quantidade, "Quantidade", 1))
        object.__setattr__(self, "preco_unitario", dinheiro(self.preco_unitario))

    @property
    def subtotal(self):
        return self.quantidade * self.preco_unitario


@dataclass(frozen=True)
class Venda:
    itens: tuple[ItemVenda, ...]
    data: datetime
    cpf: str | None = None
    origem: str = "direta"
    id: int | None = None

    def __post_init__(self):
        itens = tuple(self.itens)
        if not itens or not all(isinstance(item, ItemVenda) for item in itens):
            raise ValueError("A venda precisa de pelo menos um item válido.")
        if self.origem not in {"direta", "condicional"}:
            raise ValueError("Origem da venda inválida.")
        if len({item.sku for item in itens}) != len(itens):
            raise ValueError("Agrupe as quantidades do mesmo SKU na venda.")
        if not isinstance(self.data, datetime):
            raise ValueError("Informe a data da venda.")
        object.__setattr__(self, "itens", itens)
        if self.cpf is not None:
            object.__setattr__(self, "cpf", normalizar_cpf(self.cpf))

    @property
    def total(self):
        return sum(item.subtotal for item in self.itens)

    def confirmar_baixa(self, variacoes):
        """Verifica a disponibilidade de todos os itens antes de alterar o primeiro."""
        if self.origem == "condicional":
            return  # A reserva da sacola já debitou o disponível.
        for item in self.itens:
            variacao = variacoes.get(item.sku)
            if variacao is None or not variacao.produto.ativo or item.quantidade > variacao.disponivel:
                raise ValueError(f"SKU inativo, ausente ou com estoque insuficiente: {item.sku}.")
        for item in self.itens:
            variacoes[item.sku].vender(item.quantidade)


@dataclass(frozen=True)
class CertificadoGarantia:
    cpf: str
    descricao: str
    banho: str
    data_compra: date
    validade: date
    codigo: int | None = None

    def validar_cobertura(self, dia):
        return self.data_compra <= dia <= self.validade

    def __post_init__(self):
        object.__setattr__(self, "cpf", normalizar_cpf(self.cpf))
        object.__setattr__(self, "descricao", texto(self.descricao, "a descrição da peça"))
        object.__setattr__(self, "banho", texto(self.banho, "o banho da peça"))
        if self.validade < self.data_compra:
            raise ValueError("A cobertura deve terminar após a compra.")

    @classmethod
    def emitir(cls, variacao, cpf, data_compra):
        if not isinstance(variacao, VariacaoSemijoia):
            raise ValueError("Apenas semijoias geram certificado.")
        if isinstance(data_compra, datetime):
            data_compra = data_compra.date()
        atributos = variacao.atributos
        try:
            validade = data_compra + timedelta(days=atributos["garantia_dias"])
        except OverflowError as erro:
            raise ValueError("Prazo de garantia fora do intervalo de datas.") from erro
        return cls(cpf, variacao.produto.nome, atributos["banho"], data_compra, validade)



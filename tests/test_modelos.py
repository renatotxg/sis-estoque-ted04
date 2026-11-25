"""Testes de domínio. Todos os saldos e datas usados aqui são locais ao teste."""

from datetime import date, datetime, timedelta
from decimal import Decimal
import unittest

from sistema.modelos import (
    CertificadoGarantia, Cliente, ItemSacola, ItemVenda, Produto,
    SacolaCondicional, VariacaoGrade, VariacaoPerfume, VariacaoProduto,
    VariacaoSemijoia, Venda, normalizar_cpf,
)


class TestModelos(unittest.TestCase):
    def setUp(self):
        self.blusa = Produto("Blusa", "roupas", "79,90", estoque_minimo=2)
        self.grade = VariacaoProduto.criar(self.blusa, "BL-M", {"tamanho": "M", "cor": "Azul"},
                                           disponivel=4)
        self.cliente = Cliente("529.982.247-25", "Ana", "99999-0000")
        self.hora = datetime(2026, 11, 1, 10)
        self.itens = [ItemSacola("BL-M", 2), ItemSacola("BL-P", 1)]

    def test_preco_cadastro_e_identificacao_legivel(self):
        self.assertEqual(self.blusa.preco, Decimal("79.90"))
        self.assertEqual(str(self.grade), "BL-M — Blusa")
        for valor in ("inválido", "NaN", "Infinity", -1, "12,345"):
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                Produto("Blusa", "roupa", valor)

    def test_cpf_e_nome_do_cliente(self):
        self.assertEqual(self.cliente.cpf, "52998224725")
        for cpf in ("52998224726", "11111111111", "ABC52998224725", ""):
            with self.subTest(cpf=cpf), self.assertRaises(ValueError):
                normalizar_cpf(cpf)
        with self.assertRaises(ValueError):
            Cliente(self.cliente.cpf, "", "99")

    def test_contrato_abstrato_e_tipos_por_categoria(self):
        with self.assertRaises(TypeError):
            VariacaoProduto(self.blusa, "BL-M", {})
        self.assertIsInstance(self.grade, VariacaoGrade)
        with self.assertRaises(ValueError):
            VariacaoProduto.criar(self.blusa, "BL-G", {"tamanho": "G"})
        self.assertFalse(self.grade.verificar_validade(date.today()))

    def test_alterar_copia_dos_atributos_preserva_a_grade(self):
        copia = self.grade.atributos
        copia["cor"] = "verde"
        self.assertEqual(self.grade.atributos["cor"], "Azul")
        with self.assertRaises(AttributeError):
            self.grade.disponivel = -1

    def test_minimo_no_limite_e_supressao_para_inativo(self):
        self.assertFalse(self.grade.alerta_minimo)
        self.grade.atualizar_saldo(-2)
        self.assertTrue(self.grade.alerta_minimo)
        self.grade.atualizar_saldo(1)
        self.assertFalse(self.grade.alerta_minimo)
        produto = Produto("Coleção anterior", "roupa", 10, ativo=False)
        linha = VariacaoProduto.criar(produto, "ANT", {"tamanho": "M", "cor": "Azul"})
        self.assertFalse(linha.alerta_minimo)
        with self.assertRaises(ValueError):
            linha.reservar(1)

    def test_reserva_e_conciliacao_movem_apenas_pecas_corretas(self):
        self.grade.reservar(3)
        self.assertEqual((self.grade.disponivel, self.grade.transitorio), (1, 3))
        with self.assertRaises(ValueError):
            self.grade.conciliar(3, 4)
        self.assertEqual(self.grade.conciliar(3, 1), 2)
        self.assertEqual((self.grade.disponivel, self.grade.transitorio), (2, 0))

    def test_saldo_recusa_quantidades_invalidas_sem_alteracao(self):
        for valor in (0, -1, True, 1.5, 5):
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                self.grade.reservar(valor)
        self.assertEqual((self.grade.disponivel, self.grade.transitorio), (4, 0))

    def test_lote_de_perfume_no_limite_configurado(self):
        produto = Produto("Essência", "perfume", 100)
        linha = VariacaoProduto.criar(produto, "P1", {"volumetria": "50", "validade": "2026-03-02"},
                                      disponivel=1)
        self.assertIsInstance(linha, VariacaoPerfume)
        self.assertTrue(linha.verificar_validade(date(2026, 1, 1)))
        self.assertFalse(linha.verificar_validade(date(2026, 1, 1), 59))
        linha.vender(1)
        self.assertFalse(linha.verificar_validade(date(2026, 1, 1)))
        with self.assertRaises(ValueError):
            VariacaoProduto.criar(produto, "P2", {"volumetria": 50, "validade": "2026-02-31"})

    def test_sacola_compoe_itens_conta_pecas_e_conserva_cliente(self):
        sacola = SacolaCondicional(self.cliente, self.itens, self.hora)
        self.itens.clear()
        self.assertEqual(len(sacola), 3)
        self.assertIs(sacola.cliente, self.cliente)
        self.assertEqual(sacola.conciliar_retorno({"BL-M": 1}), {"BL-M": 1, "BL-P": 1})
        for devolvidos in ({"OUTRO": 1}, {"BL-P": 2}, {"BL-M": -1}):
            with self.subTest(devolvidos=devolvidos), self.assertRaises(ValueError):
                sacola.conciliar_retorno(devolvidos)

    def test_sacola_atrasa_apenas_depois_de_48h_se_aberta(self):
        sacola = SacolaCondicional(self.cliente, self.itens, self.hora)
        depois = self.hora + timedelta(hours=48, seconds=1)
        self.assertFalse(sacola.is_atrasada_48h(sacola.prazo))
        self.assertTrue(sacola.is_atrasada_48h(depois))
        fechada = SacolaCondicional(self.cliente, self.itens, self.hora, fechada=True)
        self.assertFalse(fechada.is_atrasada_48h(depois))
        with self.assertRaises(ValueError):
            fechada.conciliar_retorno({})

    def test_venda_total_preserva_preco_e_historico_por_cpf(self):
        itens = [ItemVenda("BL-M", 2, self.blusa.preco)]
        venda = Venda(itens, self.hora, self.cliente.cpf)
        anonima = Venda(itens, self.hora)
        self.assertEqual(venda.total, Decimal("159.80"))
        self.assertEqual(self.cliente.consultar_historico([venda, anonima]), (venda,))
        venda.confirmar_baixa({"BL-M": self.grade})
        self.assertEqual(self.grade.disponivel, 2)

    def test_venda_com_linha_invalida_preserva_primeira(self):
        venda = Venda([ItemVenda("BL-M", 2, 79), ItemVenda("INEXISTENTE", 1, 1)], self.hora)
        with self.assertRaises(ValueError):
            venda.confirmar_baixa({"BL-M": self.grade})
        self.assertEqual(self.grade.disponivel, 4)

    def test_garantia_preserva_banho_e_inclui_ultimo_dia(self):
        produto = Produto("Anel", "semijoia", 89)
        linha = VariacaoProduto.criar(produto, "AN", {"banho": "ródio", "garantia_dias": 30})
        self.assertIsInstance(linha, VariacaoSemijoia)
        cert = CertificadoGarantia.emitir(linha, self.cliente.cpf, self.hora)
        self.assertEqual((cert.banho, cert.descricao), ("ródio", "Anel"))
        self.assertTrue(cert.validar_cobertura(date(2026, 12, 1)))
        self.assertFalse(cert.validar_cobertura(date(2026, 12, 2)))
        with self.assertRaises(ValueError):
            CertificadoGarantia.emitir(self.grade, self.cliente.cpf, self.hora)

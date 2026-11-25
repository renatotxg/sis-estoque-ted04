"""Regras da RM Store exercitadas pela mesma API que atende à aplicação."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from sistema.estoque import Estoque


CPF = "52998224725"
CLIENTE = (CPF, "Cliente de teste", "99999999999")


class TestEstoque(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.banco = Path(pasta.name) / "loja.sqlite"
        self.agora = datetime(2026, 11, 10, 9, tzinfo=timezone.utc)
        self.loja = Estoque(self.banco, relogio=lambda: self.agora)

    def roupa(self, sku="CAM-M", quantidade=5, minimo=2):
        self.loja.cadastrar(sku, "Camisa de linho", "roupa", 89.90, minimo,
                            quantidade, {"tamanho": "M", "cor": "Azul"}, "estoquista")

    def semijoia(self):
        self.loja.cadastrar("BR-01", "Brinco", "semijoia", 59.90, 0, 4,
                            {"banho": "ouro 18k", "garantia_dias": 90}, "estoquista")

    def saldos(self, sku):
        item, = self.loja.consultar(sku)
        return item["disponivel"], item["transitorio"]

    def test_busca_por_nome_sku_categoria_e_variacao(self):
        self.roupa()
        self.loja.adicionar_variacao("CAM-M", "CAM-G", 89.90, 2, 3,
                                     {"tamanho": "G", "cor": "Verde"}, "estoquista")
        for termo, esperados in (
            ("linho", {"CAM-M", "CAM-G"}), ("CAM-G", {"CAM-G"}),
            ("roupa", {"CAM-M", "CAM-G"}), ("Verde", {"CAM-G"}),
        ):
            with self.subTest(termo=termo):
                self.assertEqual({p["sku"] for p in self.loja.consultar(termo)}, esperados)
        self.loja.vender({"CAM-G": 2}, "caixa")
        self.assertEqual(self.saldos("CAM-M"), (5, 0))
        self.assertEqual(self.saldos("CAM-G"), (1, 0))

    def test_alerta_no_limite_some_com_reposicao_ou_inativacao(self):
        self.roupa(quantidade=2)
        self.assertEqual([p["sku"] for p in self.loja.alertas()["minimo"]], ["CAM-M"])
        self.loja.entrada("CAM-M", 1, "estoquista")
        self.assertEqual(self.loja.alertas()["minimo"], [])
        self.loja.vender({"CAM-M": 3}, "caixa")
        self.loja.editar("CAM-M", "Camisa de linho", 89.90, 2, False, "gestao")
        self.assertEqual(self.saldos("CAM-M"), (0, 0))
        self.assertEqual(self.loja.alertas()["minimo"], [])

    def test_entrada_persiste_saldo_e_responsavel_apos_reabertura(self):
        self.roupa()
        self.loja.entrada("CAM-M", 4, "conferente.teste")
        reaberta = Estoque(self.banco)
        self.assertEqual(reaberta.consultar("CAM-M")[0]["disponivel"], 9)
        eventos = [e for e in reaberta.historico() if e["responsavel"] == "conferente.teste"]
        self.assertEqual(len(eventos), 1)
        evento, = eventos
        self.assertEqual(evento["sku"], "CAM-M")
        self.assertEqual(evento["quantidade"], 4)
        self.assertEqual(datetime.fromisoformat(evento["data"]).date(), self.agora.date())

    def test_sku_duplicado_preserva_produto_e_saldo(self):
        self.roupa()
        with self.assertRaises(ValueError):
            self.roupa(quantidade=90)
        self.assertEqual(self.saldos("CAM-M"), (5, 0))

    def test_operacoes_invalidas_nao_deixam_venda_ou_reserva_parcial(self):
        self.roupa()
        self.semijoia()
        itens = {"CAM-M": 1, "BR-01": 5}
        with self.assertRaises(ValueError):
            self.loja.vender(itens, "caixa", *CLIENTE)
        with self.assertRaises(ValueError):
            self.loja.abrir_sacola(itens, *CLIENTE, "vendedora")
        self.assertEqual(self.saldos("CAM-M"), (5, 0))
        self.assertEqual(self.saldos("BR-01"), (4, 0))
        self.assertEqual(self.loja.sacolas(), [])
        self.assertEqual(self.loja.vendas(), [])
        self.assertEqual(self.loja.garantias(CPF), [])

    def test_sacola_exige_cpf_valido(self):
        self.roupa()
        for cpf in ("", "11111111111", "52998224726"):
            with self.subTest(cpf=cpf), self.assertRaises(ValueError):
                self.loja.abrir_sacola({"CAM-M": 1}, cpf, "Maria", CLIENTE[2], "vendedora")
        self.assertEqual(self.saldos("CAM-M"), (5, 0))

    def test_quantidade_invalida_nao_altera_estoque_nem_historico(self):
        self.roupa()
        historico_inicial = self.loja.historico()
        for quantidade in (0, -1, 1.5):
            with self.subTest(quantidade=quantidade):
                with self.assertRaises(ValueError):
                    self.loja.vender({"CAM-M": quantidade}, "caixa")
                with self.assertRaises(ValueError):
                    self.loja.entrada("CAM-M", quantidade, "estoquista")
        self.assertEqual(self.loja.historico(), historico_inicial)
        self.assertEqual(self.saldos("CAM-M"), (5, 0))

    def test_venda_nao_consume_unidades_em_transito(self):
        self.roupa(quantidade=3)
        sacola = self.loja.abrir_sacola({"CAM-M": 2}, *CLIENTE, "vendedora")
        with self.assertRaises(ValueError):
            self.loja.vender({"CAM-M": 2}, "caixa")
        self.loja.vender({"CAM-M": 1}, "caixa")
        self.assertEqual(self.saldos("CAM-M"), (0, 2))
        self.loja.conciliar(sacola, {"CAM-M": 1}, "caixa")
        self.assertEqual(self.saldos("CAM-M"), (1, 0))

    def test_alerta_somente_depois_de_48_horas_e_enquanto_aberta(self):
        self.roupa()
        sacola = self.loja.abrir_sacola({"CAM-M": 1}, *CLIENTE, "vendedora")
        self.agora += timedelta(hours=48)
        self.assertEqual(self.loja.alertas()["atrasadas"], [])
        self.agora += timedelta(seconds=1)
        self.assertEqual([s["id"] for s in self.loja.alertas()["atrasadas"]], [sacola])
        self.loja.conciliar(sacola, {"CAM-M": 1}, "caixa")
        self.assertEqual(self.loja.alertas()["atrasadas"], [])
        self.assertEqual(self.loja.vendas(), [])

    def test_sacola_mista_devolve_roupa_e_gera_venda_e_garantia_da_joia(self):
        self.roupa()
        self.semijoia()
        sacola = self.loja.abrir_sacola({"CAM-M": 2, "BR-01": 1}, *CLIENTE, "vendedora")
        self.assertEqual(self.saldos("CAM-M"), (3, 2))
        self.assertEqual(self.saldos("BR-01"), (3, 1))
        self.assertEqual(len(self.loja.itens_sacola(sacola)), 2)
        self.loja.conciliar(sacola, {"CAM-M": 2}, "caixa")
        self.assertEqual(self.saldos("CAM-M"), (5, 0))
        self.assertEqual(self.saldos("BR-01"), (3, 0))
        venda, = self.loja.vendas()
        self.assertEqual((venda["origem"], venda["sacola_id"]), ("condicional", sacola))
        retido, = self.loja.itens_venda(venda["id"])
        self.assertEqual((retido["sku"], retido["quantidade"]), ("BR-01", 1))
        self.assertEqual(len(self.loja.garantias(CPF)), 1)
        with self.assertRaises(ValueError):
            self.loja.conciliar(sacola, {}, "caixa")
        self.assertEqual(len(self.loja.vendas()), 1)
        self.assertEqual(len(self.loja.garantias(CPF)), 1)

    def test_devolucao_excessiva_mantem_reserva_aberta(self):
        self.roupa()
        sacola = self.loja.abrir_sacola({"CAM-M": 2}, *CLIENTE, "vendedora")
        with self.assertRaises(ValueError):
            self.loja.conciliar(sacola, {"CAM-M": 3}, "caixa")
        self.assertEqual(self.saldos("CAM-M"), (3, 2))
        self.assertEqual(self.loja.sacolas()[0]["status"], "aberta")
        self.assertEqual(self.loja.vendas(), [])

    def test_venda_de_semijoia_exige_cpf_e_emite_garantia_consultavel(self):
        self.semijoia()
        with self.assertRaises(ValueError):
            self.loja.vender({"BR-01": 1}, "caixa")
        self.assertEqual(self.saldos("BR-01"), (4, 0))
        self.loja.vender({"BR-01": 1}, "caixa", *CLIENTE)
        outro_cpf = "11144477735"
        self.loja.vender({"BR-01": 1}, "caixa", outro_cpf, "Outra cliente", "98999999999")
        certificado, = self.loja.garantias("529.982.247-25")
        self.assertEqual(certificado["cpf"], CPF)
        self.assertEqual([g["cpf"] for g in self.loja.garantias(outro_cpf)], [outro_cpf])
        self.assertIn("Brinco", certificado["descricao"])
        self.assertEqual(certificado["banho"].lower(), "ouro 18k")
        self.assertEqual(datetime.fromisoformat(certificado["compra"]).date(), self.agora.date())
        self.assertEqual(certificado["validade"], (self.agora + timedelta(days=90)).date().isoformat())

    def test_perfume_alerta_por_lote_e_antecedencia_escolhida(self):
        limite = (self.agora + timedelta(days=60)).date().isoformat()
        futuro = (self.agora + timedelta(days=61)).date().isoformat()
        self.loja.cadastrar("PF-50", "Essência", "perfume", 120, 0, 1,
                            {"volumetria": 50, "validade": limite}, "estoquista")
        self.loja.entrada("PF-50", 2, "estoquista", "LT-2", futuro)
        self.assertEqual(self.loja.alertas(59)["validade"], [])
        em_60 = self.loja.alertas()["validade"]
        self.assertEqual([l["validade"] for l in em_60], [limite])
        self.assertEqual({l["validade"] for l in self.loja.alertas(61)["validade"]}, {limite, futuro})
        sacola = self.loja.abrir_sacola({"PF-50": 3}, *CLIENTE, "vendedora")
        self.assertEqual(self.loja.alertas(61)["validade"], [])
        self.loja.conciliar(sacola, {"PF-50": 3}, "caixa")
        repostos = {l["validade"]: l["disponivel"] for l in self.loja.alertas(61)["validade"]}
        self.assertEqual(repostos, {limite: 1, futuro: 2})

    def test_duas_operadoras_disputam_a_ultima_unidade(self):
        self.roupa(quantidade=1)
        clientes = [Estoque(self.banco), Estoque(self.banco)]
        partida = Barrier(2)

        def confirmar(indice):
            partida.wait(timeout=5)
            try:
                clientes[indice].vender({"CAM-M": 1}, f"caixa{indice}")
            except ValueError:
                return "bloqueada"
            return "confirmada"

        with ThreadPoolExecutor(max_workers=2) as equipe:
            resultados = list(equipe.map(confirmar, range(2)))
        self.assertCountEqual(resultados, ["bloqueada", "confirmada"])
        self.assertEqual(self.saldos("CAM-M"), (0, 0))
        self.assertEqual(len(self.loja.vendas()), 1)

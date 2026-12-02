"""Telas e ações da loja. Cada operação confere a permissão no servidor."""

from datetime import datetime
from html import escape
from urllib.parse import urlencode

from .acesso import PERFIS
from .modelos import inteiro
from .webui import alerta, campo, escolha, formulario, grupo, link, tabela, texto, titulo


CATEGORIAS = {
    "roupa": "Roupa", "bolsa": "Bolsa ou mochila",
    "perfume": "Perfume", "semijoia": "Semijoia",
}
ATRIBUTOS = {
    "roupa": ("cor", "tamanho"), "bolsa": ("cor", "tamanho"),
    "perfume": ("volumetria", "validade"), "semijoia": ("banho", "garantia_dias"),
}
ROTULOS = {
    "cor": "Cor", "tamanho": "Tamanho", "volumetria": "Volume (ml)",
    "validade": "Validade", "banho": "Tipo de banho", "garantia_dias": "Garantia (dias)",
}
MENU = {
    "consulta": ("Consultar estoque", "consulta"),
    "abrir_sacola": ("Abrir sacola condicional", "abrir_sacola"),
    "sacolas": ("Devoluções e conciliações", "devolver"),
    "venda": ("Registrar venda", "venda"),
    "catalogo": ("Cadastrar produto ou variação", "catalogo"),
    "editar": ("Editar catálogo", "catalogo"),
    "entrada": ("Receber mercadoria", "entrada"),
    "garantias": ("Consultar garantias", "garantias"),
    "validade": ("Validade dos lotes", "validade"),
    "compras": ("Reposição e giro", "reposicao"),
    "auditoria": ("Histórico de movimentações", "auditoria"),
    "usuarios": ("Contas da equipe", "usuarios"),
}


def _consulta(tela, conteudo, botao):
    return (f'<form method="get" action="/"><input type="hidden" name="tela" '
            f'value="{escape(tela, quote=True)}">{conteudo}<button>{escape(botao)}</button></form>')


def _vinculo(rotulo, tela, **parametros):
    return link(rotulo, tela + "&" + urlencode(parametros))


def _lista(dados, colunas, vazio="Nenhum registro encontrado."):
    if not dados:
        return texto(vazio)
    return tabela(list(colunas.values()), [[r.get(k, "") for k in colunas] for r in dados])


def _data(valor):
    if not valor:
        return ""
    momento = datetime.fromisoformat(str(valor))
    if momento.tzinfo:
        momento = momento.astimezone()
    return momento.strftime("%d/%m/%Y %H:%M")


def _variacao(estoque, sku):
    for item in estoque.consultar(sku):
        if item["sku"] == sku.strip().upper():
            return item
    raise ValueError("Variação não encontrada.")


def _painel(usuario, estoque):
    alertas = estoque.alertas()
    avisos = []
    grupos = [("minimo", "variações no estoque mínimo", "atencao")]
    if usuario.pode("devolver"):
        abertas = sum(s["status"] == "aberta" for s in estoque.sacolas())
        avisos.append(texto(f"Sacolas em aberto: {abertas}"))
        grupos.append(("atrasadas", "sacolas com mais de 48 horas", "critico"))
    if usuario.pode("validade"):
        grupos.append(("validade", "lotes vencidos ou com validade em até 60 dias", "atencao"))
    for chave, rotulo, nivel in grupos:
        total = len(alertas[chave])
        avisos.append(alerta(f"{total} {rotulo}", nivel if total else "normal"))
    links = [link(rotulo, tela) for tela, (rotulo, permissao) in MENU.items()
             if usuario.pode(permissao)]
    return titulo("Painel da RM Store") + grupo("".join(links)) + "".join(avisos)


def _inventario(campos, estoque):
    termo = campos.get("termo", "")
    registros = estoque.consultar(termo)
    hoje = estoque._agora().date().isoformat()

    avisos_validade = {}

    for lote in estoque.alertas()["validade"]:
        sku = lote["sku"]

        if sku not in avisos_validade:
            if lote["validade"] < hoje:
                avisos_validade[sku] = "⚠ Vencido"
            elif lote["validade"] == hoje:
                avisos_validade[sku] = "⚠ Vence hoje"
            else:
                avisos_validade[sku] = "⚠ Validade próxima"

    linhas = []

    for item in registros:
        attrs = " · ".join(
            f"{ROTULOS.get(k, k)} {v}"
            for k, v in item["atributos"].items()
        )

        preco = f"R$ {float(item['preco']):.2f}".replace(".", ",")

        avisos = []

        if item["sku"] in avisos_validade:
            avisos.append(avisos_validade[item["sku"]])

        if item["disponivel"] <= item["minimo"]:
            avisos.append("⚠ Reposição")

        if not item["ativo"]:
            estado = "Inativo"
        else:
            estado = " · ".join(avisos) or "✓ Normal"

        linhas.append([
            item["sku"],
            item["nome"],
            CATEGORIAS[item["categoria"]],
            attrs,
            preco,
            item["disponivel"],
            item["transitorio"],
            item["minimo"],
            estado
        ])

    busca = _consulta(
        "consulta",
        campo("termo", "Nome, SKU, categoria ou variação", termo),
        "Buscar"
    )

    return titulo("Consulta de estoque") + busca + (
        tabela(
            ["SKU", "Produto", "Categoria", "Variação",
             "Preço", "Loja", "Em trânsito", "Mínimo", "Situação"],
            linhas
        ) if linhas else texto("Nenhum produto corresponde à busca.")
    )


def _entrada(campos, estoque):
    sku = campos.get("sku", "")
    busca = _consulta("entrada", campo("sku", "SKU ou código de barras", sku, obrigatorio=True),
                      "Selecionar variação")
    if not sku:
        return titulo("Entrada de mercadoria") + busca
    item = _variacao(estoque, sku)
    sku = item["sku"]
    dados = _oculto("sku", sku) + campo("quantidade", "Quantidade recebida", "1", "number", True)
    if item["categoria"] == "perfume":
        dados += campo("lote", "Código do lote", obrigatorio=True)
        dados += campo("validade", "Validade do lote", tipo="date", obrigatorio=True)
    return (titulo("Entrada de mercadoria") + busca + texto(f"{item['nome']} · {sku}")
            + formulario("entrada", dados, "Confirmar entrada"))


def _oculto(nome, valor):
    return f'<input type="hidden" name="{escape(nome, quote=True)}" value="{escape(str(valor), quote=True)}">'


def _catalogo(campos, usuario, estoque):
    base = campos.get("base", "").strip()
    categoria = campos.get("categoria", "")
    if base:
        produto = _variacao(estoque, base)
        categoria = produto["categoria"]
    cabecalho = titulo("Catálogo")
    if categoria not in CATEGORIAS:
        opcoes = "".join(_vinculo(rotulo, "catalogo", categoria=cat) for cat, rotulo in CATEGORIAS.items())
        return (cabecalho + texto("Novo produto — escolha a categoria.") + grupo(opcoes)
                + _consulta("catalogo", campo("base", "SKU existente para adicionar uma variação",
                                              obrigatorio=True), "Adicionar variação"))
    dados = _oculto("categoria", categoria)
    if base:
        dados += _oculto("base", base)
        cabecalho += texto(f"Nova variação de {produto['nome']} ({base})")
    else:
        cabecalho += texto(f"Novo produto · {CATEGORIAS[categoria]}")
        dados += campo("nome", "Nome do produto", obrigatorio=True)
    dados += campo("sku", "SKU único da variação ou código de barras", obrigatorio=True)
    dados += campo("preco", "Preço unitário (R$)", obrigatorio=True)
    dados += campo("quantidade", "Quantidade inicial", "0", "number", True)
    if usuario.pode("minimo"):
        dados += campo("minimo", "Estoque mínimo", "0", "number", True)
    for chave in ATRIBUTOS[categoria]:
        tipo = {"validade": "date", "volumetria": "number", "garantia_dias": "number"}.get(chave, "text")
        dados += campo(chave, ROTULOS[chave], tipo=tipo, obrigatorio=True)
    return cabecalho + formulario("catalogo", dados, "Salvar cadastro")


def _editar(campos, usuario, estoque):
    sku = campos.get("sku", "")
    busca = _consulta("editar", campo("sku", "SKU ou código de barras", sku, obrigatorio=True),
                      "Abrir cadastro")
    conteudo = titulo("Editar catálogo") + busca
    if not sku:
        return conteudo
    item = _variacao(estoque, sku)
    dados = _oculto("sku", sku) + campo("nome", "Nome do produto", item["nome"], obrigatorio=True)
    dados += escolha("ativo", "Situação do produto", {"1": "Ativo", "0": "Inativo"},
                     "1" if item["ativo"] else "0")
    dados += campo("preco", "Preço da variação (R$)", item["preco"], obrigatorio=True)
    if usuario.pode("minimo"):
        dados += campo("minimo", "Estoque mínimo da variação", item["minimo"], "number", True)
    for chave in ATRIBUTOS[item["categoria"]]:
        valor = item["atributos"][chave]
        if chave == "validade":
            dados += texto(f"Validade do lote inicial: {valor}")
        else:
            tipo = "number" if chave in ("volumetria", "garantia_dias") else "text"
            dados += campo(chave, ROTULOS[chave], valor, tipo, True)
    return conteudo + texto("O nome e a situação se aplicam a todas as variações do produto.") + formulario(
        "editar", dados, "Salvar alterações")


def _itens_envio():
    return ('<label>Itens da operação<textarea name="itens" rows="4" required '
            'placeholder="CAM-AZ-M&#10;CAM-PT-G;2"></textarea></label>'
            + texto("Digite ou bipe um SKU por linha. Para várias unidades, use SKU;quantidade."))


def _ler_itens(valor):
    itens = {}
    for linha in valor.splitlines():
        if not linha.strip():
            continue
        sku, separador, quantidade = linha.strip().partition(";")
        sku = sku.strip()
        if not sku:
            raise ValueError("Informe o SKU em cada linha.")
        q = inteiro(quantidade if separador else 1, "Quantidade", 1)
        itens[sku] = itens.get(sku, 0) + q
    if not itens:
        raise ValueError("Informe pelo menos um item.")
    return itens


def _saida(tela):
    sacola = tela == "abrir_sacola"
    dados = campo("cpf", "CPF do cliente", obrigatorio=sacola)
    if sacola:
        dados += campo("nome", "Nome do cliente", obrigatorio=True)
        dados += campo("telefone", "Telefone", tipo="tel", obrigatorio=True)
    dados += _itens_envio()
    if sacola:
        dados += campo("observacao", "Observação (opcional)")
    detalhe = "" if sacola else texto("Para vender semijoias, informe o CPF do cliente para a garantia.")
    return titulo(MENU[tela][0]) + detalhe + formulario(tela, dados, "Confirmar retirada" if sacola else "Confirmar venda")


def _retornos(campos, usuario, estoque):
    conteudo = titulo("Sacolas condicionais")
    sacolas = estoque.sacolas()
    atrasadas = {s["id"] for s in estoque.alertas()["atrasadas"]}
    resumo = []
    for s in sacolas:
        estado = "⚠ Atrasada" if s["id"] in atrasadas else s["status"].capitalize()
        resumo.append([s["id"], s["nome"], _data(s["abertura"]), estado])
    conteudo += tabela(["Nº", "Cliente", "Retirada", "Situação"], resumo) if resumo else texto("Nenhuma sacola registrada.")
    abertas = {str(s["id"]): f"#{s['id']} · {s['nome']}" for s in sacolas if s["status"] == "aberta"}
    if not abertas:
        return conteudo
    selecionada = campos.get("id", "")
    conteudo += _consulta("sacolas", escolha("id", "Sacola em aberto", abertas, selecionada), "Preparar retorno")
    if selecionada not in abertas:
        return conteudo
    selecionada_info = next(s for s in sacolas if str(s["id"]) == selecionada)
    if selecionada_info.get("observacao"):
        conteudo += texto(f"Observação: {selecionada_info['observacao']}")
    itens = estoque.itens_sacola(int(selecionada))
    dados = _oculto("id", selecionada)
    conteudo += titulo(f"Retorno da sacola #{selecionada}") + _lista(itens, {"sku": "SKU", "quantidade": "Retirados"})
    conteudo += formulario("devolver", dados, "Confirmar devolução de todas as peças")
    if usuario.pode("conciliar"):
        for i in itens:
            dados += campo(f"ret_{i['sku']}", f"{i['sku']} · devolvidos de {i['quantidade']}",
                           i["quantidade"], "number", True)
        conteudo += texto("Informe quantas unidades voltaram. As que ficaram com o cliente viram uma venda.")
        conteudo += formulario("conciliar", dados, "Confirmar devoluções e vender peças retidas")
    return conteudo


def _garantias(campos, estoque):
    cpf = campos.get("cpf", "").strip()
    conteudo = titulo("Certificados de garantia") + _consulta(
        "garantias", campo("cpf", "CPF do cliente", cpf, obrigatorio=True), "Consultar certificados")
    if cpf:
        certificados = estoque.garantias(cpf)
        if not certificados:
            return conteudo + texto("Nenhuma garantia vinculada a este CPF.")
        for g in certificados:
            conteudo += grupo(titulo(f"Certificado nº {g['id']}") + texto(g["descricao"])
                              + texto(f"CPF {g['cpf']} · Venda nº {g['venda_id']} · SKU {g['sku']}")
                              + texto(f"Banho {g['banho']} · Quantidade {g['quantidade']}")
                              + texto(f"Compra em {g['compra'][:10]} · Cobertura até {g['validade'][:10]}"))
    return conteudo


def _validade(campos, estoque):
    dias = inteiro(campos.get("dias", "60"), "Antecedência")
    if dias > 36500:
        raise ValueError("Escolha um intervalo de até 36.500 dias.")
    busca = _consulta("validade", campo("dias", "Dias de antecedência", dias, "number", True), "Atualizar período")
    lotes = estoque.alertas(dias)["validade"]
    return (titulo("Validade dos lotes") + busca
            + _lista(lotes, {"sku": "SKU", "nome": "Perfume", "lote": "Lote", "validade": "Validade",
                             "disponivel": "Unidades na loja"}, "Nenhum lote em alerta neste período."))


def _compras(campos, estoque):
    dados = estoque.alertas()["minimo"]
    dias = inteiro(campos.get("dias", "30"), "Dias", 1)
    if dias > 36500:
        raise ValueError("Escolha um intervalo de até 36.500 dias.")
    return (titulo("Reposição por variação")
            + _lista(dados, {"sku": "SKU", "nome": "Produto", "disponivel": "Disponível", "minimo": "Mínimo"},
                     "Todos os itens ativos estão acima do estoque mínimo.")
            + '<p><a href="/reposicao.csv" download>Baixar lista de reposição em CSV</a></p>'
            + titulo("Giro de mercadorias")
            + _consulta("compras", campo("dias", "Últimos dias", dias, "number", True), "Consultar giro")
            + _lista(estoque.giro(dias), {"sku": "SKU", "nome": "Produto", "vendido": "Unidades vendidas"}))


def _usuarios(usuario, acesso):
    contas = acesso.listar_usuarios(usuario)
    dados = campo("nome", "Nome completo", obrigatorio=True) + campo("login", "Login", obrigatorio=True)
    dados += escolha("perfil", "Perfil de acesso", PERFIS, "vendas")
    dados += campo("senha", "Senha inicial (mínimo de 8 caracteres)", tipo="password", obrigatorio=True)
    return (titulo("Contas da equipe") + tabela(["Nome", "Login", "Perfil"],
            [[c.nome, c.login, PERFIS[c.perfil]] for c in contas])
            + formulario("usuarios", dados, "Criar conta"))


def pagina(tela, campos, usuario, estoque, acesso, mensagem=""):
    """Seleciona a tela e verifica a permissão antes de consultar os dados."""
    if tela == "inicio":
        return (alerta(mensagem) if mensagem else "") + _painel(usuario, estoque)
    if tela not in MENU:
        raise ValueError("Tela desconhecida.")
    usuario.exigir(MENU[tela][1])
    telas = {
        "consulta": lambda: _inventario(campos, estoque),
        "entrada": lambda: _entrada(campos, estoque),
        "catalogo": lambda: _catalogo(campos, usuario, estoque),
        "editar": lambda: _editar(campos, usuario, estoque),
        "venda": lambda: _saida("venda"),
        "abrir_sacola": lambda: _saida("abrir_sacola"),
        "sacolas": lambda: _retornos(campos, usuario, estoque),
        "compras": lambda: _compras(campos, estoque),
        "validade": lambda: _validade(campos, estoque),
        "garantias": lambda: _garantias(campos, estoque),
        "usuarios": lambda: _usuarios(usuario, acesso),
        "auditoria": lambda: titulo("Histórico de movimentações") + _lista(
            estoque.historico(), {"data": "Data e hora", "acao": "Operação", "sku": "SKU",
                                  "quantidade": "Quantidade", "responsavel": "Responsável"}),
    }
    return link("Voltar ao painel", "inicio") + (alerta(mensagem) if mensagem else "") + telas[tela]()


def acao(nome, campos, usuario, estoque, acesso):
    """Executa uma operação de escrita. O responsável sempre vem da sessão."""
    permitidas = {"catalogo", "editar", "entrada", "venda", "abrir_sacola", "conciliar", "devolver", "usuarios"}
    if nome not in permitidas:
        raise ValueError("Operação desconhecida.")
    usuario.exigir("catalogo" if nome == "editar" else nome)
    def valor(chave):
        return campos.get(chave, "").strip()
    login = usuario.login
    if nome == "catalogo":
        base = valor("base")
        categoria = _variacao(estoque, base)["categoria"] if base else valor("categoria")
        if categoria not in ATRIBUTOS:
            raise ValueError("Escolha uma categoria válida.")
        atributos = {chave: valor(chave) for chave in ATRIBUTOS[categoria]}
        minimo = inteiro(valor("minimo"), "Estoque mínimo") if usuario.pode("minimo") else 0
        parametros = (valor("preco"), minimo, inteiro(valor("quantidade"), "Quantidade inicial"), atributos, login)
        if base:
            estoque.adicionar_variacao(base, valor("sku"), *parametros)
        else:
            estoque.cadastrar(valor("sku"), valor("nome"), categoria, *parametros)
        return "consulta", "Cadastro salvo. A variação já pode ser consultada pelo SKU."
    if nome == "editar":
        item = _variacao(estoque, valor("sku"))
        minimo = inteiro(valor("minimo"), "Estoque mínimo") if usuario.pode("minimo") else None
        if valor("ativo") not in ("0", "1"):
            raise ValueError("Selecione a situação do produto.")
        atributos = {k: (v if k == "validade" else valor(k)) for k, v in item["atributos"].items()}
        estoque.editar(item["sku"], valor("nome"), valor("preco"), minimo, valor("ativo") == "1", login, atributos)
        return "consulta", "Cadastro atualizado."
    if nome == "entrada":
        quantidade = inteiro(valor("quantidade"), "Quantidade recebida", 1)
        estoque.entrada(valor("sku"), quantidade, login, valor("lote"), valor("validade"))
        return "consulta", "Entrada registrada no estoque."
    if nome in ("venda", "abrir_sacola"):
        itens = _ler_itens(valor("itens"))
        cliente = (valor("cpf"), valor("nome"), valor("telefone"))
        if nome == "venda":
            numero = estoque.vender(itens, login, *cliente)
            return "inicio", f"Venda nº {numero} confirmada."
        numero = estoque.abrir_sacola(itens, *cliente, login, observacao=valor("observacao"))
        return "inicio", f"Sacola nº {numero} aberta. Os itens estão em trânsito."
    if nome in ("conciliar", "devolver"):
        numero = inteiro(valor("id"), "Número da sacola", 1)
        itens = estoque.itens_sacola(numero)
        if nome == "devolver":
            devolvidos = {item["sku"]: item["quantidade"] for item in itens}
        else:
            devolvidos = {item["sku"]: inteiro(valor("ret_" + item["sku"]), "Unidades devolvidas")
                          for item in itens}
        estoque.conciliar(numero, devolvidos, login)
        return "sacolas", f"Retorno da sacola nº {numero} registrado."
    acesso.cadastrar_usuario(usuario, valor("login"), valor("nome"), valor("perfil"), campos.get("senha", ""))
    return "usuarios", "Conta criada."

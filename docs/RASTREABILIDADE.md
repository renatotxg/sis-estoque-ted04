# Da TED 03 à implementação

A referência é a [SRS original](TED03_SRS_SIS_Estoque.pdf). A seção 7 descreve os 11 requisitos funcionais, a seção 8 reúne os requisitos de qualidade e a Figura 3, na página 13 do PDF, mostra as seis classes de domínio. A [ata](Ata_Validacao.pdf) acompanha a especificação. A numeração a seguir conserva os identificadores da equipe.

## Requisitos funcionais, regras e evidências

Os métodos abaixo pertencem a `Estoque`, em `sistema/estoque.py`. Os nomes dos testes podem ser procurados na saída do comando do README.

| Requisito e aceite | Como observar no sistema | Evidência automatizada |
| --- | --- | --- |
| RF-01 · CA-01 | `cadastrar` cria produto e primeira variação na mesma transação. `editar` altera cadastro e inativa o produto mantendo histórico. | `test_sku_duplicado_preserva_produto_e_saldo` e `test_alerta_no_limite_some_com_reposicao_ou_inativacao` |
| RF-02 · RN-03 · CA-01 | `adicionar_variacao` liga um SKU ao produto. A categoria determina os campos obrigatórios. | `test_contrato_abstrato_e_tipos_por_categoria` |
| RF-03 · RN-03 · CA-01 | `consultar` pesquisa nome, SKU, categoria e valores da grade e devolve os dois saldos. | `test_busca_por_nome_sku_categoria_e_variacao` |
| RF-04 · RN-01/02 · CA-02 | `alertas` inclui variação com disponível igual ou inferior ao mínimo e produto ativo. | `test_alerta_no_limite_some_com_reposicao_ou_inativacao` |
| RF-05 · RN-03/04 · CA-03 | `vender` baixa apenas o SKU escolhido e desfaz a transação inteira se uma linha falhar. | `test_operacoes_invalidas_nao_deixam_venda_ou_reserva_parcial` |
| RF-06 · RN-05/08 · CA-04 | `abrir_sacola` exige cliente e transfere peças ao transitório. | `test_sacola_exige_cpf_valido` e `test_venda_nao_consume_unidades_em_transito` |
| RF-07 · RN-06 · CA-05 | `alertas` compara o instante da retirada com o relógio. Só sacolas abertas há mais de 48 h entram no alerta. | `test_alerta_somente_depois_de_48_horas_e_enquanto_aberta` |
| RF-08 · RN-07 · CA-06 | `conciliar` repõe as devolvidas e vende as peças retidas pelo preço registrado na retirada. | `test_sacola_mista_devolve_roupa_e_gera_venda_e_garantia_da_joia` |
| RF-09 · CA-07 | `entrada` registra o lote e a validade. `alertas(dias)` lista lotes com saldo vencidos ou a vencer até a data-limite. A janela padrão é 60 dias. | `test_perfume_alerta_por_lote_e_antecedencia_escolhida` |
| RF-10 · RN-08 · CA-08 | Venda direta ou condicional de semijoia gera certificado por linha de venda, com quantidade, CPF, peça, banho, compra e validade. `garantias` permite a consulta. | `test_venda_de_semijoia_exige_cpf_e_emite_garantia_consultavel` |
| RF-11 · RN-03 · CA-01 | `entrada` repõe o SKU e grava quantidade, instante e login da sessão. | `test_entrada_persiste_saldo_e_responsavel_apos_reabertura` |

**RN-09.** A tela de compras mostra giro por período e exporta os itens para reposição em CSV. A decisão sobre quantidade a comprar e a negociação com o fornecedor ficam com a gerência. O teste `test_consulta_escapada_e_exportacao_da_lista` verifica a exportação.

## Figura 3 e classes em Python

| Classe da Figura 3 | Atributos e operações representados | Ligação e multiplicidade |
| --- | --- | --- |
| Produto | Identificador, nome, categoria, estado e mínimo. `verificar_alerta_minimo` aplica a condição do alerta. | Um produto possui uma ou mais variações. O cadastro cria a primeira e a chave `produto_id` liga as demais. |
| VariacaoProduto | SKU, atributos da categoria, mínimo, preço e saldos. `atualizar_saldo`, `verificar_validade`, reserva e conciliação. | Cada variação referencia um produto. Pode participar de várias vendas e sacolas, identificada pelo SKU em cada linha. |
| Cliente | CPF normalizado, nome, telefone e `consultar_historico`. | Cada sacola tem um cliente. O cliente pode ter várias sacolas e vendas. Na venda direta a identificação é opcional, salvo para a garantia. |
| SacolaCondicional | Identificador, retirada, situação, observação. `calcular_tempo_aberto`, `is_atrasada_48h` e `conciliar_retorno`. | A sacola reúne um cliente e uma ou mais linhas `ItemSacola`. Cada linha referencia uma variação. |
| Venda | Identificador, instante, origem, CPF opcional e `total`. `confirmar_baixa` valida todos os itens antes de baixar o estoque. | Uma venda contém uma ou mais linhas `ItemVenda`. Pode gerar zero ou mais certificados. |
| CertificadoGarantia | Código, CPF, peça, banho, emissão e validade. `validar_cobertura` inclui o último dia. | Cada registro de certificado referencia uma venda. Os dados da peça vendidos são copiados para o certificado na emissão. |

### Decisões tomadas ao implementar o diagrama

- **Identidade e valores monetários.** O SKU identifica a variação no banco. O preço efetivo fica no registro dessa variação e é passado ao objeto `Produto` ao reconstruir o domínio. As linhas da operação conservam quantidade e preço. O domínio usa `Decimal` e o SQLite conserva a representação decimal em texto.
- **Mínimo por variação.** A figura apresenta o mínimo em Produto. A premissa P-01 especifica ajuste por variação. O domínio aceita o padrão do produto e a aplicação persiste o limite efetivo por SKU.
- **Herança e abstração.** As ligações da Figura 3 são associações. Para implementar RF-02, `VariacaoProduto` define o método abstrato `validar_atributos`. `VariacaoGrade`, `VariacaoPerfume` e `VariacaoSemijoia` implementam esse método. A criação usa o mesmo contrato para todas as categorias.
- **Relacionamentos e ciclo de vida.** Uma venda e uma sacola compõem suas respectivas linhas. A variação referenciada já existe no catálogo e pode participar de outras operações. A inativação mantém essas referências históricas. Lotes, linhas, usuários e movimentações detalham a persistência exigida pela SRS.
- **Métodos especiais.** `str(variacao)` mostra SKU e nome. `len(sacola)` soma as quantidades físicas, inclusive quando várias unidades compartilham o mesmo SKU.
- **Rotação dos lotes.** Em uma saída, o sistema consome primeiro o lote com validade mais próxima. Ao devolver parte de uma retirada com vários lotes, recompõe os lotes reservados de modo que as peças vendidas sejam as de vencimento mais próximo. É uma convenção operacional, pois a SRS não define a escolha de lote na conciliação.

## Qualidade e validação em laboratório

| Requisito | Implementação e verificação |
| --- | --- |
| RNF-01 · até quatro cliques | No painel autenticado, clique em abrir sacola, clique no CPF, percorra os campos com Tab e confirme a retirada. O [roteiro](ROTEIRO.md) permite reproduzir esse percurso com três cliques e digitação. |
| RNF-02 · responsividade | Os formulários se reorganizam em telas estreitas e tabelas têm rolagem horizontal. Validar no laboratório em 1366 × 768 e em celular na vertical. |
| RNF-03 · acessibilidade | Os avisos do painel combinam cor, símbolo, rótulo e contagem. Verifique os estados Normal, Atenção e Crítico. |
| RNF-04 · menos de dois segundos | Medir na rede do laboratório o tempo entre confirmar a consulta, venda ou navegação e visualizar o resultado. A duração da suíte de testes não mede essa latência. |
| RNF-05 · atomicidade | `Banco.transacao` usa `BEGIN IMMEDIATE` antes de consultar e alterar saldos. O teste `test_duas_operadoras_disputam_a_ultima_unidade` confirma que apenas uma venda vence a disputa. |
| RNF-06 · acesso e auditoria | Autenticação individual, permissões conferidas no servidor e responsável gravado nas movimentações. `tests/test_acesso.py` e `tests/test_http.py` verificam autenticação e restrições inclusive no acesso direto às rotas. |
| RNF-07 · navegador | O servidor Python gera e entrega páginas web. O acesso pelo celular usa a rede do laboratório conforme o README. A compatibilidade visual entre navegadores e o uso do leitor físico dependem dos dispositivos disponíveis. |

O leitor de código de barras pode atuar como teclado com sufixo Enter. Na venda e na retirada, cada bip insere um SKU em uma linha. O teste `test_leitor_repetido_e_conciliacao_no_caixa` exercita o processamento das linhas e o fechamento da operação.

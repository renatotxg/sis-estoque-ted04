# Uma sacola, do balcão à garantia

Faça o primeiro ensaio em uma base recém-criada com `python preparar.py`. Entre como `admin` para percorrer todas as telas. O cenário usa dados fictícios. Uma cliente leva uma camisa e um brinco para provar. Ela devolve a camisa e compra o brinco.

## 1. Descobrir o saldo inicial

Abra **Consultar estoque**. Busque `CAM-M` (camisa azul M) e depois `BR-01` (brinco de argola). A camisa começa com 5 unidades disponíveis e o brinco com 4. Ambos começam com zero em trânsito. A camisa verde G é outro SKU, `CAM-G`, e começa com 2.

## 2. Reservar duas peças

No painel, clique em **Abrir sacola condicional**. Clique no CPF, digite `529.982.247-25` e use **Tab** para avançar. Preencha o nome `Cliente Demonstração`, o telefone `99999999999` e os itens abaixo, um por linha. Clique em **Confirmar retirada**. Anote o número da sacola.

```text
CAM-M
BR-01
```

Cada linha vale uma unidade. Para retirar duas camisas iguais, por exemplo, a linha seria `CAM-M;2`. Volte à consulta e compare os saldos.

| Momento | CAM-M loja / trânsito | BR-01 loja / trânsito | CAM-G loja / trânsito |
| --- | --- | --- | --- |
| Antes da retirada | 5 / 0 | 4 / 0 | 2 / 0 |
| Após abrir a sacola | 4 / 1 | 3 / 1 | 2 / 0 |
| Após devolver a camisa e vender o brinco | 5 / 0 | 3 / 0 | 2 / 0 |

## 3. Fechar a sacola

Abra **Devoluções e conciliações**, selecione a sacola e clique em **Preparar retorno**. No formulário de fechamento por item, preencha os campos de **quantidades devolvidas** com **1 para CAM-M e 0 para BR-01**. Clique em **Confirmar devoluções e vender peças retidas**. A camisa volta ao balcão. O brinco sai do trânsito e gera uma venda de R$ 59,90. A retirada já havia reduzido o disponível, então a venda da peça retida só precisa encerrar a reserva.

Em **Consultar garantias**, pesquise o CPF usado na abertura. Mostre o certificado com peça, banho, data da compra e validade. O prazo de 90 dias foi escolhido para esse produto de demonstração. Pare o servidor, abra-o novamente e consulte o mesmo CPF para demonstrar a persistência.

## 4. Mostrar os alertas e uma operação recusada

- **Estoque mínimo.** A camisa `CAM-G` inicia com 2 unidades e mínimo 2. No painel, mostre o alerta. Em **Receber mercadoria**, registre uma unidade desse SKU. O disponível passa a 3 e o alerta dessa variação desaparece.
- **Perfume.** Em **Validade dos lotes**, consulte a janela de 60 dias. A carga cria um perfume com vencimento a 35 dias da preparação. Reduza a janela para 10 dias e compare a lista logo após criar a base.
- **Saldo insuficiente.** Em **Registrar venda**, informe `CAM-M;99` em uma linha. Confira a mensagem de recusa e volte ao inventário. O saldo da camisa deve continuar o mesmo.
- **48 horas.** Execute a suíte de testes. Abra o teste de prazo em `tests/test_estoque.py` e mostre os instantes usados nas asserções. A regra usa “mais de 48 horas”, portanto uma sacola exatamente no limite ainda está no prazo.

## 5. Explicar o código em voz alta

| Se o professor perguntar… | Demonstração que você pode fazer |
| --- | --- |
| “O que é um objeto aqui?” | Abra `sistema/modelos.py`. Um produto representa a camisa de linho. Sua variação `CAM-M` identifica a peça azul de tamanho M e tem saldo próprio. |
| “Onde vocês aplicaram encapsulamento?” | Abra `VariacaoProduto.reservar`. A operação verifica a quantidade, diminui o disponível e aumenta o transitório. As propriedades de saldo permitem consultar o resultado. |
| “Onde entram herança e polimorfismo?” | Compare as subclasses de `VariacaoProduto`. Todas implementam `validar_atributos`. Ao criar uma variação, o perfume exige volume e validade e a semijoia exige banho e prazo de garantia. |
| “Para que servem os métodos especiais?” | Mostre o teste de `str` e `len` em `tests/test_modelos.py`. O primeiro torna o objeto legível e o segundo informa a quantidade de unidades na sacola. |
| “E se o último item de uma venda der erro?” | Em `tests/test_estoque.py`, procure o teste que faz uma operação com vários itens e saldo insuficiente. O SQLite desfaz as mudanças daquela transação. |
| “Como saber se o código segue o desenho?” | Abra a Figura 3 na página 13 da SRS e a [matriz de rastreabilidade](RASTREABILIDADE.md). Siga o caminho Cliente → SacolaCondicional → variações e depois a ligação entre Venda e CertificadoGarantia. |

Para dividir a defesa entre os quatro integrantes, uma pessoa pode apresentar o problema e o UML, outra mostrar a reserva e os saldos, a terceira explicar a venda e a garantia, e a quarta executar os testes e demonstrar a persistência.

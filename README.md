# SIS Estoque · RM Store

Projeto integrador da Unibalsas para a TED 04 de Algoritmos e Programação Avançada. O sistema controla o estoque da RM Store por variação de produto e registra vendas, reposições e sacolas condicionais. Também permite consultar garantias e acompanhar a validade dos lotes, conforme os requisitos da TED 03.

**Equipe** — Daniel Veríssimo Nunes Medeiros, Jaislane Santos da Silva, Renato Guido Teixeira e Sanggar Santos Guimarães.

## Funcionalidades

- Cadastro de produtos e variações por SKU, como tamanho, cor ou volume.
- Consulta de estoque disponível e em trânsito, com alerta de reposição quando o saldo atinge o mínimo.
- Registro de entradas, vendas e sacolas condicionais, com alerta para sacolas abertas há mais de 48 horas.
- Controle de validade por lote de perfume e consulta de garantias de semijoias pelo CPF.

### Como funciona uma sacola condicional

Quando uma cliente leva uma camisa e um brinco para experimentar, as duas peças passam do estoque disponível para o estoque em trânsito. Se ela devolver a camisa e decidir ficar com o brinco, o sistema devolve a camisa ao estoque, registra a venda do brinco e emite a garantia.

## Execução local

O projeto usa Python 3.11 ou superior e SQLite. Todas as dependências fazem parte da biblioteca padrão do Python.

```console
python preparar.py
python app.py
```

O primeiro comando cria a base de demonstração em `data/estoque.sqlite3` e exibe as credenciais dos perfis `admin`, `estoque`, `vendas`, `caixa` e `compras`. O perfil `admin` tem acesso a todos os módulos. Nas próximas execuções, basta iniciar a aplicação com `python app.py`. [Abrir o sistema no navegador](http://127.0.0.1:8000)

## Testes

```console
python -m unittest discover -s tests -v
```

A suíte usa bases temporárias e verifica, entre outros casos, a disputa pela última unidade, a devolução parcial de uma sacola e o prazo para o alerta de atraso.

## Estrutura

| Caminho | Responsabilidade |
| --- | --- |
| `app.py` | Servidor HTTP e sessões |
| `preparar.py` | Carga inicial de demonstração |
| `sistema/modelos.py` | Entidades e validações |
| `sistema/estoque.py` | Operações de estoque, venda e sacola |
| `sistema/persistencia.py` | Tabelas e transações SQLite |
| `sistema/acesso.py` | Autenticação e permissões |
| `sistema/telas.py` e `sistema/webui.py` | Interface web |
| `tests/` | Testes automatizados |

## Documentação

- [Especificação da TED 03](docs/TED03_SRS_SIS_Estoque.pdf)
- [Matriz de rastreabilidade](docs/RASTREABILIDADE.md)
- [Ata de validação](docs/Ata_Validacao.pdf)
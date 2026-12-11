# Design do Baixador

O Baixador é um aplicativo GTK 4 de janela única. A sequência da tela é colar o link, escolher o destino quando necessário e acompanhar a fila. O Núcleo 1.9 oferece paletas clara e escura conforme a preferência do sistema. A interface é livre de anúncios.

## Identidade visual

| Elemento | Especificação |
| --- | --- |
| Ícone do aplicativo | [SVG editável](assets/io.github.local.Baixador.svg) com fundo azul `#2346A5`, seta e bandeja em `#ECF5FF`. A janela exibe o ícone a 48 px lógicos. |
| Tipografia | O tema GTK define a família, com fonte monoespaçada para caminhos e links. O título usa 28 px, as seções 16 px e os valores usam algarismos tabulares. |
| Cores da interface | As paletas de [`tokens.json`](tokens.json) usam superfícies neutras, azul em **Baixar** e no progresso e cores semânticas acompanhadas de texto nos estados. |
| Superfícies | Janela, cartão, controle e trilho têm raios de 16, 12, 8 e 4 px. Formulário e fila têm bordas de 1 px. |

![Ícone do Baixador renderizado em quatro tamanhos](docs/design/icone-escala.png)

### Espaçamento

| Tokens no GTK | Valores em px lógicos | Uso na interface |
| --- | --- | --- |
| `SPACE_1`, `SPACE_2` | 4, 8 | Título e subtítulo, detalhes, campos, botões e ações da fila |
| `SPACE_3`, `SPACE_4` | 16, 24 | 16 px entre os cartões e nas margens internas. 24 px na escala para agrupamentos maiores. |
| `SPACE_5`, `SPACE_6`, `SPACE_7` | 32, 48, 64 | Respiro do estado vazio e valores maiores da escala |

A janela nasce com 720 × 640 px lógicos e usa 380 × 500 como tamanho mínimo. O campo URL e **Baixar** solicitam 44 px de altura, controles padrão 40 px e ações secundárias da fila 36 px. Em janela estreita, o corpo rola verticalmente e os textos longos usam quebra de linha ou abreviação, com a versão completa na dica de ferramenta quando disponível.

## Componentes e estados

| Componente ou estado | O que aparece |
| --- | --- |
| Cabeçalho | Ícone, nome, lista de serviços aceitos e botão **Histórico** |
| Formulário | Campo URL, **Baixar**, cartão com caminho e ações **Escolher pasta** e **Abrir pasta**. |
| Histórico | Painel lateral com até 20 links concluídos, do mais recente ao mais antigo. Selecionar um link preenche o campo e devolve o foco a ele. |
| Fila vazia | Ícone simbólico, **Fila vazia** e instrução para começar. |
| Na fila | Origem, link, **Na fila** e **Cancelar** |
| Baixando | Detalhe da etapa, barra quando há estimativa de progresso e **Cancelar**. O detalhe pode incluir bytes, velocidade, nova tentativa ou busca no espelho. |
| Concluído | Estado **Concluído**, mensagem do motor e **Remover da fila**. |
| Falhou ou cancelado | Estado textual, motivo quando disponível, **Tentar novamente** e **Remover da fila**. |

O foco inicial fica no campo de link. O rótulo aciona o campo pelo mnemônico e **Enter** envia. Erros de entrada aparecem junto ao formulário. A barra de progresso tem nome acessível e usa a fração do motor. O fragmento do MEGA aparece mascarado na fila e no histórico, inclusive nas dicas de ferramenta. O campo inteiro fica mascarado durante a edição de um link do MEGA com fragmento.

As transições usam molas analíticas e o relógio de quadros do GTK. O destino e os chips sobrepõem os rótulos na troca. O odômetro apresenta os números já formatados pelo motor e a animação para quando o GTK está configurado para reduzir movimento.

## Capturas de referência

As capturas do Núcleo 1.9 foram feitas no aplicativo GTK com links, arquivos e valores simulados. A janela padrão tem 720 × 640 px e a compacta tem 380 × 500 px.

| Janela | Fila vazia | Fila com itens | Histórico | Escolha de destino |
| --- | --- | --- | --- | --- |
| Clara, padrão | [Abrir](docs/design/nucleo-1.9/claro-normal/vazia.png) | [Abrir](docs/design/nucleo-1.9/claro-normal/fila.png) | [Abrir](docs/design/nucleo-1.9/claro-normal/historico.png) | [Abrir](docs/design/nucleo-1.9/claro-normal/destino.png) |
| Escura, padrão | [Abrir](docs/design/nucleo-1.9/escuro-normal/vazia.png) | [Abrir](docs/design/nucleo-1.9/escuro-normal/fila.png) | [Abrir](docs/design/nucleo-1.9/escuro-normal/historico.png) | [Abrir](docs/design/nucleo-1.9/escuro-normal/destino.png) |
| Clara, compacta | [Abrir](docs/design/nucleo-1.9/claro-compacto/vazia.png) | [Abrir](docs/design/nucleo-1.9/claro-compacto/fila.png) | [Abrir](docs/design/nucleo-1.9/claro-compacto/historico.png) | [Abrir](docs/design/nucleo-1.9/claro-compacto/destino.png) |
| Escura, compacta | [Abrir](docs/design/nucleo-1.9/escuro-compacto/vazia.png) | [Abrir](docs/design/nucleo-1.9/escuro-compacto/fila.png) | [Abrir](docs/design/nucleo-1.9/escuro-compacto/historico.png) | [Abrir](docs/design/nucleo-1.9/escuro-compacto/destino.png) |

| Tema escuro em janela padrão | Histórico em janela clara compacta |
| --- | --- |
| ![Baixador com uma transferência de demonstração e os detalhes de progresso](docs/design/nucleo-1.9/escuro-normal/fila.png) | ![Painel lateral com links de demonstração e a chave do MEGA coberta](docs/design/nucleo-1.9/claro-compacto/historico.png) |

## Onde editar

- [`app.py`](app.py) monta a janela e seus componentes. [`theme.py`](theme.py) aplica [`tokens.json`](tokens.json) a [`theme.css`](theme.css).
- [`motion.py`](motion.py) implementa as molas e as trocas de camadas. [`metrics_view.py`](metrics_view.py) desenha a apresentação de bytes e velocidade.
- [`engine.py`](engine.py) produz os detalhes da fila a partir do estado dos motores de download.
- [`instalar-no-menu.py`](instalar-no-menu.py) registra o lançador do aplicativo e instala o ícone.

# Design do Baixador

O Baixador é um aplicativo GTK 4 de janela única. A sequência da tela é colar o link, escolher o destino quando necessário e acompanhar a fila. A interface usa o tema do sistema e é livre de anúncios.

## Identidade visual

| Elemento | Especificação |
| --- | --- |
| Ícone do aplicativo | [SVG editável](assets/io.github.local.Baixador.svg) com fundo azul `#2346A5`, seta e bandeja em `#ECF5FF`. A janela exibe o ícone a 48 px lógicos. |
| Tipografia | O tema GTK define a família. O título usa 21 pt, as seções 12 pt e o nome da fonte do download 11 pt. Os detalhes numéricos usam algarismos tabulares. |
| Cores da interface | Texto e contornos derivam do tema GTK. A ação **Baixar** usa a classe `suggested-action`. Falhas usam `@error_color` junto de um rótulo textual. |
| Superfícies | Formulário e área da fila têm bordas de 1 px e cantos de 12 px. A lista usa separadores entre as transferências. |

![Ícone do Baixador renderizado em quatro tamanhos](docs/design/icone-escala.png)

### Espaçamento

| Tokens no GTK | Valores em px lógicos | Uso na interface |
| --- | --- | --- |
| `SPACE_1`, `SPACE_2` | 4, 8 | Título e subtítulo, detalhes, campos, botões e ações da fila |
| `SPACE_3`, `SPACE_4` | 16, 24 | Margens internas do formulário e das linhas, margens externas e separação das seções |
| `SPACE_5`, `SPACE_6`, `SPACE_7` | 32, 48, 64 | Reservados na escala de espaçamento |

A janela nasce com 720 × 640 px lógicos e usa 380 × 500 como tamanho mínimo solicitado ao GTK. O campo URL e o botão **Baixar** solicitam altura de 44 px. Os botões secundários solicitam 40 px. Em janela estreita, o caminho e o link podem ser abreviados, e as métricas podem ocupar duas linhas. A fila rola verticalmente.

## Componentes e estados

| Componente ou estado | O que aparece |
| --- | --- |
| Cabeçalho | Ícone, nome, lista de serviços aceitos e botão **Histórico** |
| Formulário | Rótulo **Link para baixar**, campo URL, **Baixar**, caminho e **Escolher pasta** |
| Histórico | Painel com até 20 links concluídos, do mais recente ao mais antigo. Selecionar um link preenche o campo e devolve o foco a ele. A chave do MEGA fica oculta na lista. |
| Fila vazia | Ícone simbólico de pasta, **Nenhum download ainda** e instrução para começar |
| Na fila | Origem, link, **Na fila** e **Cancelar** |
| Baixando | Detalhe da etapa, barra quando há estimativa de progresso e **Cancelar**. O detalhe pode incluir bytes, velocidade, nova tentativa ou busca no espelho. |
| Concluído | Estado **Concluído** e contagem dos arquivos. **Abrir pasta** permanece disponível no cabeçalho da fila. |
| Falhou ou cancelado | Estado textual, motivo quando disponível e **Tentar novamente** |

O foco inicial fica no campo de link. O rótulo aciona o campo pelo mnemônico e **Enter** envia. Um erro de entrada aparece junto ao formulário e devolve o foco ao campo. A barra de progresso tem nome acessível explícito. A chave do MEGA fica fora do link exibido na fila e de sua dica de ferramenta.

## Capturas de referência

As capturas usam o tema da sessão GTK e uma transferência simulada, com link e caminho de teste.

| Janela inicial | Download em andamento | Janela estreita |
| --- | --- | --- |
| ![Fila vazia com formulário de link](docs/design/janela-vazia.png) | ![Fila com uma transferência simulada a 43%](docs/design/janela-progresso.png) | ![Transferência em janela estreita, com métricas em duas linhas](docs/design/janela-compacta.png) |

## Onde editar

- [`app.py`](app.py) contém os tokens `SPACE_*`, o CSS GTK em `STYLE`, a janela e o componente `DownloadRow`.
- [`engine.py`](engine.py) produz os detalhes da fila a partir do estado dos motores de download.
- [`instalar-no-menu.py`](instalar-no-menu.py) registra o lançador do aplicativo e instala o ícone.

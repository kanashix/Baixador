# Baixador

Aplicativo desktop para Linux que recebe links do Bunkr, EroMe, Coomer e MEGA e salva os arquivos disponíveis na pasta escolhida. A interface roda localmente em GTK. A fila processa um link por vez e mostra o andamento da tarefa, a conclusão ou a mensagem de erro.

O [guia de design](DESIGN.md) reúne identidade visual, tokens de espaçamento, componentes, estados da fila e capturas da interface.

## Usar

1. Abra **Baixador** no menu de aplicativos ou execute `./abrir.sh` na pasta do projeto.
2. Cole um link e pressione **Enter** ou clique em **Baixar**.
3. Use **Escolher pasta** antes de adicionar o link para mudar o destino. O padrão é a pasta Downloads do sistema, em **Baixador**.
4. Para ver os arquivos, clique em **Abrir pasta**. O motor organiza o conteúdo em subpastas do site.
5. Abra **Histórico** para ver até 20 links concluídos, do mais recente ao mais antigo. Selecione um para preencher o campo. O histórico fica disponível ao reabrir o aplicativo.

Durante a execução, a fila mostra a etapa, os bytes recebidos e a velocidade quando o motor fornece esses dados. A barra acompanha a transferência atual quando o tamanho é conhecido. É possível cancelar um item ou repetir itens cancelados e com falha. Cada item conserva a pasta escolhida quando entrou na fila. Ao fechar a janela, o processo de download é encerrado e a fila da sessão é descartada. Os arquivos já salvos e os parciais ficam na pasta.

O histórico usa o diretório de estado do sistema, normalmente `~/.local/state/baixador/historico.json`, com acesso restrito ao usuário. Os links do MEGA preservam a chave no arquivo local para reutilização. O histórico oculta a chave na lista.

No Bunkr, use links de álbuns ou arquivos, incluindo `bunkr.sk`, `bunkr.cr` e `bunkr.site`. Álbuns baixam até dois arquivos de cada vez. A fila mostra a contagem concluída, a velocidade somada das transferências e uma estimativa de progresso baseada no avanço de cada arquivo. No MEGA, use links públicos de arquivos ou pastas com a chave após `#`. Os arquivos do MEGA são organizados em `MEGA/<ID do compartilhamento>/` dentro do destino.

## Preparar em outro Linux

Requer Python 3.10+, GTK 4.12+, os módulos Python `gi` e `requests`, Bash, curl, tar e sha256sum. No CachyOS/Arch, os componentes gráficos e HTTP são distribuídos como `gtk4`, `python-gobject` e `python-requests`. Para compilar o motor do MEGA, a preparação usa um compilador C, pkg-config e os arquivos de desenvolvimento da GLib (GIO), da libcurl e do OpenSSL.

Na pasta do projeto, rode uma vez:

```bash
./preparar.sh
./abrir.sh
```

O script verifica o SHA-256 do wheel do gallery-dl e do código-fonte do Megatools. Em seguida, compila o Megatools com a libcurl e o OpenSSL do sistema para usar os certificados de confiança locais. Os motores ficam em `.engine/` e já estão preparados neste computador. [gallery-dl 1.32.21](https://pypi.org/project/gallery-dl/1.32.21/), [Megatools 1.12.2.20261116](https://xff.cz/megatools/builds/), [licença do Megatools](https://xff.cz/megatools/builds/LICENSE).

Para adicionar o aplicativo ao menu da sua conta, execute `./instalar-no-menu.py`. O lançador aparece como **Baixador** na categoria **Internet**, com o ícone em `assets/`. Se mover a pasta do projeto, execute o instalador no novo local. [Padrão de entradas do menu](https://specifications.freedesktop.org/desktop-entry/latest/).

## Decisões

- GTK permite usar os diálogos de pasta e o gerenciador de arquivos do sistema. O layout usa a escala de espaçamento 4, 8, 16, 24, 32, 48 e 64.
- O formulário de link tem destaque na janela e a fila agrupa andamento, métricas e ações de cada item. O refinamento seguiu a hierarquia de layout do Impeccable, as orientações de interface da Anthropic e os testes com estados e textos extremos do AI for UI. [Impeccable](https://github.com/pbakaus/impeccable), [Anthropic Frontend Design](https://github.com/anthropics/skills/tree/main/skills/frontend-design), [AI for UI](https://aiforui.dev/skills).
- O gallery-dl extrai arquivos do Bunkr, EroMe e Coomer. O Megatools baixa links públicos do MEGA e preserva a estrutura das pastas compartilhadas. A fila usa a contagem de arquivos relatada pelos motores. [Sites do gallery-dl](https://github.com/mikf/gallery-dl/blob/v1.32.21/docs/supportedsites.md), [comando de download do Megatools](https://xff.cz/megatools/man/megatools-dl.html).
- O gallery-dl usa limites de espera de 15 s por operação de rede na busca e 25 s na transferência HTTP. Para o Coomer, a transferência usa 8 s por operação e uma nova tentativa, com mensagem específica ao identificar um servidor de mídia sem resposta. Novas tentativas ficam visíveis na fila, e o motor pode retomar um arquivo parcial quando o servidor permite requisições por intervalo. A leitura em blocos de 256 KiB reduz o número de operações locais. A velocidade depende da conexão e do servidor de origem.
- A interface é livre de anúncios. Os motores usam acesso público e dependem da disponibilidade dos arquivos e das respostas dos sites.
- No Bunkr, cada transferência usa a retomada por intervalo do gallery-dl. Após um HTTP 429, o álbum passa a iniciar apenas uma transferência de cada vez e respeita a espera do motor antes de repetir a solicitação. [Fila de referência do BunkrDownloader](https://github.com/Lysagxra/BunkrDownloader).
- Para links do Coomer, o motor solicita os arquivos originais da publicação. Ele pode usar a rota de mídia indicada nos metadados do Coomer e verificar seu SHA-256. Se o download pelo Coomer falhar, o Baixador busca a mesma publicação no Coomerfans pelo serviço, perfil e horário de publicação. A busca cobre até cinco páginas do perfil e testa até quatro candidatos por arquivo. O arquivo só é finalizado se o SHA-256 coincidir com o hash no caminho original informado pelo Coomer. A alternativa depende desses metadados e da disponibilidade no espelho. [Extrator Coomerfans do gallery-dl](https://github.com/mikf/gallery-dl/releases/tag/v1.32.13).
- O repositório contém o código, o ícone e os scripts de instalação. A pasta local `.engine/` fica no `.gitignore` e é preparada por `./preparar.sh`.

## Validação

- A janela abriu no KDE Plasma. O teste da interface cobriu foco inicial, envio por Enter, validação de entrada, fila, cancelamento e nova tentativa.
- Os três extratores salvaram arquivos de teste a partir de respostas HTTP controladas em um servidor local. Um teste adicional confirmou os bytes gravados, o uso literal da pasta de destino e a detecção de duplicata.
- Em HTTP local, foi verificado o progresso antes do fim, a retomada após desconexão via requisição por intervalo, a integridade do arquivo e a exibição de bytes quando o servidor omite o tamanho total. A saída de progresso do MEGA foi testada com um subprocesso controlado.
- O gallery-dl reconheceu os formatos de arquivo e álbum em `bunkr.sk`, `bunkr.cr` e `bunkr.site`. Links públicos do Bunkr e do EroMe foram baixados até o fim na janela GTK.
- No MEGA, a fila foi testada com um processo controlado para gravação, duplicata, falha e cancelamento. O teste público de arquivo usou a compilação com a libcurl do sistema e conferiu o checksum publicado.
- Os testes locais do Bunkr confirmaram concorrência de dois arquivos, redução após HTTP 429, retomada após interrupção, preservação dos dois parciais ao cancelar e repetição sem duplicatas.
- O mesmo álbum público do Bunkr (8 arquivos, 8.699.796.006 bytes) levou 245,4 s com o motor sequencial e 215,3 s na versão final com duas transferências simultâneas. Uma passagem intermediária levou 202,6 s. As duas passagens em paralelo terminaram sem novas tentativas e com SHA-256 idênticos nos oito arquivos.
- Os testes locais do Coomer confirmaram a gravação do original verificado e a rejeição de conteúdo divergente ou redirecionado na rota alternativa. O reteste público encerrou em 41,8 segundos por falta de resposta do servidor de mídia, com zero bytes recebidos. As sondagens dos servidores públicos n1 a n4 também expiraram a partir desta conexão. A transferência pública do original segue sem confirmação.
- Com os motores preparados, rode `python -m unittest discover -s tests -v` para testar a rota principal, a ativação do Coomerfans, a validação SHA-256 e a rejeição de conteúdo divergente ou redirecionado.
- No teste pela janela GTK, o link do Coomer concluiu via Coomerfans em 56,4 s após o timeout da rota inicial. O arquivo final teve 28.669.371 bytes, SHA-256 idêntico ao esperado e nenhum parcial na pasta de teste.
- Links de pasta do MEGA foram validados com entradas sintéticas.
- As dependências usadas na validação foram GTK 4.24.1 e PyGObject 3.58.1 (LGPL-2.1-or-later), Requests 2.34.2 (Apache-2.0) e gallery-dl 1.32.21 (GPL-2.0). Todas funcionaram localmente sem serviços pagos.

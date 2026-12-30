# FM Sentinela Raspberry

Monitor de transmissão FM para **Raspberry Pi 5 de 4 GB**, com Raspberry Pi OS Lite de 64 bits, Ethernet e microSD de 32 GB. Versão de bancada **v0.7.4**. A captura com quatro rádios, a alimentação e a estabilidade contínua ainda precisam de validação no equipamento físico.

Cada emissora usa um RTL-SDR dedicado em uma porta USB exclusiva. Os quatro canais começam desligados. A configuração, os dados e o mecanismo de atualização desta instalação são independentes do Sentinela para BTV.

**Novo na v0.7.4** — O cabeçalho de cada emissora no **Monitor** exibe o [PS e o RadioText](docs/modulacao.md#decodificador-rds). Em **Modulação → Estéreo**, as [réguas de precisão](docs/modulacao.md#réguas-de-precisão) mostram os picos da soma e da diferença, o balanço e a perda na soma mono.

[Imagens recebidas](docs/modulacao.md#imagens-recebidas) guarda as quatro últimas imagens RDS2 diferentes de cada emissora. Selecione uma miniatura para ampliar e consultar o horário e o diagnóstico da transferência sem sair da escuta.

Abra [Diagnóstico RFT](docs/modulacao.md#diagnóstico-rft) na aba RDS2 para ver quantos bytes faltam e quais segmentos foram recuperados. O receptor agora conserva as partes compatíveis do mesmo logotipo entre repetições mesmo quando o marcador de ciclo alterna sem CRC de arquivo.

[Modulação → RDS → RDS2](docs/modulacao.md#decodificador-rds2) mostra o sincronismo dos três fluxos adicionais, o espectro de 54 a 80 kHz e a recepção de logotipos e imagens transmitidos por RFT.

[Modulação → RDS](docs/modulacao.md#decodificador-rds) apresenta os dados recebidos em 57 kHz. Confira o nome curto, o RadioText, os grupos recebidos e a qualidade dos blocos enquanto ouve a emissora.

[Modulação → Estéreo](docs/modulacao.md#análise-estéreo) mostra o goniômetro, os picos L/R, as formas de onda e a compatibilidade mono por emissora. Alterne entre o espectro MPX e o histórico de correlação de 60 segundos.

[Modulação → Cascata](docs/modulacao.md#espectro-e-cascata) mostra o espectro MPX de 0 a 80 kHz e os últimos 30 segundos de cada canal. Use cursor, zoom, média, pico e congelamento para examinar o sinal. Os VUs de L/R e de desvio positivo e negativo ficam ao lado da cascata.

Em [Modulação → Multicanal](docs/modulacao.md#multicanal), compare até quatro emissoras autorizadas em uma grade. Cada cartão mostra o espectro MPX, potência, modulação, áudio L+R, RF e injeções. Clique em **Ouvir** para acompanhar um canal ou no nome da emissora para abrir os detalhes.

[Potência MPX](docs/modulacao.md#potência-mpx) em dBr integrada por 60 segundos, histórico e contadores do tempo acima de 100% e do limite de cada emissora. Confira os dois limites em **Modulação → Limites**. O valor inicial de +8,0 dBr é uma referência visual configurável para operação local.

Em **Monitor** ou **Modulação**, inicie a escuta e alterne entre **Mono** e **Estéreo**. O LED acompanha o sincronismo do decodificador no trecho reproduzido. Se o fluxo sincronizado falhar, o navegador tenta recuperar a escuta em mono. Na tela de modulação, o número central mostra o pico a cada meio segundo e a agulha se move suavemente. Veja [escuta e sincronismo](docs/modulacao.md#escuta-e-sincronismo).

**Modulação** — Clique no VU de modulação de uma emissora ou abra **Modulação**. Acompanhe os picos, o histórico de 60 segundos, os VUs de áudio e RF e as estimativas de injeção. O botão **Limites** abre os ajustes da emissora. Veja [como interpretar e validar as leituras](docs/modulacao.md).

**Restauração** — Em **Atualizações → Restaurar versão local**, o administrador escolhe até três versões anteriores compatíveis já presentes no Raspberry. A restauração preserva os registros e acrescenta a operação à auditoria. Consulte o [guia de restauração](docs/restauracao.md).

**Aquisição USB** — Em **Monitor**, toque no indicador de ppm e abra **Aquisição USB**. Confira a CPU estimada por receptor, a idade do último bloco, as interrupções e a cobertura de amostras por sintonia. Consulte o [roteiro de 24 horas](docs/bancada.md#ensaio-de-24-horas-com-quatro-receptores), o [plano de versões](ROADMAP.md) e a [referência visual](DESIGN.md).

**Frequência** — Toque no valor em ppm ao lado da frequência para ver o diagnóstico de recepção. Em **Dados analíticos**, compare RF, desvio estimado e piso local. Consulte o [guia das medições](docs/historico.md). A sintonia permanece manual.

**Painéis e permissões** — Em **Configurações**, gerencie os painéis remotos, os bots de aviso de desconexão e as permissões de cada usuário por emissora. Revise as contas antigas, que mantêm acesso geral até a primeira seleção. Consulte o [guia de painéis e acessos](docs/paineis.md). A imagem para o Raspberry Pi 2 é uma etapa separada.

| Canal | Sugestão inicial | Porta USB |
| --- | --- | --- |
| 01 | Classic Pan · 88,3 MHz | Escolher no Pi |
| 02 | Jovem Pan · 91,1 MHz | Escolher no Pi |
| 03 | Definir nome e frequência | Escolher no Pi |
| 04 | Definir nome e frequência | Escolher no Pi |

O painel tem medidores de RF, áudio L+R, piloto estéreo e energia na faixa do RDS, escuta pelo navegador, registro de eventos, relatórios e notificações pelo Telegram. A energia em 57 kHz é uma estimativa. Ela não confirma a decodificação de dados RDS. O nível em dBFS depende do ganho e do receptor.

## Gravações de ocorrências

Em **Configurações → Gravações de ocorrências**, o administrador pode habilitar cada emissora, escolher as falhas e salvar os ajustes. Gravação e envio pelo Telegram começam desligados. A troca de nome ou frequência desativa a gravação do canal alterado. O histórico mantém os trechos da emissora original até a limpeza automática.

- O áudio mono L+R de 32 kHz e 16 bits usa o mesmo receptor e decodificador da escuta. O sistema mantém os blocos recentes na RAM e grava apenas ocorrências selecionadas. O tamanho do buffer acompanha o maior tempo de disparo do canal, inclusive 300 s.
- Escolha de 1 a 60 s antes e depois do início e do retorno. Com 15 s de cada lado, um silêncio de 15 s gera um arquivo de 45 s. Uma falha longa gera dois arquivos de 30 s. Para unir janelas sobrepostas, a primeira gravação pode aguardar até a soma dos dois tempos mais 2 s de confirmação, contados do início da falha. O alerta segue no disparo.
- Em **Logs**, clique em **Ouvir início**, **Ouvir retorno** ou **Ouvir início e retorno**. O reprodutor oferece **Baixar gravação**. As contas com acesso à escuta podem consultar esses arquivos. As ações ficam na auditoria. Não há áudio retroativo, gravação pelo HDMI ou áudio embutido no PDF.
- Ao ativar o envio, os bots respeitam as emissoras, os tipos e os destinos de alertas. O áudio segue separadamente e não se repete a cada lembrete. Se o aviso ainda estiver pendente após a espera de 12 s ou o envio do arquivo falhar, consulte a gravação local. Não há reenvio automático do áudio. O Telegram e os destinatários podem manter cópias após o descarte local.
- O instalador inclui libmp3lame0 para MP3 mono a 96 kbit/s. Atualizações pelo painel também funcionam sem essa biblioteca. Nesse caso o sistema salva WAV e envia como documento. Um minuto ocupa cerca de 0,72 MB em MP3 ou 3,84 MB em WAV.
- Cada canal tem retenção de 7, 15, 30 ou 60 dias e limite de 32 a 4096 MB. O padrão é 30 dias e 256 MB. O primeiro limite atingido remove os arquivos locais mais antigos. O gravador reserva 512 MiB livres. Proteja a pasta privada ao fazer backups.
- Os trechos podem ficar parciais no aquecimento do buffer ou durante perda do SDR. Nenhum dado é recriado durante uma lacuna. Sem amostras, não há arquivo. Reiniciar ou reconfigurar o canal pode interromper recortes pendentes. O áudio permite ouvir a programação recebida. Para avaliar piloto e RDS, consulte também as medições correspondentes.

## Primeira instalação

1. No [Raspberry Pi Imager](https://www.raspberrypi.com/software/), prepare um **microSD dedicado** com Raspberry Pi OS Lite (64 bits, Trixie). A gravação apaga o cartão escolhido. Configure um usuário, SSH e o fuso de São Paulo. Inicie o Pi com Ethernet, refrigeração ativa e fonte adequada. Reserve um endereço DHCP no roteador.
2. Entre via SSH no **Raspberry Pi**. Confira a interface cabeada com `ip -br addr`. Se ela tiver outro nome, substitua `eth0` abaixo.
3. Instale a partir da tag. O pacote de atualização do painel contém apenas a aplicação. A instalação inicial usa o repositório completo.

```bash
sudo apt update
sudo apt install -y git ca-certificates
git clone --depth 1 --branch v0.7.4 https://github.com/cleziotc/sentinela-raspberry.git
cd sentinela-raspberry
sudo bash scripts/install.sh eth0
sudo systemctl is-active monitor-rf.service
ip -br -4 addr show eth0
sudo grep '^FM_PASSWORD=' /etc/monitor-rf/monitor.env
```

4. Na rede local abra `https://IP-DO-PI:8443`. Compare a impressão digital SHA-256 do certificado autoassinado com a impressa no SSH. Entre com `fm` e a senha gerada. Guarde a senha em local privado. Mantenha a administração restrita à rede confiável.

## Associar as portas

1. Abra **Configurações → Receptores USB**. Comece com um receptor. Clique em **Atualizar portas** e selecione a porta detectada no canal desejado.
2. Marque **Monitorar emissora**, confira nome, frequência e ganho e clique em **Salvar receptores**. Identifique o conector físico com uma etiqueta.
3. Conecte o próximo receptor, atualize a lista e escolha a nova porta. Repita até quatro vezes. Os canais 03 e 04 têm frequências de exemplo. Altere-as antes de ativar.
4. Em **Monitor**, confira a escuta de cada emissora, ajuste os limites de acordo com as leituras reais e salve. Para desativar um canal, desmarque o monitoramento e salve. O vínculo fica disponível para reutilização.

O identificador salvo combina o caminho do controlador no Linux com a sequência de portas até o conector. O número do barramento mostrado pelo Linux pode mudar. A associação independe do índice de abertura e do número de série, inclusive quando todos os receptores informam `00000001`. O sistema verifica o dispositivo aberto antes da sintonia e da leitura. Uma porta vazia fica em falha e o serviço tenta novamente a cada três segundos. Ele não transfere a emissora para outro conector.

Trocar os dongles de lugar mantém a sintonia em cada porta. Etiquete também os cabos de antena. Inserir um hub ou mudar de controlador altera o caminho. Se o sistema deixar de reconhecer o caminho após uma mudança de hardware ou kernel, confira a associação no painel.

## Operação

Em **Logs**, escolha **Filtros atuais** ou **Tudo · 90 dias** e clique em **Exportar PDF**. O relatório inclui todas as páginas da aba selecionada. O administrador também pode exportar a auditoria. Veja [como interpretar as curvas e os tempos](docs/historico.md#relatório-em-pdf).

Em **Logs → Eventos de RF**, selecione uma emissora para ver **Tempo em falha** ao lado da contagem. Escolha um parâmetro para consultar apenas as falhas dele. Com todos os parâmetros, os intervalos simultâneos contam uma única vez.

- **Telegram** — Configure até quatro bots independentes. Escolha quais emissoras cada um acompanha em **Configurações → Alertas pelo Telegram**.
- **Histórico** — Consulte [dados analíticos e logs](docs/historico.md). Acompanhe a ocupação do microSD em Configurações. O serviço salva os ajustes em `/var/lib/monitor-rf/local.json` e `local.receivers.json`. Faça backup privado dessas configurações e de `/etc/monitor-rf`.
- **Indicadores do sistema** — No topo do monitor web e no HDMI, a temperatura vem do sensor térmico da CPU ou SoC a cada 10 segundos. O uso da CPU considera todos os núcleos, de 0 a 100%, com amostras a cada 2 segundos. A RAM em uso é a fração da memória total que o Linux não informa como disponível. A ocupação do microSD usa o espaço formatado das partições do sistema e de inicialização no mesmo cartão, com leitura a cada minuto. A primeira leitura de CPU exige duas amostras.
- **HDMI** — Consulte a ativação abaixo. A aquisição funciona independentemente da tela.
- **Atualizações** — O Raspberry Pi verifica a versão estável a cada seis horas, mesmo sem um navegador aberto. Com Ethernet ativa e sem consulta recente, a primeira tentativa ocorre cerca de um minuto após iniciar o serviço. Se a consulta automática falhar, ele tenta novamente após uma hora. Para consultar a qualquer momento, use **Atualizações → Verificar versões**.
- **Aviso de nova versão** — O HDMI mostra a versão disponível no lugar do título, sem cobrir alertas, indicadores ou relógio. No navegador, o aviso aparece abaixo da navegação. O administrador pode abrir **Ver atualização** para ler as notas. As contas de consulta apenas veem o aviso.
- **Instalação manual** — Confira a versão e escolha **Instalar versão**. Se a versão mudar durante a confirmação, confira as notas novamente. O atualizador confere o SHA-256 e tenta restaurar a aplicação anterior se os canais em operação não voltarem. Instalar ou reverter interrompe a aquisição por alguns instantes. O instalador inicial não deve ser executado novamente.

## Troca de emissora

Em **Configurações → Receptores**, altere nome ou frequência. A seção **Troca de emissora** mostra o cadastro anterior e o novo. Escolha se deseja manter os limites e temporizadores ou restaurar o padrão. Revise cada bot vinculado e confirme em **Salvar receptores**. Por padrão, os limites, os tempos e os vínculos permanecem como estão. Um bot que perde seu último canal fica desativado e mantém as credenciais.

Se houver falhas abertas, a troca encerra cada uma com sua duração no histórico da emissora anterior. Os destinos mantidos que receberam o alerta recebem o aviso de encerramento conforme seus filtros. Os bots desvinculados deixam de acompanhar o canal. A auditoria registra as opções. Uma troca feita com o mesmo nome e frequência do cadastro anterior no mesmo canal retoma a série correspondente.

O relatório diário e `/falhas` incluem as emissoras anteriores e atuais dos canais selecionados nas últimas 24 horas. Cada quadro mostra o tempo monitorado, o tempo em falha e a disponibilidade observada. A coleta dos períodos começa na v0.1.7. Um traço indica que não há dados suficientes. Consulte [como calculamos a disponibilidade](docs/historico.md). Os comandos `/status` e `/ultimo` mostram a sintonia atual.

## Alertas pelo Telegram

A v0.1.7 preserva bots, canais, destinos e filtros da v0.1.6. Na primeira atualização a partir da v0.1.4, os sete tipos de alerta começam marcados em cada canal. Se a instalação tinha apenas o bot das versões anteriores à v0.1.4, ele continua como Bot 1 com os quatro canais selecionados.

1. Escolha **Bot 1**, **Bot 2**, **Bot 3** ou **Bot 4** e ative a opção desse bot. Cada posição ativa exige um bot diferente do BotFather. Evite usar o mesmo bot também no BTV.
2. Envie `/start` ao bot em conversa privada. Informe o token e o ID do proprietário. Para manter um token já cadastrado, deixe o campo vazio. Se usar grupo, adicione o bot, confira a permissão para mensagens e fotos e informe o ID negativo.
3. Em **Emissoras deste bot**, marque um ou mais canais. A seleção acompanha o número do canal após uma mudança de nome ou frequência. Um canal pode participar de vários bots. Um canal inativo pode ficar selecionado para uso futuro.
4. Em **Tipos de alerta por emissora**, marque os avisos desejados para cada canal deste bot. Escolha entre áudio baixo, possível silêncio, RF baixa, piloto de 19 kHz, RDS de 57 kHz, falha no receptor e saturação. Deixar todos desmarcados mantém a emissora nas consultas e relatórios sem avisos imediatos.
5. Confira os destinos de alertas e normalizações. Se quiser, programe o relatório diário com horário de Brasília e destinos próprios. Salve o bot antes de trocar de posição. O botão **Testar Bot** envia uma mensagem de teste para cada destino ativo daquele bot.
6. No privado do proprietário, use `/status`, `/ultimo` ou `/falhas`. Os comandos e os relatórios de 24 horas também respeitam os canais marcados, inclusive na soma dos tempos de falha.

Por exemplo, a equipe da Classic Pan pode usar o Bot 1 apenas no canal 01 e a da Jovem Pan, o Bot 2 apenas no canal 02. A engenharia pode receber ambos pelo Bot 3. Se dois bots enviarem a mesma emissora ao mesmo grupo, o grupo receberá uma mensagem de cada bot.

### Notificação persistente

Em **Configurações → Alertas pelo Telegram**, escolha cada bot e emissora. Ligue **Notificação persistente**, marque os tipos na coluna **Persistente** e salve o bot. O tipo também precisa estar marcado em **Imediato**. A atualização mantém a persistência desligada nos cadastros anteriores.

- **Intervalo** de 1 a 1.440 minutos, com 3 minutos como sugestão inicial. O primeiro intervalo começa quando o disparo é confirmado. A duração exibida inclui o tempo de disparo. Se o áudio cair às 02h00min00s e o disparo levar 10 segundos, o primeiro lembrete de 3 minutos vence às 02h03min10s.
- **Agrupamento** ligado por padrão. Quando vence um lembrete, o bot lista as falhas persistentes válidas daquela emissora no mesmo destino. Os tipos que normalizaram saem da lista. A falta de leitura do receptor suspende lembretes de medições dependentes. Com RF baixa, áudio, piloto e RDS aguardam sinal válido. Desative o agrupamento para receber uma mensagem por ocorrência.
- **Estou ciente** registra o técnico e a hora. Os lembretes retornam após 30 minutos por padrão. Ajuste de 1 a 1.440 minutos ou use 0 até a normalização. **Pausar** oferece 15, 30 ou 60 minutos. É possível desativar as duas funções separadamente. **Reativar notificações** reinicia o intervalo. **Consultar status** exibe as falhas persistentes válidas da emissora.
- **Responsáveis** incluem o proprietário e, no grupo, até 32 IDs de usuários autorizados por bot. Uma ação no grupo vale para aquele grupo. O privado e os outros bots continuam independentes. Use os botões do aviso mais recente de cada ocorrência. Os comandos privados continuam restritos ao proprietário.
- **Fixar lembrete** exige permissão para fixar mensagens no grupo. O bot solicita a fixação silenciosa e remove apenas as próprias fixações ao substituir ou encerrar os lembretes. Uma recusa de permissão fica registrada na auditoria.
- **Operação** mantém abertura e retorno com gráfico. Ciência e pausa preservam os alarmes no monitor e no HDMI. Após reinício, a fila recupera as ocorrências persistentes registradas da mesma emissora e porta e aguarda leitura válida. O sistema não consegue detectar mudanças ocorridas enquanto estava desligado. Ao reconectar, envia o resumo devido sem reproduzir os intervalos perdidos. Uma confirmação de rede perdida após a entrega pode causar repetição.

Antes de usar no plantão, teste o som da conversa com o telefone bloqueado e com o modo noturno habitual. Cada lembrete solicita uma notificação normal. O Telegram e o telefone controlam o som.

### Duração das falhas a partir da v0.1.6

O áudio, o RF, o piloto e o RDS são avaliados em blocos de 250 ms. O sistema espera o tempo configurado antes de disparar o alerta. Quando a falha se confirma, registra o início do primeiro bloco consecutivo abaixo do limite. Uma queda mais curta que o tempo configurado não gera ocorrência.

O retorno precisa manter pelo menos 1 dB acima do limite por 2 s consecutivos. A contagem pausa no começo dessa sequência. Se a recuperação falhar, a mesma ocorrência continua e inclui a pausa. Se for confirmada, o horário de retorno é o início da sequência. Falha de receptor e saturação continuam imediatas.

Por exemplo, com disparo de 10 s, uma queda às 06:25:18 gera alerta às 06:25:28. O áudio volta às 06:25:33 e o sistema confirma às 06:25:35. O monitor web, o HDMI, o Telegram, os logs e o relatório contabilizam 15 s. O cartão destaca a parte da falha visível nos últimos 60 s. O horário no topo indica quando a atualização foi gerada.

O histórico anterior mantém os valores gravados. Os gráficos analíticos de níveis continuam mostrando as medições coletadas. A duração se refere às leituras do monitor, sujeitas à janela configurada para o RDS.

### Quando o Telegram envia um aviso

Cada ocorrência tem um identificador próprio. O sistema enfileira imediatamente uma abertura e a respectiva normalização por bot e destino, com os filtros atuais. Falhas distintas em duas emissoras continuam gerando dois avisos. Se a mesma emissora voltar a falhar depois da normalização, o novo alerta sai assim que o temporizador da medição confirmar a falha.

Se áudio baixo evoluir para possível silêncio, o bot que já enviou o primeiro aviso não repete a abertura. Para receber apenas a confirmação de silêncio, deixe marcado **Possível silêncio** e desmarque **Áudio baixo**. A normalização acompanha o tipo de abertura daquele destino. A mudança de descrição de uma falha contínua do receptor segue a mesma regra. A tela, o histórico, as consultas e os relatórios mantêm as medições e os eventos dos canais selecionados, independentemente do filtro dos avisos.

Se o Telegram recusar uma foto por formato ou permissão, o sistema tenta enviar o texto. Se a rede perder a confirmação, a fila tenta novamente sem enviar uma cópia em texto imediatamente. Uma entrega já aceita pelo Telegram cuja resposta se perdeu ainda pode ser repetida na tentativa seguinte.

As filas de envio são separadas por bot e destino. Após restringir a seleção, avisos pendentes sem canal identificável da versão anterior são descartados para evitar envio indevido. Guarde em local privado os arquivos de configuração `telegram.json` e `telegram-2.json` a `telegram-4.json` em `/var/lib/monitor-rf`. Eles contêm tokens. A v0.1.4 ignora os filtros por tipo de alerta. Antes de reverter para uma versão anterior à v0.1.4, desative o Bot 1 se ele não puder receber todas as emissoras. As versões anteriores ignoram o filtro.

## Configurar o painel HDMI

O instalador desde a v0.1.3 prepara o controle HDMI mesmo sem monitor conectado. Antes de concluir, ele verifica o início automático do controle e testa a comunicação com o serviço usando a conta do painel. A tela permanece desligada até ser ativada pelo administrador na interface web. Depois da instalação, toda a configuração de vídeo é feita pelo navegador.

**Atualização pelo painel** — Se o controle da v0.1.2 já está instalado, a atualização preserva o monitor, a resolução e o estado de ativação. O visualizador recarrega a página ao detectar a nova versão. Instalações antigas que nunca receberam o módulo de vídeo precisam de manutenção do sistema para instalá-lo. O atualizador web só substitui os arquivos da aplicação.

1. Conecte o monitor e entre como administrador em **Configurações → Saída HDMI → Verificar HDMI**.
2. Marque **Ativar painel HDMI** e escolha a saída pelo nome do conector e do monitor, quando disponível. Use a resolução **Automática (preferida)** ou uma das anunciadas pelo monitor.
3. Clique em **Aplicar HDMI** e confirme. A seleção vale imediatamente e nos próximos boots. O painel local é somente leitura e usa o primeiro console (tty1). O visualizador usa uma saída por vez e requer o sistema Lite sem gerenciador de desktop.
4. Para desligar o painel, desmarque a opção e aplique. Isso funciona mesmo sem monitor conectado. A aquisição das emissoras continua durante as alterações de vídeo.

Ao trocar a tela, verifique a lista novamente e reaplique uma resolução compatível. Se a saída salva estiver ausente, escolha outra ou reconecte a tela na mesma porta. O diagnóstico verifica se o visualizador processou dados recentemente. Se não houver imagem, confira a entrada selecionada no monitor, o cabo e os registros.

```bash
grep -H . /sys/class/drm/card*-HDMI-A-*/status
systemctl status sentinela-hdmi.socket monitor-rf-hdmi.service --no-pager
sudo journalctl -b -u monitor-rf-hdmi.service -n 40 --no-pager
```

Se usou o script antigo da v0.1.0 que desativava os consoles, use `sudo bash scripts/hdmi.sh disable` na cópia do projeto e reinicie em manutenção para restaurá-los.

## Validação

Veja o [roteiro de bancada](docs/bancada.md) antes de entrar em operação contínua. O microSD no slot libera as quatro portas USB para os rádios. A capacidade de alimentação é compartilhada. Verifique a carga total e a estabilidade térmica. Consulte a [documentação da Raspberry Pi](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply).

Base de software adaptada do [FM Sentinela](https://github.com/cleziotc/monitor-rf) v0.4.10. Este projeto mantém sua própria numeração de versões.

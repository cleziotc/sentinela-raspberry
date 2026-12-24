# FM Sentinela Raspberry

Monitor de transmissão FM para **Raspberry Pi 5 de 4 GB**, com Raspberry Pi OS Lite de 64 bits, Ethernet e microSD de 32 GB. Versão de bancada **v0.1.3**. A captura com quatro rádios, a alimentação e a estabilidade contínua ainda precisam de validação no equipamento físico.

Cada emissora usa um RTL-SDR dedicado em uma porta USB exclusiva. Os quatro canais começam desligados. A configuração, os dados e o mecanismo de atualização desta instalação são independentes do Sentinela para BTV.

| Canal | Sugestão inicial | Porta USB |
| --- | --- | --- |
| 01 | Classic Pan · 88,3 MHz | Escolher no Pi |
| 02 | Jovem Pan · 91,1 MHz | Escolher no Pi |
| 03 | Definir nome e frequência | Escolher no Pi |
| 04 | Definir nome e frequência | Escolher no Pi |

O painel tem medidores de RF, áudio L+R, piloto estéreo e energia na faixa do RDS, escuta pelo navegador, registro de eventos, relatórios e notificações pelo Telegram. A energia em 57 kHz é uma estimativa. Ela não confirma a decodificação de dados RDS. O nível em dBFS depende do ganho e do receptor.

## Primeira instalação

1. No [Raspberry Pi Imager](https://www.raspberrypi.com/software/), prepare um **microSD dedicado** com Raspberry Pi OS Lite (64 bits, Trixie). A gravação apaga o cartão escolhido. Configure um usuário, SSH e o fuso de São Paulo. Inicie o Pi com Ethernet, refrigeração ativa e fonte adequada. Reserve um endereço DHCP no roteador.
2. Entre via SSH no **Raspberry Pi**. Confira a interface cabeada com `ip -br addr`. Se ela tiver outro nome, substitua `eth0` abaixo.
3. Instale a partir da tag. O pacote de atualização do painel contém apenas a aplicação. A instalação inicial usa o repositório completo.

```bash
sudo apt update
sudo apt install -y git ca-certificates
git clone --depth 1 --branch v0.1.3 https://github.com/cleziotc/sentinela-raspberry.git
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

- **Telegram** — Crie um bot exclusivo, envie `/start` no privado e configure o proprietário. Se usar grupo, adicione o bot e escolha os destinos de alertas e relatórios. Um bot exclusivo evita concorrência com o BTV.
- **Histórico** — Consulte [dados analíticos e logs](docs/historico.md). Acompanhe a ocupação do microSD em Configurações. O serviço salva os ajustes em `/var/lib/monitor-rf/local.json` e `local.receivers.json`. Faça backup privado dessas configurações e de `/etc/monitor-rf`.
- **Indicadores do sistema** — No topo do monitor web e no HDMI, a temperatura vem do sensor térmico da CPU ou SoC a cada 10 segundos. O uso da CPU considera todos os núcleos, de 0 a 100%, com amostras a cada 2 segundos. A RAM em uso é a fração da memória total que o Linux não informa como disponível. A ocupação do microSD usa o espaço formatado das partições do sistema e de inicialização no mesmo cartão, com leitura a cada minuto. A primeira leitura de CPU exige duas amostras.
- **HDMI** — Consulte a ativação abaixo. A aquisição funciona independentemente da tela.
- **Atualizações** — O painel consulta as releases deste repositório, confere o SHA-256 e tenta restaurar a aplicação anterior se os canais em operação não voltarem. Instalar ou reverter interrompe a aquisição por alguns instantes. O instalador inicial não deve ser executado novamente.

## Configurar o painel HDMI

O instalador da v0.1.3 prepara o controle HDMI mesmo sem monitor conectado. Antes de concluir, ele verifica o início automático do controle e testa a comunicação com o serviço usando a conta do painel. A tela permanece desligada até ser ativada pelo administrador na interface web. Depois da instalação, toda a configuração de vídeo é feita pelo navegador.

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

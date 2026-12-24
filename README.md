# FM Sentinela Raspberry

Monitor de transmissão FM para **Raspberry Pi 5 de 4 GB**, com Raspberry Pi OS Lite de 64 bits, Ethernet e microSD de 32 GB. Versão de bancada **v0.1.0**. A captura com quatro rádios, a alimentação e a estabilidade contínua ainda precisam de validação no equipamento físico.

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
git clone --depth 1 --branch v0.1.0 https://github.com/cleziotc/sentinela-raspberry.git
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
- **HDMI opcional** — Em um Pi dedicado com SSH já testado, execute `sudo bash scripts/hdmi.sh enable` e reinicie em uma janela de manutenção. Isso desativa os consoles locais de texto para exibir o painel. Para desfazer, use `sudo bash scripts/hdmi.sh disable` via SSH e reinicie. A captura funciona sem HDMI.
- **Atualizações** — O painel consulta as releases deste repositório, confere o SHA-256 e tenta restaurar a aplicação anterior se os canais em operação não voltarem. Instalar ou reverter interrompe a aquisição por alguns instantes. O instalador inicial não deve ser executado novamente.

## Validação

Veja o [roteiro de bancada](docs/bancada.md) antes de entrar em operação contínua. O microSD no slot libera as quatro portas USB para os rádios. A capacidade de alimentação é compartilhada. Verifique a carga total e a estabilidade térmica. Consulte a [documentação da Raspberry Pi](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply).

Base de software adaptada do [FM Sentinela](https://github.com/cleziotc/monitor-rf) v0.4.10. Este projeto mantém sua própria numeração de versões.

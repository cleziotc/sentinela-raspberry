# Validação do Raspberry Pi 5

Mantenha o monitor atual em serviço durante os ensaios. Use um bot de teste ou mantenha o Telegram desligado até conferir as associações.

## Diagnóstico local

```bash
lsusb -t
sudo -u monitor-rf python3 -B -c 'import sys; sys.path.insert(0, "/opt/monitor-rf/current"); import usb_radio; print(usb_radio.inventory())'
sudo journalctl -b -u monitor-rf.service -n 60 --no-pager
sudo journalctl -b -k --no-pager | grep -Ei 'disconnect|enumerate|reset high-speed|voltage|over-current|throttl'
vcgencmd get_throttled
vcgencmd measure_temp
df -h /var/lib/monitor-rf
```

O inventário reconhece receptores USB Realtek `0bda:2832` e `0bda:2838`. Se um receptor aparecer no Linux, mas estiver ocupado, confira se outro aplicativo ou o driver de TV digital está usando o dispositivo. Não rode `rtl_test` ou `rtl_sdr` em paralelo com a captura. O processo por canal chama `librtlsdr` diretamente em `usb_radio.py`.

Em um Pi dedicado, somente se `lsusb -t` mostrar `dvb_usb_rtl28xxu` ocupando o receptor, é possível reservar o equipamento para rádio desativando o carregamento automático desse módulo de TV. Isso afeta também outros dispositivos que usem esse módulo. Salve a linha `blacklist dvb_usb_rtl28xxu` em um arquivo próprio em `/etc/modprobe.d/` e reinicie em manutenção. Para reverter, remova a linha e reinicie.

## Testes de aceitação

| Ensaio | Resultado esperado |
| --- | --- |
| Instalar em sistema Lite sem monitor | O instalador valida o controle HDMI sem abrir o console de vídeo |
| Conectar o monitor após a instalação, ativar em Configurações e reiniciar | O dashboard reaparece no monitor e na resolução escolhidos sem comandos adicionais |
| Usar 1280×720, 1366×768 ou 1920×1080 | Os quatro indicadores do sistema mostram textos e valores acima das barras, inclusive na ausência de leitura |
| Desativar a tela pelo painel e reiniciar | A tela permanece desativada e pode ser reativada pelo navegador |
| Ligar com zero emissoras ativas | Painel orienta a configurar e nenhum SDR é aberto |
| Ativar 1, 2, 3 e 4 canais | Medições e escuta correspondem à frequência de cada porta |
| Selecionar 01, 02, 01 + 02 e 03 + 04 em quatro bots de teste | Alertas e normalizações do canal 01 chegam somente ao primeiro e ao terceiro bot |
| Aplicar filtros diferentes para a mesma emissora em dois bots | Cada bot envia o alerta e o retorno apenas para o tipo escolhido |
| Simular áudio baixo seguido de silêncio contínuo | O bot com os dois tipos envia uma abertura e um retorno. O bot apenas de silêncio avisa quando o silêncio é confirmado |
| Disparar o mesmo tipo em duas emissoras com dois segundos de diferença | Cada uma recebe aviso imediato após a confirmação, com o próprio horário de início |
| Normalizar e provocar outra falha no mesmo canal | O novo alerta não sofre bloqueio pela ocorrência anterior |
| Consultar /status e /falhas no privado do segundo bot | O texto, o gráfico e os totais consideram apenas o canal 02 |
| Reiniciar com quatro bots ativos | A seleção e os destinos de cada bot permanecem salvos |
| Repetir ou omitir uma porta ativa | Salvamento recusado e vínculos anteriores preservados |
| Desconectar um SDR com quatro canais ativos | Só a emissora daquela porta entra em falha |
| Reconectar na mesma porta | Leituras retornam sem intervenção e há uma normalização |
| Iniciar faltando um dos SDRs | As demais associações se mantêm, mesmo com índices diferentes |
| Reiniciar com os receptores conectados em outra ordem | As etiquetas físicas continuam correspondendo às emissoras |
| Alterar um canal com os outros ativos | Os outros canais continuam em operação |
| Manter todos ativos por pelo menos 24 h | Verificar interrupções, temperatura, alimentação, uso de CPU e espaço livre |

Faça os testes de desconexão fora de produção, com os dongles apoiados. Se houver falhas, verifique cabos, fonte e ventilação. Se precisar de hub com alimentação própria, repita as associações depois da mudança. O serviço não corrige mau contato nem insuficiência elétrica.

## Testes de software

Na raiz da cópia do projeto, com Python 3.11 ou posterior, NumPy, SciPy, Cairo, Node.js recente e GNU tar disponíveis, execute como usuário comum.

```bash
python3 -m unittest discover -p 'test_*.py'
node test_panel.cjs
python3 teste_fluxos.py
bash scripts/package.sh
(cd dist && sha256sum -c *.sha256)
```

Para simular o painel em uma estação de desenvolvimento, execute `python3 monitor.py` e abra `http://127.0.0.1:8080/configuracoes`. Os quatro caminhos são fictícios e os ajustes ficam em arquivos separados da coleta real. Os testes de USB simulam o sistema de arquivos do Linux, a enumeração da biblioteca e os descritores abertos. A bancada de sinais usa quatro fluxos sintéticos.

### Duração e recuperação na v0.1.6

Execute `python3 -m unittest test_timing -v` para simular as sequências com relógio controlado. Em bancada isolada, aplique áudio abaixo de −50 dBr por 15 s com RF válida, limite de −35 dBr e disparo de 10 s. Mantenha o áudio recuperado acima de −34 dBr por mais de 2 s. Confirme que a abertura ocorre após 10 s e a normalização após 17 s, com 15 s de falha. Compare o monitor web, o HDMI, a imagem do Telegram, os registros e o comando `/falhas`. Repita com uma recuperação interrompida antes dos 2 s e confira que a ocorrência continua.

### Troca de emissora na v0.1.7

Execute `python3 -m unittest test_swap test_audit -v`. O teste usa um banco temporário e simula o Telegram. No aparelho de bancada, troque a emissora de um canal com alerta aberto e confira os vínculos propostos, a confirmação, a auditoria e o filtro **Fim do monitoramento**. Compare o relatório de 24 h com `/status` e `/falhas`. Verifique após reinício se os limites, filtros e destinos correspondem às escolhas salvas.

## Ensaio de 24 horas com quatro receptores

Em **Monitor**, toque em **ppm** ao lado da frequência de cada canal. O bloco **Aquisição USB** aparece mesmo enquanto a estimativa de frequência ainda está em formação.

1. Confirme a emissora, a frequência e a porta dos quatro canais. Anote o horário inicial, a CPU global, a temperatura e a RAM.
2. Anote os valores por canal no início e depois de 1, 6, 12 e 24 horas. Use o HDMI e a escuta pelo navegador durante parte do ensaio. Observe se a contagem de blocos cresce em torno de quatro por segundo.
3. Exija 24 horas sem interrupções imprevistas, sem novos descartes, sem troca de emissora e sem reinícios. Verifique os registros de falha, inclusive se o contador reiniciar. Se houver falha, anote a hora e o canal para comparar com o diário do sistema.
4. Em bancada separada, retire um receptor e recoloque-o na mesma porta. Os outros três devem continuar recebendo. O canal afetado deve contar uma interrupção, mesmo com várias tentativas de reconexão. Confira a normalização e a escuta da emissora original.

### Interpretação

- A CPU é uma estimativa relativa a um núcleo. Soma o processo de captura, a thread de análise e o tempo de decodificação de áudio do canal. Pode ultrapassar 100% com tarefas em paralelo. A CPU geral inclui outras tarefas e tem uma escala diferente. O primeiro valor leva cerca de dois segundos. Um traço indica leitura indisponível.
- Cada bloco válido contém 256 mil pares I/Q em 250 ms. A idade é o intervalo desde o último bloco processado. Interrupções contam transições depois de a captura começar. Um receptor ausente na partida aparece sem leitura.
- **Descartadas** contabiliza pares I/Q completos lidos em blocos incompletos rejeitados e nos blocos recusados por atraso excessivo. Os dois blocos normais de estabilização por abertura ficam de fora.
- **Ausentes (est.)** usa o intervalo entre blocos válidos antes e depois da falha, descontando um bloco e multiplicando o tempo por 1.024.000 pares/s. Durante a interrupção a estimativa continua crescendo. Inclui a recuperação da captura e pode incluir amostras descartadas. Não some as colunas. O fluxo do RTL não traz uma sequência que permita medir toda perda no barramento USB.
- A causa exibida descreve o sintoma observado pelo software. Para investigar cabos, alimentação ou temperatura, compare os horários com os demais diagnósticos.

Os contadores residem em memória. Reiniciar o serviço ou alterar frequência, porta, ganho efetivo, correção em ppm ou ativação inicia outra sessão. Mudar apenas um limite de alarme preserva a sessão.

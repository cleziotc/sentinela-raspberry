# Dados analíticos e logs

O equipamento coleta mesmo sem uma página aberta. Em **Dados analíticos**, escolha uma emissora e uma janela de tempo. O nome, a frequência e o número do canal identificam a série. Se mudar o nome ou a sintonia, a série antiga continua disponível até os registros expirarem.

A cada bloco de 250 ms, o serviço registra os níveis usados pelo painel. O gravador reúne mínimos, máximos, soma e quantidade por minuto. A média exibida é aritmética na unidade indicada, ponderada pela quantidade de blocos válidos. RDS é uma estimativa da energia na faixa de 57 kHz. Também aparecem o valor por bloco, o piso estimado e a proporção de amostras saturadas. Sob RF baixa, a coleta dos parâmetros derivados é suspensa. Na saturação do conversor só o diagnóstico de saturação entra no histórico.

| Janela | Intervalo por ponto e por linha do CSV |
| --- | --- |
| 1 h, 6 h e 24 h | 1 minuto |
| 7 dias | 10 minutos |
| 30 dias | 30 minutos |
| 90 dias | 90 minutos |

Os gráficos preservam os extremos de cada intervalo. Toque ou mova o ponteiro para ler os valores. As lacunas indicam intervalos inteiros sem amostras válidas. Um ponto pode representar um intervalo parcial. O arquivo CSV usa ponto e vírgula e horário de Brasília. Os gráficos térmicos mostram a máxima e a faixa de variação. O CSV informa o horário do pico. As barras mantêm o pico móvel de 24 horas. A TV continua mostrando os sensores disponíveis.

## Desvio de frequência e piso espectral

No monitor, toque no indicador **ppm** ao lado da frequência. Ele compara a frequência média recebida com a nominal após a correção manual já configurada. Um desvio positivo de 103,1 Hz em 103,1 MHz corresponde a +1 ppm. A frequência exibida é uma estimativa e as casas decimais não garantem exatidão. O número inclui a referência do receptor, o transmissor e efeitos de recepção. Para calibrar o receptor, use uma referência conhecida.

- São usados quatro blocos de 250 ms por segundo. O cálculo aproveita a média do discriminador FM antes da remoção da componente contínua. A indicação se renova a cada segundo, depois de 30 segundos válidos.
- No navegador, até 2 ppm em módulo aparecem em verde. Acima de 2 ppm, em amarelo. Acima de 5 ppm, em vermelho. São referências visuais sem vínculo com os alarmes. O ajuste de sintonia continua manual.
- A indicação é suspensa com RF baixa, falha USB, saturação ou qualidade insuficiente. O cálculo recomeça após uma interrupção ou mudança de sintonia. A confiança é heurística. Descartamos blocos com deslocamento superior a 25 kHz, variação relativa da envoltória acima de 34% ou menos de 35 dB entre RF integrada e piso por kHz. Uma dispersão das médias de um segundo de até 50 Hz recebe indicação alta, até 180 Hz moderada e acima disso a estimativa fica oculta enquanto a janela estiver instável.
- O piso local usa oito espectros de 1024 amostras por bloco com janela Hann, espaçamento de 1 kHz e quartil inferior das potências normalizado para ruído branco. Excluímos o centro do receptor, as bordas e a faixa de 120 kHz de cada lado do centro da emissora. Outras portadoras, interferência e ganho influenciam o resultado. A unidade é dBFS por 1 kHz, distinta do piso do RDS em dBr.
- Os três primeiros gráficos de **Dados analíticos** compartilham o cursor. O histórico traz mínimos, médias e máximos por intervalo. A faixa de 24 horas no diagnóstico usa os valores já gravados. Lacunas correspondem à falta de amostras válidas, inclusive antes da instalação da v0.3.1.
- Quando disponível, o registro de alerta guarda o desvio no início e na confirmação. Se a estimativa for suspensa, o último valor válido é identificado como anterior, com idade de até cinco minutos. Uma queda de RF por si só não identifica a causa. Verifique a escuta, o piso e a estabilidade da recepção.

## Histórico do Raspberry Pi

As curvas de temperatura da CPU, uso de CPU, RAM e microSD seguem a janela escolhida e independem da emissora. A temperatura mostra o pico de cada intervalo. As porcentagens mostram a média ponderada pelo número de leituras válidas e a faixa entre mínimo e máximo. CPU e RAM são amostradas a cada dois segundos, temperatura a cada dez e microSD a cada minuto. Os dados de uso são consolidados por minuto e mantidos por até 90 dias. A coleta dessas novas séries começa na instalação da v0.1.2. Os gráficos mantêm as lacunas anteriores e o histórico térmico existente.

## Eventos

**Logs** permite combinar emissora, período, parâmetro e classificação. Alertas indicam quedas confirmadas pelos temporizadores. Falhas do receptor incluem perda de leitura e saturação. Normalizações registram o retorno. Uma evolução de áudio baixo para possível silêncio deixa outro registro. A lista mostra 50 ocorrências por página, com ordenação por horário. Os eventos transitórios do Monitor e da TV compartilham o mesmo relógio e a mesma prioridade.

### Tempo em falha

Ao selecionar uma emissora em **Eventos de RF**, o tempo em falha aparece ao lado da quantidade de registros. O total abrange todas as páginas do período e considera o parâmetro selecionado. Com todos os parâmetros, um segundo com várias falhas conta uma única vez. A classificação e a ordenação afetam apenas a lista e sua contagem. Em **Todas as emissoras** e na auditoria, o indicador fica oculto.

Cada ocorrência encerrada usa a duração registrada na normalização ou no fim do monitoramento. O alerta de abertura não soma uma segunda duração. Por exemplo, quatro pares de alerta e normalização com 22, 21, 22 e 22 segundos representam 8 registros e 00:01:27 em falha.

O cálculo inclui falhas confirmadas ainda ativas e considera apenas a parte que cai dentro do período. A página consulta os dados a cada 15 segundos. Quando faltam durações, o painel indica histórico parcial e soma apenas os intervalos conhecidos.

## Armazenamento no cartão

- Em modo dedicado, o serviço grava níveis e eventos em `/var/lib/monitor-rf/local.history.sqlite`. Na simulação usa um arquivo separado, `local-simulation.demo.sqlite`. Não são gravados áudio nem amostras I/Q.
- O gravador assíncrono solicita gravações a cada 30 segundos, na mudança de minuto e ao receber um evento. O último lote ainda em memória pode se perder em uma interrupção abrupta. Erros de gravação e perdas por fila cheia são sinalizados nas páginas de histórico.
- `thermal.sqlite` mantém até 90 dias de dados dos sensores disponíveis.
- A limpeza segue o relógio do Raspberry Pi, em ciclos de minuto. Verifique a sincronização de horário. A retenção é móvel, sem recuperação retroativa de eventos da versão anterior. A ocupação varia com as ocorrências. O SQLite reutiliza páginas liberadas.
- As consultas exigem a autenticação da rede no equipamento instalado. A interface local do HDMI não oferece os endpoints de histórico.

## Duração e relatório de 24 horas

Desde a v0.1.6, o monitor conta a partir do primeiro bloco abaixo do limite até o começo de uma recuperação estável de dois segundos. A contagem usa o mesmo relógio monotônico do HDMI. Um alarme das 15:12:22 às 15:12:37 dura 00:00:15. O tempo de disparo faz parte da duração de uma falha confirmada. Se áudio baixo evoluir para possível silêncio, o início é mantido.

O proprietário pode enviar `/falhas` no privado. A janela é móvel, de 24 horas até o momento da consulta. O relatório inclui as ocorrências encerradas e as ativas. Os horários de início e as durações exibidos são limitados à janela. Cada página traz até cinco ocorrências. Use `/falhas 2`, `/falhas 3` e assim por diante. A consulta é refeita a cada comando.

O gráfico mostra quantidade e duração por parâmetro para cada combinação de canal, nome e frequência monitorada, inclusive após a troca ou a desativação do canal. Cada emissora soma os intervalos com pelo menos um alerta, sem sobreposições. O total geral aplica a mesma regra entre as emissoras, incluindo eventuais sintonias anteriores. Se áudio falha por 15 s e o piloto falha por 10 s dentro desses 15 s, o gráfico mostra os dois tempos, e o total registra 15 s. O tempo com alerta inclui falhas locais de recepção e não comprova que o transmissor ficou desligado. Períodos sem monitoramento não permitem afirmar que a recepção esteve normal.

### Trocas e disponibilidade

Ao trocar o nome, mudar a sintonia, reconfigurar o receptor com reinício da aquisição ou desativar o canal, as falhas abertas são encerradas com a duração até aquele instante. Use **Logs → Eventos de RF → Classificação → Fim do monitoramento** para encontrar esses registros. Eles são distintos das normalizações. Os filtros do relatório seguem os canais que o bot acompanha no momento da consulta. Um bot desvinculado deixa de consultar o histórico daquele canal.

A v0.1.7 registra períodos de monitoramento por emissora com resolução de segundos. As leituras e as tentativas de aquisição durante falha do SDR mantêm a contagem. A troca ou desativação fecha o trecho. Um reinício do serviço ou um intervalo de mais de 5 s entre leituras ou tentativas inicia outro trecho. As pausas ficam fora do denominador. As tentativas com falha do receptor contam como tempo em falha.

A disponibilidade é a porcentagem do tempo monitorado sem nenhum alerta confirmado. Em 6 h com 30 s de falha, a disponibilidade é de 99,86%. O relatório considera a janela móvel de 24 h. Um traço substitui o percentual quando não há tempo medido, quando faltam dados da ocorrência ou quando uma falha ultrapassa os períodos conhecidos. Os eventos históricos anteriores permanecem no banco sem reconstrução retroativa da cobertura. O valor reflete a recepção observada no equipamento.

Cada página contém até oito quadros de emissora e cinco ocorrências. O relatório agendado envia páginas adicionais quando necessário para apresentar todas as emissoras. Use `/falhas 2` e as páginas seguintes para ver mais ocorrências.

## Auditoria

Em **Logs → Auditoria**, a conta administradora `fm` pode combinar conta, período, ação, resultado e ordem. A consulta inicial mostra as últimas 24 horas em horário de Brasília. Há 50 registros por página e atualização automática a cada 15 segundos. A aba **Eventos de RF** continua disponível para as contas de consulta. A saída HDMI fica fora da auditoria web.

Cada linha identifica data, hora, conta, IP observado pelo servidor, ação, resultado e detalhes. Compare a referência de sessão para distinguir acessos simultâneos da mesma conta. Ela é aleatória e independente da credencial de acesso. O IP pode ser o de um intermediário. Contas compartilhadas só identificam a conta usada.

- **Login** registra entradas, falhas de credenciais e o início do bloqueio temporário por excesso de tentativas. Em caso de falha, o nome é o informado na tentativa e a identidade não foi comprovada.
- **Logout** indica uso do botão Sair. **Expiração** indica 15 minutos sem interação, mesmo quando a aba foi fechada. O servidor verifica a cada cinco segundos e usa o horário limite da sessão. A duração conta desde o login.
- **Encerramento** identifica substituição por novo login, revogação por troca de senha ou exclusão da conta, limite de sessões e reinício do serviço. Neste último caso, o horário corresponde à detecção no início seguinte, sem estimar uma duração.
- **Operação** inclui abertura das páginas, início e fim de escuta, acessos negados e erros nas solicitações administrativas. As consultas automáticas e as renovações de sessão ficam fora do diário. Rejeições sem sessão são agrupadas por IP e operação em janelas de 30 segundos.
- **Configuração** mostra canal e valores anteriores e novos de sintonia, ganho, AGC, correção, janela de RDS, limites e temporizadores. Registra também conta criada, removida ou com senha redefinida, número do bot do Telegram, mudanças de canais, horário do relatório e teste de envio. O diário omite senhas, cookies, credenciais e IDs privados do bot.
- **Atualizações** registra a solicitação de verificar, instalar ou reverter uma versão. Consulte o resultado final em **Atualizações**. A inicialização do serviço registra a versão em execução.

O histórico começa na primeira inicialização. O arquivo local `/var/lib/monitor-rf/local.audit.sqlite` é separado do histórico das emissoras. A limpeza ocorre ao iniciar e a cada minuto de execução, com janela de 90 dias. Em caso de falha de gravação, o serviço emite um aviso e mantém a aquisição. A aba indica perdas detectadas desde a inicialização quando a consulta está disponível. O diário cobre operações pelo painel. Edições diretas via SSH e operações externas ao aplicativo ficam fora do escopo.

## Relatório em PDF

Em **Logs → Eventos de RF**, selecione os filtros e clique em **Exportar PDF**. O arquivo A4 é gerado no Raspberry Pi e baixado pelo navegador. A consulta usa o horário de Brasília no momento da exportação. Uma ocorrência recebida após a última atualização da tela pode aparecer no arquivo.

- **Filtros atuais** mantém a emissora, a janela, o parâmetro, a classificação e a ordem. Inclui todas as páginas da lista.
- **Tudo · 90 dias** considera todo o histórico disponível da aba nos últimos 90 dias, mantendo a ordem. Alterar um filtro volta a selecionar **Filtros atuais**.
- **Auditoria** exige conta administradora. A exportação usa conta, ação, resultado, período e ordem. Inclui IP, referência de sessão e detalhes registrados. O próprio pedido de PDF entra na auditoria com o código do documento depois da consulta.

A primeira página identifica o período, a seleção, as contagens e a distribuição dos registros. Com uma emissora selecionada, o cálculo do tempo em falha segue as mesmas regras da tela. A classificação afeta apenas as linhas e as respectivas contagens. O total por emissora une os intervalos sobrepostos, mesmo quando o detalhamento de dois parâmetros contém o mesmo trecho. A duração de cada recuperação pode incluir tempo anterior ao início do recorte.

A partir da v0.2.0, cada alerta e normalização armazena a curva disponível dos 60 segundos anteriores à captura, com o limite da época, sem áudio ou amostras I/Q. O instante de captura pode ser posterior ao início ou ao retorno por causa dos temporizadores. O código da ocorrência relaciona a abertura e a recuperação. A linha vermelha marca o instante do evento quando ele cabe na janela. O tracejado indica o limite. As evidências são compactadas e expiram com o registro.

Para eventos anteriores, o PDF usa os minutos vizinhos da mesma emissora e frequência, até cinco antes e cinco depois, quando disponíveis. As barras indicam extremos e a linha indica a média. A marca vertical representa o minuto do evento. Esses dados não recuperam a forma exata de quedas breves. Quando não há dados suficientes, o documento informa a ausência de curva. A falta de leitura do receptor não demonstra uma interrupção da transmissão.

O serviço gera um documento por vez e remove os arquivos temporários após o envio. A duração da exportação e o tamanho do arquivo dependem do volume de eventos. O serviço já utiliza Cairo e as fontes DejaVu presentes na instalação do Raspberry Pi.

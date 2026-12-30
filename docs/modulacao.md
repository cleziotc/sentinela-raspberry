# Modulação por emissora

Em **Monitor**, clique no VU **Modulação total** ou abra **Modulação** no menu. Escolha uma das emissoras disponíveis para sua conta. **Ouvir** inicia a escuta e **Parar** a encerra. A troca de canal também encerra a escuta. Há uma captura USB por canal, compartilhada por todos os usuários.

## Decodificador RDS

Abra **Modulação → RDS** e selecione a emissora. A captura de cada canal ativo alimenta o decodificador mesmo com o navegador fechado. A deênfase e a seleção mono ou estéreo da escuta não afetam os dados. Clique no resumo de PS e RT nas demais telas de modulação para abrir o canal correspondente.

No **Monitor** do navegador, cada cartão exibe o PS e o RT completos conforme são decodificados. As mensagens longas ocupam quantas linhas forem necessárias. Ao perder a leitura do receptor ou o sincronismo RDS, o painel substitui os textos por traços. A conta de consulta recebe apenas os textos das emissoras autorizadas. A tela HDMI permanece inalterada.

### Dados da emissora

- **PS** reúne os quatro segmentos do nome curto de até oito caracteres. O nome cadastrado no Sentinela permanece separado.
- **RadioText** mostra até 64 caracteres no grupo 2A e até 32 em 2B. A montagem termina com o código de fim de texto ou os 16 segmentos. A mudança da indicação A/B ou do formato reinicia a montagem. Os acentos do alfabeto RDS são convertidos para exibição no navegador.
- **RT+** mostra artista e título quando a aplicação é anunciada e as posições recebidas correspondem ao texto disponível. **LPS** mostra o nome longo em UTF-8 quando o grupo 15A é recebido.
- **PI** identifica o serviço. O painel exibe o código estendido **ECC**, o tipo de programa **PTY** pela tabela RDS, o nome **PTYN**, a indicação música ou fala **M/S** e os sinalizadores de programa e anúncio de trânsito **TP** e **TA**.
- **CT** apresenta a última data e hora transmitidas com o deslocamento local anunciado. O equipamento não ajusta seu relógio com esses dados. **AF** reúne a lista de frequências alternativas FM pelo método A do grupo 0A. O receptor permanece na frequência cadastrada.

Um traço indica ausência de informação válida. Algumas emissoras transmitem apenas parte desses campos. A perda de sincronismo remove os dados correntes. A retomada exige novo grupo válido.

### Qualidade e histórico

Para sincronizar, o decodificador verifica a sequência dos quatro blocos de 26 bits e os respectivos códigos de verificação. Só aceita grupos completos. A porcentagem de blocos válidos considera os blocos avaliados com enquadramento nos últimos 60 segundos. As 12 barras representam intervalos de 5 segundos. Os períodos de busca sem enquadramento ficam fora dessa conta. Confira também o estado de sincronismo atual.

Em **Grupos e histórico**, a distribuição considera os grupos completos dos últimos 60 segundos. O histórico em memória mantém as últimas 40 mudanças de PS e RT do receptor, com PI e horário de Brasília. Reconexão do receptor, perda de RF abaixo do limite, nova sintonia ou reinício podem zerar esse histórico. Os logs e a auditoria do equipamento continuam separados.

A injeção de RDS e o alarme de nível continuam medindo a energia ao redor de 57 kHz. É possível medir energia sem receber grupos válidos.

## Decodificador RDS2

Em **Modulação → RDS → RDS2**, selecione a emissora e use **Ouvir** se quiser acompanhar o áudio. A decodificação continua com a escuta desligada. PS, PI e RT na faixa superior são os do serviço principal em 57 kHz.

Acompanhe os fluxos 1, 2 e 3 em 66,5, 71,25 e 76 kHz. Cada um tem seu próprio relógio, sincronismo e contagem de erros nos últimos 60 segundos. O espectro usa a linha mais recente da cascata entre 54 e 80 kHz em bandas de 25 Hz.

- **Sem nível** indica que a estimativa de injeção está indisponível e o fluxo segue sem sincronismo.
- **Buscando** indica que há uma estimativa de nível e o receptor procura grupos válidos. Uma leitura de 2,7% por si só não comprova tráfego.
- **Sincronizado** indica que o receptor conseguiu verificar os quatro blocos de um grupo. Os percentuais podem incluir blocos anteriores a uma perda de sincronismo dentro da janela.
- **Grupos tipo C** conta os grupos válidos desse tipo nos três fluxos durante a janela. Eles podem carregar outras aplicações além das imagens.

### Imagens e arquivos

A recepção cobre anúncios pelo método 1 em canais RFT de 0 a 15, com AID FF7F para logotipo e FF80 para apresentação de imagens. O receptor reúne segmentos de cinco bytes por endereço, inclusive quando chegam por fluxos diferentes. A barra mede bytes únicos recebidos. Quando anunciado, o CRC do arquivo ou de cada trecho deve conferir. Um trecho incorreto aguarda retransmissão. É possível chegar a 100% e ainda aguardar o CRC.

A interface exibe PNG estático ou JPEG direto, até 163.840 bytes e 2.048 pixels por dimensão, após verificar estrutura e dimensões. O navegador faz a leitura final da imagem. Sem CRC de arquivo, a tela informa essa limitação. Até a próxima imagem ficar pronta, o painel identifica a última completa. Sem transmissão compatível, a área fica em espera. Outros formatos, aplicações privadas e textos encapsulados nos fluxos adicionais não são interpretados nesta etapa.

A montagem ao vivo e até 16 eventos por sintonia ficam em memória, restritos ao acesso da emissora. A perda dos três sincronismos limpa a recepção ao vivo. Um canal de arquivo sem atividade expira em dois minutos. Mudanças de sintonia ou de PI reiniciam a recepção. A galeria permanece disponível e os alarmes não mudam.

A bancada usa sinais sintéticos com RDS clássico e três fluxos adicionais, incluindo remontagem entre fluxos, erros de CRC e perda de sinal. A interoperabilidade com cada codificador precisa ser verificada no ar. Referências de protocolo e interoperabilidade incluem o [RDS Forum](https://rds.org.uk/pages/rds2-receivers.html), [redsea](https://github.com/windytan/redsea) e [OnAir-SDR](https://github.com/adswill/OnAir-SDR).

### Diagnóstico RFT

Abra **Modulação → RDS → RDS2** e expanda **Diagnóstico RFT** abaixo da barra do logotipo ou da apresentação de imagens. Na v0.7.2, a interface informa bytes exatos. Com 13.290 de 13.294 bytes, por exemplo, faltam quatro bytes. O índice 2658 identifica o último dos 2.659 segmentos desse arquivo, pois a numeração começa em zero.

- **Canal RFT, ID e versão** identificam a transferência. O canal RFT pode receber partes vindas dos três fluxos da emissora.
- **Tempo e taxa útil** mostram o tempo desde o primeiro anúncio aceito e a média de bytes únicos por segundo. A contagem de tempo termina quando a montagem e a verificação acabam. O campo **Último avanço** indica há quanto tempo chegou um novo segmento ou CRC.
- **Pendentes agora** inclui segmentos que ainda podem chegar na primeira passagem. A lista mostra até seis índices pendentes. Para estimar um novo ciclo, o receptor observa o retorno do último ao primeiro quarto dos endereços. A estimativa não altera o arquivo. A entrada no meio de um ciclo e a ordem dos três fluxos podem afetar essa contagem.
- **Faltavam ao virar o ciclo** mostra quantos segmentos ainda faltavam na última volta observada. **Repetidos** conta cópias idênticas já presentes. **Recuperados** conta segmentos aceitos depois de uma lacuna na virada ou de rejeição por CRC.
- **CRC do arquivo** indica se o transmissor anunciou essa verificação, quantos códigos chegaram, o resultado e eventuais falhas acumuladas. Em caso de erro, o receptor indica até seis índices de trechos a rever e descarta somente os trechos inválidos. Se houver um único CRC global, toda a imagem precisa ser recebida novamente.

O Sentinela conserva o progresso do logotipo entre ciclos quando a aplicação, o canal, o ID, a versão, o uso de CRC e o tamanho permanecem iguais. Se a emissora reenviar conteúdo divergente no mesmo endereço, mudar o descritor ou alterar um CRC já recebido, a montagem recomeça. **Últimos eventos** mostra o motivo. Para slides sem CRC, a alternância do marcador ainda indica uma nova imagem. Sem CRC de arquivo, o receptor depende da identificação enviada pelo codificador, da consistência dos segmentos repetidos e das verificações de formato.

Se a barra parar em 99%, compare os índices pendentes em dois ciclos. A permanência de um índice aponta onde investigar a transmissão e a recepção. O painel não inventa bytes ausentes. Se a barra chegar a 100% e o estado for **Aguardando CRC**, todos os bytes chegaram e ainda faltam códigos de verificação.

## Imagens recebidas

Em **Modulação → RDS → RDS2**, a faixa abaixo do espectro e das aplicações reúne os quatro últimos arquivos diferentes da emissora, entre logotipos e imagens de apresentação. A gravação ocorre mesmo com o navegador fechado. A galeria começa vazia na primeira atualização. Para aparecer ali, uma imagem da v0.7.2 precisa ser transmitida e recebida novamente.

- A hora de Brasília indica quando o Sentinela terminou de receber a imagem. Mantenha o relógio do equipamento sincronizado. A hora não depende do CT da emissora.
- Uma cópia idêntica a um dos quatro arquivos mantém a posição e o registro original. Ao chegar o quinto arquivo diferente, sai apenas o mais antigo. Arquivos incompletos, com formato rejeitado ou com CRC anunciado ainda pendente ou inválido não entram. **Não anunciado** indica que o receptor não pôde verificar o CRC do arquivo.
- Clique ou toque na miniatura para ver o original e o diagnóstico registrado na conclusão. Use as setas ou as miniaturas para navegar. Feche com o botão ×, Esc ou um clique fora da janela. A escuta continua na mesma página.
- O histórico segue o canal, o nome e a frequência da emissora, com as mesmas permissões do painel. Se mudar essa combinação, a galeria anterior volta ao restabelecer os três valores. Reiniciar, perder sinal e interromper uma transferência não apagam a galeria.
- No equipamento, o arquivo local `/var/lib/monitor-rf/local.rds2.sqlite` fica separado de logs e auditoria. Não há expiração por tempo. Em caso de aviso de falha, confira o espaço e as permissões de gravação. A inclusão e a retirada da imagem anterior formam uma única transação.

## Análise estéreo

Abra **Modulação → Estéreo** e selecione a emissora. O analisador usa o áudio decodificado com a deênfase configurada de 50 ou 75 µs. Funciona sem iniciar a escuta. Durante a reprodução, alterne entre **Mono** e **Estéreo** para comparar o som. A seleção e o volume do navegador não alteram os cálculos.

- **Imagem estéreo** mostra a soma na vertical e a diferença na horizontal. Um sinal igual nos dois canais desenha uma linha vertical. Um canal isolado produz uma diagonal. Canais iguais com polaridade oposta produzem uma linha horizontal.
- **Correlação de fase** compara os canais a cada 250 ms pela soma dos produtos L × R dividida pela raiz do produto das energias de L e R. Valores próximos de +1 indicam sinais semelhantes. Valores negativos persistentes merecem uma escuta em mono. Uma passagem breve abaixo de zero pode fazer parte da programação.
- **Forma de onda** mostra o mínimo e o máximo de cada trecho de 5 ms nos últimos 5 segundos. Os VUs L e R e as leituras (L+R)/2 e (L−R)/2 mostram picos em dBFS. O **Balanço** mostra a diferença de nível RMS em dB e indica o lado mais forte.
- **Soma mono** compara a potência de (L+R)/2 com a média das potências de L e R, em dB. Canais iguais resultam em 0 dB. Canais sem correlação dão cerca de −3 dB. Uma perda persistente acima de 6 dB destaca um possível cancelamento em vermelho. Esse destaque visual não gera alerta.
- **Correlação · 60 s** alterna com **Espectro MPX**. O navegador acumula o histórico enquanto a tela está aberta. A troca de emissora reinicia a janela. O rodapé mantém as injeções estimadas de piloto, RDS e RDS2.

As medições usam todas as amostras do bloco. Apenas os desenhos usam dados reduzidos. Sem sincronismo estéreo durante todo o bloco, as leituras estéreo ficam indisponíveis. Se um dos canais ficar abaixo de −60 dBFS RMS, o painel omite a correlação e o balanço. Se a potência média cair abaixo desse patamar, também omite a soma mono. Um traço indica leitura indisponível.

### Réguas de precisão

A v0.7.4 apresenta os picos de **(L+R)/2** e **(L−R)/2** de −60 a 0 dBFS. O nível da diferença pode ser baixo durante uma locução ao centro. Esses dois valores não recebem classificação.

A régua de **Balanço** vai de 6 dB à esquerda (L) até 6 dB à direita (R). O centro indica níveis RMS iguais. A régua de **Soma mono** vai de −12 a 0 dB e mostra quanto se perde na soma. Leituras fora da escala mantêm o valor numérico e o ponteiro no extremo correspondente.

| Classificação visual | Desvio do centro | Perda na soma mono |
| --- | --- | --- |
| Excelente · verde | Até 0,5 dB | Até 1,5 dB |
| Bom · azul | Acima de 0,5 até 1,5 dB | Acima de 1,5 até 3 dB |
| Moderado · amarelo | Acima de 1,5 até 3 dB | Acima de 3 até 6 dB |
| Ruim · vermelho | Acima de 3 dB | Acima de 6 dB |

As faixas são referências operacionais. O conteúdo da programação pode alterar o balanço e a compatibilidade mono. Após a leitura inicial, a classificação só cruza um limite quando três blocos consecutivos de 250 ms confirmam a mudança. O ponteiro acompanha cada bloco com transição suave. A falta de dados válidos remove imediatamente o ponteiro e a classificação da medida afetada. Nenhuma dessas faixas aciona alarmes.

## Espectro e cascata

Na tela **Modulação**, escolha a emissora e abra **Cascata**. O endereço direto do canal 1 é `/modulacao#cascata-1`. Os botões e a lista de emissoras respeitam as permissões da conta. O nome da estação, os ajustes, a escuta e a seleção de canal continuam no topo.

- **Cursor** mostra a frequência central e o nível da banda. Clique ou arraste no gráfico ou use as setas com o controle do cursor em foco. Na cascata, selecione uma linha para ler um instante anterior. A linha superior é a mais recente. Clique no espectro para voltar ao presente.
- **Zoom** amplia a região do cursor de 1× a 16×. O controle do cursor permite percorrer a faixa completa. Para ampliar o painel, use o botão no canto direito. Esc sai da ampliação.
- **Média 2 s** mostra em azul a média das potências lineares das últimas oito linhas válidas. **Pico 30 s** mostra em amarelo o maior valor de cada banda nas últimas 120 linhas. Durante a formação, ambos usam as linhas disponíveis. As duas curvas terminam no topo da cascata, mesmo com o cursor numa linha anterior.
- **Congelar** mantém o espectro e a cascata para inspeção. A escuta, os VUs, os alertas e a aquisição continuam. **Retomar** exibe novamente a janela atual. A troca de emissora encerra o congelamento e a escuta.

### Como interpretar

A FFT usa 200 ms de MPX antes da deênfase com janela Hann a cada bloco de 250 ms. O Sentinela soma em potência linear cinco linhas de 5 Hz por banda de 25 Hz. Os centros vão de 0 a 80 kHz, com bandas parciais nas pontas. O cursor lê os valores em passos de 0,5 dB. A referência de 0 dB é um seno de desvio de pico de 75 kHz concentrado em uma banda. A leitura por banda difere da potência MPX integrada em dBr e das injeções calculadas em janelas próprias.

A linha colorida identifica as regiões de L+R, piloto de 19 kHz, L−R centrado em 38 kHz, RDS de 57 kHz e RDS2 de 66,5, 71,25 e 76 kHz. A cor na cascata representa intensidade, do azul escuro ao laranja. Sinais abaixo de −90 dB e acima de −18 dB usam as cores extremas. Para verificar um pico estreito, amplie a região. Os marcadores indicam frequências esperadas e não confirmam a decodificação de dados.

Os VUs de áudio mostram picos digitais em dBFS de L e R reconstruídos após a deênfase e antes do volume de escuta, somente com sincronismo estéreo durante o bloco inteiro. Mudar a escuta para mono não altera a medição. Os VUs de desvio mostram a magnitude de cada polaridade em percentual de 75 kHz. A linha branca indica o limite da emissora. Os VUs acompanham o áudio durante a escuta sincronizada. O espectro e a potência MPX continuam no tempo da captura.

O histórico de até 30 segundos fica em memória por receptor. A página recebe primeiro o trecho disponível e depois apenas as linhas novas. Uma interrupção ou perda de validade reinicia a janela. Um equipamento calibrado é necessário para validar a precisão absoluta.

## Multicanal

Em **Modulação → Multicanal**, cada cartão corresponde a um canal habilitado e autorizado para sua conta. A numeração e a cor são as do canal original. Clique no nome para abrir a medição individual. A grade se adapta à largura disponível. O endereço direto é `/modulacao#multicanal`.

**Ouvir** troca a escuta para a emissora escolhida. O contorno e o botão **Parar** identificam a seleção. Os controles de volume, mono, estéreo e LED ficam acima da grade. Durante a escuta sincronizada, os VUs e as injeções desse canal acompanham o áudio. O espectro e a potência continuam acompanhando a captura. Ao mudar de tela, a escuta para.

O traço branco indica o pico retido de modulação. A potência MPX mostra o progresso até completar 60 segundos válidos. A condição do cartão acompanha os alertas do Monitor. Os limites de modulação e potência são visuais. Se um receptor ficar sem leitura, seus instrumentos ficam sem valores e os demais continuam operando.

### Espectro compacto

A tela reutiliza a FFT de cada bloco de 250 ms antes da deênfase. Soma as potências de linhas de 5 Hz em bandas de 200 Hz centradas de 0 a 80 kHz, com bandas parciais nas extremidades. A escala vertical vai de −90 a 0 dB. Um seno com desvio de pico de 75 kHz concentrado em uma banda corresponde a 0 dB. A referência de potência MPX em dBr é diferente. O traço compacto serve para comparação visual. Os indicadores numéricos de injeção usam suas próprias bandas de integração.

As marcas identificam L+R, piloto de 19 kHz, L−R centrado em 38 kHz, RDS de 57 kHz e RDS2 em 66,5, 71,25 e 76 kHz. As porcentagens estimam injeção. A presença de energia não comprova decodificação. Clique na faixa com PS e RadioText para abrir os dados decodificados em 57 kHz.

## Escuta e sincronismo

Em **Monitor** ou **Modulação**, inicie a escuta e selecione **Mono** ou **Estéreo**. A aba começa em estéreo automático e mantém a preferência ao alternar entre emissoras. A seleção atua localmente sobre o áudio e não muda a sintonia, os alarmes nem as gravações mono.

O LED verde indica decodificação estéreo sincronizada no trecho que está tocando. O decodificador verifica a amplitude e a coerência de fase do piloto, recupera a referência de 38 kHz, demodula a diferença e aplica a mesma deênfase à soma e à diferença. A matriz reconstrói os dois canais no navegador. O LED pode estar aceso em uma locução centralizada com conteúdo idêntico em L e R. Ele não verifica o dispositivo de saída do ouvinte.

A perda de sincronismo ou a recepção sem qualidade suficiente desliga o LED e suprime o canal de diferença. A escuta continua em mono quando há áudio disponível. O estéreo retorna automaticamente quando o sincronismo volta, salvo se **Mono** estiver selecionado. A interrupção do receptor encerra a escuta.

O gráfico histórico mantém o pico de cada bloco de 250 ms. A agulha de modulação, os picos instantâneos e os VUs de áudio e RF usam dez janelas de 25 ms por bloco. O navegador pode descartar quadros visuais atrasados. A retenção e o histórico permitem conferir os picos. A injeção é estimada por bloco. Os indicadores de estado e alarmes continuam independentes da reprodução.

O navegador usa o relógio de saída do áudio para mostrar os valores do canal ouvido. A reserva começa em 200 ms e pode subir até 400 ms após interrupções. Esses tempos não incluem a aquisição do bloco, rede, processamento ou latência dos alto-falantes e fones. A sincronização é aproximada. O fluxo usa cerca de 1,03 Mbit/s por ouvinte em ambos os modos, permitindo alternar sem reconexão. Sem escuta, a tela usa apenas as leituras enviadas em lotes.

Se a fila ficar atrasada, o navegador descarta áudio antigo e retoma a reprodução. Se o fluxo sincronizado for interrompido ou vier em formato inesperado, o navegador tenta uma vez o fluxo mono compatível. Nesse caso, o botão Estéreo fica desativado e os medidores voltam a acompanhar as leituras do servidor. Para tentar o estéreo novamente, clique em **Parar** e **Ouvir**.

## Potência MPX

O cartão azul usa o MPX completo após remover o centro estimado da portadora e antes da deênfase. A medição inclui o piloto, o canal de diferença estéreo e as subportadoras dentro da banda do receptor. A referência de 0 dBr é uma senoide que provoca desvio de pico de ±19 kHz. É o desvio produzido pela senoide, independentemente da frequência do tom. A intensidade sonora percebida exige outra medição.

Para cada uma das N amostras válidas em 60 segundos, o cálculo usa o desvio instantâneo corrigido em Hz. A potência relativa é `10 log10(2 × soma(desvio²) / (N × 19000²))`. A janela móvel de 30.720.000 amostras avança 250 ms de cada vez. O sistema guarda somas e contagens em RAM e dispensa guardar o MPX bruto. A referência segue [ITU-R BS.412-9](https://www.itu.int/rec/R-REC-BS.412-9-199812-I/en) e [ITU-R SM.1268-5](https://www.itu.int/rec/R-REC-SM.1268-5-201908-I/en). O limite inicial de +8,0 dBr é uma escolha operacional do painel. Ele não é um limite normativo.

Na partida e após uma lacuna, aguarde 60 segundos contínuos de dados válidos, mais o alinhamento do primeiro bloco. Enquanto isso, o cartão mostra o progresso. A escala do VU vai de −4 a +12 dBr e o número pode extrapolar a escala. O gráfico exibe o histórico das leituras integradas nos últimos 60 segundos. A média desse histórico é calculada em potência linear. Um intervalo sem leitura fica em branco.

## Tempo acima dos limites

As linhas mostram a duração acumulada e a fração do tempo válido com o módulo do desvio estritamente acima de 75 kHz e do limite escolhido. A 110%, o segundo limiar é 82,5 kHz. Se o limite for 100%, aparece apenas uma linha. Os intervalos se sobrepõem e as durações não devem ser somadas.

Cada marca mostra um bloco de 250 ms com pelo menos uma ultrapassagem. A contagem usa as amostras individuais das duas polaridades. A indicação **Parcial** usa somente o trecho válido já adquirido desde a partida ou a última interrupção. A potência e os contadores acompanham a aquisição, incluindo durante a escuta. Uma alteração do limite recalcula os tempos da janela atual. Uma nova sintonia ou correção de amplitude reinicia a integração. Esses indicadores não enviam alertas.

## Pico estatístico

Em **Modulação**, o número central continua mostrando o pico amostrado no intervalo de leitura. O traço branco retém o máximo por 1, 3 ou 5 segundos, conforme o ajuste da emissora. A leitura azul **Pico estatístico** usa essa mesma retenção. Compare-a com o traço branco. Ela pode superar o número central quando um pico anterior ainda está retido.

A cada 50 ms calculamos os percentis 0,1 e 99,9 do desvio com sinal e escolhemos o maior valor absoluto. Os extremos mais raros pesam menos nessa leitura. O histórico, o limite visual e os desvios positivo e negativo continuam usando os picos amostrados. Durante a escuta, a estatística usa blocos completos até o trecho ouvido. Um valor isolado não identifica a origem de uma falha.

## Continuidade e qualidade

Cada fluxo USB mantém seus próprios 2 ms de I/Q para sobreposição. A medição avança 250 ms por bloco com deslocamento de 1 ms em relação à aquisição. Na partida ou ao reiniciar a sobreposição, os primeiros e últimos 1 ms do bloco ficam fora da leitura imediata. O bloco seguinte recupera o último milissegundo. A primeira janela estatística tem 48 ms. Falha de RF, saturação, sintonia nova ou intervalo de leitura superior a 600 ms interrompem a continuidade.

A janela de Hann pondera apenas a estimativa do centro da portadora. O conteúdo subsônico pode deslocar essa média mesmo com sintonia fixa. Um bloco pode indicar redução de confiança quando ocorre pelo menos uma das condições abaixo.

- Diferença acima de 450 Hz entre centros consecutivos ou acima de 600 Hz entre as estimativas de início e fim do bloco. O desvio em ppm mostrado no cartão usa uma média separada de 30 segundos.
- Margem de RF sobre o piso estimado abaixo de 45 dB.
- Variação relativa da amplitude de RF de pelo menos 20%.
- Presença de amostras saturadas. Valores positivos inferiores a 0,01% aparecem como **< 0,01%**.

Cada emissora mantém os últimos 12 blocos válidos de 250 ms. Na partida ou após uma interrupção, **Avaliando** aparece enquanto a janela se forma, sem atrasar os medidores. Com 8 ou mais blocos afetados, aparece **Moderada**. Com 4 ou menos, aparece **Alta**. Entre 5 e 7, o indicador mantém a classificação anterior, com **Alta** como padrão inicial. Um bloco com vários motivos conta uma vez. Passe o mouse sobre o cartão para ver os motivos da redução de confiança.

Essa janela se aplica apenas à indicação de confiança. As condições que invalidam a medição continuam suspendendo a leitura imediatamente e reiniciam a avaliação. Os picos e as injeções de blocos válidos seguem disponíveis, inclusive durante a escuta.

Quando os centros consecutivos diferem em mais de 450 Hz, o milissegundo recuperado do bloco anterior usa a referência daquele bloco. Uma mudança abrupta dentro do bloco ainda pode influenciar temporariamente os picos. O sistema não interpola lacunas nem ajusta o PPM ou o ganho automaticamente.

## Interpretação

- Na tela Modulação, o número central indica o maior módulo dos picos positivo e negativo observados no último intervalo de aproximadamente meio segundo. A agulha e as barras têm movimento suavizado. O áudio e a RF mostram a média de potência no intervalo, convertida para dB. Durante a escuta sincronizada, o cartão da emissora em Monitor segue o mesmo critério. A referência de 100% é 75 kHz. O traço branco marca o pico retido e a marca vermelha indica o limite escolhido. A escala termina em 130% e o número central continua mostrando o valor calculado.
- O histórico em memória cobre até 60 segundos. Mínima, média aritmética e máxima consideram apenas os picos de blocos válidos. A média de picos é diferente da potência MPX em dBr. A troca de sintonia, a correção de amplitude e o reinício descartam a janela. O histórico de ocorrências permanece separado.
- A demodulação usa um ramo de banda larga antes da deênfase. O receptor digitaliza a 1,024 MS/s. O processamento filtra o canal, reduz para 512 kS/s, calcula as diferenças de fase, remove o centro estimado e aplica transição de 80 a 92 kHz. A sobreposição preserva as transições internas do fluxo válido.
- Uma janela Hann de 200 ms estima as injeções pelo desvio de pico de uma senoide de mesma potência, descontando o piso local. O piloto usa 19 kHz ±25 Hz. RDS e RDS2 usam ±2,25 kHz ao redor de 57, 66,5, 71,25 e 76 kHz. Um traço indica estimativa indisponível. Ruído e interferências também podem ocupar essas faixas. A confirmação de dados exige decodificação.
- RF abaixo do limite, saturação, interrupção, variação excessiva de amplitude ou margem insuficiente sobre o piso suspendem a estimativa. A confiança é uma indicação operacional. Ruído, multipercurso, canais adjacentes, ganho e filtros podem alterar os picos. Compare com uma referência antes de decidir ajustes no transmissor.

## Ajustes e validação

O administrador usa **Limites** ou o atalho por canal em **Configurações**. Os ajustes são associados ao canal, nome, frequência e porta USB nos arquivos `local.modulation.json` e `local.mpx.json`. Uma combinação nova começa nos padrões. Os ajustes ficam registrados na auditoria.

| Ajuste | Padrão | Efeito |
| --- | --- | --- |
| Limite | 100% | De 90 a 110%, em passos de 1%. Apenas indicação visual, sem aviso de modulação no Telegram. |
| Limite MPX | +8,0 dBr | De −4,0 a +12,0 dBr, em passos de 0,1 dB. Referência visual local. |
| Retenção | 3 s | 1, 3 ou 5 segundos. |
| Deênfase | 75 µs | 50 ou 75 µs. Afeta a escuta, as gravações e o nível de áudio L+R. Confira o limite de silêncio ao mudar. |
| Correção | 0% | De −10 a +10% sobre a amplitude usada em picos, potência, durações e injeções. Independente da correção de sintonia em ppm. |

1. Verifique o nível de RF, a saturação e as interrupções em cada receptor com todos os canais em uso.
2. Com gerador de referência, aplique modulação senoidal de 1 kHz e confira desvios de 37,5, 75 e 82,5 kHz. Os valores nominais são 50%, 100% e 110%. Só ajuste a correção se houver diferença proporcional e repetível, usando 100 × (referência / leitura − 1).
3. Confira a resposta das subportadoras com sinais conhecidos. Alterne a deênfase e verifique que a leitura MPX permanece estável.
4. Durante a validação contínua com quatro receptores, acompanhe a contagem de interrupções e a CPU. A simulação de software não certifica o conjunto de RF, alimentação e USB do Raspberry.

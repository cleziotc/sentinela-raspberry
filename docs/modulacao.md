# Modulação por emissora

Em **Monitor**, clique no VU **Modulação total** ou abra **Modulação** no menu. Escolha uma das emissoras disponíveis para sua conta. **Ouvir** inicia a escuta e **Parar** a encerra. A troca de canal também encerra a escuta. Há uma captura USB por canal, compartilhada por todos os usuários.

## Escuta e sincronismo

Em **Monitor** ou **Modulação**, inicie a escuta e selecione **Mono** ou **Estéreo**. A aba começa em estéreo automático e mantém a preferência ao alternar entre emissoras. A seleção atua localmente sobre o áudio e não muda a sintonia, os alarmes nem as gravações mono.

O LED verde indica decodificação estéreo sincronizada no trecho que está tocando. O decodificador verifica a amplitude e a coerência de fase do piloto, recupera a referência de 38 kHz, demodula a diferença e aplica a mesma deênfase à soma e à diferença. A matriz reconstrói os dois canais no navegador. O LED pode estar aceso em uma locução centralizada com conteúdo idêntico em L e R. Ele não verifica o dispositivo de saída do ouvinte.

A perda de sincronismo ou a recepção sem qualidade suficiente desliga o LED e suprime o canal de diferença. A escuta continua em mono quando há áudio disponível. O estéreo retorna automaticamente quando o sincronismo volta, salvo se **Mono** estiver selecionado. A interrupção do receptor encerra a escuta.

O gráfico histórico mantém o pico de cada bloco de 250 ms. A agulha de modulação, os picos instantâneos e os VUs de áudio e RF usam dez janelas de 25 ms por bloco. O navegador pode descartar quadros visuais atrasados. A retenção e o histórico permitem conferir os picos. A injeção é estimada por bloco. Os indicadores de estado e alarmes continuam independentes da reprodução.

O navegador usa o relógio de saída do áudio para mostrar os valores do canal ouvido. A reserva começa em 200 ms e pode subir até 400 ms após interrupções. Esses tempos não incluem a aquisição do bloco, rede, processamento ou latência dos alto-falantes e fones. A sincronização é aproximada. O fluxo usa cerca de 1,03 Mbit/s por ouvinte em ambos os modos, permitindo alternar sem reconexão. Sem escuta, a tela usa apenas as leituras enviadas em lotes.

Se a fila ficar atrasada, o navegador descarta áudio antigo e retoma a reprodução. Se o fluxo sincronizado for interrompido ou vier em formato inesperado, o navegador tenta uma vez o fluxo mono compatível. Nesse caso, o botão Estéreo fica desativado e os medidores voltam a acompanhar as leituras do servidor. Para tentar o estéreo novamente, clique em **Parar** e **Ouvir**.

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

O administrador usa **Limite** ou o atalho por canal em **Configurações**. Os ajustes são associados ao canal, nome, frequência e porta USB no arquivo local.modulation.json. Uma combinação nova começa nos padrões. Os ajustes ficam registrados na auditoria.

| Ajuste | Padrão | Efeito |
| --- | --- | --- |
| Limite | 100% | De 90 a 110%, em passos de 1%. Apenas indicação visual, sem aviso de modulação no Telegram. |
| Retenção | 3 s | 1, 3 ou 5 segundos. |
| Deênfase | 75 µs | 50 ou 75 µs. Afeta a escuta, as gravações e o nível de áudio L+R. Confira o limite de silêncio ao mudar. |
| Correção | 0% | De −10 a +10% sobre picos e injeções. Independente da correção de sintonia em ppm. |

1. Verifique o nível de RF, a saturação e as interrupções em cada receptor com todos os canais em uso.
2. Com gerador de referência, aplique modulação senoidal de 1 kHz e confira desvios de 37,5, 75 e 82,5 kHz. Os valores nominais são 50%, 100% e 110%. Só ajuste a correção se houver diferença proporcional e repetível, usando 100 × (referência / leitura − 1).
3. Confira a resposta das subportadoras com sinais conhecidos. Alterne a deênfase e verifique que a leitura MPX permanece estável.
4. Durante a validação contínua com quatro receptores, acompanhe a contagem de interrupções e a CPU. A simulação de software não certifica o conjunto de RF, alimentação e USB do Raspberry.

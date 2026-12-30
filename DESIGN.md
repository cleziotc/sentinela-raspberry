# Referência visual do monitor de modulação

A referência para as telas de modulação é o protótipo V3 aprovado. Para **Atualizações**, prevalece a página da **v0.3.3** em [admin.html](https://github.com/cleziotc/sentinela-raspberry/blob/v0.3.3/admin.html). Aplicar essas referências às prévias, aos vídeos e às telas implementadas. Conferir as telas lado a lado antes de publicar a interface. Preservar posições, hierarquia, tipografia, cores por canal, escalas, marcadores, VUs e gráficos.

- **Visão geral** e **Multicanal** devem permitir identificar a emissora em escuta e alternar a monitoração entre os canais autorizados. Manter o comando de escuta em todas as telas de análise.
- **Cascata** e cada espectro MPX devem marcar RDS e RDS2. Dar leitura própria aos níveis de RDS e de RDS2.
- **Estéreo** deve respeitar a seleção de deênfase de 50 ou 75 µs na escuta. A medição de potência do MPX completo em dBr usa o sinal antes da deênfase e uma janela de 60 segundos.
- **RDS e RDS2** deve mostrar dados decodificados, incluindo PS e RadioText de até 64 caracteres. Distinguir presença de energia de dados válidos.
- Permitir configurar até 110% como limite operacional normal de modulação. Diferenciar falta de dados, formação da medição e falha.

A v0.3.2 preserva o monitor atual. O diagnóstico adicional fica recolhido junto ao indicador de ppm.

## Modulação na v0.4.0

A tela individual segue a prévia aprovada para esta etapa. A seleção de emissora, a escuta e o limite ficam acima do histórico de 60 segundos e do mostrador circular. A segunda linha reúne áudio e RF, injeções e confiança da leitura. Os gráficos respeitam as lacunas e o traço branco indica pico retido. No celular, os instrumentos aparecem em uma coluna.

## Modulação na v0.4.6

No painel Full HD, o histórico fica à esquerda, o instrumento circular ao centro e a potência MPX à direita, em azul. Logo abaixo, a faixa temporal de 60 segundos reúne o tempo acumulado e a porcentagem acima de cada limite. Quando o limite selecionado coincide com 100%, as duas linhas se unem. Os cartões de áudio e RF, injeção e confiança permanecem na parte inferior. A escuta e os limites continuam no topo, ao lado da emissora. Telas menores reorganizam os cartões.

## Multicanal na v0.4.7

No painel Full HD, a grade V3 exibe até quatro cartões em duas colunas. Cada cartão tem identificação, escuta, potência MPX e estado no topo. O espectro de 0 a 80 kHz fica à esquerda e os VUs à direita. O rodapé separa as três injeções RDS2, o piloto e o RDS. Enquanto a análise estéreo e a decodificação de dados estão em desenvolvimento, a faixa de informações mostra confiança, pico, desvio e deênfase. Os dois VUs inferiores mostram L+R e RF.

## Cascata na v0.5.0

O painel principal segue a divisão 1280 × 550 do V3. À esquerda ficam os controles, o espectro colorido de 0 a 80 kHz, a cascata de 30 segundos e a escala de intensidade. À direita ficam os quatro VUs verticais, a potência MPX, as injeções e o estado estéreo. A faixa superior mantém o seletor, a escuta, os limites e o acesso às outras telas. Em telas estreitas, os VUs passam para baixo. Monitor e Dados analíticos usam títulos independentes do modelo do equipamento.

## Estéreo na v0.6.0

O goniômetro fica entre os VUs L e R, com a correlação de fase logo abaixo. A coluna da direita reúne as formas de onda, soma, diferença, balanço e perda em mono. O quadro inferior alterna entre espectro MPX e histórico de correlação, mantendo as injeções de piloto, RDS e RDS2 visíveis. Em telas estreitas os quadros ficam empilhados. A seleção de emissora e a escuta seguem o padrão da Cascata.

## RDS na v0.7.0

O nome curto e o RadioText ficam em destaque acima dos dados de serviço e da tabela de qualidade. A segunda aba mostra os grupos e o histórico de texto por emissora. O cabeçalho conserva a escuta e a seleção de canal. A linha de RDS em 57 kHz exibe sincronismo e blocos válidos. Na v0.7.0, as três linhas de RDS2 indicavam somente níveis.

## RDS2 na v0.7.1

A terceira aba conserva a troca de canal e a escuta. PS, PI e RT vêm do RDS de 57 kHz. A coluna esquerda reúne a qualidade dos quatro fluxos e o espectro ampliado. A direita apresenta as duas transferências e os últimos eventos. No celular, os cartões ficam em sequência. Exibir apenas imagens recebidas pelo ar. Ao receber uma nova imagem, identificar a última completa. Diferenciar busca, falta de nível e sincronismo confirmado.

## Transferências RDS2 na v0.7.2

Mostrar na própria linha do arquivo a contagem exata de bytes e, abaixo da barra, o saldo pendente ou o estado do CRC. A seção expansível **Diagnóstico RFT** mantém os detalhes ao lado da imagem no desktop. No celular, os dados ocupam toda a largura do cartão. O painel de eventos registra mudanças de identificação e os motivos de reinício.

## Atualizações a partir da v0.3.3

- Manter os cartões **Em execução** e **Última versão estável**, o estado da atualização, as notas e o histórico local.
- Preservar o seletor **Restaurar versão local** com até três versões anteriores compatíveis presentes no equipamento. Atualizar os números a cada release e manter a seleção enquanto a página consulta o estado.
- Representar também a lista vazia, a confirmação da troca e a opção **Voltar à instalada** quando uma versão restaurada estiver em execução. Manter visível o aviso sobre reinício, proteção dos logs e auditoria.

## Galeria RDS2 na v0.7.3

A faixa **Imagens recebidas** fica abaixo das duas colunas do RDS2. Cada miniatura indica o tipo, a hora e a data de conclusão. A primeira tem o destaque **Mais recente**. No computador há quatro posições lado a lado. Em telas menores a faixa passa para duas ou uma coluna.

A ampliação mantém a tela e a escuta atuais. A janela reúne a imagem sem cortes, os dados técnicos, a identificação da emissora e uma fila de miniaturas. O efeito de abertura respeita a preferência de movimento reduzido. Se a imagem aberta sair da fila, ela continua visível até o usuário navegar ou fechar.

## Réguas estéreo e RDS no Monitor na v0.7.4

A opção 2 mantém as quatro escalas fixas sob as formas de onda. A primeira linha contém os picos M e S, a segunda traz balanço e soma mono. Um ponteiro branco indica a posição atual. O valor numérico acompanha a medição mesmo fora da escala. A cor e o texto da classificação complementam o ponteiro. Em telas estreitas as réguas ficam em uma coluna.

No **Monitor**, o nome cadastrado, a frequência e a escuta permanecem no topo. O PS divide uma linha com o horário. O RT ocupa a largura disponível abaixo, com quebra automática e sem rolagem horizontal. A ausência de texto é indicada por um traço.

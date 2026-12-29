# Referência visual do monitor de modulação

A referência para as novas telas é o protótipo V3 aprovado. Conferir as telas implementadas lado a lado com o protótipo antes de publicar a interface. Preservar posições, hierarquia, tipografia, cores por canal, escalas, marcadores, VUs e gráficos.

- **Visão geral** e **Multicanal** devem permitir identificar a emissora em escuta e alternar a monitoração entre os canais autorizados. Manter o comando de escuta em todas as telas de análise.
- **Cascata** e cada espectro MPX devem marcar RDS e RDS2. Dar leitura própria aos níveis de RDS e de RDS2.
- **Estéreo** deve respeitar a seleção de deênfase de 50 ou 75 µs na escuta. A medição de potência do MPX completo em dBr usa o sinal antes da deênfase e uma janela de 60 segundos.
- **RDS e RDS2** deve mostrar dados decodificados, incluindo PS e RadioText de até 64 caracteres. Distinguir presença de energia de dados válidos.
- Permitir configurar até 110% como limite operacional normal de modulação. Diferenciar falta de dados, formação da medição e falha.

A v0.3.2 preserva o monitor atual. O diagnóstico adicional fica recolhido junto ao indicador de ppm.

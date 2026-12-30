# FM Sentinela Raspberry • Plano de versões

O monitor de transmissão deve continuar operando com até quatro receptores independentes. O processamento de modulação usa a captura existente de cada porta. Um cliente de visualização lento não deve atrasar o caminho de alarmes.

| Versão prevista | Entrega | Verificação principal |
| --- | --- | --- |
| 0.3.2 | Diagnóstico e separação das etapas de processamento | [Ensaio de 24 horas](docs/bancada.md#ensaio-de-24-horas-com-quatro-receptores) |
| 0.3.3 | [Restauração de até três versões locais](docs/restauracao.md) | Preservar logs, auditoria e o [seletor de Atualizações](DESIGN.md#atualizações-a-partir-da-v033) nas próximas versões |
| 0.4.0 | [Modulação por emissora, histórico de 60 s e deênfase](docs/modulacao.md) | Sinais de referência e limites por emissora |
| 0.4.1 | Escuta mono/estéreo e medidores sincronizados | Separação L/R, perda do piloto, relógio de saída e quatro escutas simultâneas |
| 0.4.2 | Recuperação de áudio e legibilidade | Escuta no Chrome, rajadas de rede e retenção de picos |
| 0.4.3 | Precisão e pico estatístico | Graves, pulsos na troca de blocos e saltos de sintonia |
| 0.4.4 | Continuidade da medição com RF válida | Variações do centro, picos e escuta sincronizada |
| 0.4.5 | Estabilidade da confiança da medição | Variações breves, degradação persistente e perda de sinal |
| 0.4.6 | Potência MPX e tempo acima dos limites | Janela de 60 s, lacunas e limites configuráveis |
| 0.4.7 | Multicanal e refinamento da visão geral | Comparação com o [layout V3](DESIGN.md) e escuta |
| 0.5.0 | [Espectro MPX e Cascata](docs/modulacao.md#espectro-e-cascata) | Conferir frequências e marcações RDS e RDS2 |
| 0.6.0 | [Análise estéreo](docs/modulacao.md#análise-estéreo) com a deênfase configurada | Testes L/R e 50/75 µs |
| 0.7.0 | [Decodificação RDS em 57 kHz](docs/modulacao.md#decodificador-rds) | Dados conhecidos, CRC e perda de sincronismo |
| 0.7.1 | [Decodificação RDS2 e imagens RFT](docs/modulacao.md#decodificador-rds2) | Três fluxos conhecidos e verificação dos arquivos |
| 0.7.2 | [Recuperação e diagnóstico RFT](docs/modulacao.md#diagnóstico-rft) | Repetições com perdas distintas, troca de versão e CRC |
| 0.7.3 | [Galeria persistente de imagens RDS2](docs/modulacao.md#imagens-recebidas) | Recepção, repetição, quinta imagem, reinício e isolamento por emissora |
| 0.7.4 | [Réguas de precisão](docs/modulacao.md#réguas-de-precisão) e textos RDS no Monitor | Limites, estabilidade, perda de sincronismo e escopo por emissora |
| 0.8.0 e 0.8.1 | Alarmes, históricos e relatórios | Rastreabilidade por emissora |
| 0.9.0 e 0.9.5 | HDMI, desempenho e calibração | Comparação com referência e ensaio de 168 horas |
| 1.0.0 | Versão final | Resultados de bancada, documentação e atualização pelo painel |

A sequência é uma previsão. Cada etapa depende da validação da anterior. Os recursos posteriores à 0.7.4 ainda estão planejados.

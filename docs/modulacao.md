# Modulação por emissora

Em **Monitor**, clique no VU **Modulação total** ou abra **Modulação** no menu. Escolha uma das emissoras disponíveis para sua conta. **Ouvir** inicia a escuta mono e **Parar** a encerra. A troca de canal também encerra a escuta. Há uma captura USB por canal, compartilhada por todos os usuários.

## Interpretação

- O mostrador indica o maior módulo dos picos positivo e negativo de cada bloco de 250 ms. A referência de 100% é 75 kHz. O traço branco marca o pico retido e a marca vermelha indica o limite escolhido. A escala termina em 130% e o número central continua mostrando o valor calculado.
- O histórico em memória cobre até 60 segundos. Mínima, média aritmética e máxima consideram apenas os picos de blocos válidos. A média de picos é diferente da potência MPX em dBr. A troca de sintonia, a correção de amplitude e o reinício descartam a janela. O histórico de ocorrências permanece separado.
- A demodulação usa um ramo de banda larga antes da deênfase. O receptor digitaliza a 1,024 MS/s. O processamento filtra o canal, reduz para 512 kS/s, calcula as diferenças de fase, retira a média e aplica transição de 80 a 92 kHz. Descarta 1 ms em cada extremidade para evitar transientes. Picos muito curtos nessa região podem passar despercebidos.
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

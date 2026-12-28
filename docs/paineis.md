# Painéis remotos e acesso por emissora

## Operação

Em **Configurações → Painéis remotos**, digite o código de oito caracteres do monitor e informe um nome único, por exemplo **Sala da diretoria**. O código vale dez minutos. Cada monitor requer autorização individual. A lista informa o estado, o horário do último contato e a telemetria declarada pelo dispositivo.

1. Marque as emissoras deste painel. Se deixar a seleção vazia, a tela remota fica sem emissoras.
2. Para cada emissora, marque os bots que receberão os avisos de perda e retorno da conexão. Um bot precisa estar ativo, atender a emissora e possuir destino de alertas. Os avisos de painel têm seleção própria, independente dos filtros de falha de RF.
3. Use **Painéis por emissora** para revisar a distribuição e editar vínculos. **Editar** também permite renomear o monitor. **Revogar** remove o acesso. Uma próxima conexão exige nova aprovação.
4. Em **Logs → Auditoria**, filtre por **Painéis** para conferir autorizações, alterações, revogações e avisos. A indisponibilidade de um monitor remoto não altera os indicadores de transmissão.

O servidor aguarda o primeiro contato autorizado. Depois disso, verifica o estado a cada dois segundos. Após 60 segundos sem contato, registra uma ocorrência para cada emissora ativa com avisos selecionados. Cada destino recebe um aviso de abertura e outro no retorno. Se um mesmo bot acompanhar duas emissoras daquele painel, pode receber dois avisos identificados. O servidor dá uma tolerância de 60 segundos após reiniciar e preserva as ocorrências abertas. O último horário de contato salvo em disco pode ter até cinco minutos de defasagem após uma interrupção.

O servidor sabe que perdeu contato, mas não distingue falta de energia, queda da internet ou falha do cliente. Se a própria central perder acesso ao Telegram, o envio fica sujeito à fila e à volta da conectividade.

## Usuários

Em **Configurações → Usuários de consulta**, escolha pelo menos uma emissora ao criar uma conta. Use **Emissoras** para revisar acessos. A conta administrativa fm mantém o controle do equipamento. Contas anteriores à v0.3.0 mantêm acesso geral até a primeira seleção explícita. Redefinir a senha preserva a seleção. As alterações de acesso invalidam as sessões da conta.

O vínculo usa o canal, o nome e a frequência. Se a emissora mudar, a seleção anterior continua permitindo consultar o histórico daquela identidade enquanto estiver autorizada. A nova sintonia exige autorização própria. Ao salvar a seleção novamente, só as identidades marcadas permanecem autorizadas. A auditoria geral é exclusiva do administrador. A telemetria do Raspberry Pi é comum a todas as emissoras.

## Integração do futuro cliente

O cliente do Raspberry Pi 2 será instalado separadamente. Não inclua senhas nem uma identidade pronta na imagem do cartão. Gere no primeiro início 32 bytes aleatórios por dispositivo, guarde o segredo localmente com permissões restritas e represente-o em 64 caracteres hexadecimais minúsculos. Use HTTPS com certificado válido. Não registre o cabeçalho de autenticação em logs.

Envie POST para `/api/panel/v1` com `Authorization: Bearer <segredo>` e `Content-Type: application/json`. O corpo pode ser `{}` ou incluir os campos abaixo, até 512 bytes. Omita os sensores ausentes.

```json
{"ip":"192.168.1.42","cpu":9.3,"temp":48.1,"version":"0.1.0"}
```

- `pending` devolve `code`, `expires_in` e `retry` em segundos. Mostre o código no próprio monitor e consulte novamente após cinco segundos. Há até 64 solicitações simultâneas e 64 painéis autorizados.
- `ok` devolve `name`, `timestamp` Unix, `layout=columns`, `retry=2` e `stations` em ordem de canal. Substitua os dados anteriores integralmente. Cada estação inclui `slot`, `name`, `mhz`, `receiver`, `signals` e `incidents`. Somente emissoras ativas autorizadas são enviadas.
- O receptor indica `ok`, `waiting` ou `fault`. Cada sinal de áudio, RF, piloto e RDS indica `ok`, `countdown` com `seconds` e `delay`, `fault`, `suspended` ou `unavailable`. Abaixo da emissora, exiba o motivo e a duração de cada ocorrência conforme o HDMI local. Os estados são `active`, `recent` e `resolved`.
- Se receber `pending` de novo, limpe os dados anteriores. Em `retry`, consulte novamente no intervalo indicado. Em HTTP 429 aguarde 60 segundos. Em perda de contato, sinalize dados indisponíveis e evite mostrar condições antigas como normais.

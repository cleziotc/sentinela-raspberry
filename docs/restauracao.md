# Restauração de versão no Raspberry Pi

Em **Atualizações**, confira a versão em execução. Escolha **Restaurar versão local**, selecione o destino e confirme a troca. O administrador precisa entrar novamente após o reinício. A recepção fica interrompida durante a troca, portanto programe uma janela de manutenção.

A v0.7.4 reconhece as três versões anteriores abaixo. A lista mostra somente as cópias presentes em `/opt/monitor-rf/releases` que correspondam aos arquivos oficiais. Uma instalação nova pode ter a lista vazia. Uma versão pulada na atualização não será baixada. A restauração funciona sem consultar o GitHub.

| Destino | Recursos |
| --- | --- |
| v0.7.3 | Galeria RDS2 e leituras numéricas de estéreo, sem PS e RT no Monitor |
| v0.7.2 | Diagnóstico RFT e recepção de imagens ao vivo, sem galeria |
| v0.7.1 | RDS2 e imagens, sem o diagnóstico detalhado de transferências |

A v0.7.3 mantém a galeria em funcionamento. A v0.7.2 e a v0.7.1 preservam os arquivos, mas não exibem nem arquivam imagens na galeria. Ao voltar à v0.7.4, selecione a mesma emissora para rever as imagens.

As três versões anteriores leem os ajustes de modulação existentes. O limite de potência fica em arquivo separado e é usado a partir da v0.4.6. A integração recomeça após o reinício.

O seletor permanece disponível em todas as versões restauradas. A versão escolhida persiste após reiniciar o Raspberry. Para instalar uma nova atualização do GitHub, selecione a versão marcada como **Instalada** e clique em **Voltar à instalada**. Depois use **Verificar versões**.

## O que acontece com os dados

- A operação mantém os bancos atuais. Uma falha registrada depois da atualização continua disponível ao retornar a uma versão anterior. Os campos exclusivos de uma versão mais recente podem ficar invisíveis até voltar a ela.
- A auditoria recebe a solicitação com usuário, origem e destino, além do resultado da verificação. Os registros seguem a retenção normal de 90 dias.
- Antes de reiniciar, o serviço sincroniza a fila de eventos e cria cópias SQLite dos bancos de histórico e auditoria em `/var/lib/monitor-rf/restore-backup`. Essas cópias são substituídas na próxima restauração. Não incluem gravações de áudio nem constituem backup externo. Nenhuma cópia antiga é colocada sobre os bancos ativos.
- A troca exige espaço para as cópias mais uma reserva de 128 MiB. Se a cópia ou sua verificação falhar, a versão atual continua em uso.
- O serviço testa a versão, a Ethernet se antes disponível e os canais que estavam recebendo. Se não voltarem em cerca de 50 segundos, tenta reiniciar com a versão instalada. Uma inicialização interrompida durante o teste também volta à instalada.

## Manutenção das próximas releases

O serviço sem privilégios escolhe apenas diretórios locais administrados pelo sistema. O atualizador original continua responsável por instalar a versão base. O seletor confere o proprietário, as permissões e os SHA-256 dos oito arquivos do pacote. O estado da seleção é específico da versão base.

Antes de publicar outra versão, revisar a compatibilidade dos bancos e das permissões, testar a ida e a volta e atualizar as três entradas de `COMPATIBLE` em `restore.py` usando `fingerprint` no diretório extraído de cada pacote final. O pacote inclui os módulos internos reunidos durante a compilação. A árvore de fontes pode ter conteúdo diferente.

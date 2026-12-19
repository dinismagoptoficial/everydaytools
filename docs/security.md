# Segurança e limites

O caso previsto é uma instalação privada com utilizadores que não são todos de confiança. Os endpoints de tarefas pedem sessão e confirmam o dono em cada leitura, upload, execução, download, cancelamento e eliminação. O administrador vê estados gerais. Não abre documentos de outras pessoas.

As palavras-passe usam Argon2id. Tokens de sessão e recuperação têm 256 bits aleatórios e só o hash fica gravado. O login substitui a sessão anterior. Mudar a palavra-passe revoga as outras. Contas desativadas perdem o acesso na hora. O setup corre numa transação SQLite e só existe antes da primeira conta.

Os uploads vão para um diretório aleatório por tarefa. A API exige reserva prévia, limita os bytes reais, verifica o formato exacto e não só a família MIME, recusa extensões não suportadas e não usa o nome enviado como caminho. Se um ficheiro do lote falhar, os outros ficam e só esse índice se reenvia. O JSON tem limite de 2 MB. O SVG passa por XML seguro, sem referências externas, scripts, CSS ou foreignObject. A palavra-passe SMTP fica cifrada com AES-GCM. A chave vem de EVERYDAY_SECRET_KEY ou de /data/database/secret.key. Os downloads autenticados têm limite de pedidos. Com HTTPS ou COOKIE_SECURE, a aplicação envia HSTS.

As transformações correm em processos filhos com timeout e limites de ficheiro, CPU e espaço de endereçamento. O container tem limites de CPU, memória e processos. O filesystem raiz é só de leitura, sem capacidades, sem elevação de privilégios e sem rede. O Landlock prende cada conversor ao seu diretório e aos recursos do programa ou modelo. A base de dados e os diretórios de outras tarefas ficam fora do alcance. Se o kernel não tiver Landlock, o processamento falha. Não há fallback silencioso sem isolamento.

Os processos são mortos em grupo antes de libertar a vaga ou apagar dados. O SQLite coordena atribuição e quotas. Locks de filesystem coordenam upload, execução e eliminação. Os prazos ficam gravados e também são verificados no acesso. Se um download já recebeu bytes, apagar o ficheiro no servidor não os tira ao cliente. O servidor não guarda cópias extra.

ZIP, TAR e 7z rejeitam caminhos absolutos, `..` e symlinks. O TAR recusa dispositivos e hardlinks. A extração usa IO limitado e nomes internos únicos, sem `extractall` para caminhos arbitrários. Há limites de quantidade de ficheiros, tamanho expandido, taxa de expansão ZIP, tempo, memória e quota global. O 7z usa uma factory de escrita controlada.

Limitações: o isolamento é uma defesa a mais, não uma prova de que os conversores são invulneráveis. Mantém kernel, Docker e dependências atualizados. A API de upload identifica o formato. Não é um antivírus. Algumas proteções do browser e a cópia para a área de transferência dependem de HTTP ou HTTPS. Em HTTP local há fallback de cópia. Não se promete apagamento físico forense. Snapshots, backups do host e ficheiros já descarregados ficam fora do controlo da aplicação.

# Integração de pedidos com estoque

Exemplo demonstrativo para uma loja pequena: lê o CSV exportado pelo e-commerce, valida cada pedido e o envia para uma API REST de estoque. O integrador repete chamadas que recebem HTTP 503, registra pedidos aceitos em SQLite para não reenviá-los e produz um relatório JSON com envios, rejeições e falhas.

O CSV incluso tem 30 linhas: 27 pedidos únicos válidos, um sem e-mail, um com quantidade negativa e uma repetição do pedido `P-1001`. A API falsa também guarda o estoque em memória e devolve 503 deterministicamente a cada cinco chamadas, para facilitar a demonstração.

## Rodar em 3 comandos

Com Python 3.10+:

```bash
pip install -r requirements.txt
python api_estoque.py
python integrador.py
```

O servidor fica ativo no segundo comando; rode o terceiro em outro terminal. O estado de idempotência fica em `estado.sqlite3`, e cada execução substitui `relatorio.json` com o resumo daquela rodada. Para começar uma demonstração do zero, remova esse banco local antes da primeira execução.

Para ver o estoque aceito, abra `http://127.0.0.1:5000/estoque`. Para rodar os testes automatizados: `python -m unittest -v`.

## Exemplo de relatório

Na primeira execução bem-sucedida, o resumo esperado é semelhante a:

```json
{
  "linhas": 30,
  "enviados": 27,
  "rejeitados": 3,
  "falhas": 0,
  "ja_processados": 0,
  "tentativas_503": 6
}
```

O total de tentativas 503 varia conforme os pedidos e a posição dos erros simulados. Nas execuções seguintes com o mesmo SQLite, `enviados` passa a 0 e `ja_processados` contabiliza os pedidos já confirmados. Rejeições continuam visíveis em toda leitura do CSV. Se uma tentativa falhar após os retries, a linha aparece em `falhas` para análise ou reprocessamento.

## Limites da amostra

O estoque falso é mantido em memória e reinicia com o processo da API. A chave de idempotência local é o `pedido_id`; em produção, o serviço remoto também deve aceitar uma chave idempotente para cobrir uma queda entre o aceite remoto e a gravação local. O exemplo não inclui autenticação, observabilidade externa, fila, nem atualização/cancelamento de pedidos.

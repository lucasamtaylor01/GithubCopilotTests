# JSON-RPC e o Copilot SDK

## O que é JSON-RPC

É um **protocolo simples para um programa chamar funções de outro**, trocando
mensagens JSON. A versão usada é a 2.0. Ele não define *o que* se chama, só o
formato das mensagens. São apenas 3 tipos:

```json
// 1) Pedido: tem id e method
{"jsonrpc": "2.0", "id": "a1", "method": "ping", "params": {"message": "hello"}}

// 2) Resposta: repete o id, com result OU error
{"jsonrpc": "2.0", "id": "a1", "result": {"message": "pong: hello"}}
{"jsonrpc": "2.0", "id": "a1", "error": {"code": -32601, "message": "Unhandled method ..."}}

// 3) Notificação: sem id, ninguém responde
{"jsonrpc": "2.0", "method": "session.event", "params": {...}}
```

O `id` serve para casar resposta e pedido, porque vários podem estar em andamento
ao mesmo tempo. Os `code` de erro são padronizados, por exemplo `-32601` (método
não encontrado) e `-32603` (erro interno).

O transporte (cabeçalho `Content-Length` e stdin/stdout) é detalhe à parte: o
JSON-RPC funcionaria igual por TCP ou WebSocket.

## Os métodos do Copilot

Cada `method` é o nome de uma operação que o Copilot CLI entende, organizada em
grupos por prefixo. Estes nomes foram contados no SDK instalado (1.0.14):

| Grupo | Exemplos | Para quê |
|---|---|---|
| (raiz) | `connect`, `ping`, `runtime.shutdown` | conectar, testar e desligar |
| `auth` / `account` | `auth.getStatus` | login e conta |
| `models` / `tools` | | listar modelos e ferramentas |
| `session.*` | `session.create`, `session.send`, `session.abort`, `session.delete` | ciclo de vida da conversa |
| `session.*` (subgrupos) | `session.agent.*`, `session.commands.*`, `session.canvas.*` | agentes, comandos, extensões |
| `mcp.*` | | servidores MCP |
| `sessionFs.*` | | sistema de arquivos da sessão |

O grupo `session` domina, com centenas de métodos. A comunicação também vai
**no sentido contrário**: o CLI chama o SDK, por exemplo com `userInput.request`
(pedir uma resposta ao usuário) e `systemMessage.transform`.

## As camadas

Estrutura observada no SDK instalado, que bate com a "Architecture" do README
oficial (aplicação → cliente do SDK → JSON-RPC → runtime do Copilot):

```
┌─ 1. Seu app ──────────────────────────────────────────┐
│  client.create_session(), session.send_and_wait()     │
├─ 2. O SDK ────────────────────────────────────────────┤
│  client.py / session.py  -> API amigável              │
│  generated/rpc.py        -> tipos gerados do protocolo│
│  _jsonrpc.py             -> transporte JSON-RPC       │
├─ 3. O runtime do Copilot (CLI) ───────────────────────┤
│  conversa com o modelo e executa as ferramentas       │
└───────────────────────────────────────────────────────┘
        entre 2 e 3: JSON-RPC via stdin/stdout
```

Nota: a documentação atual descreve a versão 2 do SDK, em que o runtime roda por
padrão **dentro do seu processo**. Na versão 1.x (usada neste projeto), o runtime
é um processo separado falando por stdin/stdout. O protocolo é o mesmo.

## Referências

**Protocolo JSON-RPC**
- [Especificação do JSON-RPC 2.0](https://www.jsonrpc.org/specification): a fonte
  oficial; define pedido, resposta, notificação e os códigos de erro.
- [JSON-RPC na Wikipédia](https://en.wikipedia.org/wiki/JSON-RPC): visão geral e
  histórico das versões.

**Copilot SDK (documentação oficial)**
- [Copilot SDK: how-tos](https://docs.github.com/en/copilot/how-tos/copilot-sdk):
  índice da documentação.
- [Setup](https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup): como
  configurar e hospedar o SDK.
- [Agent loop](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/agent-loop):
  o ciclo em que o agente decide, usa ferramentas e responde.
- [Streaming events](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/streaming-events):
  os eventos que chegam como notificações `session.event`.
- [Hooks](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/hooks):
  interceptar o que o agente faz.

**Repositório e pacote**
- [github/copilot-sdk](https://github.com/github/copilot-sdk#architecture): README
  com a seção "Architecture".
- [Documentação no repositório](https://github.com/github/copilot-sdk/blob/main/docs/README.md)
  e [guias de setup](https://github.com/github/copilot-sdk/blob/main/docs/setup/README.md).
- [github-copilot-sdk no PyPI](https://pypi.org/project/github-copilot-sdk/): o
  pacote Python usado aqui.

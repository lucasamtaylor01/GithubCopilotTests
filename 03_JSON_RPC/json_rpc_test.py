"""
See the REAL JSON-RPC messages between the Copilot SDK and the Copilot runtime.

    Your app -> Copilot SDK -> (JSON-RPC over stdin/stdout) -> Copilot runtime

Needs Python 3.11+, `pip install github-copilot-sdk==1.0.14` (version 1.x of the
SDK), and a Copilot login.
Sending the prompt counts against your Copilot usage.

    python json_rpc_test.py             -> only the steps and the answer
    python json_rpc_test.py --verbose   -> also every JSON-RPC message
"""

import asyncio  # roda código assíncrono (async/await)
import json  # converte dicionário Python em texto JSON
import sys  # dá acesso aos argumentos da linha de comando

from copilot import CopilotClient, RuntimeConnection
from copilot._jsonrpc import JsonRpcClient  # private module: only for learning!

# True se o script foi chamado com --verbose (ativa a impressão das mensagens).
VERBOSE = "--verbose" in sys.argv
# A pergunta enviada ao Copilot.
PROMPT = "In one sentence, what is JSON-RPC?"


# ---------------------------------------------------------------
# 1. THE SPY: prints each message, then lets the SDK work normally
# ---------------------------------------------------------------

def hide_secrets(value):
    """Replace any token or secret, so it is never printed."""
    # Dicionário: troca por "***" o valor de chaves sensíveis; nas demais,
    # chama a si mesma (recursão) para olhar dentro de dicionários aninhados.
    if isinstance(value, dict):
        return {
            k: "***" if any(s in k.lower() for s in ("token", "secret", "password"))
            else hide_secrets(v)
            for k, v in value.items()
        }
    # Lista: aplica o mesmo tratamento a cada item.
    if isinstance(value, list):
        return [hide_secrets(v) for v in value]
    # Qualquer outro valor (texto, número...) passa sem mudar.
    return value


def show(direction, message):
    # Imprime uma mensagem com a seta da direção. Só age com --verbose.
    if not VERBOSE:
        return
    # Dicionário -> texto JSON, já sem segredos (ensure_ascii=False mantém acentos).
    text = json.dumps(hide_secrets(message), ensure_ascii=False)
    # Mensagens muito longas são cortadas para o terminal ficar legível.
    if len(text) > 400:
        text = text[:400] + " ... (cut)"
    print(f"\n{direction} {text}", flush=True)


# Guarda as funções originais do SDK antes de trocá-las.
original_send = JsonRpcClient._send_message
original_handle = JsonRpcClient._handle_message


# Substituta de _send_message (async, como a original): mostra e depois envia.
# *args e **kwargs repassam, sem mudar, qualquer outro argumento recebido.
async def spy_send(self, message, *args, **kwargs):
    show("SDK -> CLI:", message)
    return await original_send(self, message, *args, **kwargs)


# Substituta de _handle_message (comum, não async): mostra e depois processa.
def spy_handle(self, message, *args, **kwargs):
    show("CLI -> SDK:", message)
    return original_handle(self, message, *args, **kwargs)


# A troca em si (monkey patching): daqui em diante o SDK usa as versões espiãs.
JsonRpcClient._send_message = spy_send
JsonRpcClient._handle_message = spy_handle


# ---------------------------------------------------------------
# 2. YOUR APP: normal SDK code, with no JSON in sight
# ---------------------------------------------------------------

async def main():
    # Fala com o Copilot como processo separado, via stdin/stdout.
    connection = RuntimeConnection.for_stdio()

    # "async with" abre o cliente (envia "connect") e o fecha no final.
    async with CopilotClient(connection=connection) as client:

        # 1) Ping -> method "ping"; a resposta é "pong: hello".
        print("\n===== 1) Ping =====")
        await client.ping("hello")

        # 2) Login -> method "auth.getStatus".
        print("\n===== 2) Am I logged in? =====")
        auth = await client.get_auth_status()
        if not auth.isAuthenticated:
            print("\nYou are not logged in to Copilot. Log in and run this again.")
            return

        # 3) Sessão (uma conversa) -> method "session.create".
        # available_tools=[] = sem ferramentas: o Copilot só conversa.
        print("\n===== 3) Create a session =====")
        session = await client.create_session(available_tools=[])

        async with session:  # desconecta a sessão ao sair do bloco
            # 4) Prompt -> method "session.send". A resposta imediata traz só
            # um messageId; o texto chega depois, em notificações "session.event".
            # O send_and_wait espera a sessão terminar e devolve a mensagem final.
            print("\n===== 4) Send a prompt =====")
            reply = await session.send_and_wait(PROMPT)

        # O app recebe só o texto, sem JSON.
        print("\n===== What your app gets =====")
        print(reply.data.content if reply else "(no answer)")


# Roda só se o arquivo for executado diretamente; asyncio.run inicia a main.
if __name__ == "__main__":
    asyncio.run(main())
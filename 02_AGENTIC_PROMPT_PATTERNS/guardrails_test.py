"""
guardrails_test.py
Atividade prática: construir um fluxo de agente controlado.

O programa pede ao Copilot uma análise de um repositório em formato JSON e se
protege contra o que pode dar errado ("guardrails", ou grades de proteção):

    1. Timeout      -> não esperar a resposta para sempre.
    2. Logs         -> registrar cada passo, para saber o que aconteceu.
    3. Validação    -> conferir a resposta antes de usá-la.
    4. Erros        -> tratar cada tipo de falha de um jeito específico.

Fluxo geral:
    main -> parse_args -> run_workflow -> send_with_timeout -> apply_scenario
         -> strip_code_fences -> json.loads -> validate_report -> print_report

Instalação (Python 3.11 ou mais novo):
    pip install github-copilot-sdk

Como rodar cada cenário:
    python guardrails_test.py --scenario normal
    python guardrails_test.py --scenario timeout
    python guardrails_test.py --scenario validation-failure
"""

import argparse  # lê opções da linha de comando (ex.: --scenario)
import asyncio  # executa funções assíncronas (async/await)
import json  # converte texto JSON <-> objetos Python
import logging  # módulo padrão de logs
import sys  # saída do terminal e código de saída do programa
import uuid  # gera identificadores únicos
from datetime import datetime, timezone  # data e hora para os logs
from logging.handlers import RotatingFileHandler  # arquivo de log com rotação
from pathlib import Path  # caminhos de arquivos

# CopilotClient conversa com o Copilot CLI.
# PermissionHandler decide se o agente pode ou não usar uma ferramenta.
from copilot import CopilotClient, PermissionHandler


# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------
# Por convenção, nomes em MAIÚSCULAS são constantes: não mudam durante a execução.

# None usa o modelo padrão configurado no seu Copilot CLI.
MODEL = None

# No SDK de Python, o timeout é medido em SEGUNDOS.
DEFAULT_WAIT_TIMEOUT_SECONDS = 180.0

# O "contrato" da resposta: nome de cada campo obrigatório -> tipo esperado.
# list = lista (array no JSON), str = texto (string no JSON).
REQUIRED_FIELDS = {
    "analysis_plan": list,
    "architecture_overview": str,
    "technology_stack": list,
    "unknowns": list,
    "recommendations": list,
}


# Os logs ficam em uma pasta "logs" ao lado deste arquivo.
LOG_FILE = Path(__file__).parent / "logs" / "agent.log"

# Um ID por execução, para juntar todas as linhas da mesma rodada.
RUN_ID = uuid.uuid4().hex[:8]

logger = logging.getLogger("guardrails")


# ---------------------------------------------------------------------------
# Descrição do repositório e prompt
# ---------------------------------------------------------------------------

# Só o link: o agente precisa acessar a página para conhecer o repositório.
REPOSITORY_URL = "https://github.com/thiag-off/chat_application"

# O f antes das aspas (f-string) permite inserir variáveis com {chaves}.
# O prompt diz exatamente o formato desejado. Mesmo assim, o modelo pode não
# obedecer, e é por isso que validamos a resposta mais abaixo.
# .strip() remove espaços e linhas em branco do começo e do fim.
PROMPT = f"""
You are helping an engineer analyze a software repository before an
architecture review.

Repository URL:
{REPOSITORY_URL}

Fetch this URL and read the README and file structure before answering.
Base your answer only on what you actually read. If you cannot access
something, say so in "unknowns" instead of guessing.

Respond with ONLY a valid JSON object. Do not include any text, explanation,
or Markdown code fences before or after the JSON.

The JSON object must contain exactly these five fields:
- "analysis_plan": an array of strings, the ordered steps you would take to analyze this repository
- "architecture_overview": a non-empty string describing how the repository is organized
- "technology_stack": an array of strings naming the technologies involved
- "unknowns": an array of strings listing what cannot be determined from the description
- "recommendations": an array of strings with concrete next steps for the engineer
""".strip()


# ---------------------------------------------------------------------------
# Cenários de teste
# ---------------------------------------------------------------------------
# Permitem provocar falhas de propósito, para ver se as proteções funcionam.

SCENARIOS = ("normal", "timeout", "validation-failure")

SCENARIO_SETTINGS = {
    # Execução normal, com um timeout realista.
    "normal": {"wait_timeout": DEFAULT_WAIT_TIMEOUT_SECONDS, "force_invalid_response": False},
    # Timeout curto demais para qualquer resposta real: força o erro de timeout.
    "timeout": {"wait_timeout": 0.5, "force_invalid_response": False},
    # Troca a resposta real por uma errada: força o erro de validação.
    "validation-failure": {"wait_timeout": DEFAULT_WAIT_TIMEOUT_SECONDS, "force_invalid_response": True},
}

# Resposta errada de propósito, usada no cenário validation-failure:
#   falta analysis_plan, architecture_overview é null,
#   unknowns está vazio e recommendations tem o tipo errado.
# json.dumps transforma um dicionário Python em texto JSON (None vira null).
SIMULATED_INVALID_RESPONSE = json.dumps(
    {
        "architecture_overview": None,
        "technology_stack": ["Python", "PostgreSQL", "Docker"],
        "unknowns": [],
        "recommendations": "Add architecture documentation",
    }
)


def parse_args() -> argparse.Namespace:
    """Lê as opções digitadas no terminal.

    O "-> argparse.Namespace" indica o tipo do retorno: um objeto em que cada
    opção vira um atributo (aqui, args.scenario).
    """
    parser = argparse.ArgumentParser(description="Controlled agent workflow")
    parser.add_argument(
        "--scenario",
        choices=SCENARIOS,  # só aceita estes valores; outro gera erro
        default="normal",  # valor usado se a opção não for informada
        help="Which test scenario to run (default: normal)",  # aparece no --help
    )
    return parser.parse_args()


def apply_scenario(raw_text: str, scenario: str) -> str:
    """Devolve a resposta errada no cenário validation-failure.

    Nos outros cenários, devolve o texto recebido sem mudar nada.
    """
    if SCENARIO_SETTINGS[scenario]["force_invalid_response"]:
        return SIMULATED_INVALID_RESPONSE
    return raw_text


# ---------------------------------------------------------------------------
# Funções auxiliares
# ---------------------------------------------------------------------------

def strip_code_fences(text: str) -> str:
    """Remove as cercas de código Markdown (```), caso o modelo as coloque.

    Sem isso, json.loads falharia mesmo com um JSON correto lá dentro.
    """
    cleaned = text.strip()
    if cleaned.startswith("```"):
        # split("\n", 1) corta só na primeira quebra de linha; [1] é o resto,
        # ou seja, descartamos a linha de abertura (ex.: ```json).
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else ""
        if cleaned.rstrip().endswith("```"):
            # [:-3] pega tudo menos os 3 últimos caracteres (o ``` final).
            cleaned = cleaned.rstrip()[:-3]
    return cleaned.strip()


def print_report(report: dict) -> None:
    """Mostra o relatório no terminal. Só é chamada depois da validação."""
    print("\n=== ANALYSIS PLAN ===")
    # enumerate numera os itens da lista, começando em 1.
    for i, step in enumerate(report["analysis_plan"], start=1):
        print(f"{i}. {step}")

    print("\n=== ARCHITECTURE OVERVIEW ===")
    print(report["architecture_overview"])

    # Os três campos restantes são listas, então um mesmo laço serve para todos.
    for field in ("technology_stack", "unknowns", "recommendations"):
        # "technology_stack" vira o título "TECHNOLOGY STACK".
        print(f"\n=== {field.replace('_', ' ').upper()} ===")
        for item in report[field]:
            print(f"- {item}")


class ReportValidationError(Exception):
    """Erro próprio: o JSON foi lido, mas não tem a estrutura exigida.

    Herdar de Exception permite usar "raise" e "except" com ele, separando este
    problema dos outros tipos de erro.
    """


# ---------------------------------------------------------------------------
# Passo 2: Observabilidade (logs)
# ---------------------------------------------------------------------------

class JsonFormatter(logging.Formatter):
    """Transforma cada registro de log em um objeto JSON de uma linha."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            # record.created é o momento do evento, em segundos desde 1970.
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "run_id": RUN_ID,
            "event": record.getMessage(),
            # ** junta os campos extras (se houver) a este dicionário.
            **getattr(record, "fields", {}),
        }
        # default=str converte em texto o que o JSON não saberia representar.
        return json.dumps(entry, ensure_ascii=False, default=str)


def setup_logging() -> None:
    """Define para onde os logs vão: terminal e arquivo. Chamada uma vez só."""
    LOG_FILE.parent.mkdir(exist_ok=True)  # cria a pasta, se não existir

    handlers = [
        logging.StreamHandler(sys.stdout),  # terminal
        # Ao chegar a ~1 MB, agent.log vira agent.log.1 e um novo é criado.
        # Guardamos no máximo 3 arquivos antigos.
        RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
    ]
    for handler in handlers:
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)

    logger.setLevel(logging.INFO)  # ignora mensagens DEBUG


def log(event: str, level: int = logging.INFO, **fields) -> None:
    """Registra um evento com um nível e campos extras.

    **fields recebe qualquer argumento nomeado como um dicionário.
    Exemplo: log("PROMPT_SENT", chars=900) -> fields == {"chars": 900}
    """
    logger.log(level, event, extra={"fields": fields})


def on_permission_request(request, invocation):
    """Chamada pelo SDK quando o agente pede permissão para usar uma ferramenta.

    request    -> o que o agente quer fazer (ler arquivo, rodar comando etc.)
    invocation -> informações sobre a sessão que fez o pedido

    Registramos só o tipo do pedido e, se for um link, o endereço. O pedido
    completo pode conter comandos, caminhos ou dados sensíveis.

    Atenção: approve_all aceita praticamente tudo, inclusive comandos de
    terminal. O log deixa o uso visível, mas não bloqueia nada.
    """
    # getattr pega o atributo; se não existir, usa o segundo valor.
    fields = {"kind": getattr(request, "kind", "unknown")}
    url = getattr(request, "url", None)
    if url:
        # Corta o que vem depois de "?", onde podem existir tokens.
        fields["url"] = url.split("?", 1)[0]
    log("PERMISSION_REQUEST", **fields)
    return PermissionHandler.approve_all(request, invocation)


# ---------------------------------------------------------------------------
# Passo 1: Timeout e cancelamento
# ---------------------------------------------------------------------------

async def send_with_timeout(session, prompt: str, wait_timeout: float):
    """Envia o prompt e espera a resposta por no máximo wait_timeout segundos.

    "async def" cria uma função assíncrona: ela pode pausar em cada "await"
    enquanto espera a rede, e precisa ser chamada com "await".

    O timeout só faz o NOSSO programa parar de esperar. O agente continuaria
    trabalhando, por isso chamamos session.abort() para cancelar o trabalho.
    """
    try:
        return await session.send_and_wait(prompt, timeout=wait_timeout)
    except TimeoutError:
        log("ABORT_STARTED", logging.WARNING)
        try:
            await session.abort()
            log("ABORT_SUCCEEDED")
        except Exception as abort_error:
            # Se o cancelamento falhar, registramos, mas o erro principal
            # continua sendo o timeout.
            log("ABORT_FAILED", logging.ERROR, error=str(abort_error))
        # "raise" sozinho relança o TimeoutError para quem chamou a função.
        raise


# ---------------------------------------------------------------------------
# Passo 3: Validação local
# ---------------------------------------------------------------------------

def validate_report(report) -> list[str]:
    """Confere a estrutura do relatório e devolve a lista de problemas.

    Lista vazia significa que o relatório é válido. Juntamos todos os erros, em
    vez de parar no primeiro, para ver tudo o que está errado de uma só vez.
    """
    errors: list[str] = []

    # JSON válido nem sempre é um objeto: "[1, 2]" ou "42" também são válidos.
    if not isinstance(report, dict):
        return [f"report is {type(report).__name__}, expected a JSON object"]

    # .items() percorre o dicionário em pares (chave, valor).
    for field, expected_type in REQUIRED_FIELDS.items():
        expected = "string" if expected_type is str else "array"

        # 1) O campo existe?
        if field not in report:
            errors.append(f"{field} is missing")
            continue  # pula para o próximo campo

        value = report[field]

        # 2) Não é null? (null no JSON vira None no Python)
        if value is None:
            errors.append(f"{field} is null, expected a non-empty {expected}")
        # 3) O tipo está certo?
        elif not isinstance(value, expected_type):
            errors.append(f"{field} has type {type(value).__name__}, expected a non-empty {expected}")
        # 4) Texto: não pode ser vazio nem só espaços.
        elif expected_type is str:
            if not value.strip():
                errors.append(f"{field} is an empty string")
        # 5) Lista: não pode ser vazia...
        elif not value:
            errors.append(f"{field} is an empty array")
        # 6) ...e todos os itens precisam ser textos não vazios.
        # any() devolve True se pelo menos um item atender à condição.
        elif any(not isinstance(item, str) or not item.strip() for item in value):
            errors.append(f"{field} must contain only non-empty strings")

    return errors


# ---------------------------------------------------------------------------
# Fluxo principal
# ---------------------------------------------------------------------------

async def run_workflow(scenario: str) -> int:
    """Executa o fluxo completo e devolve o código de saída.

    0 significa sucesso. Qualquer outro número significa falha; usamos um número
    para cada tipo:
        1 = erro inesperado    2 = timeout
        3 = JSON inválido      4 = estrutura inválida
    """
    settings = SCENARIO_SETTINGS[scenario]
    log("START", scenario=scenario)

    client = CopilotClient()
    session = None  # criada dentro do try; começa vazia para o finally testar

    try:
        await client.start()  # inicia a conexão com o Copilot CLI
        session = await client.create_session(  # abre uma conversa
            on_permission_request=on_permission_request,
            model=MODEL,
        )

        log("PROMPT_SENT", chars=len(PROMPT), timeout_s=settings["wait_timeout"])
        response = await send_with_timeout(session, PROMPT, settings["wait_timeout"])
        # Se não veio resposta, usamos texto vazio (que falhará no json.loads).
        raw_text = response.data.content if response else ""
        log("RESPONSE_RECEIVED", chars=len(raw_text))

        raw_text = apply_scenario(raw_text, scenario)  # injeta a falha simulada

        # json.loads transforma o texto JSON em objetos Python.
        report = json.loads(strip_code_fences(raw_text))

        errors = validate_report(report)
        if errors:
            log("VALIDATION_FAILED", logging.WARNING, error_count=len(errors))
            # "raise" lança o erro e pula direto para o except correspondente.
            raise ReportValidationError("; ".join(errors))
        log("VALIDATION_PASSED")

        print_report(report)
        return 0

    # Passo 4: o Python testa os "except" de cima para baixo e usa o primeiro
    # que combinar. Por isso o genérico (Exception) precisa ser o ÚLTIMO: se
    # viesse primeiro, capturaria todos os outros.
    except TimeoutError:
        log("FAILURE_TIMEOUT", logging.ERROR, timeout_s=settings["wait_timeout"])
        print("Timeout: the agent did not answer in time. No report was produced.")
        return 2

    except json.JSONDecodeError as error:
        log("FAILURE_PARSE", logging.ERROR, error=str(error))
        print("Parse failure: the response was not valid JSON. No report was produced.")
        return 3

    except ReportValidationError as error:
        log("FAILURE_VALIDATION", logging.ERROR, error=str(error))
        print(f"Validation failure: {error}. No report was produced.")
        return 4

    except Exception as error:
        log("FAILURE_UNEXPECTED", logging.ERROR, error_type=type(error).__name__, error=str(error))
        print(f"Unexpected error: {error}. No report was produced.")
        return 1

    # "finally" roda SEMPRE, com sucesso ou erro: é o lugar de fazer a limpeza.
    finally:
        if session is not None:
            try:
                await session.disconnect()  # fecha a conversa
            except Exception as error:
                log("DISCONNECT_FAILED", logging.WARNING, error=str(error))
        try:
            await client.stop()  # encerra a conexão com o CLI
        except Exception as error:
            log("CLIENT_STOP_FAILED", logging.WARNING, error=str(error))


def main() -> None:
    """Ponto de entrada: lê as opções, roda o fluxo e encerra o programa."""
    args = parse_args()
    setup_logging()
    # asyncio.run é a ponte entre o código comum e o código assíncrono.
    exit_code = asyncio.run(run_workflow(args.scenario))
    # Informa o resultado ao terminal (veja com: echo $?).
    sys.exit(exit_code)


# Só chama main() se este arquivo for executado diretamente,
# e não quando for importado por outro arquivo.
if __name__ == "__main__":
    main()

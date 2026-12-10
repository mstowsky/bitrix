import os
import requests
import time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


BITRIX_WEBHOOK_URL = os.environ.get(
    "BITRIX_WEBHOOK_URL",
    ""
).strip()

if not BITRIX_WEBHOOK_URL:
    raise RuntimeError(
        "Не задана переменная окружения BITRIX_WEBHOOK_URL"
    )

BITRIX_WEBHOOK_URL = (
    BITRIX_WEBHOOK_URL.rstrip("/") + "/"
)

BITRIX_REQUEST_TIMEOUT = (3, 7)
BITRIX_BATCH_LIMIT = 25


def safe_error_message(error):
    """
    Удаляет URL вебхука из текста ошибки,
    чтобы секрет не попадал в логи.
    """

    message = str(error)

    message = message.replace(
        BITRIX_WEBHOOK_URL,
        "[BITRIX_WEBHOOK_URL]"
    )

    return message

def to_decimal(value, default=Decimal("0")):
    """
    Безопасно преобразует значение в Decimal.
    None и пустая строка -> default.
    """

    if value is None or value == "":
        return default

    try:
        return Decimal(str(value))

    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(
            f"Невозможно преобразовать значение "
            f"'{value}' в Decimal"
        )


def decimal_to_bitrix_price(value):
    """
    Подготавливает Decimal для передачи цены в Bitrix24.
    Цена округляется до 2 знаков после запятой.
    """

    return value.quantize(Decimal("0.01"))


def round_4(value):
    return value.quantize(
        Decimal("0.0001"),
        rounding=ROUND_HALF_UP
    )

def bitrix_request(method, endpoint, **kwargs):
    """
    Выполняет запрос к Bitrix24, замеряет время выполнения
    и отдельно обрабатывает timeout.
    """

    url = BITRIX_WEBHOOK_URL + endpoint

    timeout = kwargs.pop(
        "timeout",
        BITRIX_REQUEST_TIMEOUT
    )

    start_time = time.perf_counter()

    try:
        response = requests.request(
            method,
            url,
            timeout=timeout,
            **kwargs
        )

        elapsed = time.perf_counter() - start_time

        print(
            f"BITRIX REQUEST: "
            f"{method} {endpoint} | "
            f"status={response.status_code} | "
            f"time={elapsed:.3f}s"
        )

        return response

    except requests.Timeout:

        elapsed = time.perf_counter() - start_time

        print(
            f"BITRIX TIMEOUT: "
            f"{method} {endpoint} | "
            f"timeout={timeout} | "
            f"time={elapsed:.3f}s"
        )

        raise


    except requests.RequestException as e:

        elapsed = time.perf_counter() - start_time

        print(
            f"BITRIX REQUEST ERROR: "
            f"{method} {endpoint} | "
            f"time={elapsed:.3f}s | "
            f"error={safe_error_message(e)}"
        )

        raise


def bitrix_batch(commands):
    """
    Выполняет команды Bitrix24 через batch API.

    commands:
        список кортежей:
        [
            ("command_key", "method?param=value"),
            ...
        ]

    Один batch-запрос содержит максимум 25 команд.
    """

    results = {}
    errors = {}

    for start in range(0, len(commands), BITRIX_BATCH_LIMIT):

        chunk = commands[
            start:start + BITRIX_BATCH_LIMIT
        ]

        chunk_commands = dict(chunk)

        try:

            response = bitrix_request(
                "POST",
                "batch.json",
                json={
                    "halt": 0,
                    "cmd": chunk_commands
                },
                timeout=(5, 60)
            )

        except requests.Timeout as e:

            raise requests.Timeout(
                f"Bitrix batch timeout: {e}"
            ) from e

        data = response.json()

        if "error" in data:
            error_message = data.get(
                "error_description",
                data.get("error")
            )

            raise ValueError(error_message)

        result_data = data.get(
            "result",
            {}
        )

        chunk_results = result_data.get(
            "result",
            {}
        )

        chunk_errors = result_data.get(
            "result_error",
            {}
        )

        results.update(chunk_results)
        errors.update(chunk_errors)

    return results, errors

def bitrix_call(method, params=None):
    """Выполнить REST-запрос к Bitrix24."""

    response = bitrix_request(
        "POST",
        method,
        json=params or {},
        timeout=30
    )

    response.raise_for_status()

    data = response.json()

    if "error" in data:
        raise RuntimeError(
            f"Bitrix API error: "
            f"{data.get('error')} - "
            f"{data.get('error_description')}"
        )

    return data.get("result")
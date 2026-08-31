import re
import requests
from decimal import Decimal

INVESTING_URL = "https://www.investing.com/currencies/cny-rub"


def investingcom_cnyrub(test=False):
    """
Если просто вызвать investingcom_cnyrub(), то функция вернет числовое значение курса CNY/RUB
Если вызывать с параметром investingcom_cnyrub(test=True), то функция не вернет ничего, но выведет тестовые данные
    """

    # -------------------------------------------------
    # 1. Получаем страницу CNY/RUB на Investing.com
    # -------------------------------------------------

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/150.0.0.0 Safari/537.36"
        ),
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "Accept-Language": (
            "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7"
        ),
    }

    page_response = requests.get(
        INVESTING_URL,
        headers=headers,
        timeout=20
    )

    if page_response.status_code != 200:
        result = {
            "status": "ERROR",
            "step": "investing_page",
            "http_status": page_response.status_code,
            "message": (
                "Не удалось получить страницу Investing.com"
            )
        }

        return result if test else None

    html = page_response.text

    # -------------------------------------------------
    # 2. Ищем instrument_id
    # -------------------------------------------------

    instrument_id = None

    match = re.search(
        r'"instrument_id"\s*:\s*"?(\d+)"?',
        html
    )

    if match:
        instrument_id = match.group(1)

    if not instrument_id:
        match = re.search(
            r'"pair_ID"\s*:\s*"?(\d+)"?',
            html
        )

        if match:
            instrument_id = match.group(1)

    if not instrument_id:
        result = {
            "status": "ERROR",
            "step": "find_instrument_id",
            "message": (
                "Не удалось найти instrument_id "
                "на странице Investing.com"
            )
        }

        return result if test else None

    # -------------------------------------------------
    # 3. Запрашиваем данные через внутренний API
    # -------------------------------------------------

    api_url = (
        "https://api.investing.com/api/financialdata/"
        f"{instrument_id}/historical/chart/"
    )

    api_headers = {
        "User-Agent": headers["User-Agent"],
        "Accept": "application/json, text/plain, */*",
        "domain-id": "www",
        "Referer": INVESTING_URL,
        "Origin": "https://www.investing.com",
    }

    api_params = {
        "interval": "PT1M",
        "pointscount": "60",
    }

    api_response = requests.get(
        api_url,
        headers=api_headers,
        params=api_params,
        timeout=20
    )

    if api_response.status_code != 200:
        result = {
            "status": "ERROR",
            "step": "investing_api",
            "instrument_id": instrument_id,
            "api_url": api_url,
            "http_status": api_response.status_code,
            "response": api_response.text[:3000],
        }

        return result if test else None

    # -------------------------------------------------
    # 4. Разбираем JSON
    # -------------------------------------------------

    try:
        data = api_response.json()

    except Exception:
        result = {
            "status": "ERROR",
            "step": "parse_json",
            "instrument_id": instrument_id,
            "api_url": api_url,
            "message": (
                "Investing.com вернул ответ, "
                "который не удалось разобрать как JSON"
            ),
            "response": api_response.text[:1000],
        }

        return result if test else None

    # -------------------------------------------------
    # 5. Получаем последнюю цену
    # -------------------------------------------------

    try:
        points = data["data"]

        if not points:
            raise ValueError("Пустой список котировок")

        last_point = points[-1]

        timestamp = last_point[0]
        price = last_point[1]

    except (KeyError, IndexError, TypeError, ValueError) as error:
        result = {
            "status": "ERROR",
            "step": "parse_price",
            "instrument_id": instrument_id,
            "api_url": api_url,
            "message": (
                f"Не удалось получить последнюю цену: {error}"
            ),
            "data": data,
        }

        return result if test else None

    # -------------------------------------------------
    # 6. Возвращаем результат
    # -------------------------------------------------

    if test:
        print("status: OK")
        print("source:", "Investing.com")
        print("symbol:", "CNY/RUB")
        print("instrument_id:", instrument_id)
        print("price:", price)
        print("timestamp:", timestamp)
        print("api_url:", api_url)
        print("points:", len(data["data"]))
        return None

    return Decimal(str(price))


# print(investingcom_cnyrub())
# investingcom_cnyrub(test=True)
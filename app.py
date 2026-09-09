import os
import time
from decimal import InvalidOperation

import requests
from flask import Flask, jsonify, request

from helpers import decimal_to_bitrix_price, to_decimal
from investingcom import get_cny_rub_rate
from logistics import logistics_calculate
from notifications import deal_add_comment, send_deal_calculated_success_notification

BITRIX_WEBHOOK_URL = os.environ["BITRIX_WEBHOOK_URL"]
BITRIX_CALCULATE_SECRET = os.environ["BITRIX_CALCULATE_SECRET"]

app = Flask(__name__)


# =========================================================
# 1. ТЕСТ
# =========================================================

@app.route("/test", methods=["POST", "GET"])
def test():
    json_data = request.get_json(silent=True)
    form_data = request.form.to_dict()
    args_data = request.args.to_dict()

    print("========================================")
    print("TEST REQUEST")
    print("Method:", request.method)
    print("Content-Type:", request.content_type)
    print("JSON:", json_data)
    print("FORM:", form_data)
    print("ARGS:", args_data)
    print("Headers:", dict(request.headers))
    print("========================================")

    return jsonify({
        "status": "OK",
        "method": request.method,
        "json": json_data,
        "form": form_data,
        "args": args_data
    })


# =========================================================
# 2. ТЕСТ БИТРИКС24
# =========================================================

@app.route("/bitrix-test", methods=["GET", "POST"])
def bitrix_test():
    deal_id = 2463

    try:
        response = requests.get(
            BITRIX_WEBHOOK_URL
            + "crm.deal.get.json",
            params={
                "id": deal_id
            },
            timeout=10
        )

        print("========================================")
        print("BITRIX TEST")
        print("HTTP status:", response.status_code)
        print("Response:")
        print(response.text)
        print("========================================")

        return {
            "status": "OK",
            "bitrix_status": response.status_code,
            "bitrix_response_raw": response.text
        }

    except Exception as e:

        print("BITRIX TEST ERROR:")
        print(str(e))

        return {
            "status": "ERROR",
            "message": str(e)
        }, 500


# =========================================================
# 3. РАСЧЁТ ЛОГИСТИКИ
# =========================================================

BITRIX_REQUEST_TIMEOUT = (3, 7)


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

    except requests.Timeout as e:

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
            f"error={e}"
        )

        raise


BITRIX_BATCH_LIMIT = 25

def bitrix_batch(commands):
    """
    Выполняет команды Bitrix24 через batch API.

    commands:
        список кортежей:
        [
            ("command_key", "method?param=value"),
            ...
        ]

    Один batch-запрос содержит максимум 25 команд,
    чтобы снизить вероятность timeout.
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


# =========================================================
# 3.1. ПОЛУЧЕНИЕ И ВАЛИДАЦИЯ ДАННЫХ
# =========================================================

@app.route("/calculate-deal", methods=["GET"])
def calculate_deal():
    # =====================================================
    # 3.1.1. ПОЛУЧАЕМ ID СДЕЛКИ ИЗ URL
    # =====================================================

    deal_id = request.args.get("deal_id")

    if not deal_id:
        print("ERROR: Не указан deal_id")

        return {
            "status": "ERROR",
            "message": "Не указан deal_id"
        }, 400

    try:

        print("========================================")
        print("START CALCULATE DEAL")
        print("Deal ID:", deal_id)
        print("========================================")

        # =================================================
        # 3.1.2. ПОЛУЧАЕМ ТОВАРЫ СДЕЛКИ
        # =================================================

        products_response = bitrix_request(
            "GET",
            "crm.deal.productrows.get.json",
            params={
                "id": deal_id
            }
        )

        products_data = products_response.json()

        if "error" in products_data:
            print("VALIDATION ERROR:")
            print("Ошибка получения товаров сделки:")
            print(
                products_data.get(
                    "error_description",
                    products_data.get("error")
                )
            )

            return {
                "status": "ERROR",
                "message": "Ошибка получения товаров сделки",
                "details": products_data.get(
                    "error_description",
                    products_data.get("error")
                )
            }, 400

        products = products_data.get(
            "result",
            []
        )

        if not products:
            print("VALIDATION ERROR:")
            print("В сделке нет товарных позиций")

            return {
                "status": "ERROR",
                "message": "В сделке нет товарных позиций"
            }, 400

        print("Products found:", len(products))

        # =================================================
        # 3.1.3. ПОЛУЧАЕМ СДЕЛКУ
        # =================================================

        deal_response = bitrix_request(
            "GET",
            "crm.deal.get.json",
            params={
                "id": deal_id
            }
        )

        deal_data = deal_response.json()

        if "error" in deal_data:
            print("ERROR: Ошибка получения сделки")
            print(
                deal_data.get(
                    "error_description",
                    deal_data.get("error")
                )
            )

            return {
                "status": "ERROR",
                "message": "Ошибка получения сделки",
                "details": deal_data.get(
                    "error_description",
                    deal_data.get("error")
                )
            }, 400

        deal = deal_data.get("result")

        if not deal:
            print("ERROR: Сделка не найдена")

            return {
                "status": "ERROR",
                "message": "Сделка не найдена"
            }, 404

        # =================================================
        # 3.1.4. ПОЛУЧАЕМ ОТВЕТСТВЕННОГО ЗА СДЕЛКУ
        # =================================================

        assigned_by_id = deal.get("ASSIGNED_BY_ID")

        print("Deal responsible USER ID:", assigned_by_id)

        if not assigned_by_id:
            print("ERROR: У сделки не указан ответственный")

            return {
                "status": "ERROR",
                "message": (
                    "У сделки не указан ответственный"
                )
            }, 400

        # =================================================
        # 3.1.5. ПОЛУЧАЕМ ПАРАМЕТРЫ ЛОГИСТИКИ
        # =================================================

        print("========================================")
        print("Получение данных для логистики")
        print("========================================")

        # -------------------------------------------------
        # Курс CNY/RUB (F)
        # Получаем напрямую с сайта investing.com + 1.5
        # -------------------------------------------------
        cnyrub_rate = get_cny_rub_rate() + to_decimal("1.5")

        # -------------------------------------------------
        # Затраты на перевод (H)
        # -------------------------------------------------
        exchange_percent = to_decimal(deal.get("UF_CRM_1787204775"))

        # -------------------------------------------------
        # Цена доставки за 1 кг в юанях
        # -------------------------------------------------
        shipment_per_1kg_cny = to_decimal(deal.get("UF_CRM_1787204885"))

        # -------------------------------------------------
        # Наценка (N)
        # -------------------------------------------------
        margin = to_decimal(deal.get("UF_CRM_1787204829"))

        # -------------------------------------------------
        # Стоимость доставки по РФ, руб
        # -------------------------------------------------
        shipment_price_rf = to_decimal(deal.get("UF_CRM_1788338570"))

        # -------------------------------------------------
        # Форма оплаты
        #
        # 73 — Предоплата 100%
        # 71 — Предоплата + постоплата
        # 75 — Постоплата 100%
        # -------------------------------------------------

        payment_type = deal.get("UF_CRM_1759988165")

        payment_type_names = {
            "73": "Предоплата 100%",
            "71": "Предоплата + постоплата",
            "75": "Постоплата 100%",
        }

        if (
                payment_type == "71"
                or payment_type == "75"
        ):
            is_post_payment = True
        else:
            is_post_payment = False

        print(
            "Logistics parameters from Bitrix deal card:"
        )
        print("cnyrub_rate =", cnyrub_rate)
        print("exchange_percent =", exchange_percent)
        print("shipment_per_1kg_cny =", shipment_per_1kg_cny)
        print("margin =", margin)
        print("shipment_price_rf =", shipment_price_rf)
        print("payment_type =", payment_type, payment_type_names.get(payment_type))

        # =================================================
        # 3.1.6. ХРАНИМ ПОДГОТОВЛЕННЫЕ ТОВАРЫ
        # =================================================

        calculated_products = []

        # Кэш товаров каталога.
        # Позволяет не обращаться повторно к Bitrix,
        # если один PRODUCT_ID встречается несколько раз.
        catalog_products_cache = {}

        # Кэш родительских товаров.
        # Позволяет не обращаться повторно к Bitrix,
        # если несколько товаров имеют одного parentId.
        parent_products_cache = {}

        # =================================================
        # 3.1.6.1. ПОЛУЧАЕМ ID ТОВАРОВ КАТАЛОГА
        # =================================================

        catalog_product_ids = set()

        for product in products:

            product_id = product.get("PRODUCT_ID")

            if not product_id:
                continue

            try:
                catalog_product_ids.add(int(product_id))

            except (ValueError, TypeError):
                continue

        # =================================================
        # 3.1.6.2. ПОЛУЧАЕМ ТОВАРЫ КАТАЛОГА BATCH
        # =================================================

        catalog_batch_commands = [
            (
                f"product_{product_id}",
                f"catalog.product.get?id={product_id}"
            )
            for product_id in sorted(catalog_product_ids)
        ]

        catalog_batch_results, catalog_batch_errors = (
            bitrix_batch(catalog_batch_commands)
        )

        catalog_product_errors = {}

        for product_id in catalog_product_ids:

            command_key = f"product_{product_id}"

            if command_key in catalog_batch_errors:

                catalog_product_errors[product_id] = (
                    catalog_batch_errors[command_key]
                )

                catalog_products_cache[product_id] = {}

            else:

                catalog_result = catalog_batch_results.get(
                    command_key,
                    {}
                )

                catalog_products_cache[product_id] = (
                    catalog_result.get(
                        "product",
                        {}
                    )
                )
        # =================================================
        # 3.1.6.3. ПОЛУЧАЕМ ID РОДИТЕЛЬСКИХ ТОВАРОВ
        # =================================================

        parent_ids = set()

        for catalog_product in catalog_products_cache.values():

            if not catalog_product:
                continue

            parent_id_data = catalog_product.get(
                "parentId"
            )

            if isinstance(parent_id_data, dict):

                parent_id = parent_id_data.get(
                    "value"
                )

            else:

                parent_id = parent_id_data

            if not parent_id:
                continue

            try:

                parent_id = int(parent_id)

            except (ValueError, TypeError):

                continue

            if parent_id:
                parent_ids.add(parent_id)

        # =================================================
        # 3.1.6.4. ПОЛУЧАЕМ РОДИТЕЛЬСКИЕ ТОВАРЫ BATCH
        # =================================================

        parent_batch_commands = [
            (
                f"parent_{parent_id}",
                f"catalog.product.get?id={parent_id}"
            )
            for parent_id in sorted(parent_ids)
        ]

        parent_batch_results, parent_batch_errors = (
            bitrix_batch(parent_batch_commands)
        )

        parent_product_errors = {}

        for parent_id in parent_ids:

            command_key = f"parent_{parent_id}"

            if command_key in parent_batch_errors:

                parent_product_errors[parent_id] = (
                    parent_batch_errors[command_key]
                )

                parent_products_cache[parent_id] = {}

            else:

                parent_result = parent_batch_results.get(
                    command_key,
                    {}
                )

                parent_products_cache[parent_id] = (
                    parent_result.get(
                        "product",
                        {}
                    )
                )

        # =================================================
        # 3.1.7. ПРОВЕРЯЕМ ВСЕ ТОВАРЫ
        # =================================================

        for product in products:

            row_id = product.get("ID")
            product_id = product.get("PRODUCT_ID")
            product_name = product.get("PRODUCT_NAME")

            # =================================================
            # Количество товара
            # =================================================

            quantity_raw = product.get("QUANTITY")

            # =================================================
            # Текущая цена сделки
            #
            # Нужна для rollback.
            #
            # PRICE — цена одной единицы.
            # =================================================

            current_deal_price = to_decimal(
                product.get("PRICE")
            )

            print("----------------------------------------")
            print(
                f"Checking product: "
                f"row_id={row_id} "
                f"product_id={product_id} "
                f"name={product_name!r} "
                f"quantity={quantity_raw}",
                flush=True
            )

            # =================================================
            # Проверка row_id
            # =================================================

            if not row_id:
                print("VALIDATION ERROR:")
                print("У товара отсутствует row_id")
                print("Product ID:", product_id)
                print("Product name:", product_name)

                return {
                    "status": "ERROR",
                    "message": (
                        "У товарной позиции "
                        "отсутствует ID строки"
                    ),
                    "product_id": product_id,
                    "product_name": product_name
                }, 400

            # =================================================
            # Проверка PRODUCT_ID
            # =================================================

            if not product_id:
                print("VALIDATION ERROR:")
                print("У товара отсутствует PRODUCT_ID")
                print("Row ID:", row_id)
                print("Product name:", product_name)

                return {
                    "status": "ERROR",
                    "message": (
                        "У товарной позиции "
                        "отсутствует PRODUCT_ID"
                    ),
                    "row_id": row_id,
                    "product_name": product_name
                }, 400

            # =================================================
            # Проверка количества
            # =================================================

            if (
                    quantity_raw is None
                    or quantity_raw == ""
            ):
                print("VALIDATION ERROR:")
                print("У товара не указано количество")
                print("Row ID:", row_id)
                print("Product ID:", product_id)
                print("Product name:", product_name)

                return {
                    "status": "ERROR",
                    "message": (
                        "У товарной позиции "
                        "не указано количество"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name
                }, 400

            try:

                product_quantity = to_decimal(
                    quantity_raw
                )

            except ValueError as e:

                print("VALIDATION ERROR:")
                print("Некорректное количество товара")
                print("Quantity:", quantity_raw)
                print("Error:", str(e))

                return {
                    "status": "ERROR",
                    "message": (
                        "Количество товара "
                        "не является числом"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "quantity": quantity_raw
                }, 400

            if product_quantity <= 0:
                print("VALIDATION ERROR:")
                print("Количество товара должно быть больше нуля")
                print("Quantity:", product_quantity)

                return {
                    "status": "ERROR",
                    "message": (
                        "Количество товара "
                        "должно быть больше нуля"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "quantity": str(product_quantity)
                }, 400

            # =================================================
            # 3.1.8. ПОЛУЧАЕМ ТОВАР ИЗ КАТАЛОГА
            # =================================================

            product_id_int = int(product_id)

            print(
                "Catalog product loaded from batch:",
                product_id_int
            )

            if product_id_int in catalog_product_errors:
                print("VALIDATION ERROR:")
                print("Ошибка получения товара из каталога")
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print(
                    "Bitrix error:",
                    catalog_product_errors[
                        product_id_int
                    ]
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Ошибка получения "
                        "товара из каталога"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "details": catalog_product_errors[
                        product_id_int
                    ]
                }, 400

            catalog_product = catalog_products_cache.get(
                product_id_int,
                {}
            )

            if not catalog_product:
                print("VALIDATION ERROR:")
                print("Товар не найден в каталоге")
                print("Product ID:", product_id)
                print("Product name:", product_name)

                return {
                    "status": "ERROR",
                    "message": (
                        "Товар не найден "
                        "в каталоге"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name
                }, 404

            # =================================================
            # 3.1.9. ОПРЕДЕЛЯЕМ РОДИТЕЛЬСКИЙ ТОВАР
            # =================================================

            parent_id_data = catalog_product.get(
                "parentId"
            )

            if isinstance(parent_id_data, dict):

                parent_id = parent_id_data.get(
                    "value"
                )

            else:

                parent_id = parent_id_data

            print("Catalog product ID:", product_id)
            print("Parent product ID:", parent_id)

            # =================================================
            # 3.1.10. ПОЛУЧАЕМ ТОВАР ДЛЯ ОПРЕДЕЛЕНИЯ ЦЕНЫ
            # =================================================

            if parent_id:

                try:

                    parent_id = int(parent_id)

                except (ValueError, TypeError):

                    print("VALIDATION ERROR:")
                    print("Некорректный parentId")
                    print("Product ID:", product_id)
                    print("Parent ID:", parent_id)

                    return {
                        "status": "ERROR",
                        "message": (
                            "Некорректный parentId "
                            "товара"
                        ),
                        "row_id": row_id,
                        "product_id": product_id,
                        "product_name": product_name,
                        "parent_id": parent_id
                    }, 400

                print(
                    "Parent product loaded from batch:",
                    parent_id
                )

                if parent_id in parent_product_errors:
                    print("VALIDATION ERROR:")
                    print(
                        "Ошибка получения "
                        "родительского товара"
                    )
                    print("Product ID:", product_id)
                    print("Parent ID:", parent_id)
                    print(
                        "Bitrix error:",
                        parent_product_errors[
                            parent_id
                        ]
                    )

                    return {
                        "status": "ERROR",
                        "message": (
                            "Ошибка получения "
                            "родительского товара"
                        ),
                        "row_id": row_id,
                        "product_id": product_id,
                        "product_name": product_name,
                        "parent_product_id": parent_id,
                        "details": parent_product_errors[
                            parent_id
                        ]
                    }, 400

                price_product = parent_products_cache.get(
                    parent_id,
                    {}
                )

                if not price_product:
                    print("VALIDATION ERROR:")
                    print(
                        "Не удалось получить "
                        "родительский товар"
                    )
                    print("Product ID:", product_id)
                    print("Parent ID:", parent_id)

                    return {
                        "status": "ERROR",
                        "message": (
                            "Не удалось получить "
                            "родительский товар"
                        ),
                        "row_id": row_id,
                        "product_id": product_id,
                        "product_name": product_name,
                        "parent_product_id": parent_id
                    }, 400

                price_product_id = parent_id

            else:

                price_product = catalog_product
                price_product_id = int(product_id)

            if not price_product:
                print("VALIDATION ERROR:")
                print(
                    "Не удалось получить "
                    "товар для определения цены"
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Не удалось получить "
                        "товар для определения цены"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "price_product_id": price_product_id
                }, 400

            # =================================================
            # 3.1.11. ПОЛУЧАЕМ PROPERTY53
            #
            # "Цена в юанях"
            # =================================================

            property_53 = price_product.get(
                "property53"
            )

            if property_53 is None:
                print("========================================")
                print("VALIDATION ERROR")
                print(
                    "Свойство 'Цена в юанях' "
                    "отсутствует"
                )
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print("Row ID:", row_id)
                print(
                    "Price product ID:",
                    price_product_id
                )
                print("========================================")

                return {
                    "status": "ERROR",
                    "message": (
                        "Свойство 'Цена в юанях' "
                        "не заполнено"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "price_product_id": price_product_id,
                    "price_property": 53,
                    "price_property_name": "Цена в юанях"
                }, 404

            # =================================================
            # 3.1.12. ИЗВЛЕКАЕМ VALUE PROPERTY53
            # =================================================

            if isinstance(property_53, dict):

                price_cny = property_53.get(
                    "value"
                )

            else:

                price_cny = property_53

            if (
                    price_cny is None
                    or price_cny == ""
            ):
                print("========================================")
                print("VALIDATION ERROR")
                print(
                    "Значение свойства "
                    "'Цена в юанях' пустое"
                )
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print("Row ID:", row_id)
                print(
                    "Price product ID:",
                    price_product_id
                )
                print("property53:", property_53)
                print("========================================")

                return {
                    "status": "ERROR",
                    "message": (
                        "Значение свойства "
                        "'Цена в юанях' пустое"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "price_product_id": price_product_id,
                    "price_property": 53,
                    "price_property_name": "Цена в юанях",
                    "property53": property_53
                }, 404

            # =================================================
            # 3.1.13. ПОЛУЧАЕМ PROPERTY57
            #
            # "Вес упаковки (кг)"
            # =================================================

            property_57 = price_product.get(
                "property57"
            )

            if property_57 is None:
                print("========================================")
                print("VALIDATION ERROR")
                print(
                    "Свойство 'Вес упаковки (кг)' "
                    "отсутствует"
                )
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print("Row ID:", row_id)
                print(
                    "Price product ID:",
                    price_product_id
                )
                print(
                    "Weight property:",
                    57
                )
                print("========================================")

                return {
                    "status": "ERROR",
                    "message": (
                        "Свойство 'Вес упаковки (кг)' "
                        "не заполнено"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "price_product_id": price_product_id,
                    "weight_property": 57,
                    "weight_property_name": "Вес упаковки (кг)"
                }, 404

            # =================================================
            # 3.1.14. ИЗВЛЕКАЕМ VALUE PROPERTY57
            # =================================================

            if isinstance(property_57, dict):

                product_package_weight = (property_57.get("value"))

            else:

                product_package_weight = property_57

            if (
                    product_package_weight is None
                    or product_package_weight == ""
            ):
                print("========================================")
                print("VALIDATION ERROR")
                print(
                    "Значение свойства "
                    "'Вес упаковки (кг)' пустое"
                )
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print("Row ID:", row_id)
                print(
                    "Price product ID:",
                    price_product_id
                )
                print(
                    "property57:",
                    property_57
                )
                print("========================================")

                return {
                    "status": "ERROR",
                    "message": (
                        "Значение свойства "
                        "'Вес упаковки (кг)' пустое"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "price_product_id": price_product_id,
                    "weight_property": 57,
                    "weight_property_name": "Вес упаковки (кг)",
                    "property57": property_57
                }, 404

            # =================================================
            # 3.1.15. ПРЕОБРАЗУЕМ В DECIMAL
            # =================================================

            try:

                product_package_weight = to_decimal(
                    product_package_weight
                )

            except ValueError:

                print("VALIDATION ERROR:")
                print("Некорректный вес упаковки")
                print("Weight:", product_package_weight)

                return {
                    "status": "ERROR",
                    "message": (
                        "Вес упаковки "
                        "не является числом"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "product_package_weight": str(
                        product_package_weight
                    )
                }, 400

            # =================================================
            # 3.1.16. ПРЕОБРАЗУЕМ ЦЕНУ В DECIMAL
            # =================================================

            try:

                product_price_cny_per_one = to_decimal(
                    price_cny
                )

            except ValueError:

                print("========================================")
                print(
                    "VALIDATION ERROR: "
                    "Некорректная цена в юанях"
                )
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print("Row ID:", row_id)
                print(
                    "Price product ID:",
                    price_product_id
                )
                print("Price CNY:", price_cny)
                print("property53:", property_53)
                print("========================================")

                return {
                    "status": "ERROR",
                    "message": (
                        "Значение свойства "
                        "'Цена в юанях' "
                        "не является числом"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "price_product_id": price_product_id,
                    "price_property": 53,
                    "price_property_name": "Цена в юанях",
                    "price_cny": price_cny
                }, 400

            if product_price_cny_per_one < 0:
                print("VALIDATION ERROR:")
                print(
                    "Цена в юанях не может быть отрицательной"
                )
                print(
                    "Price CNY:",
                    product_price_cny_per_one
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Цена в юанях не может быть отрицательной"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "price_cny": str(product_price_cny_per_one)
                }, 400

            # =================================================
            # 3.1.17. ПРОВЕРЯЕМ ПАРАМЕТРЫ ЛОГИСТИКИ
            # =================================================

            if cnyrub_rate <= 0:
                print("VALIDATION ERROR:")
                print("Курс CNY/RUB должен быть больше нуля")

                return {
                    "status": "ERROR",
                    "message": (
                        "Курс CNY/RUB должен быть "
                        "больше нуля"
                    ),
                    "cnyrub_rate": str(cnyrub_rate)
                }, 400

            # =================================================
            # 3.1.18. РАСЧЁТ
            # =================================================

            print("----------------------------------------")
            print("LOGISTICS CALCULATION")
            print("Product:", product_name)
            print("Quantity:", product_quantity)
            print("Price CNY per one:", product_price_cny_per_one)
            print("CNY/RUB rate:", cnyrub_rate)
            print("Exchange percent:", exchange_percent)
            print("Margin:", margin)
            print("Shipment price RF:", shipment_price_rf)
            print("payment_type =", payment_type, payment_type_names.get(payment_type))

            # Количество товарных позиций
            product_positions_count = len(products)

            # Получаем общую стоимость
            final_price = logistics_calculate(
                product_quantity,
                product_price_cny_per_one,
                cnyrub_rate,
                exchange_percent,
                product_package_weight,
                shipment_per_1kg_cny,
                margin,
                shipment_price_rf,
                product_positions_count,
                is_post_payment
            )

            # =================================================
            # 3.1.19. ОБЩАЯ ЦЕНА И ЦЕНА ЗА ЕДИНИЦУ
            # =================================================

            final_price_total = final_price

            final_price_per_one = (
                    final_price_total /
                    product_quantity
            )

            print("----------------------------------------")
            print("CALCULATION RESULT BEFORE ROUNDING")
            print("Product:", product_name)
            print(
                "Quantity:",
                product_quantity
            )
            print(
                "Calculated final price TOTAL:",
                final_price_total
            )
            print(
                "Calculated final price PER ONE:",
                final_price_per_one
            )
            print("----------------------------------------")

            # =================================================
            # 3.1.20. ФИНАЛЬНОЕ ОКРУГЛЕНИЕ
            #
            # Только здесь преобразуем цену в формат
            # Битрикс (обычно 2 знака после запятой).
            # =================================================

            final_price_per_one_bitrix = (
                decimal_to_bitrix_price(
                    final_price_per_one
                )
            )

            print("----------------------------------------")
            print("FINAL PRICE FOR BITRIX")
            print(
                "Product:",
                product_name
            )
            print(
                "Unrounded total:",
                final_price_total
            )
            print(
                "Unrounded per one:",
                final_price_per_one
            )
            print(
                "Rounded per one:",
                final_price_per_one_bitrix
            )
            print("----------------------------------------")

            # =================================================
            # 3.1.22. СОХРАНЯЕМ ТОВАР
            # =================================================

            calculated_products.append({
                "row_id": row_id,
                "product_id": product_id,
                "product_name": product_name,
                "product_quantity": product_quantity,
                "current_deal_price": current_deal_price,
                "original_price": product_price_cny_per_one,
                "final_price": final_price_total,
                "final_price_per_one": final_price_per_one,
                "final_price_per_one_bitrix": final_price_per_one_bitrix,
                "price_product_id": price_product_id
            })

        # =================================================
        # 3.1.23. ВСЕ ТОВАРЫ ПРОШЛИ ВАЛИДАЦИЮ
        # =================================================

        print("========================================")
        print("VALIDATION: OK")
        print("All products passed validation:", len(calculated_products))
        print("========================================")

        # =========================================================
        # 3.2. ОБНОВЛЕНИЕ ЦЕН
        # =========================================================

        update_results = []
        updated_products = []
        update_error = None

        # =========================================================
        # 3.2.1. ФОРМИРУЕМ BATCH-КОМАНДЫ
        # =========================================================

        update_commands = []

        for product in calculated_products:
            row_id = product["row_id"]
            final_price_per_one_bitrix = (
                product["final_price_per_one_bitrix"]
            )

            print("----------------------------------------")
            print("Preparing product update:")
            print("Product:", product["product_name"])
            print("Row ID:", row_id)
            print("Quantity:", product["product_quantity"])
            print(
                "Unrounded total:",
                product["final_price"]
            )
            print(
                "Unrounded price per one:",
                product["final_price_per_one"]
            )
            print(
                "Bitrix price per one:",
                final_price_per_one_bitrix
            )

            # =====================================================
            # Команда для crm.item.productrow.update
            #
            # Формат:
            # crm.item.productrow.update?
            # id=ROW_ID&
            # fields[price]=PRICE
            # =====================================================

            command_key = f"update_{row_id}"

            command = (
                "crm.item.productrow.update"
                f"?id={int(row_id)}"
                f"&fields[price]={final_price_per_one_bitrix}"
            )

            update_commands.append(
                (
                    command_key,
                    command
                )
            )

        print("========================================")
        print(
            "Prepared batch update commands:",
            len(update_commands)
        )
        print("========================================")

        # =========================================================
        # 3.2.2. ВЫПОЛНЯЕМ ОБНОВЛЕНИЕ ЧЕРЕЗ BATCH
        # =========================================================

        try:
            update_batch_results, update_batch_errors = (
                bitrix_batch(update_commands)
            )

        except requests.Timeout as e:

            print("========================================")
            print("UPDATE BATCH TIMEOUT")
            print(str(e))
            print("========================================")

            update_error = {
                "type": "timeout",
                "message": str(e)
            }

        except requests.RequestException as e:

            print("========================================")
            print("UPDATE BATCH CONNECTION ERROR")
            print(str(e))
            print("========================================")

            update_error = {
                "type": "connection",
                "message": str(e)
            }

        except ValueError as e:

            print("========================================")
            print("UPDATE BATCH RESPONSE ERROR")
            print(str(e))
            print("========================================")

            update_error = {
                "type": "response",
                "message": str(e)
            }

        except ValueError as e:
            print("========================================")
            print("UPDATE BATCH RESPONSE ERROR")
            print(str(e))
            print("========================================")

            update_error = {
                "type": "response",
                "message": str(e)
            }

        # =========================================================
        # 3.2.3. ЕСЛИ BATCH ЗАВЕРШИЛСЯ БЕЗ КРИТИЧЕСКОЙ ОШИБКИ
        # =========================================================

        if not update_error:

            for product in calculated_products:
                row_id = product["row_id"]

                final_price_per_one_bitrix = (
                    product["final_price_per_one_bitrix"]
                )

                command_key = f"update_{row_id}"

                print("----------------------------------------")
                print("Processing batch result:")
                print("Product:", product["product_name"])
                print("Row ID:", row_id)
                print(
                    "Expected price per one:",
                    final_price_per_one_bitrix
                )

                # =================================================
                # 3.2.3.1. ПРОВЕРЯЕМ ОШИБКУ КОНКРЕТНОЙ КОМАНДЫ
                # =================================================

                if command_key in update_batch_errors:
                    error_message = (
                        update_batch_errors[command_key]
                    )

                    print("UPDATE ERROR:")
                    print("Product:", product["product_name"])
                    print("Row ID:", row_id)
                    print("Error:", error_message)

                    update_error = {
                        "type": "bitrix",
                        "message": error_message,
                        "product": product
                    }

                    break

                # =================================================
                # 3.2.3.2. ПОЛУЧАЕМ РЕЗУЛЬТАТ КОНКРЕТНОЙ КОМАНДЫ
                # =================================================

                update_data = update_batch_results.get(
                    command_key
                )

                if not update_data:
                    print("========================================")
                    print("UPDATE VERIFICATION ERROR")
                    print("Отсутствует результат batch-команды")
                    print("Product:", product["product_name"])
                    print("Row ID:", row_id)
                    print("Command key:", command_key)
                    print("========================================")

                    update_error = {
                        "type": "verification",
                        "message": (
                            "Отсутствует результат "
                            "batch-команды обновления"
                        ),
                        "product": product
                    }

                    break

                print("Batch update response:")
                print(update_data)

                # =================================================
                # 3.2.3.3. ПРОВЕРЯЕМ ФАКТИЧЕСКУЮ ЦЕНУ
                # =================================================

                try:
                    actual_price = to_decimal(
                        update_data["productRow"]["price"]
                    )

                except (
                        KeyError,
                        TypeError,
                        ValueError
                ) as e:

                    print("========================================")
                    print("UPDATE VERIFICATION ERROR")
                    print(
                        "Не удалось получить "
                        "фактическую цену"
                    )
                    print(
                        "Product:",
                        product["product_name"]
                    )
                    print("Row ID:", row_id)
                    print("Error:", str(e))
                    print("========================================")

                    update_error = {
                        "type": "verification",
                        "message": (
                            "Не удалось получить "
                            "фактическую цену после обновления"
                        ),
                        "product": product
                    }

                    break

                print(
                    "Expected price per one:",
                    final_price_per_one_bitrix
                )

                print(
                    "Actual price per one:",
                    actual_price
                )

                # =================================================
                # Сравниваем цены после одинакового округления
                # =================================================

                if (
                        decimal_to_bitrix_price(
                            actual_price
                        )
                        !=
                        decimal_to_bitrix_price(
                            final_price_per_one_bitrix
                        )
                ):
                    print("========================================")
                    print("UPDATE VERIFICATION ERROR")
                    print(
                        "Цена после обновления "
                        "не совпадает"
                    )
                    print(
                        "Expected price per one:",
                        final_price_per_one_bitrix
                    )
                    print(
                        "Actual price per one:",
                        actual_price
                    )
                    print("========================================")

                    update_error = {
                        "type": "verification",
                        "message": (
                            "Фактическая цена после "
                            "обновления не совпадает "
                            "с ожидаемой"
                        ),
                        "product": product,
                        "expected_price": str(
                            final_price_per_one_bitrix
                        ),
                        "actual_price": str(
                            actual_price
                        )
                    }

                    break

                print("Price verification: OK")
                print("Update: OK")

                # =================================================
                # Сохраняем успешно обновлённый товар
                # для возможного rollback
                # =================================================

                updated_products.append(product)

                update_results.append({
                    **product,
                    "status": "OK",

                    # Для JSON-ответа Decimal
                    # преобразуем в строку.

                    "product_quantity": str(
                        product["product_quantity"]
                    ),

                    "current_deal_price": str(
                        product["current_deal_price"]
                    ),

                    "original_price": str(
                        product["original_price"]
                    ),

                    "final_price": str(
                        product["final_price"]
                    ),

                    "final_price_per_one": str(
                        product["final_price_per_one"]
                    ),

                    "final_price_per_one_bitrix": str(
                        product[
                            "final_price_per_one_bitrix"
                        ]
                    )
                })

        # =========================================================
        # 3.2.4. ИНФОРМАЦИЯ ОБ ИТОГАХ ОБНОВЛЕНИЯ
        # =========================================================

        print("========================================")
        print("PRICE UPDATE SUMMARY")
        print(
            "Successfully updated:",
            len(updated_products)
        )
        print(
            "Total products:",
            len(calculated_products)
        )

        if update_error:
            print("Update status: ERROR")
        else:
            print("Update status: OK")

        print("========================================")

        # =========================================================
        # 3.3. ЕСЛИ ВСЕ ОБНОВЛЕНИЯ УСПЕШНЫ
        # =========================================================

        if not update_error:

            print("========================================")
            print("CALCULATE DEAL: SUCCESS")
            print("All prices updated successfully")
            print("========================================")

            # Отправляем уведомление
            notification_sent = (
                send_deal_calculated_success_notification(
                    BITRIX_WEBHOOK_URL,
                    deal_id,
                    deal.get(
                        "TITLE",
                        "Без названия"
                    ),
                    assigned_by_id
                )
            )

            if notification_sent:
                print(
                    "Notification send result: OK"
                )
            else:
                print(
                    "Notification send result: NOT OK"
                )

            # =================================================
            # Добавляем комментарий к сделке
            # =================================================

            comment_text = (
                "Сделка пересчитана ботом.\n"
                f"Курс CNY/RUB (F): {cnyrub_rate}\n"
                f"Затраты на перевод (H): "
                f"{exchange_percent}\n"
                f"Наценка (N): {margin}\n"
                f"Стоимость доставки по РФ, руб: "
                f"{shipment_price_rf}\n"
                f"Форма оплаты: {payment_type_names.get(payment_type)}"
            )

            deal_comment_added = deal_add_comment(
                BITRIX_WEBHOOK_URL,
                deal_id,
                comment_text
            )

            if deal_comment_added:
                print(
                    "Comment add result: OK"
                )
            else:
                print(
                    "Comment add result: NOT OK"
                )

            # =================================================
            # Возвращаем результат
            # =================================================

            return {
                "status": "OK",
                "deal_id": deal_id,
                "assigned_by_id": assigned_by_id,
                "notification_sent": notification_sent,
                "deal_comment_added": deal_comment_added,

                "logistics": {
                    "cnyrub_rate": str(
                        cnyrub_rate
                    ),
                    "exchange_percent": str(
                        exchange_percent
                    ),
                    "margin": str(
                        margin
                    )
                },

                "products": update_results
            }, 200

        # =========================================================
        # 3.4. ОШИБКА ОБНОВЛЕНИЯ — ROLLBACK
        # =========================================================

        print("========================================")
        print("UPDATE ERROR")
        print("Starting ROLLBACK")
        print("========================================")

        rollback_results = []

        for product in reversed(updated_products):

            row_id = product["row_id"]

            # =================================================
            # 3.4.1. ПОЛУЧАЕМ ИСХОДНУЮ ЦЕНУ
            # =================================================

            old_price = product[
                "current_deal_price"
            ]

            print("----------------------------------------")
            print("Rollback product:")
            print(
                "Product:",
                product["product_name"]
            )
            print(
                "Row ID:",
                row_id
            )
            print(
                "Restoring price:",
                old_price
            )

            try:

                rollback_response = bitrix_request(
                    "POST",
                    "crm.item.productrow.update.json",
                    json={
                        "id": int(row_id),
                        "fields": {
                            "price": str(old_price)
                        }
                    }
                )

                rollback_data = rollback_response.json()

                print("Rollback response:")
                print(rollback_response.text)

                if "error" in rollback_data:
                    rollback_error = (
                        rollback_data.get(
                            "error_description",
                            rollback_data.get("error")
                        )
                    )

                    print("ROLLBACK ERROR:")
                    print(rollback_error)

                    rollback_results.append({
                        "row_id": row_id,
                        "product_id": product[
                            "product_id"
                        ],
                        "product_name": product[
                            "product_name"
                        ],
                        "status": "ERROR",
                        "message": rollback_error
                    })

                    continue

                try:

                    rollback_actual_price = (
                        to_decimal(
                            rollback_data[
                                "result"
                            ][
                                "productRow"
                            ][
                                "price"
                            ]
                        )
                    )

                except (
                        KeyError,
                        TypeError,
                        ValueError
                ) as e:

                    print(
                        "ROLLBACK VERIFICATION ERROR:"
                    )
                    print(
                        "Не удалось получить "
                        "фактическую цену после rollback"
                    )
                    print(
                        "Error:",
                        str(e)
                    )

                    rollback_results.append({
                        "row_id": row_id,
                        "product_id": product[
                            "product_id"
                        ],
                        "product_name": product[
                            "product_name"
                        ],
                        "status": "ERROR",
                        "message": (
                            "Не удалось получить "
                            "фактическую цену после "
                            "rollback"
                        )
                    })

                    continue

                print(
                    "Rollback expected price:",
                    old_price
                )

                print(
                    "Rollback actual price:",
                    rollback_actual_price
                )

                if (
                        decimal_to_bitrix_price(
                            rollback_actual_price
                        )
                        !=
                        decimal_to_bitrix_price(
                            old_price
                        )
                ):
                    print(
                        "Rollback price "
                        "verification: ERROR"
                    )

                    rollback_results.append({
                        "row_id": row_id,
                        "product_id": product[
                            "product_id"
                        ],
                        "product_name": product[
                            "product_name"
                        ],
                        "status": "ERROR",
                        "message": (
                            "Фактическая цена после "
                            "rollback не совпадает "
                            "с исходной"
                        ),
                        "expected_price": str(
                            old_price
                        ),
                        "actual_price": str(
                            rollback_actual_price
                        )
                    })

                    continue

                print(
                    "Rollback price "
                    "verification: OK"
                )
                print("Rollback: OK")

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product[
                        "product_id"
                    ],
                    "product_name": product[
                        "product_name"
                    ],
                    "status": "OK",
                    "restored_price": str(
                        old_price
                    )
                })

            except requests.RequestException as e:

                print(
                    "ROLLBACK CONNECTION ERROR:"
                )
                print(str(e))

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product[
                        "product_id"
                    ],
                    "product_name": product[
                        "product_name"
                    ],
                    "status": "ERROR",
                    "message": str(e)
                })

            except ValueError as e:

                print(
                    "ROLLBACK RESPONSE ERROR:"
                )
                print(str(e))

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product[
                        "product_id"
                    ],
                    "product_name": product[
                        "product_name"
                    ],
                    "status": "ERROR",
                    "message": str(e)
                })

            except Exception as e:

                print(
                    "ROLLBACK EXCEPTION:"
                )
                print(str(e))

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product[
                        "product_id"
                    ],
                    "product_name": product[
                        "product_name"
                    ],
                    "status": "ERROR",
                    "message": str(e)
                })

        # =========================================================
        # 3.5. ФИНАЛЬНЫЙ РЕЗУЛЬТАТ ПОСЛЕ ROLLBACK
        # =========================================================

        rollback_errors = [
            item
            for item in rollback_results
            if item["status"] == "ERROR"
        ]

        print("========================================")

        if rollback_errors:

            print(
                "ROLLBACK FINISHED WITH ERRORS"
            )

        else:

            print("ROLLBACK: OK")

        print("========================================")

        return {
            "status": "ERROR",
            "deal_id": deal_id,
            "message": "Ошибка обновления товаров",
            "details": update_error["message"],
            "update_error": {
                "type": update_error["type"],
                "message": update_error["message"]
            },
            "rollback": rollback_results
        }, 500

    # =========================================================
    # 3.6. ОШИБКА СОЕДИНЕНИЯ С БИТРИКС24
    # =========================================================

    except requests.RequestException as e:

        print("========================================")
        print("BITRIX CONNECTION ERROR")
        print(str(e))
        print("========================================")

        return {
            "status": "ERROR",
            "message": "Ошибка соединения с Битрикс24",
            "details": str(e)
        }, 502

    # =========================================================
    # 3.7. ОШИБКА ОБРАБОТКИ ДАННЫХ
    # =========================================================

    except (
            TypeError,
            ValueError,
            InvalidOperation
    ) as e:

        print("========================================")
        print("DATA PROCESSING ERROR")
        print(str(e))
        print("========================================")

        return {
            "status": "ERROR",
            "message": "Ошибка обработки данных",
            "details": str(e)
        }, 400

    # =========================================================
    # 3.8. НЕПРЕДВИДЕННАЯ ОШИБКА
    # =========================================================

    except Exception as e:

        print("========================================")
        print("UNEXPECTED ERROR")
        print(str(e))
        print("========================================")

        return {
            "status": "ERROR",
            "message": "Внутренняя ошибка сервера",
            "details": str(e)
        }, 500


# =========================================================
# 4. ROOT
# =========================================================

@app.route("/", methods=["GET"])
def index():
    return "Bitrix24 bot: OK"


# =========================================================
# 5. START
# =========================================================

if __name__ == "__main__":
    port = int(
        os.environ.get(
            "PORT",
            10000
        )
    )

    app.run(
        host="0.0.0.0",
        port=port
    )

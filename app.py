import os
from decimal import InvalidOperation

import requests
from flask import Flask, jsonify, request

from helpers import (
    bitrix_batch,
    bitrix_request,
    decimal_to_bitrix_price,
    round_4,
    safe_error_message,
    to_decimal,
)
from investingcom import get_cny_rub_rate
from logistics import logistics_calculate
from notifications import deal_add_comment, send_deal_calculated_success_notification

BITRIX_CALCULATE_SECRET = os.environ["BITRIX_CALCULATE_SECRET"]

UPDATE_BATCH_SIZE = 10

app = Flask(__name__)


def get_property_value(product_data, property_name):
    """
    Извлекает значение свойства товара Bitrix24.

    Свойство может прийти как обычное значение
    или как словарь с ключом value.
    """

    property_data_value = product_data.get(property_name)

    if isinstance(property_data_value, dict):
        return property_data_value.get("value")

    return property_data_value


def is_missing_or_zero_price(price_value):
    """
    Проверяет, нужно ли пропустить товар.

    Пропускаем:
    - отсутствующее значение;
    - None;
    - пустую строку;
    - строку из пробелов;
    - нулевую цену.

    Некорректные и отрицательные значения
    здесь не пропускаем — их проверит основной код.
    """

    if price_value is None:
        return True

    if (
            isinstance(price_value, str)
            and not price_value.strip()
    ):
        return True

    try:
        return to_decimal(price_value) == 0

    except ValueError:
        return False


def get_price_product_from_cache(
    product,
    catalog_products_cache,
    parent_products_cache,
):
    """
    Получает товар, из которого нужно читать property53.

    Если товар является вариантом, цена берётся
    из родительского товара.
    """

    product_id = product.get("PRODUCT_ID")

    try:
        product_id = int(product_id)

    except (ValueError, TypeError):
        return None

    catalog_product = catalog_products_cache.get(
        product_id,
        {},
    )

    if not catalog_product:
        return None

    parent_id_data = catalog_product.get("parentId")

    if isinstance(parent_id_data, dict):
        parent_id = parent_id_data.get("value")
    else:
        parent_id = parent_id_data

    if not parent_id:
        return catalog_product

    try:
        parent_id = int(parent_id)

    except (ValueError, TypeError):
        return None

    return parent_products_cache.get(
        parent_id,
        {},
    )


# =========================================================
# 1. ТЕСТ
# =========================================================

@app.route("/test", methods=["POST", "GET"])
def test():
    json_data = request.get_json(silent=True)

    form_data = request.form.to_dict()
    args_data = request.args.to_dict()

    json_keys = (
        list(json_data.keys())
        if isinstance(json_data, dict)
        else None
    )

    form_keys = list(form_data.keys())
    args_keys = list(args_data.keys())

    print(
        "========================================",
        "TEST REQUEST",
        f"Method: {request.method}",
        f"Content-Type: {request.content_type}",
        f"JSON keys: {json_keys}",
        f"FORM keys: {form_keys}",
        f"ARGS keys: {args_keys}",
        "========================================",
        sep="\n",
    )

    return jsonify({
        "status": "OK",
        "method": request.method,
        "content_type": request.content_type,
        "json_keys": json_keys,
        "form_keys": form_keys,
        "args_keys": args_keys,
    })


# =========================================================
# 2. РАСЧЁТ ЛОГИСТИКИ
# =========================================================

# =========================================================
# 2.1. ПОЛУЧЕНИЕ И ВАЛИДАЦИЯ ДАННЫХ
# =========================================================

@app.route("/calculate-deal", methods=["GET", "POST"])
def calculate_deal():
    # ---------------------------------------------------------
    # Получаем ID сделки
    #
    # GET:
    #   /calculate-deal?deal_id=2531
    #
    # POST от робота Битрикс:
    #   document_id[2] = DEAL_2531
    # ---------------------------------------------------------

    deal_id = request.args.get("deal_id")

    if not deal_id:
        document_id = request.form.get("document_id[2]")

        if document_id:
            deal_id = document_id.replace("DEAL_", "", 1)

    if not deal_id:
        print(
            "ERROR: Не указан deal_id",
        )

        return {
            "status": "ERROR",
            "message": "Не указан deal_id",
        }, 400

    print(
        "Request method:", request.method, sep=" ",
    )
    print(
        "Deal ID:", deal_id, sep=" ",
    )

    try:

        print(
            "========================================",
            "START CALCULATE DEAL",
            " ".join([str("Deal ID:"), str(deal_id)]),
            "========================================", sep="\n",
        )

        # =================================================
        # 2.1.1. ПОЛУЧАЕМ ТОВАРЫ СДЕЛКИ
        # =================================================

        products_response = bitrix_request(
            "GET",
            "crm.deal.productrows.get.json",
            params={
                "id": deal_id,
            },
        )

        products_data = products_response.json()

        if "error" in products_data:
            print(
                "VALIDATION ERROR:",
                "Ошибка получения товаров сделки:",
                " ".join([
                    str(
                        products_data.get(
                            "error_description",
                            products_data.get("error"),
                        ),
                    ),
                ]),
                sep="\n",
            )

            return {
                "status": "ERROR",
                "message": "Ошибка получения товаров сделки",
                "details": products_data.get(
                    "error_description",
                    products_data.get("error"),
                ),
            }, 400

        products = products_data.get(
            "result",
            [],
        )

        if not products:
            print(
                "VALIDATION ERROR:",
                "В сделке нет товарных позиций", sep="\n",
            )

            return {
                "status": "ERROR",
                "message": "В сделке нет товарных позиций",
            }, 400

        print("Products found:", len(products))

        # =================================================
        # 2.1.2. ПОЛУЧАЕМ СДЕЛКУ
        # =================================================

        deal_response = bitrix_request(
            "GET",
            "crm.deal.get.json",
            params={
                "id": deal_id,
            },
        )

        deal_data = deal_response.json()

        if "error" in deal_data:
            print(
                "ERROR: Ошибка получения сделки",
                " ".join([
                    str(
                        deal_data.get(
                            "error_description",
                            deal_data.get("error"),
                        ),
                    ),
                ]),
                sep="\n",
            )

            return {
                "status": "ERROR",
                "message": "Ошибка получения сделки",
                "details": deal_data.get(
                    "error_description",
                    deal_data.get("error"),
                ),
            }, 400

        deal = deal_data.get("result")

        if not deal:
            print("ERROR: Сделка не найдена")

            return {
                "status": "ERROR",
                "message": "Сделка не найдена",
            }, 404

        # =================================================
        # 2.1.3. ПОЛУЧАЕМ ОТВЕТСТВЕННОГО
        # =================================================

        assigned_by_id = deal.get("ASSIGNED_BY_ID")

        print("Deal responsible USER ID:", assigned_by_id)

        if not assigned_by_id:
            print(
                "ERROR: У сделки не указан ответственный",
            )

            return {
                "status": "ERROR",
                "message": (
                    "У сделки не указан ответственный"
                ),
            }, 400

        # =================================================
        # 2.1.4. ПОЛУЧАЕМ ПАРАМЕТРЫ ЛОГИСТИКИ
        # =================================================

        print(
            "========================================",
            "Получение данных для логистики",
            "========================================", sep="\n",
        )

        # Курс CNY/RUB
        cnyrub_rate = get_cny_rub_rate() + to_decimal("1.5")

        # Затраты на перевод
        exchange_percent = to_decimal(
            deal.get("UF_CRM_1787204775"),
        )

        # Цена доставки за 1 кг в юанях
        shipment_per_1kg_cny = to_decimal(
            deal.get("UF_CRM_1787204885"),
        )

        # Наценка
        margin = to_decimal(
            deal.get("UF_CRM_1787204829"),
        )

        # Стоимость доставки по РФ
        shipment_price_rf = to_decimal(
            deal.get("UF_CRM_1788338570"),
        )

        # Форма оплаты
        #
        # 73 — Предоплата 100%
        # 71 — Предоплата + постоплата
        # 75 — Постоплата 100%

        payment_type = str(
            deal.get("UF_CRM_1759988165"),
        )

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
            "Logistics parameters from Bitrix deal card:",
            " ".join([str("cnyrub_rate ="), str(cnyrub_rate)]),
            " ".join([str("exchange_percent ="), str(exchange_percent)]),
            " ".join([str("shipment_per_1kg_cny ="), str(shipment_per_1kg_cny)]),
            " ".join([str("margin ="), str(margin)]),
            " ".join([str("shipment_price_rf ="), str(shipment_price_rf)]),
            " ".join([
                str("payment_type ="),
                str(payment_type),
                str(payment_type_names.get(payment_type)),
            ]),
            sep="\n",
        )

        # =================================================
        # 2.1.5. ХРАНИМ ПОДГОТОВЛЕННЫЕ ТОВАРЫ
        # =================================================

        calculated_products = []
        skipped_products = []

        # Кэш товаров каталога
        catalog_products_cache = {}

        # Кэш родительских товаров
        parent_products_cache = {}

        # =================================================
        # ФИНАНСОВЫЙ РЕЗУЛЬТАТ СДЕЛКИ
        #
        # Сумма margin_amount всех товарных позиций.
        # =================================================

        financial_result = to_decimal("0")
        shipment_china_to_izhevsk_total = to_decimal("0")

        # =================================================
        # 2.1.5.1. ПОЛУЧАЕМ ID ТОВАРОВ КАТАЛОГА
        # =================================================

        catalog_product_ids = set()

        for product in products:

            product_id = product.get("PRODUCT_ID")

            if not product_id:
                continue

            try:
                catalog_product_ids.add(
                    int(product_id),
                )

            except (ValueError, TypeError):
                continue

        # =================================================
        # 2.1.5.2. ПОЛУЧАЕМ ТОВАРЫ КАТАЛОГА BATCH
        # =================================================

        catalog_batch_commands = [
            (
                f"product_{product_id}",
                f"catalog.product.get?id={product_id}",
            )
            for product_id in sorted(
                catalog_product_ids,
            )
        ]

        catalog_batch_results, catalog_batch_errors = (
            bitrix_batch(
                catalog_batch_commands,
            )
        )

        catalog_product_errors = {}

        for product_id in catalog_product_ids:

            command_key = f"product_{product_id}"

            if command_key in catalog_batch_errors:

                catalog_product_errors[product_id] = (
                    catalog_batch_errors[
                        command_key
                    ]
                )

                catalog_products_cache[
                    product_id
                ] = {}

            else:

                catalog_result = (
                    catalog_batch_results.get(
                        command_key,
                        {},
                    )
                )

                catalog_products_cache[
                    product_id
                ] = (
                    catalog_result.get(
                        "product",
                        {},
                    )
                )

        # =================================================
        # 2.1.5.3. ПОЛУЧАЕМ ID РОДИТЕЛЬСКИХ ТОВАРОВ
        # =================================================

        parent_ids = set()

        for catalog_product in (
                catalog_products_cache.values()
        ):

            if not catalog_product:
                continue

            parent_id_data = (
                catalog_product.get(
                    "parentId",
                )
            )

            if isinstance(
                    parent_id_data,
                    dict,
            ):

                parent_id = (
                    parent_id_data.get(
                        "value",
                    )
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
        # 2.1.5.4. ПОЛУЧАЕМ РОДИТЕЛЬСКИЕ ТОВАРЫ BATCH
        # =================================================

        parent_batch_commands = [
            (
                f"parent_{parent_id}",
                f"catalog.product.get?id={parent_id}",
            )
            for parent_id in sorted(parent_ids)
        ]

        parent_batch_results, parent_batch_errors = (
            bitrix_batch(
                parent_batch_commands,
            )
        )

        parent_product_errors = {}

        for parent_id in parent_ids:

            command_key = f"parent_{parent_id}"

            if command_key in parent_batch_errors:

                parent_product_errors[parent_id] = (
                    parent_batch_errors[
                        command_key
                    ]
                )

                parent_products_cache[
                    parent_id
                ] = {}

            else:

                parent_result = (
                    parent_batch_results.get(
                        command_key,
                        {},
                    )
                )

                parent_products_cache[
                    parent_id
                ] = (
                    parent_result.get(
                        "product",
                        {},
                    )
                )

        # =================================================
        # 2.1.6. ПРОВЕРЯЕМ ВСЕ ТОВАРЫ
        # =================================================

        # =================================================
        # ОПРЕДЕЛЯЕМ КОЛИЧЕСТВО ТОВАРОВ ДЛЯ ПЕРЕСЧЁТА
        #
        # Учитываем только позиции:
        # - с существующим property53;
        # - с заполненной ценой;
        # - с ценой, отличной от нуля.
        #
        # Именно на это количество будет делиться
        # стоимость доставки по РФ.
        # =================================================

        eligible_product_positions_count = 0

        for candidate_product in products:

            candidate_price_product = (
                get_price_product_from_cache(
                    candidate_product,
                    catalog_products_cache,
                    parent_products_cache,
                )
            )

            if not candidate_price_product:
                continue

            candidate_price = get_property_value(
                candidate_price_product,
                "property53",
            )

            if is_missing_or_zero_price(candidate_price):
                continue

            eligible_product_positions_count += 1

        print(
            "========================================",
            "PRODUCTS ELIGIBLE FOR CALCULATION",
            " ".join([
                str("Total deal positions:"),
                str(len(products)),
            ]),
            " ".join([
                str("Positions to calculate:"),
                str(eligible_product_positions_count),
            ]),
            "========================================",
            sep="\n",
            flush=True,
        )

        for product in products:

            row_id = product.get("ID")
            product_id = product.get("PRODUCT_ID")
            product_name = product.get("PRODUCT_NAME")

            # =================================================
            # Количество товара
            # =================================================

            quantity_raw = product.get(
                "QUANTITY",
            )

            print(
                "----------------------------------------",
                f"Checking product: "
                f"row_id={row_id} "
                f"product_id={product_id} "
                f"name={product_name!r} "
                f"quantity={quantity_raw}",
                sep="\n",
                flush=True,
            )

            # =================================================
            # Проверка row_id
            # =================================================

            if not row_id:
                print(
                    "VALIDATION ERROR:",
                    "У товара отсутствует row_id",
                    " ".join([str("Product ID:"), str(product_id)]),
                    " ".join([str("Product name:"), str(product_name)]),
                    sep="\n",
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "У товарной позиции "
                        "отсутствует ID строки"
                    ),
                    "product_id": product_id,
                    "product_name": product_name,
                }, 400

            # =================================================
            # Проверка PRODUCT_ID
            # =================================================

            if not product_id:
                print(
                    "VALIDATION ERROR:",
                    "У товара отсутствует PRODUCT_ID",
                    " ".join([str("Row ID:"), str(row_id)]),
                    " ".join([str("Product name:"), str(product_name)]),
                    sep="\n",
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "У товарной позиции "
                        "отсутствует PRODUCT_ID"
                    ),
                    "row_id": row_id,
                    "product_name": product_name,
                }, 400

            # =================================================
            # Проверка количества
            # =================================================

            if (
                    quantity_raw is None
                    or quantity_raw == ""
            ):
                print(
                    "VALIDATION ERROR:",
                    "У товара не указано количество",
                    " ".join([str("Row ID:"), str(row_id)]),
                    " ".join([str("Product ID:"), str(product_id)]),
                    " ".join([str("Product name:"), str(product_name)]),
                    sep="\n",
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "У товарной позиции "
                        "не указано количество"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                }, 400

            try:

                product_quantity = to_decimal(
                    quantity_raw,
                )

            except ValueError as e:

                print(
                    "VALIDATION ERROR:",
                    "Некорректное количество товара",
                    " ".join([str("Quantity:"), str(quantity_raw)]),
                    " ".join([str("Error:"), safe_error_message(e)]),
                    sep="\n",
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Количество товара "
                        "не является числом"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "quantity": quantity_raw,
                }, 400

            if product_quantity <= 0:
                print(
                    "VALIDATION ERROR:",
                    "Количество товара должно быть больше нуля",
                    " ".join([str("Quantity:"), str(product_quantity)]),
                    sep="\n",
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Количество товара "
                        "должно быть больше нуля"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "quantity": str(
                        product_quantity,
                    ),
                }, 400

            # =================================================
            # 2.1.7. ПОЛУЧАЕМ ТОВАР ИЗ КАТАЛОГА
            # =================================================

            product_id_int = int(product_id)

            print(
                "Catalog product loaded from batch:",
                product_id_int,
            )

            if product_id_int in catalog_product_errors:
                print(
                    "VALIDATION ERROR:",
                    "Ошибка получения товара из каталога",
                    " ".join([str("Product ID:"), str(product_id)]),
                    " ".join([str("Product name:"), str(product_name)]),
                    " ".join([
                        str("Bitrix error:"),
                        str(catalog_product_errors[product_id_int]),
                    ]),
                    sep="\n",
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
                    ],
                }, 400

            catalog_product = (
                catalog_products_cache.get(
                    product_id_int,
                    {},
                )
            )

            if not catalog_product:
                print(
                    "VALIDATION ERROR:",
                    "Товар не найден в каталоге",
                    " ".join([str("Product ID:"), str(product_id)]),
                    " ".join([str("Product name:"), str(product_name)]),
                    sep="\n",
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Товар не найден "
                        "в каталоге"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                }, 404

            # =================================================
            # 2.1.8. ОПРЕДЕЛЯЕМ РОДИТЕЛЬСКИЙ ТОВАР
            # =================================================

            parent_id_data = catalog_product.get(
                "parentId",
            )

            if isinstance(
                    parent_id_data,
                    dict,
            ):

                parent_id = (
                    parent_id_data.get(
                        "value",
                    )
                )

            else:

                parent_id = parent_id_data

            print(
                "Catalog product ID:",
                product_id,
                "Parent product ID:",
                parent_id,
                sep="\n",
            )

            # =================================================
            # 2.1.9. ПОЛУЧАЕМ ТОВАР ДЛЯ ОПРЕДЕЛЕНИЯ ЦЕНЫ
            # =================================================

            if parent_id:

                try:

                    parent_id = int(parent_id)

                except (
                        ValueError,
                        TypeError,
                ):

                    print(
                        "VALIDATION ERROR:",
                        "Некорректный parentId товара",
                        " ".join([str("Product ID:"), str(product_id)]),
                        " ".join([str("Parent ID:"), str(parent_id)]),
                        sep="\n",
                    )

                    return {
                        "status": "ERROR",
                        "message": (
                            "Некорректный parentId "
                            "товара"
                        ),
                        "row_id": row_id,
                        "product_id": product_id,
                        "product_name": product_name,
                        "parent_id": parent_id,
                    }, 400

                print(
                    "Parent product loaded from batch:",
                    parent_id,
                )

                if parent_id in parent_product_errors:
                    print(
                        "VALIDATION ERROR:",
                        "Ошибка получения родительского товара",
                        " ".join([str("Product ID:"), str(product_id)]),
                        " ".join([str("Parent ID:"), str(parent_id)]),
                        " ".join([
                            str("Bitrix error:"),
                            str(parent_product_errors[parent_id]),
                        ]),
                        sep="\n",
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
                        ],
                    }, 400

                price_product = (
                    parent_products_cache.get(
                        parent_id,
                        {},
                    )
                )

                if not price_product:
                    print(
                        "VALIDATION ERROR:",
                        "Не удалось получить родительский товар",
                        " ".join([str("Product ID:"), str(product_id)]),
                        " ".join([str("Parent ID:"), str(parent_id)]),
                        sep="\n",
                    )

                    return {
                        "status": "ERROR",
                        "message": (
                            "Не удалось получить "
                            "родительский товар"
                        ),
                        "row_id": row_id,
                        "product_id": product_id,
                        "product_name": product_name,
                        "parent_product_id": parent_id,
                    }, 400

                price_product_id = parent_id

            else:

                price_product = catalog_product
                price_product_id = int(product_id)

            if not price_product:
                print(
                    "VALIDATION ERROR:",
                    "Не удалось получить товар для определения цены",
                    sep="\n",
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
                    "price_product_id": price_product_id,
                }, 400

            # =================================================
            # 2.1.10. ПОЛУЧАЕМ PROPERTY53
            #
            # "Цена в юанях"
            # =================================================

            property_53 = price_product.get("property53")

            price_cny = get_property_value(
                price_product,
                "property53",
            )

            # =================================================
            # ПРОПУСКАЕМ ТОВАРЫ БЕЗ ЦЕНЫ И С НУЛЕВОЙ ЦЕНОЙ
            # =================================================

            if is_missing_or_zero_price(price_cny):

                if price_cny is None:
                    skip_reason = (
                        "Цена в юанях отсутствует"
                    )

                elif (
                        isinstance(price_cny, str)
                        and not price_cny.strip()
                ):
                    skip_reason = (
                        "Цена в юанях не заполнена"
                    )

                else:
                    skip_reason = (
                        "Цена в юанях равна нулю"
                    )

                skipped_product = {
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "reason": skip_reason,
                }

                skipped_products.append(
                    skipped_product,
                )

                print(
                    "========================================",
                    "PRODUCT SKIPPED",
                    " ".join([
                        str("Product:"),
                        str(product_name),
                    ]),
                    " ".join([
                        str("Row ID:"),
                        str(row_id),
                    ]),
                    " ".join([
                        str("Product ID:"),
                        str(product_id),
                    ]),
                    " ".join([
                        str("Reason:"),
                        str(skip_reason),
                    ]),
                    "========================================",
                    sep="\n",
                    flush=True,
                )

                continue

            # =================================================
            # 2.1.12. ПОЛУЧАЕМ PROPERTY57
            #
            # "Вес упаковки (кг)"
            # =================================================

            property_57 = price_product.get(
                "property57",
            )

            if property_57 is None:
                print(
                    "========================================",
                    "VALIDATION ERROR",
                    "Свойство 'Вес упаковки (кг)' отсутствует",
                    " ".join([str("Product ID:"), str(product_id)]),
                    " ".join([str("Product name:"), str(product_name)]),
                    " ".join([str("Row ID:"), str(row_id)]),
                    " ".join([str("Price product ID:"), str(price_product_id)]),
                    " ".join([str("Weight property:"), str(57)]),
                    "========================================",
                    sep="\n",
                )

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
                    "weight_property_name": "Вес упаковки (кг)",
                }, 404

            # =================================================
            # 2.1.13. ИЗВЛЕКАЕМ VALUE PROPERTY57
            # =================================================

            if isinstance(property_57, dict):

                product_package_weight = (
                    property_57.get(
                        "value",
                    )
                )

            else:

                product_package_weight = property_57

            if (
                    product_package_weight is None
                    or product_package_weight == ""
            ):
                print(
                    "========================================",
                    "VALIDATION ERROR",
                    "Значение свойства 'Вес упаковки (кг)' пустое",
                    " ".join([str("Product ID:"), str(product_id)]),
                    " ".join([str("Product name:"), str(product_name)]),
                    " ".join([str("Row ID:"), str(row_id)]),
                    " ".join([str("Price product ID:"), str(price_product_id)]),
                    " ".join([str("property57:"), str(property_57)]),
                    "========================================",
                    sep="\n",
                )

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
                    "property57": property_57,
                }, 404

            # =================================================
            # 2.1.14. ПРЕОБРАЗУЕМ В DECIMAL
            # =================================================

            try:

                product_package_weight = (
                    to_decimal(
                        product_package_weight,
                    )
                )

            except ValueError:

                print(
                    "VALIDATION ERROR:",
                    "Некорректный вес упаковки",
                    " ".join([str("Weight:"), str(product_package_weight)]),
                    sep="\n",
                )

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
                        product_package_weight,
                    ),
                }, 400

            # =================================================
            # 2.1.15. ПРЕОБРАЗУЕМ ЦЕНУ В DECIMAL
            # =================================================

            try:

                product_price_cny_per_one = (
                    to_decimal(
                        price_cny,
                    )
                )

            except ValueError:

                print(
                    "========================================",
                    "VALIDATION ERROR: Некорректная цена в юанях",
                    " ".join([str("Product ID:"), str(product_id)]),
                    " ".join([str("Product name:"), str(product_name)]),
                    " ".join([str("Row ID:"), str(row_id)]),
                    " ".join([str("Price product ID:"), str(price_product_id)]),
                    " ".join([str("Price CNY:"), str(price_cny)]),
                    " ".join([str("property53:"), str(property_53)]),
                    "========================================",
                    sep="\n",
                )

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
                    "price_cny": price_cny,
                }, 400

            if product_price_cny_per_one < 0:
                print(
                    "VALIDATION ERROR:",
                    "Цена в юанях не может быть отрицательной",
                    " ".join([str("Price CNY:"), str(product_price_cny_per_one)]),
                    sep="\n",
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Цена в юанях "
                        "не может быть отрицательной"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "price_cny": str(
                        product_price_cny_per_one,
                    ),
                }, 400

            # =================================================
            # 2.1.16. ПРОВЕРЯЕМ ПАРАМЕТРЫ ЛОГИСТИКИ
            # =================================================

            if cnyrub_rate <= 0:
                print(
                    "VALIDATION ERROR:",
                    "Курс CNY/RUB должен быть больше нуля",
                    sep="\n",
                )

                return {
                    "status": "ERROR",
                    "message": "Курс CNY/RUB должен быть больше нуля",
                    "cnyrub_rate": str(
                        cnyrub_rate,
                    ),
                }, 400

            # =================================================
            # 2.1.17. РАСЧЁТ
            # =================================================

            print(
                "----------------------------------------",
                "LOGISTICS CALCULATION",
                " ".join([str("Product:"), str(product_name)]),
                " ".join([str("Quantity:"), str(product_quantity)]),
                " ".join([str("Price CNY per one:"), str(product_price_cny_per_one)]),
                " ".join([str("CNY/RUB rate:"), str(cnyrub_rate)]),
                " ".join([str("Exchange percent:"), str(exchange_percent)]),
                " ".join([str("Margin:"), str(margin)]),
                " ".join([str("Shipment price RF:"), str(shipment_price_rf)]),
                " ".join([
                    str("payment_type ="),
                    str(payment_type),
                    str(
                        payment_type_names.get(
                            payment_type,
                        ),
                    ),
                ]),
                sep="\n",
            )

            # Количество товарных позиций,
            # реально участвующих в пересчёте.
            product_positions_count = (
                eligible_product_positions_count
            )

            # Получаем общую стоимость
            final_price, margin_amount = logistics_calculate(
                product_quantity,
                product_price_cny_per_one,
                cnyrub_rate,
                exchange_percent,
                product_package_weight,
                shipment_per_1kg_cny,
                margin,
                shipment_price_rf,
                product_positions_count,
                is_post_payment,
            )

            # =================================================
            # ФИНАНСОВЫЙ РЕЗУЛЬТАТ
            #
            # Суммируем margin_amount всех товарных позиций.
            # =================================================

            financial_result += margin_amount

            print(
                "Financial reserve:",
                financial_result,
            )

            shipment_china_to_izhevsk = (
                shipment_per_1kg_cny *
                cnyrub_rate *
                product_package_weight
            )

            shipment_china_to_izhevsk_total += shipment_china_to_izhevsk

            # =================================================
            # 2.1.18. ОБЩАЯ ЦЕНА И ЦЕНА ЗА ЕДИНИЦУ
            # =================================================

            final_price_total = final_price

            final_price_per_one = (
                final_price_total /
                product_quantity
            )

            print(
                "----------------------------------------",
                "CALCULATION RESULT BEFORE ROUNDING",
                " ".join([str("Product:"), str(product_name)]),
                " ".join([str("Quantity:"), str(product_quantity)]),
                " ".join([
                    str("Calculated final price TOTAL:"),
                    str(final_price_total),
                ]),
                " ".join([
                    str("Calculated final price PER ONE:"),
                    str(final_price_per_one),
                ]),
                " ".join([str("Margin amount:"), str(margin_amount)]),
                "----------------------------------------",
                sep="\n",
            )

            # =================================================
            # 2.1.19. ФИНАЛЬНОЕ ОКРУГЛЕНИЕ
            # =================================================

            final_price_per_one_bitrix = (
                decimal_to_bitrix_price(
                    final_price_per_one,
                )
            )

            print(
                "----------------------------------------",
                "FINAL PRICE FOR BITRIX",
                " ".join([str("Product:"), str(product_name)]),
                " ".join([str("Unrounded total:"), str(final_price_total)]),
                " ".join([str("Unrounded per one:"), str(final_price_per_one)]),
                " ".join([str("Rounded per one:"), str(final_price_per_one_bitrix)]),
                "----------------------------------------",
                sep="\n",
            )

            # =================================================
            # 2.1.20. СОХРАНЯЕМ ТОВАР
            # =================================================

            calculated_products.append({
                "row_id": row_id,
                "product_id": product_id,
                "product_name": product_name,
                "product_quantity": product_quantity,
                "original_price": product_price_cny_per_one,
                "final_price": final_price_total,
                "final_price_per_one": final_price_per_one,
                "final_price_per_one_bitrix": (
                    final_price_per_one_bitrix
                ),
                "margin_amount": margin_amount,
                "price_product_id": price_product_id,
            })

        # =================================================
        # ПРОВЕРКА: ЕСТЬ ЛИ ТОВАРЫ ДЛЯ ПЕРЕСЧЁТА
        # =================================================

        if not calculated_products:
            print(
                "========================================",
                "CALCULATION STOPPED",
                "No products available for calculation",
                " ".join([
                    str("Skipped products:"),
                    str(len(skipped_products)),
                ]),
                "Financial result was not updated",
                "========================================",
                sep="\n",
                flush=True,
            )

            return {
                "status": "ERROR",
                "deal_id": deal_id,
                "message": (
                    "Нет товарных позиций "
                    "с заполненной ненулевой ценой. "
                    "Пересчёт не выполнен."
                ),
                "total_products": len(products),
                "calculated_products": 0,
                "skipped_products": skipped_products,
            }, 400

        # =================================================
        # 2.1.21. ВСЕ ТОВАРЫ ПРОШЛИ ВАЛИДАЦИЮ
        # =================================================

        print(
            "========================================",
            "VALIDATION: OK",
            " ".join([
                str("All products passed validation:"),
                str(len(calculated_products)),
            ]),
            " ".join([
                str("Financial reserve:"),
                str(financial_result),
            ]),
            "========================================",
            sep="\n",
        )

        # =========================================================
        # 2.2. ОБНОВЛЕНИЕ ЦЕН
        # =========================================================

        update_results = []
        update_error = None

        # =========================================================
        # 2.2.1. ФОРМИРУЕМ BATCH-КОМАНДЫ
        # =========================================================

        update_commands = []

        for product in calculated_products:
            row_id = product["row_id"]

            final_price_per_one_bitrix = (
                product[
                    "final_price_per_one_bitrix"
                ]
            )

            print(
                "----------------------------------------",
                "Preparing product update:",
                " ".join([str("Product:"), str(product["product_name"])]),
                " ".join([str("Row ID:"), str(row_id)]),
                " ".join([str("Quantity:"), str(product["product_quantity"])]),
                " ".join([str("Unrounded total:"), str(product["final_price"])]),
                " ".join([
                    str("Unrounded price per one:"),
                    str(product["final_price_per_one"]),
                ]),
                " ".join([
                    str("Bitrix price per one:"),
                    str(final_price_per_one_bitrix),
                ]),
                sep="\n",
            )

            command_key = f"update_{row_id}"

            command = (
                "crm.item.productrow.update"
                f"?id={int(row_id)}"
                f"&fields[price]={final_price_per_one_bitrix}"
            )

            update_commands.append((
                command_key,
                command,
            ))

        print(
            "========================================",
            "Prepared batch update commands:",
            "========================================", sep="\n",
        )

        # =========================================================
        # 2.2.2. ВЫПОЛНЯЕМ ОБНОВЛЕНИЕ ЧЕРЕЗ BATCH
        #
        # Обновляем товары небольшими пачками.
        # Это уменьшает вероятность долгого выполнения
        # одного большого batch-запроса.
        # =========================================================

        update_results = []
        update_error = None

        total_update_batches = (
            (
                    len(update_commands) + UPDATE_BATCH_SIZE - 1
            ) // UPDATE_BATCH_SIZE
        )

        print(
            "========================================",
            "Starting product updates:",
            " ".join([str("Total products:"), str(len(update_commands))]),
            " ".join([str("Batch size:"), str(UPDATE_BATCH_SIZE)]),
            " ".join([str("Total update batches:"), str(total_update_batches)]),
            "========================================",
            sep="\n",
        )

        for batch_number, start in enumerate(
                range(
                    0,
                    len(update_commands),
                    UPDATE_BATCH_SIZE,
                ),
                start=1,
        ):

            batch_commands = update_commands[
                start:start + UPDATE_BATCH_SIZE
            ]

            print(
                "========================================",
                f"UPDATE BATCH "
                f"{batch_number}/{total_update_batches}",
                " ".join([
                    str("Products in batch:"),
                    str(len(batch_commands)),
                ]),
                " ".join([
                    str("Product range:"),
                    str(f"{start + 1}-{start + len(batch_commands)}"),
                ]),
                "========================================",
                sep="\n",
            )

            try:

                batch_results, batch_errors = (
                    bitrix_batch(
                        batch_commands,
                    )
                )

            except requests.Timeout as e:

                print(
                    "========================================",
                    f"UPDATE BATCH "
                    f"{batch_number}/{total_update_batches} "
                    f"TIMEOUT",
                    safe_error_message(e),
                    "========================================",
                    sep="\n",
                )

                update_error = {
                    "type": "timeout",
                    "message": safe_error_message(e),
                    "batch_number": batch_number,
                }

                break

            except requests.RequestException as e:

                print(
                    "========================================",
                    f"UPDATE BATCH "
                    f"{batch_number}/{total_update_batches} "
                    f"CONNECTION ERROR",
                    safe_error_message(e),
                    "========================================",
                    sep="\n",
                )

                update_error = {
                    "type": "connection",
                    "message": safe_error_message(e),
                    "batch_number": batch_number,
                }

                break

            except ValueError as e:

                print(
                    "========================================",
                    f"UPDATE BATCH "
                    f"{batch_number}/{total_update_batches} "
                    f"RESPONSE ERROR",
                    safe_error_message(e),
                    "========================================",
                    sep="\n",
                )

                update_error = {
                    "type": "response",
                    "message": safe_error_message(e),
                    "batch_number": batch_number,
                }

                break

            # =====================================================
            # Обрабатываем результаты текущей пачки
            # =====================================================

            batch_success_count = 0

            for command_key, command in batch_commands:

                print(
                    "----------------------------------------",
                    "Processing batch result:",
                    " ".join([str("Command:"), str(command_key)]),
                    sep="\n",
                )

                # =================================================
                # Ошибка конкретной команды
                # =================================================

                if command_key in batch_errors:
                    error_message = (
                        batch_errors[
                            command_key
                        ]
                    )

                    print(
                        "UPDATE ERROR:",
                        " ".join([str("Command:"), str(command_key)]),
                        " ".join([str("Error:"), str(error_message)]),
                        sep="\n",
                    )

                    # Находим соответствующий товар
                    failed_product = next(
                        (
                            product
                            for product in calculated_products
                            if f"update_{product['row_id']}"
                               == command_key
                        ),
                        None,
                    )

                    update_error = {
                        "type": "bitrix",
                        "message": error_message,
                        "product": failed_product,
                        "batch_number": batch_number,
                    }

                    break

                # =================================================
                # Команда выполнена успешно
                # =================================================

                update_data = batch_results.get(
                    command_key,
                )

                print(
                    "Batch update response:",
                    update_data,
                )

                # Находим соответствующий товар
                product = next(
                    (
                        product
                        for product in calculated_products
                        if f"update_{product['row_id']}"
                           == command_key
                    ),
                    None,
                )

                if product is None:
                    print(
                        "WARNING: Product not found "
                        "for command:",
                        command_key,
                    )

                    continue

                update_results.append({
                    **product,
                    "status": "OK",

                    # Для JSON-ответа Decimal
                    # преобразуем в строки.

                    "product_quantity": str(
                        product[
                            "product_quantity"
                        ],
                    ),

                    "original_price": str(
                        product[
                            "original_price"
                        ],
                    ),

                    "final_price": str(
                        product[
                            "final_price"
                        ],
                    ),

                    "final_price_per_one": str(
                        product[
                            "final_price_per_one"
                        ],
                    ),

                    "final_price_per_one_bitrix": str(
                        product[
                            "final_price_per_one_bitrix"
                        ],
                    ),

                    "margin_amount": str(
                        product[
                            "margin_amount"
                        ],
                    ),
                })

                batch_success_count += 1

                print(
                    "Update: OK",
                )

            print(
                "========================================",
                f"UPDATE BATCH "
                f"{batch_number}/{total_update_batches} "
                f"FINISHED",
                " ".join([
                    str("Successfully updated in batch:"),
                    str(batch_success_count),
                ]),
                " ".join([
                    str("Total successfully updated:"),
                    str(len(update_results)),
                ]),
                "========================================",
                sep="\n",
            )

            # Если внутри batch была ошибка,
            # прекращаем дальнейшие обновления.

            if update_error:
                break

        # =========================================================
        # 2.2.3. ИНФОРМАЦИЯ ОБ ИТОГАХ ОБНОВЛЕНИЯ
        # =========================================================

        print(
            "========================================",
            "PRICE UPDATE SUMMARY",
            " ".join([
                str("Successfully updated:"),
                str(len(update_results)),
            ]),
            " ".join([
                str("Total products:"),
                str(len(calculated_products)),
            ]),
            " ".join([
                str("Financial reserve:"),
                str(financial_result),
            ]),
            sep="\n",
        )

        if update_error:
            print(
                "Update status: ERROR",
            )
        else:
            print(
                "Update status: OK",
            )

        print("========================================")

        # =========================================================
        # 2.2.4. ЕСЛИ ВСЕ ОБНОВЛЕНИЯ УСПЕШНЫ
        #
        # Записываем финансовый результат в сделку.
        # =========================================================

        if not update_error:

            print(
                "========================================",
                "UPDATING FINANCIAL RESERVE",
                " ".join([
                    str("Deal ID:"),
                    str(deal_id),
                ]),
                " ".join([
                    str("Financial reserve:"),
                    str(financial_result),
                ]),
                "========================================",
                sep="\n",
            )

            reserve_update_response = bitrix_request(
                "POST",
                "crm.deal.update.json",
                json={
                    "id": deal_id,
                    "fields": {
                        "UF_CRM_1787204810": str(financial_result),
                    },
                },
            )

            reserve_update_data = (
                reserve_update_response.json()
            )

            if "error" in reserve_update_data:

                print(
                    "========================================",
                    "FINANCIAL RESERVE UPDATE ERROR",
                    " ".join([
                        str("Error:"),
                        str(
                            reserve_update_data.get(
                                "error_description",
                                reserve_update_data.get("error"),
                            ),
                        ),
                    ]),
                    "========================================",
                    sep="\n",
                )

                update_error = {
                    "type": "bitrix_deal",
                    "message": reserve_update_data.get(
                        "error_description",
                        reserve_update_data.get("error"),
                    ),
                }

            else:

                print(
                    "Financial reserve update: OK",
                )

        # =========================================================
        # 2.3. ЕСЛИ ВСЕ ОБНОВЛЕНИЯ УСПЕШНЫ
        # =========================================================

        if not update_error:

            print(
                "========================================",
                "CALCULATE DEAL: SUCCESS",
                "All prices updated successfully",
                "Financial reserve updated successfully",
                "========================================",
                sep="\n",
            )

            # Отправляем уведомление
            notification_sent = (
                send_deal_calculated_success_notification(
                    deal_id,
                    deal.get(
                        "TITLE",
                        "Без названия",
                    ),
                    assigned_by_id,
                )
            )

            if notification_sent:

                print(
                    "Notification send result: OK",
                )

            else:

                print(
                    "Notification send result: NOT OK",
                )

            # =================================================
            # Добавляем комментарий к сделке
            # =================================================

            comment_lines = [
                "Сделка пересчитана роботом",
                f"Форма оплаты: {payment_type_names.get(payment_type)}",
                f"Курс CNY/RUB (F): {cnyrub_rate}",
                f"Затраты на перевод (H): {exchange_percent}",
                f"Наценка (N): {margin}",
                f"Доставка по РФ, руб: {shipment_price_rf}",
                f"Доставка из Китая в РФ, руб: {round_4(shipment_china_to_izhevsk_total)}",
                f"Финансовый результат: {round_4(financial_result)}",
                "",
                f"Всего товарных позиций: {len(products)}",
                f"Рассчитано товарных позиций: {len(calculated_products)}",
                f"Пропущено товарных позиций: {len(skipped_products)}",
            ]

            if skipped_products:
                comment_lines.append("")
                comment_lines.append(
                    "Пропущенные товарные позиции:",
                )

            comment_text = "\n".join(comment_lines)

            deal_comment_added = deal_add_comment(
                deal_id,
                comment_text,
            )

            if deal_comment_added:

                print(
                    "Comment add result: OK",
                )

            else:

                print(
                    "Comment add result: NOT OK",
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
                        cnyrub_rate,
                    ),
                    "exchange_percent": str(
                        exchange_percent,
                    ),
                    "margin": str(
                        margin,
                    ),
                    "financial_result": str(
                        financial_result,
                    ),
                },

                "products": update_results,
                "skipped_products": skipped_products,
                "total_products": len(products),
                "calculated_products_count": len(calculated_products),
                "skipped_products_count": len(skipped_products),
            }, 200

        # =========================================================
        # 2.4. ОШИБКА ОБНОВЛЕНИЯ
        # =========================================================

        print(
            "========================================",
            "UPDATE ERROR",
            "Prices may have been partially updated.",
            "Rollback is disabled.",
            "========================================",
            sep="\n",
        )

        return {
            "status": "ERROR",
            "deal_id": deal_id,
            "message": "Ошибка обновления товаров",
            "details": update_error["message"],
            "update_error": {
                "type": update_error["type"],
                "message": update_error["message"],
            },
            "updated_products": update_results,
        }, 500

    # =========================================================
    # 2.5. ОШИБКА СОЕДИНЕНИЯ С БИТРИКС24
    # =========================================================

    except requests.RequestException as e:

        print(
            "========================================",
            "BITRIX CONNECTION ERROR",
            safe_error_message(e),
            "========================================",
            sep="\n",
        )

        return {
            "status": "ERROR",
            "message": "Ошибка соединения с Битрикс24",
            "details": safe_error_message(e),
        }, 502

    # =========================================================
    # 2.6. ОШИБКА ОБРАБОТКИ ДАННЫХ
    # =========================================================

    except (
            TypeError,
            ValueError,
            InvalidOperation,
    ) as e:

        print(
            "========================================",
            "DATA PROCESSING ERROR",
            safe_error_message(e),
            "========================================",
            sep="\n",
        )

        return {
            "status": "ERROR",
            "message": "Ошибка обработки данных",
            "details": safe_error_message(e),
        }, 400

    # =========================================================
    # 2.7. НЕПРЕДВИДЕННАЯ ОШИБКА
    # =========================================================

    except Exception as e:

        print(
            "========================================",
            "UNEXPECTED ERROR",
            safe_error_message(e),
            "========================================",
            sep="\n",
        )

        return {
            "status": "ERROR",
            "message": "Внутренняя ошибка сервера",
            "details": safe_error_message(e),
        }, 500


# =========================================================
# 3. ROOT
# =========================================================

@app.route("/", methods=["GET"])
def index():
    return "Bitrix24 bot: OK"


# =========================================================
# 4. START
# =========================================================

if __name__ == "__main__":
    port = int(
        os.environ.get(
            "PORT",
            10000,
        ),
    )

    app.run(
        host="0.0.0.0",
        port=port,
    )

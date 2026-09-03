import os
from decimal import InvalidOperation

import requests
from flask import Flask, jsonify, request

from helpers import decimal_to_bitrix_price, to_decimal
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

        products_response = requests.get(
            BITRIX_WEBHOOK_URL
            + "crm.deal.productrows.get.json",
            params={
                "id": deal_id
            },
            timeout=10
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

        deal_response = requests.get(
            BITRIX_WEBHOOK_URL
            + "crm.deal.get.json",
            params={
                "id": deal_id
            },
            timeout=10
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
        # 3.1.5. ПОЛУЧАЕМ ПАРАМЕТРЫ ЛОГИСТИКИ ИЗ КАРТОЧКИ СДЕЛКИ BITRIX
        # =================================================

        print("========================================")
        print("Получение данных для логистики")
        print("========================================")

        # -------------------------------------------------
        # Курс CNY/RUB (F)
        # -------------------------------------------------
        cnyrub_rate = to_decimal(deal.get("UF_CRM_1787204740"))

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
        # 73 — Предоплата 100%
        # 71 — Предоплата + постоплата
        # 75 — Постоплата 100%
        # -------------------------------------------------
        payment_type = deal.get("UF_CRM_1759988165")

        # Формируем словарь названий форм оплаты
        payment_type_names = {
            "73": "Предоплата 100%",
            "71": "Предоплата + постоплата",
            "75": "Постоплата 100%",
        }

        if (payment_type == "71") or (payment_type == "75"):
            is_post_payment = True
        else:
            is_post_payment = False

        print("Logistics parameters from Bitrix deal card:")
        print("cnyrub_rate =", cnyrub_rate)
        print("exchange_percent =", exchange_percent)
        print("product_package_weight =", product_package_weight)
        print("shipment_per_1kg_cny =", shipment_per_1kg_cny)
        print("margin =", margin)
        print("shipment_price_rf =", shipment_price_rf)
        print("payment_type =", payment_type, payment_type_names.get(payment_type))

        # =================================================
        # 3.1.6. ХРАНИМ ПОДГОТОВЛЕННЫЕ ТОВАРЫ
        # =================================================

        calculated_products = []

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
            # ВАЖНО:
            # PRICE в товарной строке Битрикс —
            # это цена ОДНОЙ единицы.
            # =================================================

            current_deal_price = to_decimal(
                product.get("PRICE")
            )

            print("----------------------------------------")
            print("Checking product:")
            print("Row ID:", row_id)
            print("Product ID:", product_id)
            print("Product name:", product_name)
            print("Quantity:", quantity_raw)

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

            product_response = requests.post(
                BITRIX_WEBHOOK_URL
                + "catalog.product.get",
                json={
                    "id": int(product_id)
                },
                timeout=10
            )

            product_data = product_response.json()

            if "error" in product_data:
                print("VALIDATION ERROR:")
                print("Ошибка получения товара из каталога")
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print(
                    "Bitrix error:",
                    product_data.get(
                        "error_description",
                        product_data.get("error")
                    )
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
                    "details": product_data.get(
                        "error_description",
                        product_data.get("error")
                    )
                }, 400

            catalog_product = product_data.get(
                "result",
                {}
            ).get(
                "product",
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
            # 3.1.10. ПОЛУЧАЕМ РОДИТЕЛЬСКИЙ ТОВАР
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

                parent_response = requests.post(
                    BITRIX_WEBHOOK_URL
                    + "catalog.product.get",
                    json={
                        "id": parent_id
                    },
                    timeout=10
                )

                parent_data = parent_response.json()

                if "error" in parent_data:
                    print("VALIDATION ERROR:")
                    print(
                        "Ошибка получения "
                        "родительского товара"
                    )
                    print("Product ID:", product_id)
                    print("Parent ID:", parent_id)
                    print(
                        "Bitrix error:",
                        parent_data.get(
                            "error_description",
                            parent_data.get("error")
                        )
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
                        "details": parent_data.get(
                            "error_description",
                            parent_data.get("error")
                        )
                    }, 400

                price_product = parent_data.get(
                    "result",
                    {}
                ).get(
                    "product",
                    {}
                )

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
            # 3.1.11. ПОЛУЧАЕМ СВОЙСТВО "ЦЕНА В ЮАНЯХ"
            #
            # PROPERTY ID = 53
            # REST-поле = property53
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
            # 3.1.12. ИЗВЛЕКАЕМ ЗНАЧЕНИЕ PROPERTY53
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
            # 3.1.13. ПОЛУЧАЕМ СВОЙСТВО "ВЕС УПАКОВКИ (КГ)"
            #
            # PROPERTY ID = 57
            # REST-поле = property57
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
            # 3.1.14. ИЗВЛЕКАЕМ ЗНАЧЕНИЕ PROPERTY57
            # =================================================

            if isinstance(property_57, dict):

                product_package_weight = property_57.get(
                    "value"
                )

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

            product_package_weight = to_decimal(
                product_package_weight
            )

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

            if product_price_cny_per_one <= 0:
                print("VALIDATION ERROR:")
                print(
                    "Цена в юанях должна быть "
                    "больше нуля"
                )
                print(
                    "Price CNY:",
                    product_price_cny_per_one
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Цена в юанях должна быть "
                        "больше нуля"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "price_cny": str(
                        product_price_cny_per_one
                    )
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

            if product_package_weight < 0:
                print("VALIDATION ERROR:")
                print(
                    "Вес упаковки не может "
                    "быть отрицательным"
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Вес упаковки не может "
                        "быть отрицательным"
                    ),
                    "product_package_weight": str(
                        product_package_weight
                    )
                }, 400

            # =================================================
            # 3.1.18. РАСЧЁТ ЧЕРЕЗ LOGISTICS.PY
            # =================================================

            print("----------------------------------------")
            print("LOGISTICS CALCULATION")
            print("Product:", product_name)
            print("Quantity:", product_quantity)
            print("Price CNY per one:", product_price_cny_per_one)
            print("CNY/RUB rate:", cnyrub_rate)
            print("Exchange percent:", exchange_percent)
            print("Package weight:", product_package_weight)
            print("Margin:", margin)
            print("Shipment price RF:", shipment_price_rf)
            print("payment_type =", payment_type, payment_type_names.get(payment_type))

            # -------------------------------------------------
            # Основной расчёт логистики
            #
            # logistics_calculate_prepayment() возвращает
            # общую финальную стоимость ВСЕГО количества
            # данного товара.
            # -------------------------------------------------

            # Количество номенклатур (строк товаров в сделке)
            product_positions_count = len(products)

            # Расчет финальной стоимости номенклатуры (строки товара в сделке)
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
            # 3.1.19. ПРОВЕРЯЕМ РЕЗУЛЬТАТ РАСЧЁТА
            # =================================================

            if final_price is None:
                print("VALIDATION ERROR:")
                print(
                    "logistics_calculate_prepayment "
                    "вернула None"
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Функция расчёта логистики "
                        "не вернула результат"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name
                }, 400

            try:

                final_price = to_decimal(
                    final_price
                )

            except ValueError as e:

                print("VALIDATION ERROR:")
                print(
                    "Функция расчёта логистики "
                    "вернула некорректное значение"
                )
                print("Result:", final_price)
                print("Error:", str(e))

                return {
                    "status": "ERROR",
                    "message": (
                        "Функция расчёта логистики "
                        "вернула некорректное значение"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "calculation_result": str(final_price)
                }, 400

            # =================================================
            # 3.1.20. ПОЛУЧАЕМ ОБЩУЮ И ЦЕНУ ЗА ЕДИНИЦУ
            #
            # ВАЖНО:
            #
            # logistics_calculate_prepayment() считает
            # ОБЩУЮ стоимость всего количества товара.
            #
            # Битрикс в поле PRICE ожидает цену ОДНОЙ
            # единицы товара.
            #
            # Поэтому здесь делим общую стоимость
            # на количество.
            # =================================================

            final_price_total = final_price

            final_price_per_one = (
                    final_price_total /
                    product_quantity
            )

            # =================================================
            # 3.1.21. ОКРУГЛЯЕМ ВЕЛИЧИНЫ
            # =================================================

            final_price_total = decimal_to_bitrix_price(
                final_price_total
            )

            final_price_per_one = decimal_to_bitrix_price(
                final_price_per_one
            )

            print("----------------------------------------")
            print("CALCULATION RESULT")
            print("Product:", product_name)
            print("Quantity:", product_quantity)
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
            # 3.1.22. СОХРАНЯЕМ ТОВАР
            #
            # current_deal_price нужен для rollback.
            #
            # final_price_total —
            # общая стоимость всей партии.
            #
            # final_price_per_one —
            # цена одной единицы, которую передадим
            # в Bitrix24.
            # =================================================

            calculated_products.append({
                "row_id": row_id,
                "product_id": product_id,
                "product_name": product_name,

                "product_quantity": int(product_quantity),

                "current_deal_price": (
                    decimal_to_bitrix_price(
                        current_deal_price
                    )
                ),

                "original_price": (
                    decimal_to_bitrix_price(
                        product_price_cny_per_one
                    )
                ),

                "final_price": final_price_total,

                "final_price_per_one": final_price_per_one,

                "price_product_id": price_product_id
            })

        # =================================================
        # 3.1.23. ВСЕ ТОВАРЫ ПРОШЛИ ВАЛИДАЦИЮ
        # =================================================

        print("========================================")
        print("VALIDATION: OK")
        print(
            "All products passed validation:",
            len(calculated_products)
        )
        print("========================================")

        # =========================================================
        # 3.2. ОБНОВЛЕНИЕ ЦЕН
        # =========================================================

        update_results = []

        updated_products = []

        update_error = None

        for product in calculated_products:

            row_id = product["row_id"]

            # =================================================
            # 3.2.1. ПОЛУЧАЕМ ЦЕНУ ДЛЯ ОБНОВЛЕНИЯ
            #
            # final_price — общая стоимость.
            #
            # В PRICE Битрикса передаём именно
            # final_price_per_one.
            # =================================================

            final_price_total = product["final_price"]
            final_price_per_one = product["final_price_per_one"]

            print("----------------------------------------")
            print("Updating product:")
            print("Product:", product["product_name"])
            print("Row ID:", row_id)
            print(
                "Quantity:",
                product["product_quantity"]
            )
            print(
                "Total price:",
                final_price_total
            )
            print(
                "Price per one:",
                final_price_per_one
            )

            try:

                update_response = requests.post(
                    BITRIX_WEBHOOK_URL
                    + "crm.item.productrow.update.json",
                    json={
                        "id": int(row_id),
                        "fields": {
                            "price": str(final_price_per_one)
                        }
                    },
                    timeout=10
                )

                update_data = update_response.json()

                print("Update response:")
                print(update_response.text)

            except requests.RequestException as e:

                print("UPDATE CONNECTION ERROR:")
                print(str(e))

                update_error = {
                    "type": "connection",
                    "message": str(e),
                    "product": product
                }

                break

            except ValueError as e:

                print("UPDATE RESPONSE ERROR:")
                print(str(e))

                update_error = {
                    "type": "response",
                    "message": str(e),
                    "product": product
                }

                break

            # =================================================
            # 3.2.2. ПРОВЕРЯЕМ ОШИБКУ БИТРИКС24
            # =================================================

            if "error" in update_data:
                error_message = update_data.get(
                    "error_description",
                    update_data.get("error")
                )

                print("UPDATE ERROR:")
                print(error_message)

                update_error = {
                    "type": "bitrix",
                    "message": error_message,
                    "product": product
                }

                break

            # =================================================
            # 3.2.3. ПРОВЕРЯЕМ ФАКТИЧЕСКУЮ ЦЕНУ
            # =================================================

            try:

                actual_price = to_decimal(
                    update_data[
                        "result"
                    ][
                        "productRow"
                    ][
                        "price"
                    ]
                )

            except (
                    KeyError,
                    TypeError,
                    ValueError
            ) as e:

                print("========================================")
                print("UPDATE VERIFICATION ERROR")
                print("Не удалось получить фактическую цену")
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
                final_price_per_one
            )

            print(
                "Actual price per one:",
                actual_price
            )

            if (
                    decimal_to_bitrix_price(actual_price)
                    !=
                    decimal_to_bitrix_price(
                        final_price_per_one
                    )
            ):
                print("========================================")
                print("UPDATE VERIFICATION ERROR")
                print("Цена после обновления не совпадает")
                print(
                    "Expected price per one:",
                    final_price_per_one
                )
                print(
                    "Actual price per one:",
                    actual_price
                )
                print("========================================")

                update_error = {
                    "type": "verification",
                    "message": (
                        "Фактическая цена после обновления "
                        "не совпадает с ожидаемой"
                    ),
                    "product": product,
                    "expected_price": str(
                        final_price_per_one
                    ),
                    "actual_price": str(actual_price)
                }

                break

            print("Price verification: OK")
            print("Update: OK")

            updated_products.append(product)

            update_results.append({
                **product,
                "status": "OK"
            })

        # =========================================================
        # 3.3. ЕСЛИ ВСЕ ОБНОВЛЕНИЯ УСПЕШНЫ
        # =========================================================

        if not update_error:

            print("========================================")
            print("CALCULATE DEAL: SUCCESS")
            print("All prices updated successfully")
            print("========================================")

            # Отправляем уведомление
            notification_sent = send_deal_calculated_success_notification(
                BITRIX_WEBHOOK_URL,
                deal_id,
                deal.get("TITLE", "Без названия"),
                assigned_by_id
            )

            if notification_sent:
                print("Notification send result: OK")
            else:
                print("Notification send result: NOT OK")

            # Добавляем комментарий к сделке
            comment_text = ("Сделка пересчитана ботом.\n"
                f"Курс CNY/RUB (F): {cnyrub_rate}\n"
                f"Затраты на перевод (H): {exchange_percent}\n"
                f"Вес упаковки, кг (J): {product_package_weight}\n"
                f"Наценка (N): {margin}\n"
                f"Стоимость доставки по РФ, руб: {shipment_price_rf}\n"
                f"Форма оплаты: {payment_type_names.get(payment_type)}"
            )

            deal_comment_added = deal_add_comment(
                BITRIX_WEBHOOK_URL,
                deal_id,
                comment_text
            )

            if deal_comment_added:
                print("Comment add result: OK")
            else:
                print("Comment add result: NOT OK")

            # Возвращаем результат после уведомления и комментария
            return {
                "status": "OK",
                "deal_id": deal_id,
                "assigned_by_id": assigned_by_id,
                "notification_sent": notification_sent,
                "deal_comment_added": deal_comment_added,

                "logistics": {
                    "cnyrub_rate": str(cnyrub_rate),
                    "exchange_percent": str(
                        exchange_percent
                    ),
                    "product_package_weight": str(
                        product_package_weight
                    ),
                    "margin": str(margin)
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
            #
            # current_deal_price — это исходная цена ОДНОЙ
            # единицы товара в Битрикс.
            #
            # Именно её и восстанавливаем.
            # =================================================

            old_price = product["current_deal_price"]

            print("----------------------------------------")
            print("Rollback product:")
            print("Product:", product["product_name"])
            print("Row ID:", row_id)
            print("Restoring price:", old_price)

            try:

                rollback_response = requests.post(
                    BITRIX_WEBHOOK_URL
                    + "crm.item.productrow.update.json",
                    json={
                        "id": int(row_id),
                        "fields": {
                            "price": str(old_price)
                        }
                    },
                    timeout=10
                )

                rollback_data = rollback_response.json()

                print("Rollback response:")
                print(rollback_response.text)

                if "error" in rollback_data:
                    rollback_error = rollback_data.get(
                        "error_description",
                        rollback_data.get("error")
                    )

                    print("ROLLBACK ERROR:")
                    print(rollback_error)

                    rollback_results.append({
                        "row_id": row_id,
                        "product_id": product["product_id"],
                        "product_name": (
                            product["product_name"]
                        ),
                        "status": "ERROR",
                        "message": rollback_error
                    })

                    continue

                try:

                    rollback_actual_price = to_decimal(
                        rollback_data[
                            "result"
                        ][
                            "productRow"
                        ][
                            "price"
                        ]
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
                    print("Error:", str(e))

                    rollback_results.append({
                        "row_id": row_id,
                        "product_id": product["product_id"],
                        "product_name": (
                            product["product_name"]
                        ),
                        "status": "ERROR",
                        "message": (
                            "Не удалось получить "
                            "фактическую цену после rollback"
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
                        "Rollback price verification: ERROR"
                    )

                    rollback_results.append({
                        "row_id": row_id,
                        "product_id": product["product_id"],
                        "product_name": (
                            product["product_name"]
                        ),
                        "status": "ERROR",
                        "message": (
                            "Фактическая цена после "
                            "rollback не совпадает "
                            "с исходной"
                        ),
                        "expected_price": str(old_price),
                        "actual_price": str(
                            rollback_actual_price
                        )
                    })

                    continue

                print(
                    "Rollback price verification: OK"
                )
                print("Rollback: OK")

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product["product_id"],
                    "product_name": (
                        product["product_name"]
                    ),
                    "status": "OK",
                    "restored_price": str(old_price)
                })

            except requests.RequestException as e:

                print("ROLLBACK CONNECTION ERROR:")
                print(str(e))

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product["product_id"],
                    "product_name": (
                        product["product_name"]
                    ),
                    "status": "ERROR",
                    "message": str(e)
                })

            except ValueError as e:

                print("ROLLBACK RESPONSE ERROR:")
                print(str(e))

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product["product_id"],
                    "product_name": (
                        product["product_name"]
                    ),
                    "status": "ERROR",
                    "message": str(e)
                })

            except Exception as e:

                print("ROLLBACK EXCEPTION:")
                print(str(e))

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product["product_id"],
                    "product_name": (
                        product["product_name"]
                    ),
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

            print("ROLLBACK FINISHED WITH ERRORS")

        else:

            print("ROLLBACK: OK")

        print("========================================")

        return {
            "status": "ERROR",
            "deal_id": deal_id,
            "message": (
                "Ошибка при обновлении товара. "
                "Выполнен откат ранее изменённых цен."
            ),
            "update_error": {
                "product_id": update_error["product"]["product_id"],
                "product_name": (
                    update_error["product"]["product_name"]
                ),
                "row_id": update_error["product"]["row_id"],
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

    except (TypeError, ValueError, InvalidOperation) as e:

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

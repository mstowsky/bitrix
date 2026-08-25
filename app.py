from flask import Flask, request, jsonify
import os
import requests
from datetime import datetime, timedelta


BITRIX_WEBHOOK_URL = os.environ["BITRIX_WEBHOOK_URL"]
BITRIX_CALCULATE_SECRET = os.environ["BITRIX_CALCULATE_SECRET"]

app = Flask(__name__)


# =========================================================
# SEND SUCCESS NOTIFICATION
# =========================================================

def send_success_notification(deal_id, deal_title, assigned_by_id):

    if not assigned_by_id:
        print("NOTIFICATION ERROR:")
        print("Не указан ASSIGNED_BY_ID")
        return False

    try:

        print("========================================")
        print("Sending success notification")
        print("Deal ID:", deal_id)
        print("Recipient USER ID:", assigned_by_id)
        print("========================================")

        notification_response = requests.post(
            BITRIX_WEBHOOK_URL
            + "im.notify.json",
            json={
                "USER_ID": int(assigned_by_id),
                "TYPE": "SYSTEM",
                "MESSAGE": (
                    f'Сделка "{deal_title} (ID {deal_id})" '
                    f"пересчитана успешно."
                )
            },
            timeout=10
        )

        notification_data = notification_response.json()

        print("Notification response:")
        print(notification_response.text)

        if "error" in notification_data:

            print("NOTIFICATION ERROR:")

            print(
                notification_data.get(
                    "error_description",
                    notification_data.get("error")
                )
            )

            return False

        print("NOTIFICATION: OK")
        print(
            "Notification ID:",
            notification_data.get("result")
        )

        return True

    except requests.RequestException as e:

        print("NOTIFICATION CONNECTION ERROR:")
        print(str(e))

        return False

    except ValueError as e:

        print("NOTIFICATION RESPONSE ERROR:")
        print(str(e))

        return False

    except Exception as e:

        print("NOTIFICATION UNEXPECTED ERROR:")
        print(str(e))

        return False


# =========================================================
# TEST
# =========================================================

@app.route("/test", methods=["POST", "GET"])
def test():

    data = request.get_json(silent=True)

    print("Got a request from Bitrix24:")
    print(data)

    return jsonify({
        "status": "OK",
        "message": "Answer is OK + "
                   + (datetime.now() + timedelta(hours=4)).strftime(
                       "%d.%m.%Y %H:%M:%S"
                   ),
        "received": data
    })


# =========================================================
# PRODUCTS TEST
#
# Получаем:
# 1. Товарные позиции сделки
# 2. Карточку каждого товара каталога
# 3. iblockId товара
# 4. Все свойства соответствующего каталога
# 5. Описание каждого propertyN
# 6. Значение каждого propertyN у товара
#
# Цель:
# определить системный код пользовательского поля
# "Закупочная цена"
# =========================================================

@app.route("/products-test", methods=["GET"])
def products_test():

    deal_id = request.args.get("deal_id")

    if not deal_id:

        return jsonify({
            "status": "ERROR",
            "message": "Не указан deal_id"
        }), 400

    try:

        print("========================================")
        print("PRODUCTS TEST")
        print("Deal ID:", deal_id)
        print("========================================")

        # =====================================================
        # 1. Получаем товарные позиции сделки
        # =====================================================

        products_response = requests.get(
            BITRIX_WEBHOOK_URL
            + "crm.deal.productrows.get.json",
            params={
                "id": deal_id
            },
            timeout=10
        )

        products_data = products_response.json()

        print("Product rows response:")
        print(products_response.text)

        if "error" in products_data:

            print("PRODUCT ROWS ERROR:")

            print(
                products_data.get(
                    "error_description",
                    products_data.get("error")
                )
            )

            return jsonify({
                "status": "ERROR",
                "message": "Ошибка получения товарных позиций",
                "details": products_data.get(
                    "error_description",
                    products_data.get("error")
                )
            }), 400

        products = products_data.get(
            "result",
            []
        )

        if not products:

            return jsonify({
                "status": "OK",
                "deal_id": deal_id,
                "products_count": 0,
                "catalog_properties": [],
                "products": []
            }), 200

        print("Products found:", len(products))

        # =====================================================
        # 2. Кэш свойств каталогов
        #
        # Если несколько товаров принадлежат одному
        # iblock, свойства получаем только один раз.
        # =====================================================

        properties_cache = {}

        # =====================================================
        # 3. Кэш описаний отдельных свойств
        #
        # Например:
        #
        # 49 -> результат catalog.productProperty.get
        # 51 -> результат catalog.productProperty.get
        # =====================================================

        property_details_cache = {}

        result_products = []

        # =====================================================
        # 4. Обрабатываем товары сделки
        # =====================================================

        for product_row in products:

            row_id = product_row.get("ID")
            product_id = product_row.get("PRODUCT_ID")
            product_name = product_row.get("PRODUCT_NAME")

            print("----------------------------------------")
            print("Product row:")
            print("Row ID:", row_id)
            print("Product ID:", product_id)
            print("Product name:", product_name)

            catalog_product = None
            catalog_error = None

            # =================================================
            # Проверяем PRODUCT_ID
            # =================================================

            if not product_id:

                print("ERROR: PRODUCT_ID отсутствует")

                result_products.append({
                    "product_row": product_row,
                    "catalog_product": None,
                    "catalog_error": {
                        "message": (
                            "У товарной позиции "
                            "отсутствует PRODUCT_ID"
                        )
                    },
                    "iblock_id": None,
                    "product_properties": []
                })

                continue

            # =================================================
            # 5. Получаем карточку товара каталога
            # =================================================

            print(
                "Getting catalog product:",
                product_id
            )

            catalog_response = requests.get(
                BITRIX_WEBHOOK_URL
                + "catalog.product.get.json",
                params={
                    "id": product_id
                },
                timeout=10
            )

            catalog_data = catalog_response.json()

            print("Catalog product response:")
            print(catalog_response.text)

            if "error" in catalog_data:

                catalog_error = {
                    "error": catalog_data.get(
                        "error"
                    ),
                    "error_description": catalog_data.get(
                        "error_description"
                    )
                }

                print("CATALOG PRODUCT ERROR:")
                print(catalog_error)

                result_products.append({
                    "product_row": product_row,
                    "catalog_product": None,
                    "catalog_error": catalog_error,
                    "iblock_id": None,
                    "product_properties": []
                })

                continue

            catalog_product = catalog_data.get(
                "result"
            )

            # =================================================
            # 6. Проверяем структуру ответа
            # =================================================

            if not isinstance(
                catalog_product,
                dict
            ):

                result_products.append({
                    "product_row": product_row,
                    "catalog_product": catalog_product,
                    "catalog_error": {
                        "message": (
                            "Некорректная структура "
                            "catalog.product.get"
                        )
                    },
                    "iblock_id": None,
                    "product_properties": []
                })

                continue

            product_data = catalog_product.get(
                "product"
            )

            if not isinstance(
                product_data,
                dict
            ):

                result_products.append({
                    "product_row": product_row,
                    "catalog_product": catalog_product,
                    "catalog_error": {
                        "message": (
                            "В ответе отсутствует "
                            "объект product"
                        )
                    },
                    "iblock_id": None,
                    "product_properties": []
                })

                continue

            # =================================================
            # 7. Получаем iblockId
            # =================================================

            iblock_id = product_data.get(
                "iblockId"
            )

            print(
                "Iblock ID:",
                iblock_id
            )

            if not iblock_id:

                result_products.append({
                    "product_row": product_row,
                    "catalog_product": catalog_product,
                    "catalog_error": {
                        "message": (
                            "У товара отсутствует iblockId"
                        )
                    },
                    "iblock_id": None,
                    "product_properties": []
                })

                continue

            iblock_key = str(
                iblock_id
            )

            # =================================================
            # 8. Получаем свойства каталога
            #
            # ВАЖНО:
            # правильный параметр:
            #
            # filter[iblockId]
            #
            # а результат находится в:
            #
            # result.productProperties
            # =================================================

            if iblock_key not in properties_cache:

                print("----------------------------------------")
                print(
                    "Getting product properties "
                    "for iblock:",
                    iblock_id
                )

                properties_response = requests.post(
                    BITRIX_WEBHOOK_URL
                    + "catalog.productProperty.list.json",
                    json={
                        "select": [
                            "id",
                            "name",
                            "iblockId",
                            "code",
                            "propertyType",
                            "sort",
                            "active",
                            "multiple",
                            "required"
                        ],
                        "filter": {
                            "iblockId": int(iblock_id)
                        },
                        "order": {
                            "id": "ASC"
                        }
                    },
                    timeout=10
                )

                properties_data = (
                    properties_response.json()
                )

                print("Product properties response:")
                print(properties_response.text)

                if "error" in properties_data:

                    print(
                        "PRODUCT PROPERTIES ERROR:"
                    )

                    print(
                        properties_data.get(
                            "error_description",
                            properties_data.get("error")
                        )
                    )

                    properties_cache[iblock_key] = {
                        "error": {
                            "error": properties_data.get(
                                "error"
                            ),
                            "error_description": (
                                properties_data.get(
                                    "error_description",
                                    properties_data.get(
                                        "error"
                                    )
                                )
                            )
                        },
                        "properties": []
                    }

                else:

                    properties_result = (
                        properties_data.get(
                            "result",
                            {}
                        )
                    )

                    # =================================================
                    # Правильная структура Bitrix24:
                    #
                    # result:
                    #     productProperties: [...]
                    # =================================================

                    if isinstance(
                        properties_result,
                        dict
                    ):

                        properties = (
                            properties_result.get(
                                "productProperties",
                                []
                            )
                        )

                    elif isinstance(
                        properties_result,
                        list
                    ):

                        properties = properties_result

                    else:

                        properties = []

                    properties_cache[iblock_key] = {
                        "error": None,
                        "properties": properties
                    }

            # =================================================
            # 9. Получаем свойства из cache
            # =================================================

            cached_properties = (
                properties_cache.get(
                    iblock_key,
                    {
                        "error": None,
                        "properties": []
                    }
                )
            )

            catalog_properties = (
                cached_properties.get(
                    "properties",
                    []
                )
            )

            catalog_properties_error = (
                cached_properties.get(
                    "error"
                )
            )

            print(
                "Catalog properties found:",
                len(catalog_properties)
            )

            # =================================================
            # 10. Извлекаем propertyN из товара
            # =================================================

            product_property_values = {}

            for key, value in product_data.items():

                if key.startswith(
                    "property"
                ):

                    product_property_values[key] = value

            print(
                "Product property fields:"
            )

            print(
                product_property_values
            )

            # =================================================
            # 11. Для каждого propertyN получаем
            #     подробную информацию через
            #     catalog.productProperty.get
            # =================================================

            property_details = []

            for key, value in product_property_values.items():

                property_id = key.replace(
                    "property",
                    "",
                    1
                )

                # -------------------------------------------------
                # Проверяем, что после "property" действительно ID
                # -------------------------------------------------

                if not property_id.isdigit():

                    continue

                property_id_int = int(
                    property_id
                )

                print("----------------------------------------")
                print(
                    "Getting property:",
                    key
                )
                print(
                    "Property ID:",
                    property_id_int
                )

                # =================================================
                # Используем cache
                # =================================================

                if property_id not in property_details_cache:

                    property_response = requests.post(
                        BITRIX_WEBHOOK_URL
                        + "catalog.productProperty.get.json",
                        json={
                            "id": property_id_int
                        },
                        timeout=10
                    )

                    property_data = (
                        property_response.json()
                    )

                    print(
                        "Property get response:"
                    )

                    print(
                        property_response.text
                    )

                    if "error" in property_data:

                        property_details_cache[
                            property_id
                        ] = {
                            "error": {
                                "error": (
                                    property_data.get(
                                        "error"
                                    )
                                ),
                                "error_description": (
                                    property_data.get(
                                        "error_description",
                                        property_data.get(
                                            "error"
                                        )
                                    )
                                )
                            },
                            "property": None
                        }

                    else:

                        property_result = (
                            property_data.get(
                                "result",
                                {}
                            )
                        )

                        if isinstance(
                            property_result,
                            dict
                        ):

                            property_object = (
                                property_result.get(
                                    "productProperty"
                                )
                            )

                        else:

                            property_object = None

                        property_details_cache[
                            property_id
                        ] = {
                            "error": None,
                            "property": property_object
                        }

                # =================================================
                # Получаем описание свойства
                # =================================================

                property_cache_data = (
                    property_details_cache.get(
                        property_id
                    )
                )

                if property_cache_data:

                    property_object = (
                        property_cache_data.get(
                            "property"
                        )
                    )

                    property_error = (
                        property_cache_data.get(
                            "error"
                        )
                    )

                else:

                    property_object = None
                    property_error = None

                # =================================================
                # Добавляем информацию о свойстве
                # =================================================

                property_details.append({
                    "property_key": key,
                    "property_id": property_id_int,
                    "value": value,
                    "property": property_object,
                    "property_error": property_error
                })

            # =================================================
            # 12. Добавляем товар
            # =================================================

            result_products.append({
                "product_row": product_row,
                "catalog_product": catalog_product,
                "catalog_error": catalog_error,
                "iblock_id": iblock_id,
                "catalog_properties_error": (
                    catalog_properties_error
                ),
                "catalog_properties": catalog_properties,
                "product_properties": property_details
            })

        # =====================================================
        # 13. Формируем общий список свойств
        # =====================================================

        all_catalog_properties = []

        for iblock_key, cache_data in (
            properties_cache.items()
        ):

            for prop in cache_data.get(
                "properties",
                []
            ):

                if not isinstance(
                    prop,
                    dict
                ):

                    continue

                all_catalog_properties.append({
                    "iblock_id": iblock_key,
                    "id": prop.get(
                        "id"
                    ),
                    "name": prop.get(
                        "name"
                    ),
                    "code": prop.get(
                        "code"
                    ),
                    "property_type": prop.get(
                        "propertyType"
                    ),
                    "sort": prop.get(
                        "sort"
                    ),
                    "active": prop.get(
                        "active"
                    ),
                    "multiple": prop.get(
                        "multiple"
                    ),
                    "required": prop.get(
                        "required"
                    )
                })

        # =====================================================
        # 14. Финальный результат
        # =====================================================

        print("========================================")
        print("PRODUCTS TEST FINISHED")
        print(
            "Products:",
            len(result_products)
        )
        print(
            "Catalog properties:",
            len(all_catalog_properties)
        )
        print("========================================")

        return jsonify({
            "status": "OK",
            "deal_id": deal_id,
            "products_count": len(result_products),
            "catalog_properties": (
                all_catalog_properties
            ),
            "products": result_products
        }), 200

    # =========================================================
    # Ошибка соединения
    # =========================================================

    except requests.RequestException as e:

        print("PRODUCTS TEST CONNECTION ERROR:")
        print(str(e))

        return jsonify({
            "status": "ERROR",
            "message": "Ошибка соединения с Битрикс24",
            "details": str(e)
        }), 502

    # =========================================================
    # Ошибка JSON
    # =========================================================

    except ValueError as e:

        print("PRODUCTS TEST RESPONSE ERROR:")
        print(str(e))

        return jsonify({
            "status": "ERROR",
            "message": "Битрикс24 вернул некорректный JSON",
            "details": str(e)
        }), 500

    # =========================================================
    # Непредвиденная ошибка
    # =========================================================

    except Exception as e:

        print("PRODUCTS TEST UNEXPECTED ERROR:")
        print(str(e))

        return jsonify({
            "status": "ERROR",
            "message": "Внутренняя ошибка сервера",
            "details": str(e)
        }), 500

# =========================================================
# CALCULATE DEAL
# =========================================================

@app.route("/calculate-deal", methods=["POST"])
def calculate_deal():

    # =========================================================
    # 1. Получаем JSON
    # =========================================================

    data = request.get_json(silent=True)

    if not data:

        print("ERROR: Не получен JSON")

        return {
            "status": "ERROR",
            "message": "Не получен JSON"
        }, 400

    # =========================================================
    # 2. Проверяем секретный ключ
    # =========================================================

    secret = data.get("secret")

    if secret != BITRIX_CALCULATE_SECRET:

        print("Unauthorized request to /calculate-deal")

        return {
            "status": "ERROR",
            "message": "Неверный секретный ключ"
        }, 401

    # =========================================================
    # 3. Получаем ID сделки
    # =========================================================

    deal_id = data.get("deal_id")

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

        # =====================================================
        # ФАЗА 1. ПОЛУЧЕНИЕ И ВАЛИДАЦИЯ ДАННЫХ
        # =====================================================

        # =====================================================
        # 4. Получаем товары сделки
        # =====================================================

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

        # =====================================================
        # 5. Получаем сделку
        # =====================================================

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

        # =====================================================
        # 6. Получаем ответственного за сделку
        # =====================================================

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

        # =====================================================
        # 7. Логистические параметры
        #
        # Пока НЕ валидируем их.
        # =====================================================

        weight = float(
            deal.get("UF_CRM_1787204740") or 0
        )

        dist = float(
            deal.get("UF_CRM_1787204775") or 0
        )

        weightk = float(
            deal.get("UF_CRM_1787204810") or 0
        )

        distk = float(
            deal.get("UF_CRM_1787204829") or 0
        )

        margin = float(
            deal.get("UF_CRM_1787204885") or 0
        )

        print("Logistics parameters:")
        print("weight =", weight)
        print("dist =", dist)
        print("weightk =", weightk)
        print("distk =", distk)
        print("margin =", margin)

        # =====================================================
        # 8. Здесь храним подготовленные товары
        # =====================================================

        calculated_products = []

        # =====================================================
        # 9. Проверяем ВСЕ товары
        # =====================================================

        for product in products:

            row_id = product.get("ID")
            product_id = product.get("PRODUCT_ID")
            product_name = product.get("PRODUCT_NAME")

            current_deal_price = float(
                product.get("PRICE") or 0
            )

            print("----------------------------------------")
            print("Checking product:")
            print("Row ID:", row_id)
            print("Product ID:", product_id)
            print("Product name:", product_name)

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
            # Получаем цены товара из каталога
            # =================================================

            catalog_response = requests.get(
                BITRIX_WEBHOOK_URL
                + "catalog.price.list.json",
                params={
                    "filter[productId][]": product_id
                },
                timeout=10
            )

            catalog_data = catalog_response.json()

            if "error" in catalog_data:

                print("VALIDATION ERROR:")
                print("Ошибка получения цен товара")
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print(
                    "Bitrix error:",
                    catalog_data.get(
                        "error_description",
                        catalog_data.get("error")
                    )
                )

                return {
                    "status": "ERROR",
                    "message": (
                        "Ошибка получения цены "
                        "товара из каталога"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "details": catalog_data.get(
                        "error_description",
                        catalog_data.get("error")
                    )
                }, 400

            prices = catalog_data.get(
                "result",
                {}
            ).get(
                "prices",
                []
            )

            # =================================================
            # Проверка наличия цен
            # =================================================

            if not prices:

                print("========================================")
                print("VALIDATION ERROR")
                print("У товара отсутствует цена в каталоге")
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print("Row ID:", row_id)
                print("Catalog prices: []")
                print("========================================")

                return {
                    "status": "ERROR",
                    "message": (
                        "У товара отсутствует "
                        "цена в каталоге"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name
                }, 400

            # =================================================
            # Проверяем catalogGroupId = 1
            # =================================================

            catalog_price_data = None

            for price_data in prices:

                if str(
                    price_data.get("catalogGroupId")
                ) == "1":

                    catalog_price_data = price_data
                    break

            if not catalog_price_data:

                print("========================================")
                print("VALIDATION ERROR")
                print("Не найдена цена catalogGroupId=1")
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print("Row ID:", row_id)
                print("Catalog prices:", prices)
                print("========================================")

                return {
                    "status": "ERROR",
                    "message": (
                        "Не найдена цена "
                        "catalogGroupId=1"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name
                }, 400

            # =================================================
            # Получаем цену каталога
            # =================================================

            catalog_price = catalog_price_data.get("price")

            if catalog_price is None:

                print("========================================")
                print(
                    "VALIDATION ERROR: "
                    "Пустая цена каталога"
                )
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print("Row ID:", row_id)
                print("Price data:", catalog_price_data)
                print("========================================")

                return {
                    "status": "ERROR",
                    "message": (
                        "Цена catalogGroupId=1 "
                        "имеет пустое значение"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name
                }, 400

            try:

                original_price = float(catalog_price)

            except (TypeError, ValueError):

                print("========================================")
                print(
                    "VALIDATION ERROR: "
                    "Некорректная цена каталога"
                )
                print("Product ID:", product_id)
                print("Product name:", product_name)
                print("Row ID:", row_id)
                print("Catalog price:", catalog_price)
                print("========================================")

                return {
                    "status": "ERROR",
                    "message": (
                        "Цена catalogGroupId=1 "
                        "имеет некорректное значение"
                    ),
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "catalog_price": catalog_price
                }, 400

            # =================================================
            # Расчёт
            # =================================================

            final_price = (
                original_price
                + weight * weightk
                + dist * distk
            ) * (1 + margin / 100)

            final_price = round(
                final_price,
                2
            )

            print("Catalog price:", original_price)
            print("Calculated price:", final_price)

            # =================================================
            # Сохраняем товар
            #
            # current_deal_price нужен для rollback.
            # =================================================

            calculated_products.append({
                "row_id": row_id,
                "product_id": product_id,
                "product_name": product_name,
                "current_deal_price": round(
                    current_deal_price,
                    2
                ),
                "original_price": round(
                    original_price,
                    2
                ),
                "final_price": final_price
            })

        # =====================================================
        # ВСЕ ТОВАРЫ ПРОШЛИ ВАЛИДАЦИЮ
        # =====================================================

        print("========================================")
        print("VALIDATION: OK")
        print(
            "All products passed validation:",
            len(calculated_products)
        )
        print("========================================")

        # =====================================================
        # ФАЗА 2. ОБНОВЛЕНИЕ ЦЕН
        # =====================================================

        update_results = []

        updated_products = []

        update_error = None

        for product in calculated_products:

            row_id = product["row_id"]
            final_price = product["final_price"]

            print("----------------------------------------")
            print("Updating product:")
            print("Product:", product["product_name"])
            print("Row ID:", row_id)
            print("New price:", final_price)

            try:

                update_response = requests.post(
                    BITRIX_WEBHOOK_URL
                    + "crm.item.productrow.update.json",
                    json={
                        "id": int(row_id),
                        "fields": {
                            "price": final_price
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
            # Проверяем ошибку Битрикс24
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
            # Проверяем фактическую цену
            # =================================================

            try:

                actual_price = float(
                    update_data[
                        "result"
                    ][
                        "productRow"
                    ][
                        "price"
                    ]
                )

            except (KeyError, TypeError, ValueError) as e:

                print("========================================")
                print("UPDATE VERIFICATION ERROR")
                print("Не удалось получить фактическую цену")
                print("Product:", product["product_name"])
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

            print("Expected price:", final_price)
            print("Actual price:", actual_price)

            if round(actual_price, 2) != round(final_price, 2):

                print("========================================")
                print("UPDATE VERIFICATION ERROR")
                print("Цена после обновления не совпадает")
                print("Expected:", final_price)
                print("Actual:", actual_price)
                print("========================================")

                update_error = {
                    "type": "verification",
                    "message": (
                        "Фактическая цена после обновления "
                        "не совпадает с ожидаемой"
                    ),
                    "product": product,
                    "expected_price": final_price,
                    "actual_price": actual_price
                }

                break

            print("Price verification: OK")
            print("Update: OK")

            updated_products.append(product)

            update_results.append({
                **product,
                "status": "OK"
            })

        # =====================================================
        # ЕСЛИ ВСЕ ОБНОВЛЕНИЯ УСПЕШНЫ
        # =====================================================

        if not update_error:

            print("========================================")
            print("CALCULATE DEAL: SUCCESS")
            print("All prices updated successfully")
            print("========================================")

            notification_sent = send_success_notification(
                deal_id,
                deal.get("TITLE", "Без названия"),
                assigned_by_id
            )

            if notification_sent:

                print("Success notification: SENT")

            else:

                print(
                    "Success notification: "
                    "NOT SENT"
                )

            return {
                "status": "OK",
                "deal_id": deal_id,
                "assigned_by_id": assigned_by_id,
                "notification_sent": notification_sent,
                "logistics": {
                    "weight": weight,
                    "dist": dist,
                    "weightk": weightk,
                    "distk": distk,
                    "margin": margin
                },
                "products": update_results
            }, 200

        # =====================================================
        # ОШИБКА ОБНОВЛЕНИЯ — ROLLBACK
        # =====================================================

        print("========================================")
        print("UPDATE ERROR")
        print("Starting ROLLBACK")
        print("========================================")

        rollback_results = []

        for product in reversed(updated_products):

            row_id = product["row_id"]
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
                            "price": old_price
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
                        "product_name": product["product_name"],
                        "status": "ERROR",
                        "message": rollback_error
                    })

                    continue

                try:

                    rollback_actual_price = float(
                        rollback_data[
                            "result"
                        ][
                            "productRow"
                        ][
                            "price"
                        ]
                    )

                except (KeyError, TypeError, ValueError) as e:

                    print("ROLLBACK VERIFICATION ERROR:")
                    print(
                        "Не удалось получить "
                        "фактическую цену после rollback"
                    )
                    print("Error:", str(e))

                    rollback_results.append({
                        "row_id": row_id,
                        "product_id": product["product_id"],
                        "product_name": product["product_name"],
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
                    round(rollback_actual_price, 2)
                    !=
                    round(old_price, 2)
                ):

                    print(
                        "Rollback price verification: ERROR"
                    )

                    rollback_results.append({
                        "row_id": row_id,
                        "product_id": product["product_id"],
                        "product_name": product["product_name"],
                        "status": "ERROR",
                        "message": (
                            "Фактическая цена после "
                            "rollback не совпадает "
                            "с исходной"
                        ),
                        "expected_price": old_price,
                        "actual_price": rollback_actual_price
                    })

                    continue

                print("Rollback price verification: OK")
                print("Rollback: OK")

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product["product_id"],
                    "product_name": product["product_name"],
                    "status": "OK",
                    "restored_price": old_price
                })

            except requests.RequestException as e:

                print("ROLLBACK CONNECTION ERROR:")
                print(str(e))

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product["product_id"],
                    "product_name": product["product_name"],
                    "status": "ERROR",
                    "message": str(e)
                })

            except ValueError as e:

                print("ROLLBACK RESPONSE ERROR:")
                print(str(e))

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product["product_id"],
                    "product_name": product["product_name"],
                    "status": "ERROR",
                    "message": str(e)
                })

            except Exception as e:

                print("ROLLBACK EXCEPTION:")
                print(str(e))

                rollback_results.append({
                    "row_id": row_id,
                    "product_id": product["product_id"],
                    "product_name": product["product_name"],
                    "status": "ERROR",
                    "message": str(e)
                })

        # =====================================================
        # Финальный результат после rollback
        # =====================================================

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
                "product_name": update_error["product"]["product_name"],
                "row_id": update_error["product"]["row_id"],
                "message": update_error["message"]
            },
            "rollback": rollback_results
        }, 500

    # =========================================================
    # Ошибка соединения с Битрикс24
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
    # Ошибка обработки данных
    # =========================================================

    except (TypeError, ValueError) as e:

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
    # Непредвиденная ошибка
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
# PRODUCT PROPERTY TEST
# =========================================================

@app.route("/product-property-test", methods=["GET"])
def product_property_test():

    product_id = request.args.get("product_id")
    value = request.args.get("value")

    if not product_id:
        return jsonify({
            "status": "ERROR",
            "message": "Не указан product_id"
        }), 400

    if value is None:
        return jsonify({
            "status": "ERROR",
            "message": "Не указано value"
        }), 400

    try:
        product_id = int(product_id)
        value = float(value)

    except (TypeError, ValueError):

        return jsonify({
            "status": "ERROR",
            "message": (
                "product_id должен быть целым числом, "
                "value должен быть числом"
            )
        }), 400

    try:

        print("========================================")
        print("PRODUCT PROPERTY TEST")
        print("Product ID:", product_id)
        print("Property ID: 51")
        print("Property key: property51")
        print("Value:", value)
        print("========================================")

        # =====================================================
        # 1. Получаем товар ДО изменения
        # =====================================================

        before_response = requests.post(
            BITRIX_WEBHOOK_URL
            + "catalog.product.get.json",
            json={
                "id": product_id
            },
            timeout=10
        )

        before_data = before_response.json()

        print("BEFORE:")
        print(before_response.text)

        if "error" in before_data:

            return jsonify({
                "status": "ERROR",
                "message": "Ошибка получения товара",
                "details": before_data.get(
                    "error_description",
                    before_data.get("error")
                )
            }), 400

        before_product = (
            before_data
            .get("result", {})
            .get("product", {})
        )

        before_value = before_product.get(
            "property51"
        )

        # =====================================================
        # 2. Записываем property51
        # =====================================================

        update_response = requests.post(
            BITRIX_WEBHOOK_URL
            + "catalog.product.update.json",
            json={
                "id": product_id,
                "fields": {
                    "property51": {
                        "value": value
                    }
                }
            },
            timeout=10
        )

        update_data = update_response.json()

        print("UPDATE:")
        print(update_response.text)

        if "error" in update_data:

            return jsonify({
                "status": "ERROR",
                "message": "Ошибка записи property51",
                "before_value": before_value,
                "details": update_data.get(
                    "error_description",
                    update_data.get("error")
                )
            }), 400

        # =====================================================
        # 3. Получаем товар повторно
        # =====================================================

        after_response = requests.post(
            BITRIX_WEBHOOK_URL
            + "catalog.product.get.json",
            json={
                "id": product_id
            },
            timeout=10
        )

        after_data = after_response.json()

        print("AFTER:")
        print(after_response.text)

        if "error" in after_data:

            return jsonify({
                "status": "ERROR",
                "message": (
                    "Значение записано, "
                    "но не удалось проверить результат"
                ),
                "before_value": before_value,
                "details": after_data.get(
                    "error_description",
                    after_data.get("error")
                )
            }), 400

        after_product = (
            after_data
            .get("result", {})
            .get("product", {})
        )

        after_value = after_product.get(
            "property51"
        )

        # =====================================================
        # 4. Определяем реальное значение
        #
        # Пока НИЧЕГО не преобразуем через float(),
        # чтобы увидеть реальную структуру Bitrix24.
        # =====================================================

        if isinstance(after_value, dict):

            # Возможные варианты структуры:
            #
            # {"value": 360}
            # {"VALUE": 360}
            # {"value": {"value": 360}}
            #
            # Поэтому пытаемся найти значение рекурсивно.

            def extract_value(obj):

                if isinstance(obj, dict):

                    if "value" in obj:
                        return extract_value(
                            obj["value"]
                        )

                    if "VALUE" in obj:
                        return extract_value(
                            obj["VALUE"]
                        )

                    return None

                if isinstance(obj, list):

                    if len(obj) == 1:
                        return extract_value(
                            obj[0]
                        )

                    return None

                return obj

            extracted_after_value = extract_value(
                after_value
            )

        else:

            extracted_after_value = after_value

        # =====================================================
        # 5. Аналогично разбираем старое значение
        # =====================================================

        if isinstance(before_value, dict):

            extracted_before_value = extract_value(
                before_value
            )

        else:

            extracted_before_value = before_value

        # =====================================================
        # 6. Проверяем результат
        # =====================================================

        write_success = False

        try:

            if extracted_after_value is not None:

                write_success = (
                    float(extracted_after_value)
                    ==
                    float(value)
                )

        except (TypeError, ValueError):

            write_success = False

        # =====================================================
        # 7. Вывод
        # =====================================================

        print("========================================")
        print("PROPERTY TEST RESULT")
        print("Before raw:", before_value)
        print(
            "Before extracted:",
            extracted_before_value
        )
        print("Written:", value)
        print("After raw:", after_value)
        print(
            "After extracted:",
            extracted_after_value
        )
        print("Success:", write_success)
        print("========================================")

        return jsonify({
            "status": "OK",
            "product_id": product_id,
            "property": {
                "id": 51,
                "key": "property51",
                "code": "ZAKUPOCHNAYA_TSENA_CNY_XWAJ7K",
                "name": "Тестовое поле",
                "type": "N"
            },
            "before": {
                "raw": before_value,
                "extracted": extracted_before_value
            },
            "written_value": value,
            "after": {
                "raw": after_value,
                "extracted": extracted_after_value
            },
            "write_success": write_success
        }), 200

    except requests.RequestException as e:

        print("CONNECTION ERROR:")
        print(str(e))

        return jsonify({
            "status": "ERROR",
            "message": "Ошибка соединения с Битрикс24",
            "details": str(e)
        }), 502

    except ValueError as e:

        print("RESPONSE ERROR:")
        print(str(e))

        return jsonify({
            "status": "ERROR",
            "message": "Некорректный ответ Битрикс24",
            "details": str(e)
        }), 500

    except Exception as e:

        print("UNEXPECTED ERROR:")
        print(str(e))

        return jsonify({
            "status": "ERROR",
            "message": "Внутренняя ошибка сервера",
            "details": str(e)
        }), 500

@app.route("/product-fields-test", methods=["GET"])
def product_fields_test():
    try:
        product_id = request.args.get("product_id")

        if not product_id:
            return jsonify({
                "status": "ERROR",
                "message": "Не указан параметр product_id"
            }), 400

        product_id = int(product_id)

        # ---------------------------------------------------------
        # 1. Получаем сам товар
        # ---------------------------------------------------------
        product_response = requests.get(
            f"{BITRIX_WEBHOOK_URL}crm.product.get",
            params={
                "id": product_id
            },
            timeout=30
        )

        product_data = product_response.json()

        # ---------------------------------------------------------
        # 2. Получаем поля метода crm.product
        # ---------------------------------------------------------
        fields_response = requests.get(
            f"{BITRIX_WEBHOOK_URL}crm.product.fields",
            timeout=30
        )

        fields_data = fields_response.json()

        # ---------------------------------------------------------
        # 3. Получаем информацию о родительском товаре/вариации
        # ---------------------------------------------------------
        parent_id = None

        product = product_data.get("result")

        if isinstance(product, dict):
            parent = product.get("parentId")

            if isinstance(parent, dict):
                parent_id = parent.get("value")
            elif parent:
                parent_id = parent

        parent_data = None

        if parent_id:
            parent_response = requests.get(
                f"{BITRIX_WEBHOOK_URL}crm.product.get",
                params={
                    "id": parent_id
                },
                timeout=30
            )

            parent_data = parent_response.json()

        # ---------------------------------------------------------
        # 4. Возвращаем всё диагностически
        # ---------------------------------------------------------
        return jsonify({
            "status": "OK",
            "product_id": product_id,

            "product": product_data,

            "product_fields": fields_data,

            "parent_id": parent_id,

            "parent_product": parent_data
        })

    except ValueError:
        return jsonify({
            "status": "ERROR",
            "message": "product_id должен быть числом"
        }), 400

    except Exception as e:
        return jsonify({
            "status": "ERROR",
            "message": "Внутренняя ошибка сервера",
            "details": str(e)
        }), 500

@app.route("/product-property53-test", methods=["GET"])
def product_property53_test():
    try:
        # ---------------------------------------------------------
        # Получаем параметры
        # ---------------------------------------------------------
        product_id = request.args.get("product_id")
        value = request.args.get("value")

        if not product_id:
            return jsonify({
                "status": "ERROR",
                "message": "Не указан product_id"
            }), 400

        if value is None:
            return jsonify({
                "status": "ERROR",
                "message": "Не указан value"
            }), 400

        try:
            product_id = int(product_id)
        except ValueError:
            return jsonify({
                "status": "ERROR",
                "message": "product_id должен быть числом"
            }), 400

        try:
            value = float(value)
        except ValueError:
            return jsonify({
                "status": "ERROR",
                "message": "value должен быть числом"
            }), 400

        # ---------------------------------------------------------
        # Вспомогательная функция для вызова Bitrix REST
        # ---------------------------------------------------------
        def bitrix_call(method, params):
            response = requests.post(
                BITRIX_WEBHOOK_URL + method,
                json=params,
                timeout=30
            )

            response.raise_for_status()
            return response.json()

        # ---------------------------------------------------------
        # 1. Читаем товар ДО изменения
        # ---------------------------------------------------------
        before_response = bitrix_call(
            "catalog.product.get",
            {
                "id": product_id
            }
        )

        if "error" in before_response:
            return jsonify({
                "status": "ERROR",
                "message": "Не удалось получить товар",
                "details": before_response
            }), 500

        before_product = (
            before_response
            .get("result", {})
            .get("product")
        )

        if not before_product:
            return jsonify({
                "status": "ERROR",
                "message": "Товар не найден",
                "details": before_response
            }), 404

        before_value = before_product.get("property53")

        # ---------------------------------------------------------
        # 2. Обновляем PROPERTY_53
        #
        # ВАЖНО:
        # catalog.product.update должен получить именно
        # PROPERTY_53 внутри объекта fields.
        # ---------------------------------------------------------
        update_response = bitrix_call(
            "catalog.product.update",
            {
                "id": product_id,
                "fields": {
                    "PROPERTY_53": value
                }
            }
        )

        # ---------------------------------------------------------
        # 3. Читаем товар повторно
        # ---------------------------------------------------------
        after_response = bitrix_call(
            "catalog.product.get",
            {
                "id": product_id
            }
        )

        if "error" in after_response:
            return jsonify({
                "status": "WARNING",
                "message": "Товар обновлен, но не удалось проверить результат",
                "product_id": product_id,
                "update_response": update_response,
                "before": before_value
            })

        after_product = (
            after_response
            .get("result", {})
            .get("product")
        )

        if not after_product:
            return jsonify({
                "status": "WARNING",
                "message": "Не удалось получить товар после обновления",
                "product_id": product_id,
                "update_response": update_response
            })

        after_value = after_product.get("property53")

        # ---------------------------------------------------------
        # 4. Определяем успешность записи
        # ---------------------------------------------------------
        def extract_value(raw):
            if isinstance(raw, dict):
                return raw.get("value")
            return raw

        before_extracted = extract_value(before_value)
        after_extracted = extract_value(after_value)

        write_success = (
            str(after_extracted) == str(value)
        )

        # ---------------------------------------------------------
        # 5. Возвращаем подробный результат
        # ---------------------------------------------------------
        return jsonify({
            "status": "OK" if write_success else "WARNING",

            "product_id": product_id,

            "property": {
                "name": "Цена в юанях",
                "key": "PROPERTY_53",
                "api_key": "property53",
                "type": "N"
            },

            "requested_value": value,

            "before": {
                "raw": before_value,
                "extracted": before_extracted
            },

            "update_response": update_response,

            "after": {
                "raw": after_value,
                "extracted": after_extracted
            },

            "write_success": write_success,

            "debug": {
                "before_product": before_product,
                "after_product": after_product
            }
        })

    except Exception as e:
        return jsonify({
            "status": "ERROR",
            "message": "Внутренняя ошибка сервера",
            "details": str(e)
        }), 500

@app.route("/product-purchase-price-test", methods=["GET"])
def product_purchase_price_test():
    try:
        product_id = request.args.get("product_id")

        if not product_id:
            return jsonify({
                "status": "ERROR",
                "message": "Не указан product_id"
            }), 400

        try:
            product_id = int(product_id)
        except ValueError:
            return jsonify({
                "status": "ERROR",
                "message": "product_id должен быть числом"
            }), 400

        # Получаем товар из каталога
        response = requests.post(
            BITRIX_WEBHOOK_URL + "catalog.product.get",
            json={
                "id": product_id
            },
            timeout=30
        )

        response.raise_for_status()
        data = response.json()

        # Проверяем ошибку Bitrix
        if "error" in data:
            return jsonify({
                "status": "ERROR",
                "message": "Не удалось получить товар",
                "details": data
            }), 500

        product = data.get("result", {}).get("product")

        if not product:
            return jsonify({
                "status": "ERROR",
                "message": "Товар не найден",
                "product_id": product_id,
                "details": data
            }), 404

        # ---------------------------------------------------------
        # Наше пользовательское поле:
        #
        # PROPERTY_53
        # API-ключ значения внутри catalog.product.get:
        # property53
        # ---------------------------------------------------------
        raw_purchase_price = product.get("property53")

        # Если поле не заполнено
        if raw_purchase_price is None:
            return jsonify({
                "status": "OK",
                "product_id": product_id,
                "product_name": product.get("name"),
                "purchase_price_cny": None,
                "property": {
                    "key": "PROPERTY_53",
                    "api_key": "property53",
                    "name": "Цена в юанях"
                },
                "message": "Поле «Цена в юанях» не заполнено"
            })

        # Bitrix возвращает числовое свойство в виде:
        #
        # {
        #     "value": "360",
        #     "valueId": "69"
        # }
        #
        # Поэтому извлекаем именно value.
        if isinstance(raw_purchase_price, dict):
            purchase_price = raw_purchase_price.get("value")
            value_id = raw_purchase_price.get("valueId")
        else:
            purchase_price = raw_purchase_price
            value_id = None

        # Преобразуем в число
        try:
            purchase_price = float(purchase_price)
        except (TypeError, ValueError):
            return jsonify({
                "status": "ERROR",
                "message": "Значение поля «Цена в юанях» не является числом",
                "product_id": product_id,
                "raw_value": raw_purchase_price
            }), 500

        return jsonify({
            "status": "OK",
            "product_id": product_id,
            "product_name": product.get("name"),
            "purchase_price_cny": purchase_price,
            "property": {
                "key": "PROPERTY_53",
                "api_key": "property53",
                "name": "Цена в юанях",
                "type": "N",
                "value_id": value_id
            }
        })

    except Exception as e:
        return jsonify({
            "status": "ERROR",
            "message": "Внутренняя ошибка сервера",
            "details": str(e)
        }), 500

# =========================================================
# ROOT
# =========================================================

@app.route("/", methods=["GET"])
def index():

    return "Bitrix24 logistics calculator: OK"


# =========================================================
# START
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

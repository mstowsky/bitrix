```python
import os
from decimal import Decimal, InvalidOperation

import requests
from flask import Flask, jsonify, request

from logistics import logistics_calculate_prepayment


BITRIX_WEBHOOK_URL = os.environ["BITRIX_WEBHOOK_URL"]
BITRIX_CALCULATE_SECRET = os.environ["BITRIX_CALCULATE_SECRET"]

app = Flask(__name__)


# =========================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# =========================================================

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


# =========================================================
# Отправить успешное уведомление
# =========================================================

def send_success_notification(
        deal_id,
        deal_title,
        assigned_by_id
):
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


@app.route("/bitrix-test", methods=["GET", "POST"])
def bitrix_test():

    deal_id = 2463

    try:
        response = requests.get(
            BITRIX_WEBHOOK_URL + "crm.deal.get.json",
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
# Расчет логистики
# =========================================================

@app.route("/calculate-deal", methods=["GET"])
def calculate_deal():

    # =========================================================
    # Получаем ID сделки из URL
    # =========================================================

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
        # 7. Получаем параметры логистики
        # =====================================================

        print("========================================")
        print("Получение данных для логистики")
        print("========================================")

        # -----------------------------------------------------
        # Курс юаня к рублю
        #
        # UF_CRM_1787204740
        # Поле сделки "Курс CNY/RUB"
        # -----------------------------------------------------

        cnyrub_raw = deal.get("UF_CRM_1787204740")

        print("========================================")
        print("CNY/RUB FROM DEAL:")
        print("Raw value:", repr(cnyrub_raw))
        print("========================================")

        if cnyrub_raw is None or cnyrub_raw == "":
            print("VALIDATION ERROR:")
            print("В сделке не указан курс CNY/RUB")

            return {
                "status": "ERROR",
                "message": "В сделке не указан курс CNY/RUB",
                "field": "UF_CRM_1787204740"
            }, 400

        try:
            cnyrub_rate = to_decimal(cnyrub_raw)

        except ValueError:
            print("VALIDATION ERROR:")
            print("Некорректное значение курса CNY/RUB")
            print("Raw value:", repr(cnyrub_raw))

            return {
                "status": "ERROR",
                "message": "Значение курса CNY/RUB не является числом",
                "field": "UF_CRM_1787204740",
                "value": cnyrub_raw
            }, 400

        # -----------------------------------------------------
        # Процент обмена / конвертации
        #
        # UF_CRM_1787204775
        # -----------------------------------------------------

        exchange_percent = to_decimal(
            deal.get("UF_CRM_1787204775")
        )

        # -----------------------------------------------------
        # Вес упаковки
        #
        # UF_CRM_1787204810
        # -----------------------------------------------------

        product_package_weight = to_decimal(
            deal.get("UF_CRM_1787204810")
        )

        # -----------------------------------------------------
        # Маржа
        #
        # UF_CRM_1787204829
        # -----------------------------------------------------

        margin = to_decimal(
            deal.get("UF_CRM_1787204829")
        )

        print("Logistics parameters:")
        print("cnyrub_rate =", cnyrub_rate)
        print("exchange_percent =", exchange_percent)
        print(
            "product_package_weight =",
            product_package_weight
        )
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
            # Получаем товар из каталога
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
            # Определяем родительский товар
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
            # Если есть родитель — получаем его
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
            # Получаем свойство "Цена в юанях"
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
            # Извлекаем само значение property53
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
            # Преобразуем цену в Decimal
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
            # Проверяем параметры логистики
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
            # Расчёт через logistics.py
            # =================================================

            print("----------------------------------------")
            print("LOGISTICS CALCULATION")
            print("Product:", product_name)
            print("Quantity:", product_quantity)
            print(
                "Price CNY per one:",
                product_price_cny_per_one
            )
            print(
                "CNY/RUB rate:",
                cnyrub_rate
            )
            print(
                "Exchange percent:",
                exchange_percent
            )
            print(
                "Package weight:",
                product_package_weight
            )
            print(
                "Margin:",
                margin
            )

            final_price = logistics_calculate_prepayment(
                product_quantity=int(product_quantity),
                product_price_cny_per_one=(
                    product_price_cny_per_one
                ),
                cnyrub_rate=cnyrub_rate,
                exchange_percent=exchange_percent,
                product_package_weight=(
                    product_package_weight
                ),
                margin=margin
            )

            # =================================================
            # Проверяем результат функции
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
            # Округляем обе величины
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
            # Сохраняем товар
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

            # =================================================
            # ВАЖНО:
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

            # =================================================
            # ВАЖНО:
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
                "product_name": (
                    update_error["product"]["product_name"]
                ),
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
```

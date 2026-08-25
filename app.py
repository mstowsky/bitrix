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

@app.route("/product-purchase-price-test", methods=["GET"])
def product_purchase_price_test():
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

    # ---------------------------------------------------------
    # 1. Получаем товар
    # ---------------------------------------------------------

    response = requests.post(
        BITRIX_WEBHOOK_URL + "catalog.product.get",
        json={
            "id": product_id
        }
    )

    data = response.json()

    if "error" in data:
        return jsonify({
            "status": "ERROR",
            "product_id": product_id,
            "bitrix_response": data
        }), 400

    product = data.get("result", {}).get("product", {})

    if not product:
        return jsonify({
            "status": "ERROR",
            "product_id": product_id,
            "message": "Товар не найден"
        }), 404

    # ---------------------------------------------------------
    # 2. Определяем родительский товар
    # ---------------------------------------------------------

    parent_id_data = product.get("parentId")

    if isinstance(parent_id_data, dict):
        parent_id = parent_id_data.get("value")
    else:
        parent_id = parent_id_data

    # ---------------------------------------------------------
    # 3. Если родителя нет, используем сам товар
    # ---------------------------------------------------------

    if parent_id:
        try:
            parent_id = int(parent_id)
        except (ValueError, TypeError):
            return jsonify({
                "status": "ERROR",
                "product_id": product_id,
                "message": "Некорректный parentId",
                "parent_id": parent_id
            }), 400

        parent_response = requests.post(
            BITRIX_WEBHOOK_URL + "catalog.product.get",
            json={
                "id": parent_id
            }
        )

        parent_data = parent_response.json()

        if "error" in parent_data:
            return jsonify({
                "status": "ERROR",
                "product_id": product_id,
                "parent_product_id": parent_id,
                "bitrix_response": parent_data
            }), 400

        price_product = parent_data.get(
            "result", {}
        ).get("product", {})

        price_product_id = parent_id

    else:
        price_product = product
        price_product_id = product_id

    # ---------------------------------------------------------
    # 4. Получаем свойство "Цена в юанях"
    #    PROPERTY ID = 53
    #    REST-поле = property53
    # ---------------------------------------------------------

    property_53 = price_product.get("property53")

    if property_53 is None:
        return jsonify({
            "status": "ERROR",
            "product_id": product_id,
            "parent_product_id": parent_id,
            "price_product_id": price_product_id,
            "price_property": 53,
            "price_property_name": "Цена в юанях",
            "message": "Свойство 'Цена в юанях' не заполнено"
        }), 404

    # ---------------------------------------------------------
    # 5. Извлекаем само числовое значение
    # ---------------------------------------------------------

    if isinstance(property_53, dict):
        price_yuan = property_53.get("value")
    else:
        price_yuan = property_53

    if price_yuan is None or price_yuan == "":
        return jsonify({
            "status": "ERROR",
            "product_id": product_id,
            "parent_product_id": parent_id,
            "price_product_id": price_product_id,
            "price_property": 53,
            "price_property_name": "Цена в юанях",
            "message": "Значение свойства 'Цена в юанях' пустое",
            "property53": property_53
        }), 404

    # Преобразуем в число
    try:
        price_yuan = float(price_yuan)
    except (ValueError, TypeError):
        return jsonify({
            "status": "ERROR",
            "product_id": product_id,
            "parent_product_id": parent_id,
            "price_product_id": price_product_id,
            "price_property": 53,
            "price_property_name": "Цена в юанях",
            "message": "Значение 'Цена в юанях' не является числом",
            "property53": property_53
        }), 400

    # ---------------------------------------------------------
    # 6. Возвращаем результат
    # ---------------------------------------------------------

    return jsonify({
        "status": "OK",
        "product_id": product_id,
        "parent_product_id": parent_id,
        "price_product_id": price_product_id,
        "price_property": 53,
        "price_property_name": "Цена в юанях",
        "price_yuan": price_yuan
    })


# =========================================================
# CALCULATE DEAL CNY
# =========================================================

@app.route("/calculate-deal-cny", methods=["POST"])
def calculate_deal_cny():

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

        print("Unauthorized request to /calculate-deal-cny")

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
        print("START CALCULATE DEAL CNY")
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

                price_yuan = property_53.get(
                    "value"
                )

            else:

                price_yuan = property_53

            if (
                price_yuan is None
                or price_yuan == ""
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
            # Преобразуем цену в число
            # =================================================

            try:

                original_price = float(
                    price_yuan
                )

            except (TypeError, ValueError):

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
                print("Price yuan:", price_yuan)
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
                    "price_yuan": price_yuan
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

            print(
                "Price in yuan:",
                original_price
            )

            print(
                "Calculated price:",
                final_price
            )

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
                "final_price": final_price,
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

            if (
                round(actual_price, 2)
                !=
                round(final_price, 2)
            ):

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
            print("CALCULATE DEAL CNY: SUCCESS")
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

                except (
                    KeyError,
                    TypeError,
                    ValueError
                ) as e:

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

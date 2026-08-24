from flask import Flask, request, jsonify
import os, requests
from datetime import datetime, timedelta

BITRIX_WEBHOOK_URL = os.environ["BITRIX_WEBHOOK_URL"]
BITRIX_CALCULATE_SECRET = os.environ["BITRIX_CALCULATE_SECRET"]

app = Flask(__name__)

@app.route("/test", methods=["POST", "GET"])
def test():
    data = request.get_json(silent=True)

    print("Got a request from Bitrix24:")
    print(data)

    return jsonify({
        "status": "OK",
        "message": "Answer is OK + " + (datetime.now() + timedelta(hours=4)).strftime("%d.%m.%Y %H:%M:%S"),
        "received": data
    })


@app.route("/calculate", methods=["POST"])
def calculate():
    data = request.get_json(silent=True)

    print("Calculation request:")
    print(data)

    try:
        original_price = float(data["original_price"])
        weight = float(data["weight"])
        dist = float(data["dist"])
        weightk = float(data["weightk"])
        distk = float(data["distk"])
        margin = float(data["margin"])

        final_price = (
            original_price
            + weight * weightk
            + dist * distk
        ) * (1 + margin / 100)

        print("Calculated final_price:")
        print(final_price)

        return jsonify({
            "status": "OK",
            "final_price": round(final_price, 2)
        })

    except (KeyError, TypeError, ValueError) as e:
        print("Calculation error:")
        print(str(e))

        return jsonify({
            "status": "ERROR",
            "message": f"Ошибка входных данных: {str(e)}"
        }), 400

@app.route("/products-test", methods=["GET"])
def products_test():

    deal_id = request.args.get("deal_id")

    if not deal_id:
        return {
            "status": "ERROR",
            "message": "Не указан deal_id"
        }, 400

    try:
        response = requests.get(
            BITRIX_WEBHOOK_URL + "crm.deal.productrows.get.json",
            params={
                "id": deal_id
            },
            timeout=10
        )

        print("Bitrix product rows status:", response.status_code)
        print("Bitrix product rows response:")
        print(response.text)

        bitrix_data = response.json()

        products = []

        for row in bitrix_data.get("result", []):
            products.append({
                "row_id": row.get("ID"),
                "product_id": row.get("PRODUCT_ID"),
                "product_name": row.get("PRODUCT_NAME"),
                "price": row.get("PRICE"),
                "quantity": row.get("QUANTITY")
            })

        return {
            "http_status": response.status_code,
            "deal_id": deal_id,
            "products": products
        }

    except Exception as e:
        print("Product rows error:", str(e))

        return {
            "status": "ERROR",
            "message": str(e)
        }, 500

@app.route("/products-calculate-test", methods=["GET"])
def products_calculate_test():

    deal_id = request.args.get("deal_id")

    if not deal_id:
        return {
            "status": "ERROR",
            "message": "Не указан deal_id"
        }, 400

    try:
        # ---------------------------------------------------------
        # 1. Получаем данные сделки
        # ---------------------------------------------------------

        deal_response = requests.get(
            BITRIX_WEBHOOK_URL + "crm.deal.get.json",
            params={
                "id": deal_id
            },
            timeout=10
        )

        print("Bitrix deal status:", deal_response.status_code)
        print("Bitrix deal response:")
        print(deal_response.text)

        deal_data = deal_response.json()

        if "error" in deal_data:
            return {
                "status": "ERROR",
                "message": deal_data.get("error_description", deal_data.get("error"))
            }, 400

        deal = deal_data.get("result")

        if not deal:
            return {
                "status": "ERROR",
                "message": "Сделка не найдена"
            }, 404

        # ---------------------------------------------------------
        # 2. Получаем параметры логистики из сделки
        # ---------------------------------------------------------

        weight = float(deal.get("UF_CRM_1787204740") or 0)
        dist = float(deal.get("UF_CRM_1787204775") or 0)
        weightk = float(deal.get("UF_CRM_1787204810") or 0)
        distk = float(deal.get("UF_CRM_1787204829") or 0)
        margin = float(deal.get("UF_CRM_1787204885") or 0)

        print("Logistics parameters:")
        print("weight =", weight)
        print("dist =", dist)
        print("weightk =", weightk)
        print("distk =", distk)
        print("margin =", margin)

        # ---------------------------------------------------------
        # 3. Получаем все товарные позиции сделки
        # ---------------------------------------------------------

        products_response = requests.get(
            BITRIX_WEBHOOK_URL + "crm.deal.productrows.get.json",
            params={
                "id": deal_id
            },
            timeout=10
        )

        print("Bitrix product rows status:", products_response.status_code)
        print("Bitrix product rows response:")
        print(products_response.text)

        products_data = products_response.json()

        if "error" in products_data:
            return {
                "status": "ERROR",
                "message": products_data.get(
                    "error_description",
                    products_data.get("error")
                )
            }, 400

        products = products_data.get("result", [])

        if not products:
            return {
                "status": "ERROR",
                "message": "В сделке нет товарных позиций"
            }, 400

        # ---------------------------------------------------------
        # 4. Рассчитываем новую цену для каждого товара
        # ---------------------------------------------------------

        results = []

        for product in products:

            product_name = product.get("PRODUCT_NAME", "")
            original_price = float(product.get("PRICE") or 0)

            final_price = (
                original_price
                + weight * weightk
                + dist * distk
            ) * (1 + margin / 100)

            results.append({
                "product_name": product_name,
                "original_price": round(original_price, 2),
                "final_price": round(final_price, 2)
            })

        # ---------------------------------------------------------
        # 5. Формируем вывод на экран
        # ---------------------------------------------------------

        output = "Наименование товара | Начальная цена | Конечная цена\n"
        output += "-" * 70 + "\n"

        for item in results:
            output += (
                f"{item['product_name']} | "
                f"{item['original_price']:.2f} | "
                f"{item['final_price']:.2f}\n"
            )

        print("Calculation result:")
        print(output)

        return output, 200, {
            "Content-Type": "text/plain; charset=utf-8"
        }

    except (TypeError, ValueError) as e:

        print("Calculation error:")
        print(str(e))

        return {
            "status": "ERROR",
            "message": f"Ошибка обработки данных: {str(e)}"
        }, 400

    except Exception as e:

        print("Unexpected error:")
        print(str(e))

        return {
            "status": "ERROR",
            "message": str(e)
        }, 500

@app.route("/product-price-update-test", methods=["GET"])
def product_price_update_test():

    deal_id = request.args.get("deal_id")
    row_id = request.args.get("row_id")

    if not deal_id:
        return {
            "status": "ERROR",
            "message": "Не указан deal_id"
        }, 400

    if not row_id:
        return {
            "status": "ERROR",
            "message": "Не указан row_id"
        }, 400

    try:
        # ---------------------------------------------------------
        # 1. Получаем товарные позиции сделки
        # ---------------------------------------------------------

        products_response = requests.get(
            BITRIX_WEBHOOK_URL + "crm.deal.productrows.get.json",
            params={
                "id": deal_id
            },
            timeout=10
        )

        print("Bitrix product rows status:", products_response.status_code)
        print("Bitrix product rows response:")
        print(products_response.text)

        products_data = products_response.json()

        if "error" in products_data:
            return {
                "status": "ERROR",
                "message": products_data.get(
                    "error_description",
                    products_data.get("error")
                )
            }, 400

        products = products_data.get("result", [])

        # ---------------------------------------------------------
        # 2. Ищем нужную товарную позицию
        # ---------------------------------------------------------

        product = None

        for row in products:
            if str(row.get("ID")) == str(row_id):
                product = row
                break

        if not product:
            return {
                "status": "ERROR",
                "message": (
                    f"Товарная позиция {row_id} "
                    f"не найдена в сделке {deal_id}"
                )
            }, 404

        product_name = product.get("PRODUCT_NAME")
        old_price = float(product.get("PRICE") or 0)

        # ---------------------------------------------------------
        # 3. Тестовая новая цена
        # ---------------------------------------------------------

        new_price = round(old_price + 1, 2)

        print("Product row:")
        print("row_id =", row_id)
        print("product_name =", product_name)
        print("old_price =", old_price)
        print("new_price =", new_price)

        # ---------------------------------------------------------
        # 4. ИЗМЕНЯЕМ ТОЛЬКО ЭТУ ТОВАРНУЮ ПОЗИЦИЮ
        # ---------------------------------------------------------

        update_response = requests.post(
            BITRIX_WEBHOOK_URL + "crm.item.productrow.update.json",
            json={
                "id": int(row_id),
                "fields": {
                    "price": new_price
                }
            },
            timeout=10
        )

        print("Bitrix update status:", update_response.status_code)
        print("Bitrix update response:")
        print(update_response.text)

        update_data = update_response.json()

        if "error" in update_data:
            return {
                "status": "ERROR",
                "message": update_data.get(
                    "error_description",
                    update_data.get("error")
                ),
                "bitrix_response": update_data
            }, 400

        # ---------------------------------------------------------
        # 5. Возвращаем результат
        # ---------------------------------------------------------

        return {
            "status": "OK",
            "deal_id": deal_id,
            "row_id": row_id,
            "product_name": product_name,
            "old_price": old_price,
            "new_price": new_price,
            "bitrix_response": update_data
        }

    except Exception as e:

        print("Price update error:")
        print(str(e))

        return {
            "status": "ERROR",
            "message": str(e)
        }, 500

@app.route("/products-calculate-update-test", methods=["GET"])
def products_calculate_update_test():

    deal_id = request.args.get("deal_id")

    if not deal_id:
        return {
            "status": "ERROR",
            "message": "Не указан deal_id"
        }, 400

    try:
        # =========================================================
        # 1. Получаем данные сделки
        # =========================================================

        deal_response = requests.get(
            BITRIX_WEBHOOK_URL + "crm.deal.get.json",
            params={
                "id": deal_id
            },
            timeout=10
        )

        deal_data = deal_response.json()

        if "error" in deal_data:
            return {
                "status": "ERROR",
                "message": deal_data.get(
                    "error_description",
                    deal_data.get("error")
                )
            }, 400

        deal = deal_data.get("result")

        if not deal:
            return {
                "status": "ERROR",
                "message": "Сделка не найдена"
            }, 404

        # =========================================================
        # 2. Получаем параметры логистики
        # =========================================================

        weight = float(deal.get("UF_CRM_1787204740") or 0)
        dist = float(deal.get("UF_CRM_1787204775") or 0)
        weightk = float(deal.get("UF_CRM_1787204810") or 0)
        distk = float(deal.get("UF_CRM_1787204829") or 0)
        margin = float(deal.get("UF_CRM_1787204885") or 0)

        print("Logistics parameters:")
        print("weight =", weight)
        print("dist =", dist)
        print("weightk =", weightk)
        print("distk =", distk)
        print("margin =", margin)

        # =========================================================
        # 3. Получаем товарные позиции сделки
        # =========================================================

        products_response = requests.get(
            BITRIX_WEBHOOK_URL + "crm.deal.productrows.get.json",
            params={
                "id": deal_id
            },
            timeout=10
        )

        products_data = products_response.json()

        if "error" in products_data:
            return {
                "status": "ERROR",
                "message": products_data.get(
                    "error_description",
                    products_data.get("error")
                )
            }, 400

        products = products_data.get("result", [])

        if not products:
            return {
                "status": "ERROR",
                "message": "В сделке нет товарных позиций"
            }, 400

        # =========================================================
        # 4. Обрабатываем каждый товар
        # =========================================================

        results = []

        for product in products:

            row_id = product.get("ID")
            product_id = product.get("PRODUCT_ID")
            product_name = product.get("PRODUCT_NAME")

            # Текущая цена в сделке — только для информации
            current_deal_price = float(product.get("PRICE") or 0)

            if not product_id:
                results.append({
                    "row_id": row_id,
                    "product_name": product_name,
                    "status": "ERROR",
                    "error": "У товарной позиции отсутствует PRODUCT_ID"
                })
                continue

            # =====================================================
            # 5. Получаем цену товара ИЗ КАТАЛОГА
            # =====================================================

            catalog_response = requests.get(
                BITRIX_WEBHOOK_URL + "catalog.price.list.json",
                params={
                    "filter[productId][]": product_id
                },
                timeout=10
            )

            catalog_data = catalog_response.json()

            if "error" in catalog_data:
                results.append({
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "status": "ERROR",
                    "error": catalog_data.get(
                        "error_description",
                        catalog_data.get("error")
                    )
                })
                continue

            prices = catalog_data.get(
                "result", {}
            ).get(
                "prices", []
            )

            # =====================================================
            # 6. Ищем цену типа catalogGroupId = 1
            # =====================================================

            catalog_price_data = None

            for price_data in prices:

                if str(price_data.get("catalogGroupId")) == "1":
                    catalog_price_data = price_data
                    break

            if not catalog_price_data:
                results.append({
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "status": "ERROR",
                    "error": (
                        "Не найдена цена каталога "
                        "с catalogGroupId=1"
                    )
                })
                continue

            original_price = float(
                catalog_price_data.get("price") or 0
            )

            # =====================================================
            # 7. Рассчитываем конечную цену
            # =====================================================

            final_price = (
                original_price
                + weight * weightk
                + dist * distk
            ) * (1 + margin / 100)

            final_price = round(final_price, 2)

            print("----------------------------------------")
            print("Product:", product_name)
            print("Row ID:", row_id)
            print("Product ID:", product_id)
            print("Current deal price:", current_deal_price)
            print("Catalog price:", original_price)
            print("Final price:", final_price)

            # =====================================================
            # 8. Изменяем только PRICE товарной позиции
            # =====================================================

            update_response = requests.post(
                BITRIX_WEBHOOK_URL + "crm.item.productrow.update.json",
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

            if "error" in update_data:
                results.append({
                    "row_id": row_id,
                    "product_id": product_id,
                    "product_name": product_name,
                    "current_deal_price": round(
                        current_deal_price, 2
                    ),
                    "original_price": round(
                        original_price, 2
                    ),
                    "final_price": final_price,
                    "status": "ERROR",
                    "error": update_data.get(
                        "error_description",
                        update_data.get("error")
                    )
                })

                continue

            # =====================================================
            # 9. Успешный результат
            # =====================================================

            results.append({
                "row_id": row_id,
                "product_id": product_id,
                "product_name": product_name,
                "current_deal_price": round(
                    current_deal_price, 2
                ),
                "original_price": round(
                    original_price, 2
                ),
                "final_price": final_price,
                "status": "OK"
            })

        # =========================================================
        # 10. Возвращаем результат
        # =========================================================

        return {
            "status": "OK",
            "deal_id": deal_id,

            "logistics": {
                "weight": weight,
                "dist": dist,
                "weightk": weightk,
                "distk": distk,
                "margin": margin
            },

            "products": results
        }

    except (TypeError, ValueError) as e:

        print("Calculation error:")
        print(str(e))

        return {
            "status": "ERROR",
            "message": f"Ошибка обработки данных: {str(e)}"
        }, 400

    except Exception as e:

        print("Unexpected error:")
        print(str(e))

        return {
            "status": "ERROR",
            "message": str(e)
        }, 500

@app.route("/product-catalog-price-test", methods=["GET"])
def product_catalog_price_test():

    product_id = request.args.get("product_id")

    if not product_id:
        return {
            "status": "ERROR",
            "message": "Не указан product_id"
        }, 400

    try:
        # ---------------------------------------------------------
        # Получаем все цены товара из каталога
        # ---------------------------------------------------------

        response = requests.get(
            BITRIX_WEBHOOK_URL + "catalog.price.list.json",
            params={
                "filter[productId][]": product_id
            },
            timeout=10
        )

        print("Bitrix catalog price status:", response.status_code)
        print("Bitrix catalog price response:")
        print(response.text)

        data = response.json()

        if "error" in data:
            return {
                "status": "ERROR",
                "message": data.get(
                    "error_description",
                    data.get("error")
                ),
                "bitrix_response": data
            }, 400

        # ---------------------------------------------------------
        # Получаем список цен
        # ---------------------------------------------------------

        prices = data.get("result", {}).get("prices", [])

        if not prices:
            return {
                "status": "ERROR",
                "message": "Цена для товара не найдена",
                "product_id": product_id,
                "bitrix_response": data
            }, 404

        # Пока возвращаем ВСЕ найденные цены.
        # Ничего не выбираем автоматически.
        return {
            "status": "OK",
            "product_id": int(product_id),
            "prices": prices
        }

    except (TypeError, ValueError) as e:

        print("Catalog price error:")
        print(str(e))

        return {
            "status": "ERROR",
            "message": f"Ошибка обработки данных: {str(e)}"
        }, 400

    except Exception as e:

        print("Unexpected error:")
        print(str(e))

        return {
            "status": "ERROR",
            "message": str(e)
        }, 500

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

        products = products_data.get("result", [])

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
            BITRIX_WEBHOOK_URL + "crm.deal.get.json",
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
        # 6. Логистические параметры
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
        # 7. Здесь будем хранить подготовленные товары
        # =====================================================

        calculated_products = []

        # =====================================================
        # 8. Проверяем ВСЕ товары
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
                "result", {}
            ).get(
                "prices", []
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

        # Здесь храним только товары,
        # которые уже успешно изменили.
        updated_products = []

        update_error = None

        for product in calculated_products:

            row_id = product["row_id"]
            final_price = product["final_price"]

            # =================================================
            # ТЕСТ ROLLBACK
            #
            # Временно вызываем ошибку для product_id = 17.
            #
            # ПОСЛЕ УСПЕШНОГО ТЕСТА ROLLBACK
            # ЭТОТ БЛОК НУЖНО УДАЛИТЬ.
            # =================================================

            if product["product_id"] == 17:

                print("========================================")
                print("TEST ERROR: искусственная ошибка")
                print(
                    "Product ID:",
                    product["product_id"]
                )
                print(
                    "Product name:",
                    product["product_name"]
                )
                print("========================================")

                update_error = {
                    "type": "test",
                    "message": (
                        "Искусственная ошибка "
                        "для проверки rollback"
                    ),
                    "product": product
                }

                break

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
            # Получаем реально записанную товарную позицию
            # =================================================

            product_row = (
                update_data
                .get("result", {})
                .get("productRow")
            )

            if not product_row:

                print("UPDATE ERROR:")
                print(
                    "Битрикс24 не вернул "
                    "данные обновлённой товарной позиции"
                )

                update_error = {
                    "type": "response",
                    "message": (
                        "Битрикс24 не вернул "
                        "данные обновлённой товарной позиции"
                    ),
                    "product": product
                }

                break

            # =================================================
            # Получаем фактическую цену
            # =================================================

            actual_price = product_row.get("price")

            if actual_price is None:

                print("UPDATE ERROR:")
                print(
                    "Битрикс24 не вернул "
                    "фактическую цену"
                )

                update_error = {
                    "type": "response",
                    "message": (
                        "Битрикс24 не вернул "
                        "фактическую цену товара"
                    ),
                    "product": product
                }

                break

            try:

                actual_price = float(actual_price)

            except (TypeError, ValueError):

                print("UPDATE ERROR:")
                print(
                    "Некорректная фактическая цена:"
                )
                print(actual_price)

                update_error = {
                    "type": "response",
                    "message": (
                        "Битрикс24 вернул "
                        "некорректную фактическую цену"
                    ),
                    "product": product
                }

                break

            # =================================================
            # Сравниваем ожидаемую и фактическую цену
            # =================================================

            expected_price = float(final_price)

            print("Expected price:", expected_price)
            print("Actual price:", actual_price)

            if round(actual_price, 2) != round(
                expected_price,
                2
            ):

                print("========================================")
                print("UPDATE ERROR")
                print(
                    "Цена после обновления "
                    "не совпадает"
                )
                print("Expected:", expected_price)
                print("Actual:", actual_price)
                print("========================================")

                update_error = {
                    "type": "price_mismatch",
                    "message": (
                        "Цена после обновления "
                        "не совпадает с ожидаемой"
                    ),
                    "product": product,
                    "expected_price": expected_price,
                    "actual_price": actual_price
                }

                break

            # =================================================
            # Обновление успешно
            # =================================================

            print("Price verification: OK")
            print("Update: OK")

            updated_products.append(product)

            update_results.append({
                **product,
                "status": "OK",
                "updated_price": actual_price
            })

        # =====================================================
        # ЕСЛИ ВСЕ ОБНОВЛЕНИЯ УСПЕШНЫ
        # =====================================================

        if not update_error:

            print("========================================")
            print("CALCULATE DEAL: SUCCESS")
            print("All prices updated successfully")
            print("========================================")

            return {
                "status": "OK",
                "deal_id": deal_id,
                "logistics": {
                    "weight": weight,
                    "dist": dist,
                    "weightk": weightk,
                    "distk": distk,
                    "margin": margin
                },
                "products": update_results
            }

        # =====================================================
        # ОШИБКА ОБНОВЛЕНИЯ
        #
        # Запускаем ROLLBACK
        # =====================================================

        print("========================================")
        print("UPDATE ERROR")
        print("Starting ROLLBACK")
        print("========================================")

        rollback_results = []

        # Откатываем только те товары,
        # которые были успешно обновлены.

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

                else:

                    # =========================================
                    # Проверяем фактически восстановленную цену
                    # =========================================

                    rollback_product_row = (
                        rollback_data
                        .get("result", {})
                        .get("productRow")
                    )

                    if not rollback_product_row:

                        print("ROLLBACK ERROR:")
                        print(
                            "Битрикс24 не вернул "
                            "productRow"
                        )

                        rollback_results.append({
                            "row_id": row_id,
                            "product_id": product["product_id"],
                            "product_name": product["product_name"],
                            "status": "ERROR",
                            "message": (
                                "Битрикс24 не вернул "
                                "productRow после rollback"
                            )
                        })

                        continue

                    rollback_actual_price = (
                        rollback_product_row.get("price")
                    )

                    if rollback_actual_price is None:

                        print("ROLLBACK ERROR:")
                        print(
                            "Битрикс24 не вернул "
                            "восстановленную цену"
                        )

                        rollback_results.append({
                            "row_id": row_id,
                            "product_id": product["product_id"],
                            "product_name": product["product_name"],
                            "status": "ERROR",
                            "message": (
                                "Битрикс24 не вернул "
                                "восстановленную цену"
                            )
                        })

                        continue

                    try:

                        rollback_actual_price = float(
                            rollback_actual_price
                        )

                    except (TypeError, ValueError):

                        print("ROLLBACK ERROR:")
                        print(
                            "Некорректная восстановленная цена:"
                        )
                        print(rollback_actual_price)

                        rollback_results.append({
                            "row_id": row_id,
                            "product_id": product["product_id"],
                            "product_name": product["product_name"],
                            "status": "ERROR",
                            "message": (
                                "Некорректная "
                                "восстановленная цена"
                            )
                        })

                        continue

                    # =========================================
                    # Сравниваем восстановленную цену
                    # с исходной
                    # =========================================

                    print(
                        "Rollback expected price:",
                        old_price
                    )

                    print(
                        "Rollback actual price:",
                        rollback_actual_price
                    )

                    if round(
                        rollback_actual_price,
                        2
                    ) != round(
                        old_price,
                        2
                    ):

                        print("ROLLBACK ERROR:")
                        print(
                            "Восстановленная цена "
                            "не совпадает с исходной"
                        )

                        rollback_results.append({
                            "row_id": row_id,
                            "product_id": product["product_id"],
                            "product_name": product["product_name"],
                            "status": "ERROR",
                            "message": (
                                "Восстановленная цена "
                                "не совпадает с исходной"
                            ),
                            "expected_price": old_price,
                            "actual_price": (
                                rollback_actual_price
                            )
                        })

                    else:

                        print("Rollback price verification: OK")
                        print("Rollback: OK")

                        rollback_results.append({
                            "row_id": row_id,
                            "product_id": product["product_id"],
                            "product_name": product["product_name"],
                            "status": "OK",
                            "restored_price": old_price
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

@app.route("/", methods=["GET"])
def index():
    return "Bitrix24 logistics calculator: OK"

if __name__ == "__main__":
    import os

    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

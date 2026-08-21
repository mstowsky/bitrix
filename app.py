from flask import Flask, request, jsonify
import os, requests
from datetime import datetime, timedelta

BITRIX_WEBHOOK_URL = os.environ["BITRIX_WEBHOOK_URL"]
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

@app.route("/", methods=["GET"])
def index():
    return "Bitrix24 logistics calculator: OK"


if __name__ == "__main__":
    import os

    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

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

@app.route("/", methods=["GET"])
def index():
    return "Bitrix24 logistics calculator: OK"


if __name__ == "__main__":
    import os

    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

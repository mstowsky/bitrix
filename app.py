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

@app.route("/bitrix-test", methods=["GET"])
def bitrix_test():
    try:
        response = requests.get(
            BITRIX_WEBHOOK_URL + "crm.deal.fields.json",
            timeout=10
        )

        print("Bitrix response status:", response.status_code)
        print("Bitrix response:")
        print(response.text)

        return {
            "http_status": response.status_code,
            "bitrix_response": response.json()
        }

    except Exception as e:
        print("Bitrix connection error:", str(e))

        return {
            "status": "ERROR",
            "message": str(e)
        }, 500

@app.route("/deal-test/<int:deal_id>", methods=["GET"])
def deal_test(deal_id):
    url = BITRIX_WEBHOOK_URL + "crm.deal.get"

    response = requests.post(
        url,
        json={"id": deal_id}
    )

    return jsonify({
        "http_status": response.status_code,
        "bitrix": response.json()
    })

@app.route("/deal-fields", methods=["GET"])
def deal_fields():
    url = BITRIX_WEBHOOK_URL + "crm.deal.userfield.list"

    response = requests.post(
        url,
        json={}
    )

    return jsonify({
        "http_status": response.status_code,
        "bitrix": response.json()
    })

@app.route("/file-fields", methods=["GET"])
def file_fields():
    url = BITRIX_WEBHOOK_URL + "crm.deal.userfield.list"

    response = requests.post(
        url,
        json={
            "filter": {
                "USER_TYPE_ID": "file"
            },
            "lang": "ru"
        }
    )

    return jsonify({
        "http_status": response.status_code,
        "bitrix": response.json()
    })

@app.route("/deal-comments/<int:deal_id>", methods=["GET"])
def deal_comments(deal_id):
    url = BITRIX_WEBHOOK_URL + "crm.timeline.comment.list"

    response = requests.post(
        url,
        json={
            "filter": {
                "ENTITY_ID": deal_id,
                "ENTITY_TYPE": "deal"
            }
        }
    )

    return jsonify({
        "http_status": response.status_code,
        "bitrix": response.json()
    })

@app.route("/disk-storages", methods=["GET"])
def disk_storages():
    url = BITRIX_WEBHOOK_URL + "disk.storage.getlist"

    response = requests.post(url, json={})

    return jsonify({
        "http_status": response.status_code,
        "bitrix": response.json()
    })

@app.route("/search-pdf", methods=["GET"])
def search_pdf():
    url = BITRIX_WEBHOOK_URL + "disk.search"

    response = requests.post(
        url,
        json={
            "filter": {
                "NAME": "%.pdf"
            }
        }
    )

    return jsonify({
        "http_status": response.status_code,
        "bitrix": response.json()
    })

@app.route("/crm-storages", methods=["GET"])
def crm_storages():
    url = BITRIX_WEBHOOK_URL + "disk.storage.getlist"

    response = requests.post(url, json={})
    data = response.json()

    storages = data.get("result", [])

    crm = []

    for storage in storages:
        entity_type = str(storage.get("ENTITY_TYPE", "")).lower()
        entity_id = str(storage.get("ENTITY_ID", "")).lower()
        name = str(storage.get("NAME", "")).lower()

        if "crm" in entity_type or "crm" in entity_id or "crm" in name:
            crm.append(storage)

    return jsonify({
        "http_status": response.status_code,
        "crm_storages": crm,
        "total_found": len(crm)
    })

@app.route("/storage-pdfs/<int:storage_id>", methods=["GET"])
def storage_pdfs(storage_id):
    url = BITRIX_WEBHOOK_URL + "disk.storage.getchildren"

    response = requests.post(
        url,
        json={
            "id": storage_id
        }
    )

    data = response.json()

    pdf_files = []

    for item in data.get("result", []):
        name = str(item.get("NAME", ""))

        if name.lower().endswith(".pdf"):
            pdf_files.append(item)

    return jsonify({
        "http_status": response.status_code,
        "pdf_count": len(pdf_files),
        "pdf_files": pdf_files
    })

@app.route("/", methods=["GET"])
def index():
    return "Bitrix24 logistics calculator: OK"


if __name__ == "__main__":
    import os

    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

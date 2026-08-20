from flask import Flask, request, jsonify

app = Flask(__name__)

@app.route("/test", methods=["POST", "GET"])
def test():
    data = request.get_json(silent=True)

    print("Got a request from Bitrix24:")
    print(data)

    return jsonify({
        "status": "OK",
        "message": "Status OK",
        "received": data
    })

@app.route("/", methods=["GET"])
def index():
    return "Bitrix24 connection test: OK"

if __name__ == "__main__":
    import os

    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

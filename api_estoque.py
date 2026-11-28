"""API local de estoque para demonstrar uma integração com instabilidade simulada."""
from threading import Lock

from flask import Flask, jsonify, request


def create_app(fail_every: int = 5) -> Flask:
    app = Flask(__name__)
    app.config["estoque"] = {}
    app.config["chamadas"] = 0
    app.config["lock"] = Lock()

    @app.post("/pedidos")
    def receber_pedido():
        with app.config["lock"]:
            app.config["chamadas"] += 1
            chamada = app.config["chamadas"]
            if fail_every > 0 and chamada % fail_every == 0:
                return jsonify(erro="instabilidade temporária simulada"), 503

            pedido = request.get_json(silent=True) or {}
            pedido_id = pedido.get("pedido_id")
            if not pedido_id:
                return jsonify(erro="pedido_id obrigatório"), 400
            estoque = app.config["estoque"]
            if pedido_id in estoque:
                return jsonify(status="ja_existia", pedido_id=pedido_id), 200
            estoque[pedido_id] = pedido
            return jsonify(status="aceito", pedido_id=pedido_id), 201

    @app.get("/estoque")
    def consultar_estoque():
        return jsonify(pedidos=list(app.config["estoque"].values()))

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000)

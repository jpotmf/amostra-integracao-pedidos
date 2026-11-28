"""Valida CSV, envia pedidos com retry e mantém idempotência local em SQLite."""
import argparse
import csv
import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests


def validar(linha: dict) -> tuple[dict | None, list[str]]:
    erros = []
    pedido_id = (linha.get("pedido_id") or "").strip()
    email = (linha.get("email") or "").strip()
    produto = (linha.get("produto") or "").strip()
    if not pedido_id:
        erros.append("pedido_id ausente")
    if not email:
        erros.append("e-mail ausente")
    elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        erros.append("e-mail inválido")
    if not produto:
        erros.append("produto ausente")
    try:
        quantidade = int(linha.get("quantidade", ""))
        if quantidade <= 0:
            erros.append("quantidade deve ser maior que zero")
    except (ValueError, TypeError):
        quantidade = 0
        erros.append("quantidade deve ser um inteiro")
    try:
        valor = Decimal(linha.get("valor_unitario", ""))
        if not valor.is_finite() or valor < 0:
            erros.append("valor_unitario deve ser um número não negativo")
    except (InvalidOperation, ValueError, TypeError):
        valor = Decimal("0")
        erros.append("valor_unitario inválido")
    if erros:
        return None, erros
    return {
        "pedido_id": pedido_id,
        "email": email,
        "produto": produto,
        "quantidade": quantidade,
        "valor_unitario": str(valor.quantize(Decimal("0.01"))),
    }, []


def preparar_banco(caminho: Path) -> sqlite3.Connection:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(caminho)
    conexao.execute("CREATE TABLE IF NOT EXISTS enviados (pedido_id TEXT PRIMARY KEY, enviado_em TEXT NOT NULL)")
    conexao.commit()
    return conexao


def integrar(csv_path: Path, db_path: Path, relatorio_path: Path, api_url: str,
             max_tentativas: int = 3, espera: float = 0.1, session=None) -> dict:
    cliente = session or requests.Session()
    relatorio = {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "arquivo": csv_path.name,
        "resumo": {"linhas": 0, "enviados": 0, "rejeitados": 0, "falhas": 0, "ja_processados": 0, "tentativas_503": 0},
        "enviados": [], "rejeitados": [], "falhas": [],
    }
    conexao = preparar_banco(db_path)
    ids_no_arquivo = set()
    try:
        with csv_path.open(newline="", encoding="utf-8-sig") as arquivo:
            for numero, linha in enumerate(csv.DictReader(arquivo), start=2):
                relatorio["resumo"]["linhas"] += 1
                pedido, erros = validar(linha)
                if erros:
                    relatorio["rejeitados"].append({"linha": numero, "pedido_id": (linha.get("pedido_id") or "").strip(), "motivos": erros})
                    relatorio["resumo"]["rejeitados"] += 1
                    continue
                pid = pedido["pedido_id"]
                if pid in ids_no_arquivo:
                    relatorio["rejeitados"].append({"linha": numero, "pedido_id": pid, "motivos": ["pedido repetido no CSV"]})
                    relatorio["resumo"]["rejeitados"] += 1
                    continue
                ids_no_arquivo.add(pid)
                if conexao.execute("SELECT 1 FROM enviados WHERE pedido_id = ?", (pid,)).fetchone():
                    relatorio["resumo"]["ja_processados"] += 1
                    continue

                ultimo_erro = None
                for tentativa in range(1, max_tentativas + 1):
                    try:
                        url = f"{api_url.rstrip('/')}/pedidos"
                        # Flask test_client não aceita o argumento `timeout` do requests.
                        if session is None:
                            resposta = cliente.post(url, json=pedido, timeout=5)
                        else:
                            resposta = cliente.post(url, json=pedido)
                        if resposta.status_code == 503:
                            relatorio["resumo"]["tentativas_503"] += 1
                            ultimo_erro = "HTTP 503"
                            if tentativa < max_tentativas:
                                time.sleep(espera * tentativa)
                                continue
                        elif 200 <= resposta.status_code < 300:
                            conexao.execute("INSERT INTO enviados (pedido_id, enviado_em) VALUES (?, ?)",
                                            (pid, datetime.now(timezone.utc).isoformat()))
                            conexao.commit()
                            relatorio["enviados"].append({"linha": numero, "pedido_id": pid, "tentativas": tentativa})
                            relatorio["resumo"]["enviados"] += 1
                            break
                        else:
                            ultimo_erro = f"HTTP {resposta.status_code}: {resposta.text[:200]}"
                            break
                    except requests.RequestException as exc:
                        ultimo_erro = str(exc)
                        if tentativa < max_tentativas:
                            time.sleep(espera * tentativa)
                else:
                    pass
                if ultimo_erro and not any(item["pedido_id"] == pid for item in relatorio["enviados"]):
                    relatorio["falhas"].append({"linha": numero, "pedido_id": pid, "motivo": ultimo_erro, "tentativas": max_tentativas})
                    relatorio["resumo"]["falhas"] += 1
    finally:
        conexao.close()
    relatorio_path.parent.mkdir(parents=True, exist_ok=True)
    relatorio_path.write_text(json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return relatorio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", default="pedidos.csv")
    parser.add_argument("--db", default="estado.sqlite3")
    parser.add_argument("--relatorio", default="relatorio.json")
    parser.add_argument("--api", default="http://127.0.0.1:5000")
    args = parser.parse_args()
    resultado = integrar(Path(args.csv), Path(args.db), Path(args.relatorio), args.api)
    print(json.dumps(resultado["resumo"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

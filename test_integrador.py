import csv
import tempfile
import unittest
from pathlib import Path

from api_estoque import create_app
from integrador import integrar


class TestIntegrador(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.csv_path = self.root / "pedidos.csv"
        self.db_path = self.root / "estado.sqlite3"
        self.report_path = self.root / "relatorio.json"
        self.client = create_app(fail_every=4).test_client()

    def tearDown(self):
        self.temp.cleanup()

    def gravar_csv(self, linhas):
        with self.csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["pedido_id", "email", "produto", "quantidade", "valor_unitario"])
            writer.writeheader()
            writer.writerows(linhas)

    @staticmethod
    def pedido(pid, email="teste@example.com", quantidade=1):
        return {"pedido_id": pid, "email": email, "produto": "Caneca", "quantidade": quantidade, "valor_unitario": "12.50"}

    def rodar(self):
        return integrar(self.csv_path, self.db_path, self.report_path, "http://estoque", espera=0,
                        session=self.client)

    def test_segunda_execucao_nao_duplica_e_estoque_permanece_igual(self):
        self.gravar_csv([self.pedido("A"), self.pedido("B"), self.pedido("C")])
        primeiro = self.rodar()
        estoque_1 = self.client.get("/estoque").get_json()["pedidos"]
        segundo = self.rodar()
        estoque_2 = self.client.get("/estoque").get_json()["pedidos"]
        self.assertEqual(estoque_1, estoque_2)
        self.assertEqual(len(estoque_2), 3)
        self.assertEqual(primeiro["resumo"]["enviados"], 3)
        self.assertEqual(segundo["resumo"]["ja_processados"], 3)

    def test_linha_invalida_e_rejeitada_com_motivo(self):
        self.gravar_csv([self.pedido("SEM-EMAIL", email="")])
        relatorio = self.rodar()
        self.assertEqual(relatorio["resumo"]["rejeitados"], 1)
        self.assertIn("e-mail ausente", relatorio["rejeitados"][0]["motivos"])

    def test_503_tem_retry_e_pedido_e_aceito(self):
        self.gravar_csv([self.pedido(str(i)) for i in range(1, 5)])
        relatorio = self.rodar()
        tentativas = [item["tentativas"] for item in relatorio["enviados"]]
        self.assertIn(2, tentativas)
        self.assertGreaterEqual(relatorio["resumo"]["tentativas_503"], 1)
        self.assertEqual(relatorio["resumo"]["falhas"], 0)

    def test_csv_demo_tem_30_linhas_e_rejeita_casos_combinados(self):
        fonte = Path(__file__).with_name("pedidos.csv")
        resultado = integrar(fonte, self.db_path, self.report_path, "http://estoque", espera=0,
                             session=self.client)
        self.assertEqual(resultado["resumo"]["linhas"], 30)
        motivos = [m for r in resultado["rejeitados"] for m in r["motivos"]]
        self.assertIn("e-mail ausente", motivos)
        self.assertIn("quantidade deve ser maior que zero", motivos)
        self.assertIn("pedido repetido no CSV", motivos)
        self.assertEqual(len(self.client.get("/estoque").get_json()["pedidos"]), 27)


if __name__ == "__main__":
    unittest.main()

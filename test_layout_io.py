import json
import unittest

from layout_io import build_layout_document, parse_layout_document


class LayoutIoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pages = [
            {
                "id": "Page1",
                "name": "Resumo",
                "width": 800,
                "height": 450,
                "visuals": [
                    {
                        "id": "cardVisual_total",
                        "label": "Receita total",
                        "type": "cardVisual",
                        "category": "card",
                    },
                    {
                        "id": "clusteredBarChart_month",
                        "label": "Receita por mês",
                        "type": "clusteredBarChart",
                        "category": "chart",
                    },
                ],
            },
            {
                "id": "Page2",
                "name": "Detalhes",
                "width": 800,
                "height": 450,
                "visuals": [
                    {
                        "id": "listSlicer_region",
                        "label": "Região",
                        "type": "slicer",
                        "category": "filter",
                    }
                ],
            },
        ]
        self.positions = {
            "Page1": {
                "cardVisual_total": {"x": 20, "y": 20, "width": 200, "height": 80},
                "clusteredBarChart_month": {
                    "x": 240,
                    "y": 20,
                    "width": 520,
                    "height": 400,
                },
            },
            "Page2": {
                "listSlicer_region": {
                    "x": 20,
                    "y": 20,
                    "width": 180,
                    "height": 300,
                }
            },
        }

    def test_round_trips_layout_for_every_page_and_visual(self) -> None:
        document = build_layout_document(self.pages, self.positions, "Sales.Report")
        document["pages"][0]["visuals"][0]["position"]["x"] = 35
        document["pages"][1]["visuals"][0]["position"]["y"] = 45

        imported = parse_layout_document(
            json.dumps(document).encode("utf-8"),
            self.pages,
            self.positions,
        )

        self.assertEqual(imported["Page1"]["cardVisual_total"]["x"], 35)
        self.assertEqual(imported["Page2"]["listSlicer_region"]["y"], 45)

    def test_rejects_missing_pages_and_unknown_visuals(self) -> None:
        document = build_layout_document(self.pages, self.positions, "Sales.Report")
        document["pages"].pop()
        with self.assertRaisesRegex(ValueError, "cada página"):
            parse_layout_document(
                json.dumps(document).encode("utf-8"),
                self.pages,
                self.positions,
            )

        document = build_layout_document(self.pages, self.positions, "Sales.Report")
        document["pages"][0]["visuals"][0]["id"] = "unknown_visual"
        with self.assertRaisesRegex(ValueError, "cada visual"):
            parse_layout_document(
                json.dumps(document).encode("utf-8"),
                self.pages,
                self.positions,
            )

    def test_rejects_invalid_coordinates(self) -> None:
        document = build_layout_document(self.pages, self.positions, "Sales.Report")
        document["pages"][0]["visuals"][0]["position"]["x"] = 700

        with self.assertRaisesRegex(ValueError, "limites da página"):
            parse_layout_document(
                json.dumps(document).encode("utf-8"),
                self.pages,
                self.positions,
            )


if __name__ == "__main__":
    unittest.main()

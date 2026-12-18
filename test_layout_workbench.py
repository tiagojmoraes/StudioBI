import json
import shutil
import tempfile
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from layout_io import build_layout_document
from layout_workbench import (
    align_visual_positions,
    apply_design,
    create_backup,
    distribute_visual_positions,
    match_visual_sizes,
    preview_svg,
    project_summary,
    resolve_pbip_report,
    save_pages_visual_positions,
    save_page_visual_positions,
    update_report_title,
)


class LayoutWorkbenchTests(unittest.TestCase):
    def _create_project(self, root: Path) -> tuple[Path, Path]:
        project_path = root / "Sales.pbip"
        report_dir = root / "Sales.Report"
        page_dir = report_dir / "definition" / "pages" / "Page1"
        visuals_dir = page_dir / "visuals"
        page_dir.mkdir(parents=True)
        (report_dir / "definition" / "report.json").write_text(
            json.dumps({"resourcePackages": []}),
            encoding="utf-8",
        )
        (page_dir / "page.json").write_text(
            json.dumps({"displayName": "Vendas", "width": 800, "height": 450}),
            encoding="utf-8",
        )
        visual_data = {
            "listSlicer_country": {
                "visualType": "slicer",
                "position": {"x": 20, "y": 10, "width": 200, "height": 50},
            },
            "cardVisual_revenue": {
                "visualType": "cardVisual",
                "position": {"x": 20, "y": 80, "width": 200, "height": 80},
                "query": {
                    "queryState": {
                        "Values": {
                            "projections": [{"displayName": "Soma de Receita"}]
                        }
                    }
                },
            },
            "pieChart_share": {
                "visualType": "pieChart",
                "position": {"x": 20, "y": 180, "width": 300, "height": 200},
            },
            "clusteredBarChart_month": {
                "visualType": "clusteredBarChart",
                "position": {"x": 340, "y": 180, "width": 300, "height": 200},
            },
        }
        for folder_name, visual in visual_data.items():
            folder = visuals_dir / folder_name
            folder.mkdir(parents=True)
            (folder / "visual.json").write_text(
                json.dumps(
                    {
                        "position": visual["position"],
                        "visual": {
                            key: value
                            for key, value in visual.items()
                            if key != "position"
                        },
                    }
                ),
                encoding="utf-8",
            )
        project_path.write_text(
            json.dumps({"artifacts": [{"report": {"path": "Sales.Report"}}]}),
            encoding="utf-8",
        )
        return project_path, report_dir

    def test_pbip_resolves_relative_report_and_rejects_ambiguous_projects(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_path, report_dir = self._create_project(Path(temp_dir))

            self.assertEqual(resolve_pbip_report(project_path), report_dir.resolve())
            project_path.write_text(
                json.dumps(
                    {
                        "artifacts": [
                            {"report": {"path": "Sales.Report"}},
                            {"report": {"path": "Other.Report"}},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "exatamente um"):
                resolve_pbip_report(project_path)

    def test_preview_uses_selected_palette_and_layout_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            _, report_dir = self._create_project(Path(temp_dir))
            visual_path = (
                report_dir
                / "definition"
                / "pages"
                / "Page1"
                / "visuals"
                / "pieChart_share"
                / "visual.json"
            )
            original_content = visual_path.read_text(encoding="utf-8")

            pages, preview = preview_svg(
                report_dir,
                "verde_industrial",
                "duas_colunas",
                "grade_sutil",
                24,
                14,
                accent_color="#123456",
            )

            self.assertEqual(pages[0]["visual_count"], 4)
            self.assertIn('fill="#EAF1EE"', preview)
            self.assertIn('id="grid"', preview)
            self.assertIn("#123456", preview)
            self.assertEqual(visual_path.read_text(encoding="utf-8"), original_content)

    def test_preview_can_select_a_report_page(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            _, report_dir = self._create_project(Path(temp_dir))
            pages_root = report_dir / "definition" / "pages"
            shutil.copytree(pages_root / "Page1", pages_root / "Page2")
            page_path = pages_root / "Page2" / "page.json"
            page = json.loads(page_path.read_text(encoding="utf-8"))
            page["displayName"] = "Resumo"
            page_path.write_text(json.dumps(page), encoding="utf-8")

            pages, preview = preview_svg(
                report_dir,
                "azul_executivo",
                "executivo",
                "limpo",
                24,
                14,
                page_index=1,
            )

            self.assertEqual(pages[1]["name"], "Resumo")
            self.assertIn(">Resumo</text>", preview)
            with self.assertRaisesRegex(ValueError, "não existe"):
                preview_svg(
                    report_dir,
                    "azul_executivo",
                    "executivo",
                    "limpo",
                    24,
                    14,
                    page_index=2,
                )

    def test_apply_design_updates_theme_positions_and_preserves_page_size(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            _, report_dir = self._create_project(Path(temp_dir))

            result = apply_design(
                report_dir,
                "ambar_logistico",
                "duas_colunas",
                "limpo",
                24,
                14,
                accent_color="#AA5522",
                title="Receita & margem",
            )

            page = json.loads(
                (
                    report_dir / "definition" / "pages" / "Page1" / "page.json"
                ).read_text(encoding="utf-8")
            )
            pie = json.loads(
                (
                    report_dir
                    / "definition"
                    / "pages"
                    / "Page1"
                    / "visuals"
                    / "pieChart_share"
                    / "visual.json"
                ).read_text(encoding="utf-8")
            )
            card = json.loads(
                (
                    report_dir
                    / "definition"
                    / "pages"
                    / "Page1"
                    / "visuals"
                    / "cardVisual_revenue"
                    / "visual.json"
                ).read_text(encoding="utf-8")
            )
            theme = json.loads(
                (
                    report_dir
                    / "StaticResources"
                    / "RegisteredResources"
                    / "TemaFabrica.json"
                ).read_text(encoding="utf-8")
            )
            background = (
                report_dir
                / "StaticResources"
                / "RegisteredResources"
                / "FundoExecutivo.svg"
            ).read_text(encoding="utf-8")

            self.assertIn("Âmbar logístico", result)
            self.assertEqual((page["width"], page["height"]), (800, 450))
            self.assertEqual(pie["visual"]["visualType"], "pieChart")
            self.assertNotEqual(card["position"]["y"], 80)
            self.assertEqual(
                card["visual"]["query"]["queryState"]["Values"]["projections"][0]["displayName"],
                "Soma de Receita",
            )
            self.assertNotIn("objects", card["visual"])
            self.assertEqual(theme["dataColors"][0], "#AA5522")
            self.assertIn("Receita &amp; margem", background)

    def test_save_page_positions_preserves_other_visual_properties(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            _, report_dir = self._create_project(Path(temp_dir))
            visual_path = (
                report_dir
                / "definition"
                / "pages"
                / "Page1"
                / "visuals"
                / "cardVisual_revenue"
                / "visual.json"
            )
            visual_data = json.loads(visual_path.read_text(encoding="utf-8"))
            visual_data["position"]["z"] = 4
            visual_data["position"]["tabOrder"] = 2
            visual_path.write_text(
                json.dumps(visual_data, ensure_ascii=False),
                encoding="utf-8",
            )

            updated_count = save_page_visual_positions(
                report_dir,
                "Page1",
                {
                    "cardVisual_revenue": {
                        "x": 40,
                        "y": 90,
                        "width": 220,
                        "height": 96,
                    }
                },
            )

            updated = json.loads(visual_path.read_text(encoding="utf-8"))
            self.assertEqual(updated_count, 1)
            self.assertEqual(
                {key: updated["position"][key] for key in ("x", "y", "width", "height")},
                {"x": 40, "y": 90, "width": 220, "height": 96},
            )
            self.assertEqual(updated["position"]["z"], 4)
            self.assertEqual(updated["position"]["tabOrder"], 2)
            self.assertEqual(
                updated["visual"]["query"]["queryState"]["Values"]["projections"][0][
                    "displayName"
                ],
                "Soma de Receita",
            )

    def test_save_page_positions_rejects_visuals_outside_page_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            _, report_dir = self._create_project(Path(temp_dir))
            visual_path = (
                report_dir
                / "definition"
                / "pages"
                / "Page1"
                / "visuals"
                / "pieChart_share"
                / "visual.json"
            )
            original_content = visual_path.read_text(encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "limites da página"):
                save_page_visual_positions(
                    report_dir,
                    "Page1",
                    {
                        "pieChart_share": {
                            "x": 700,
                            "y": 180,
                            "width": 200,
                            "height": 200,
                        }
                    },
                )

            self.assertEqual(
                visual_path.read_text(encoding="utf-8"),
                original_content,
            )

    def test_save_multiple_pages_validates_before_writing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            _, report_dir = self._create_project(Path(temp_dir))
            pages_root = report_dir / "definition" / "pages"
            shutil.copytree(pages_root / "Page1", pages_root / "Page2")
            page2_path = pages_root / "Page2" / "page.json"
            page2 = json.loads(page2_path.read_text(encoding="utf-8"))
            page2["displayName"] = "Detalhes"
            page2_path.write_text(json.dumps(page2), encoding="utf-8")
            first_visual_path = (
                pages_root / "Page1" / "visuals" / "cardVisual_revenue" / "visual.json"
            )
            original_content = first_visual_path.read_text(encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "limites da página"):
                save_pages_visual_positions(
                    report_dir,
                    {
                        "Page1": {
                            "cardVisual_revenue": {
                                "x": 40,
                                "y": 80,
                                "width": 200,
                                "height": 80,
                            }
                        },
                        "Page2": {
                            "cardVisual_revenue": {
                                "x": 700,
                                "y": 80,
                                "width": 200,
                                "height": 80,
                            }
                        },
                    },
                )

            self.assertEqual(first_visual_path.read_text(encoding="utf-8"), original_content)

    def test_studio_save_does_not_mutate_mounted_component_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_path, report_dir = self._create_project(Path(temp_dir))
            app = AppTest.from_file(
                str(Path(__file__).with_name("app.py")),
                default_timeout=20,
            )
            app.session_state["pbip_path"] = str(project_path)
            app.run(timeout=20)
            self.assertFalse(app.exception, app.exception)

            app.checkbox[0].uncheck().run(timeout=20)
            position_key = next(
                key
                for key in app.session_state.keys()
                if key.startswith("layout_canvas_") and key.endswith("_x")
            )
            initial_x = app.session_state[position_key]
            app.number_input(key=position_key).set_value(initial_x + 1).run(timeout=20)
            save_button = next(
                button for button in app.button if button.label.startswith("Salvar")
            )
            save_button.click().run(timeout=20)

            self.assertFalse(app.exception, app.exception)
            saved_visual = json.loads(
                (
                    report_dir
                    / "definition"
                    / "pages"
                    / "Page1"
                    / "visuals"
                    / "cardVisual_revenue"
                    / "visual.json"
                ).read_text(encoding="utf-8")
            )
            self.assertEqual(saved_visual["position"]["x"], initial_x + 1)

    def test_studio_imports_all_pages_as_draft_then_saves_them(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_path, report_dir = self._create_project(Path(temp_dir))
            pages_root = report_dir / "definition" / "pages"
            shutil.copytree(pages_root / "Page1", pages_root / "Page2")
            page2_path = pages_root / "Page2" / "page.json"
            page2 = json.loads(page2_path.read_text(encoding="utf-8"))
            page2["displayName"] = "Detalhes"
            page2_path.write_text(json.dumps(page2), encoding="utf-8")

            pages = project_summary(report_dir)
            positions_by_page = {
                page["id"]: {
                    visual["id"]: dict(visual["position"])
                    for visual in page["visuals"]
                }
                for page in pages
            }
            expected_x_by_page = {}
            for index, page in enumerate(pages):
                expected_x = 100 + 100 * index
                positions_by_page[page["id"]]["cardVisual_revenue"]["x"] = expected_x
                expected_x_by_page[page["id"]] = expected_x
            layout_json = json.dumps(
                build_layout_document(pages, positions_by_page, report_dir.name),
                ensure_ascii=False,
            ).encode("utf-8")
            original_positions = {
                page["id"]: json.loads(
                    (
                        pages_root
                        / page["id"]
                        / "visuals"
                        / "cardVisual_revenue"
                        / "visual.json"
                    ).read_text(encoding="utf-8")
                )["position"]["x"]
                for page in pages
            }

            app = AppTest.from_file(
                str(Path(__file__).with_name("app.py")),
                default_timeout=20,
            )
            app.session_state["pbip_path"] = str(project_path)
            app.run(timeout=20)
            self.assertFalse(app.exception, app.exception)
            app.checkbox[0].uncheck().run(timeout=20)
            app.file_uploader(key="layout_json_upload").upload(
                "edited-layout.json",
                layout_json,
            ).run(timeout=20)
            app.button(key="import_layout_json").click().run(timeout=20)

            self.assertFalse(app.exception, app.exception)
            self.assertTrue(app.success)
            for page_id, original_x in original_positions.items():
                visual_path = (
                    pages_root
                    / page_id
                    / "visuals"
                    / "cardVisual_revenue"
                    / "visual.json"
                )
                self.assertEqual(
                    json.loads(visual_path.read_text(encoding="utf-8"))["position"]["x"],
                    original_x,
                )

            app.button(key="save_all_positions").click().run(timeout=20)
            self.assertFalse(app.exception, app.exception)
            for page_id, expected_x in expected_x_by_page.items():
                visual_path = (
                    pages_root
                    / page_id
                    / "visuals"
                    / "cardVisual_revenue"
                    / "visual.json"
                )
                self.assertEqual(
                    json.loads(visual_path.read_text(encoding="utf-8"))["position"]["x"],
                    expected_x,
                )

    def test_align_visual_positions(self) -> None:
        positions = {
            "a": {"x": 20, "y": 30, "width": 100, "height": 50},
            "b": {"x": 200, "y": 80, "width": 120, "height": 60},
            "c": {"x": 400, "y": 20, "width": 80, "height": 40},
        }
        aligned = align_visual_positions(
            positions,
            ["a", "b", "c"],
            "top",
            1366,
            768,
        )
        self.assertEqual({aligned[key]["y"] for key in aligned}, {20})

    def test_distribute_visual_positions_horizontally(self) -> None:
        positions = {
            "a": {"x": 20, "y": 10, "width": 100, "height": 50},
            "b": {"x": 160, "y": 10, "width": 100, "height": 50},
            "c": {"x": 300, "y": 10, "width": 100, "height": 50},
        }
        distributed = distribute_visual_positions(
            positions,
            ["a", "b", "c"],
            "horizontal",
        )
        self.assertEqual(distributed["b"]["x"], 160)

    def test_match_visual_sizes(self) -> None:
        positions = {
            "a": {"x": 20, "y": 10, "width": 100, "height": 50},
            "b": {"x": 160, "y": 10, "width": 200, "height": 80},
        }
        matched = match_visual_sizes(positions, ["a", "b"], "both")
        self.assertEqual(matched["a"]["width"], 150)
        self.assertEqual(matched["b"]["width"], 150)
        self.assertEqual(matched["a"]["height"], 65)
        self.assertEqual(matched["b"]["height"], 65)

    def test_cyberpunk_palette_and_patterns_are_available(self) -> None:
        from layout_workbench import PALETTES, PATTERNS

        self.assertIn("cyberpunk_neon", PALETTES)
        self.assertIn("neon_grid", PATTERNS)
        self.assertIn("holografico", PATTERNS)

    def test_title_update_escapes_xml_and_backup_contains_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project_path, report_dir = self._create_project(Path(temp_dir))
            apply_design(
                report_dir,
                "azul_executivo",
                "executivo",
                "faixa_executiva",
                24,
                14,
            )
            update_report_title(report_dir, "Custos <2026>")
            backup = create_backup(report_dir, Path(temp_dir) / "backups")

            background = (
                report_dir
                / "StaticResources"
                / "RegisteredResources"
                / "FundoExecutivo.svg"
            ).read_text(encoding="utf-8")
            self.assertIn("Custos &lt;2026&gt;", background)
            self.assertTrue(backup.is_file())
            self.assertTrue(project_path.is_file())


if __name__ == "__main__":
    unittest.main()

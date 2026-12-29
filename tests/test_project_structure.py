import ast
import importlib
import inspect
import re
import unittest
from pathlib import Path

from pydantic import BaseModel as PydanticModel

from src.core.schema import BaseModel, PageQuery, PaginatedResponse

ROOT = Path(__file__).resolve().parents[1]


class ProjectStructureTests(unittest.TestCase):
    def test_retired_modules_have_no_sources_or_imports(self):
        for name in (
            "src/cli.py",
            "src/core/cursors.py",
            "src/settings/cursor_settings.py",
        ):
            self.assertFalse((ROOT / name).exists(), name)
        self.assertEqual(list((ROOT / "src/api/access").rglob("*.py")), [])

        retired = (
            "src.cli",
            "src.core.cursors",
            "src.settings.cursor_settings",
            "src.api.access",
        )
        for path in (ROOT / "src").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                modules = []
                if isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                elif isinstance(node, ast.Import):
                    modules = [name.name for name in node.names]
                for module in modules:
                    self.assertFalse(
                        any(
                            module == prefix or module.startswith(prefix + ".")
                            for prefix in retired
                        ),
                        f"Retired import in {path}",
                    )
                    self.assertFalse(
                        module == "scripts" or module.startswith("scripts."), str(path)
                    )

    def test_data_schemas_inherit_the_project_base_and_its_aliases(self):
        files = list((ROOT / "src/api").glob("*/domain/*.py"))
        files.append(ROOT / "src/core/schema/http.py")
        checked = 0
        for path in files:
            if path.name == "__init__.py":
                continue
            module_name = ".".join(path.relative_to(ROOT).with_suffix("").parts)
            module = importlib.import_module(module_name)
            for value in vars(module).values():
                if (
                    inspect.isclass(value)
                    and value.__module__ == module_name
                    and issubclass(value, PydanticModel)
                ):
                    self.assertTrue(issubclass(value, BaseModel), value.__name__)
                    self.assertIs(
                        value.model_config.get("alias_generator"),
                        BaseModel.model_config.get("alias_generator"),
                    )
                    checked += 1
        self.assertGreater(checked, 0)

    def test_shared_pagination_has_only_page_shows_items_and_total(self):
        self.assertEqual(set(PageQuery.model_fields), {"page", "shows"})
        self.assertEqual(set(PaginatedResponse.model_fields), {"items", "total"})
        settings = ROOT / "src/settings"
        for path in settings.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            self.assertFalse(
                any(
                    isinstance(node, ast.Constant) and node.value == "CURSOR_"
                    for node in ast.walk(tree)
                ),
                str(path),
            )

    def test_core_never_imports_api_components(self):
        for path in (ROOT / "src/core").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                    lineno = node.lineno
                elif isinstance(node, ast.Import):
                    modules = [n.name for n in node.names]
                    lineno = node.lineno
                else:
                    continue
                for module in modules:
                    self.assertFalse(
                        module == "src.api" or module.startswith("src.api."),
                        f"Core imports API in {path}:{lineno} ({module})",
                    )

    def test_daos_never_commit_directly(self):
        for path in (ROOT / "src/api").rglob("repository/*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.keyword)
                    and node.arg == "commit"
                    and isinstance(node.value, ast.Constant)
                    and node.value.value is True
                ):
                    self.fail(f"DAO passes commit=True in {path}:{node.lineno}")

    def test_no_wildcard_imports_or_blocking_sleep_in_async(self):
        for path in (ROOT / "src").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    self.assertFalse(
                        any(alias.name == "*" for alias in node.names),
                        f"Wildcard import in {path}:{node.lineno}",
                    )
                if isinstance(node, ast.AsyncFunctionDef):
                    for inner in ast.walk(node):
                        if (
                            isinstance(inner, ast.Call)
                            and isinstance(inner.func, ast.Attribute)
                            and isinstance(inner.func.value, ast.Name)
                            and inner.func.value.id == "time"
                            and inner.func.attr == "sleep"
                        ):
                            self.fail(
                                f"Blocking time.sleep in async def {path}:{inner.lineno}"
                            )

    def test_routes_declare_return_annotations(self):
        for path in (ROOT / "src/api").glob("*/infrastructure/*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.AsyncFunctionDef):
                    self.assertIsNotNone(
                        node.returns,
                        f"Endpoint missing return annotation in {path}:{node.lineno} ({node.name})",
                    )

    def test_type_suppression_ratchet(self):
        type_ignores = 0
        any_uses = 0
        casts = 0
        for path in (ROOT / "src").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            type_ignores += text.count("type: ignore")
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id == "Any":
                    any_uses += 1
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "cast"
                ):
                    casts += 1
        self.assertLessEqual(type_ignores, 4)
        self.assertLessEqual(any_uses, 17)
        self.assertLessEqual(casts, 11)

    def test_agents_md_links_resolve(self):
        agents_md = ROOT / "AGENTS.md"
        text = agents_md.read_text(encoding="utf-8")
        for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text):
            target = match.group(1).split("#", 1)[0]
            if not target or target.startswith(("http://", "https://", "mailto:")):
                continue
            self.assertTrue(
                (agents_md.parent / target).exists(),
                f"Broken link in AGENTS.md: {target}",
            )

    def test_routes_with_dict_return_declare_response_model_and_ratchet(self):
        dict_routes = 0
        for path in (ROOT / "src/api").glob("*/infrastructure/*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if not isinstance(node, ast.AsyncFunctionDef) or node.returns is None:
                    continue
                ret = ast.unparse(node.returns)
                if ret == "dict" or ret.startswith("dict["):
                    dict_routes += 1
                    has_response_model = any(
                        isinstance(dec, ast.Call)
                        and any(kw.arg == "response_model" for kw in dec.keywords)
                        for dec in node.decorator_list
                    )
                    self.assertTrue(
                        has_response_model,
                        f"Untyped dict route missing response_model in {path}:{node.lineno} ({node.name})",
                    )
        self.assertLessEqual(dict_routes, 18)


if __name__ == "__main__":
    unittest.main()

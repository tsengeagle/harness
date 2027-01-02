"""規則的樣板：每一個填好之後，用它自己的樣本測得過；不填就用不了。"""
import contextlib
import io
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "harness-core"))
import rule_check  # noqa: E402

TEMPLATES = os.path.join(ROOT, "rule-templates")


def templates():
    found = []
    for stack in sorted(os.listdir(TEMPLATES)):
        folder = os.path.join(TEMPLATES, stack)
        if os.path.isdir(folder):
            found.extend("%s/%s" % (stack, name) for name in sorted(os.listdir(folder)))
    return found


class RuleTemplatesTest(unittest.TestCase):
    def install(self, template, fill):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        repo = folder.name
        os.makedirs(os.path.join(repo, "law"))
        with open(os.path.join(repo, "law/manifest.txt"), "w", encoding="utf-8") as f:
            f.write("@decision-log law/decision-log.md\n")
        with open(os.path.join(repo, "law/decision-log.md"), "w", encoding="utf-8") as f:
            f.write("## D-001 甲\n")
        target = os.path.join(repo, "law/rules/R-01")
        shutil.copytree(os.path.join(TEMPLATES, template), target)
        if fill:
            path = os.path.join(target, "rule.yaml")
            with open(path, encoding="utf-8") as f:
                text = f.read()
            text = re.sub(r"(?m)^id: R-xx.*$", "id: R-01", text)
            text = re.sub(r"(?m)^sources: .*$", "sources: [D-001]", text)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = rule_check.main(["--repo", repo])
        return code, printed.getvalue()

    def test_there_are_templates_and_the_readme_lists_each(self):
        names = templates()
        self.assertGreaterEqual(len(names), 9)
        with open(os.path.join(TEMPLATES, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        for name in names:
            self.assertIn("`%s`" % name, readme)

    def test_every_filled_template_passes_its_own_samples(self):
        for name in templates():
            with self.subTest(template=name):
                code, out = self.install(name, fill=True)
                self.assertEqual(code, 0, out)
                self.assertIn("通過", out)
                self.assertNotIn("規則壞了", out)

    def test_a_template_copied_without_filling_is_refused(self):
        for name in templates():
            with self.subTest(template=name):
                code, out = self.install(name, fill=False)
                self.assertEqual(code, 1, out)
                self.assertIn("sources", out)

    def test_templates_named_by_the_directions_exist(self):
        import yaml
        with open(os.path.join(ROOT, "harness-core/directions.yaml"), encoding="utf-8") as f:
            catalog = yaml.safe_load(f)["directions"]
        named = [name for entry in catalog for name in entry.get("rule_templates", [])]
        self.assertEqual(sorted(named), templates())

    def test_principle_templates_named_by_the_directions_exist(self):
        """原則的樣板：方向寫的每一份都存在；每一份都有方向指到，說明也列了它。"""
        import yaml
        folder = os.path.join(ROOT, "principle-templates")
        with open(os.path.join(ROOT, "harness-core/directions.yaml"), encoding="utf-8") as f:
            catalog = yaml.safe_load(f)["directions"]
        named = [name for entry in catalog for name in entry.get("principle_templates", [])]
        found = sorted(name[:-3] for name in os.listdir(folder) if name.endswith(".md") and name != "README.md")
        self.assertEqual(sorted(named), found)
        with open(os.path.join(folder, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        for name in found:
            self.assertIn("`%s`" % name, readme)


if __name__ == "__main__":
    unittest.main()

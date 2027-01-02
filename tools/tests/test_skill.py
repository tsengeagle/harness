"""skill 的檔案：格式正確、連結指得到東西、提到的說明書章節存在。"""
import os
import re
import unittest

import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FILES = ["SKILL.md"] + sorted("skill/" + name for name in os.listdir(os.path.join(ROOT, "skill")))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class SkillTest(unittest.TestCase):
    def test_header(self):
        meta = yaml.safe_load(read("SKILL.md").split("---\n")[1])
        self.assertEqual(set(meta), {"name", "description"})
        self.assertEqual(meta["name"], "harness")
        self.assertLessEqual(len(meta["description"]), 1024)

    def test_links_exist(self):
        for rel in FILES + ["README.md"]:
            for target in re.findall(r"\]\(([^)#]+)[^)]*\)", read(rel)):
                if not target.startswith("http"):
                    path = os.path.join(ROOT, os.path.dirname(rel), target)
                    self.assertTrue(os.path.exists(path), "%s 連到不存在的 %s" % (rel, target))

    def test_every_part_is_linked_from_the_main_file(self):
        for rel in FILES[1:]:
            self.assertIn("(%s)" % rel, read("SKILL.md"))

    def test_handbook_chapters_exist(self):
        chapters = set(re.findall(r"(?m)^## (\d+)\.", read("handbook.md")))
        for rel in FILES:
            for number in re.findall(r"說明書第 (\d+) 章", read(rel)):
                self.assertIn(number, chapters, rel)

    def test_commands_name_real_files(self):
        for rel in FILES:
            for path in re.findall(r"(?:<harness>/)?((?:tools|harness-core)/\w+\.py)", read(rel)):
                self.assertTrue(os.path.exists(os.path.join(ROOT, path)), "%s 提到不存在的 %s" % (rel, path))

    def test_shared_folders_have_no_private_address(self):
        """harness-core 會複製到公開的專案，範例與 skill 也可能公開，都不能有內部的網址或主機。"""
        allowed = ("github.com", "example.com", "example.invalid")
        for folder in ("harness-core", "examples", "skill"):
            for base, _, names in os.walk(os.path.join(ROOT, folder)):
                for name in names:
                    if name.endswith((".md", ".py", ".yml", ".yaml", ".txt", ".json")):
                        path = os.path.join(base, name)
                        with open(path, encoding="utf-8") as f:
                            text = f.read()
                        hosts = re.findall(r"(?:https?://|git@)([\w.-]+)", text)
                        self.assertEqual([h for h in hosts if not h.endswith(allowed)], [], path)
                        self.assertNotRegex(text, r"\b(?:10|172|192)\.\d+\.\d+\.\d+\b", path)


if __name__ == "__main__":
    unittest.main()

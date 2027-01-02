"""GitLab 的主檔範本：該寫明的鍵都在，而且真的執行 law-check 的 script 會擋下該擋的。"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

CORE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TEMPLATE = os.path.join(CORE, "ci", "gitlab", "law-check.yml")
BASH = shutil.which("bash")

# 會影響結果的鍵。沒寫的話，MR 可以從自己的 .gitlab-ci.yml 補上
PINNED = {"stage", "image", "tags", "dependencies", "rules", "allow_failure", "interruptible", "timeout", "retry",
          "inherit", "variables", "hooks", "services", "cache", "before_script", "after_script", "script"}


def template():
    with open(TEMPLATE, encoding="utf-8") as f:
        return f.read()


class ShapeTest(unittest.TestCase):
    def setUp(self):
        self.doc = yaml.safe_load(template())

    def test_every_key_that_matters_is_pinned(self):
        self.assertEqual(PINNED - set(self.doc["law-pipeline"]), set())
        self.assertEqual((PINNED | {"parallel"}) - set(self.doc["law-check"]), set())
        self.assertNotIn("needs", self.doc["law-check"])

    def test_it_always_runs_and_always_blocks(self):
        for name in ("law-pipeline", "law-check"):
            job = self.doc[name]
            self.assertEqual(job["rules"], [{"when": "always"}])
            self.assertIs(job["allow_failure"], False)
            self.assertEqual(job["inherit"], {"default": False, "variables": False})
        self.assertEqual(self.doc["law-check"]["stage"], ".post")

    def test_script_reads_no_variable_from_outside(self):
        script = "\n".join(self.doc["law-check"]["script"])
        self.assertEqual(set(re.findall(r"\$\{?(\w+)", script)) - {"base", "head"}, set())


@unittest.skipUnless(BASH and os.name != "nt", "在 Linux 上執行範本的 script")
class ScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.origin, self.work = os.path.join(self.tmp, "origin.git"), os.path.join(self.tmp, "work")
        self.git(self.tmp, "init", "-q", "--bare", "-b", "main", self.origin)
        self.git(self.tmp, "clone", "-q", self.origin, self.work)
        self.git(self.work, "switch", "-q", "-c", "main")
        for key, value in (("user.name", "t"), ("user.email", "t@example.invalid")):
            self.git(self.work, "config", key, value)
        with open(os.path.join(CORE, "law_check.py"), encoding="utf-8") as f:
            checker = f.read()
        self.commit({"harness-core/law_check.py": checker, "src/a.txt": "1\n", "docs/log.md": "# 裁決\n\n## D-001 甲\n",
                     "law/manifest.txt": "@decision-log docs/log.md\n@amendments law/amendments/\n"
                                         "docs/log.md ruling\nlaw/ gate\nharness-core/ gate\n"})
        self.git(self.work, "push", "-q", "origin", "main")

    def git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    def commit(self, files):
        for rel, text in files.items():
            path = os.path.join(self.work, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        self.git(self.work, "add", "-A")
        self.git(self.work, "commit", "-q", "-m", "x")

    def run_job(self):
        script = "\n".join(yaml.safe_load(template().replace("__TARGET_BRANCH__", "main"))["law-check"]["script"])
        env = dict(os.environ, PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"])
        done = subprocess.run([BASH, "-c", script], cwd=self.work, env=env, capture_output=True, text=True, encoding="utf-8")
        return done.returncode, done.stdout + done.stderr

    def test_a_build_passes(self):
        self.git(self.work, "switch", "-q", "-c", "mr")
        self.commit({"src/a.txt": "2\n"})
        code, out = self.run_job()
        self.assertEqual(code, 0, out)

    def test_law_without_an_amendment_is_blocked(self):
        self.git(self.work, "switch", "-q", "-c", "mr")
        self.commit({"docs/log.md": "# 裁決\n\n## D-001 改掉\n"})
        code, out = self.run_job()
        self.assertEqual(code, 1, out)

    def test_the_branch_cannot_replace_the_checker_or_the_manifest(self):
        self.git(self.work, "switch", "-q", "-c", "mr")
        self.commit({"harness-core/law_check.py": "print('通過')\n", "law/manifest.txt": "@amendments law/amendments/\n"})
        code, out = self.run_job()
        self.assertEqual(code, 1, out)

    def test_the_target_branch_is_compared_with_what_it_was_before(self):
        self.commit({"docs/log.md": "# 裁決\n\n## D-001 改掉\n"})
        self.git(self.work, "push", "-q", "origin", "main")
        code, out = self.run_job()
        self.assertEqual(code, 1, out)

    def test_a_target_without_the_checker_does_not_pass(self):
        self.git(self.work, "rm", "-q", "harness-core/law_check.py")
        self.git(self.work, "commit", "-q", "-m", "x")
        self.git(self.work, "push", "-q", "origin", "main")
        self.git(self.work, "switch", "-q", "-c", "mr")
        self.commit({"src/a.txt": "2\n"})
        code, out = self.run_job()
        self.assertEqual(code, 2, out)


if __name__ == "__main__":
    unittest.main()

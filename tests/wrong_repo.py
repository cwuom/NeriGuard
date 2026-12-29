"""A small shop in Java or Python with tests that really run, for the experiment with wrong answers."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from neriguard import cli


JAVA = shutil.which("javac") and shutil.which("java") and subprocess.run(["javac", "-version"], capture_output=True).returncode == 0
# Compiles everything with javac and calls whatever is marked with @Test
TOOL = '''import pathlib, shutil, subprocess, sys
out = pathlib.Path("out")
shutil.rmtree(out, ignore_errors=True)
out.mkdir()
sources = sorted(map(str, pathlib.Path("src").rglob("*.java")))
done = subprocess.run(["javac", "-nowarn", "-d", str(out), *sources], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
print(done.stdout)
if done.returncode:
    sys.exit(done.returncode)
classes = [name.removeprefix("src/test/java/").removesuffix(".java").replace("/", ".") for name in sys.argv[1:]]
sys.exit(subprocess.run(["java", "-cp", str(out), "-XX:TieredStopAtLevel=1", "org.junit.Run", *classes]).returncode)
'''
JUNIT = {
    "Test": "import java.lang.annotation.*; @Retention(RetentionPolicy.RUNTIME) public @interface Test { }",
    "Before": "import java.lang.annotation.*; @Retention(RetentionPolicy.RUNTIME) public @interface Before { }",
    "Skipped": "public class Skipped extends RuntimeException { }",
    "Assume": "public class Assume { public static void assumeTrue(boolean right) { if (!right) throw new Skipped(); } }",
    "Assert": '''import java.util.Objects;
public class Assert {
    public interface Block { void run() throws Throwable; }
    public static void assertEquals(Object one, Object other) { if (!Objects.equals(one, other)) throw new AssertionError(one + " is not " + other); }
    public static void assertTrue(boolean right) { if (!right) throw new AssertionError("not true"); }
    public static void assertFalse(boolean right) { assertTrue(!right); }
    public static void assertNull(Object one) { assertEquals(null, one); }
    public static void assertNotNull(Object one) { if (one == null) throw new AssertionError("null"); }
    public static void assertThrows(Class<? extends Throwable> type, Block block) {
        try { block.run(); } catch (Throwable error) { if (type.isInstance(error)) return; throw new AssertionError(error); }
        throw new AssertionError("nothing thrown");
    }
}''',
    "Run": '''import java.lang.reflect.*;
import java.nio.file.*;
public class Run {
    public static void main(String[] names) throws Exception {
        StringBuilder said = new StringBuilder("<testsuite>");
        boolean failed = false;
        for (String name : names) {
            Class<?> type = Class.forName(name);
            for (Method test : type.getDeclaredMethods()) {
                if (test.getAnnotation(Test.class) == null) continue;
                String problem = "";
                try {
                    Constructor<?> make = type.getDeclaredConstructor();
                    make.setAccessible(true);
                    Object one = make.newInstance();
                    for (Method first : type.getDeclaredMethods()) if (first.getAnnotation(Before.class) != null) { first.setAccessible(true); first.invoke(one); }
                    test.setAccessible(true);
                    test.invoke(one);
                } catch (InvocationTargetException error) {
                    boolean skipped = error.getCause() instanceof Skipped;
                    problem = skipped ? "<skipped/>" : "<failure message='" + error.getCause().toString().replaceAll("[<>&'\\"]", " ") + "'/>";
                    failed |= !skipped;
                }
                said.append("<testcase classname='" + name + "' name='" + test.getName() + "'>" + problem + "</testcase>");
            }
        }
        Files.writeString(Path.of("out/report.xml"), said + "</testsuite>");
        System.exit(failed ? 1 : 0);
    }
}'''}
STRICT = '\n[rules]\nindifferent = "decide"\nnever-asked = "decide"\n'
PLAIN = f'[[verify.runner]]\nkind = "command"\nname = "java"\ncommand = [{json.dumps(sys.executable)}, "tool.py", "{{files}}"]\nreport = "out/report.xml"\n'
SETTINGS = PLAIN + STRICT
CODE, TEST = "src/main/java/shop/{}.java", "src/test/java/shop/{}.java"


def java_test(name, body, more="", imports="import static org.junit.Assert.*;\n"):
    return f"package shop;\nimport java.util.*;\nimport org.junit.*;\n{imports}\npublic class {name} {{\n{more}\n    @Test public void asks() throws Throwable {{\n        {body}\n    }}\n}}\n"


class Shop(unittest.TestCase):
    """Judges changes in a real checkout."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve() / "checkout"
        self.root.mkdir()
        self.git("init", "-q", "-b", "base")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.org", *arguments], check=True, capture_output=True, text=True).stdout

    def commit(self, files):
        for path, text in files.items():
            target = self.root / path
            if text is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "change")

    def judge(self, before, after, title="test: more tests", more=()):
        """Return (exit code, {kind: tests} of the experiment); everything else is in self.document."""
        self.commit(before)
        self.git("checkout", "-qB", "change")
        self.commit(after)
        output = self.root.parent / "out.json"
        code = self.verify("--title", title, "--json", str(output), "--logs", str(self.root.parent / "logs"), *more)
        self.assertEqual("", self.git("status", "--porcelain"), "the checkout was not put back")
        self.document = json.loads(output.read_text(encoding="utf-8"))
        self.asked = self.document["wrong_answers"]
        return code, {one["kind"]: one["tests"] for one in self.document["evidence"] if one["kind"] in ("indifferent", "never-asked", "indifferent-listed")}

    def verify(self, *arguments):
        with redirect_stdout(io.StringIO()) as printed, redirect_stderr(printed), patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": "", "GITHUB_ACTIONS": ""}):
            code = cli.main(["verify", "--root", str(self.root), "--base", "base", *arguments])
        self.printed = printed.getvalue()
        return code

    def plan(self, *arguments):
        self.verify("--plan", *arguments)
        return self.printed

    def java(self, code, tests, old=None, files=None, **more):
        """Judge new test classes, given as {name: source}, for these classes of the code. old holds tests that were there before, files anything else."""
        shared = {f"src/test/java/org/junit/{name}.java": f"package org.junit;\n{text}\n" for name, text in JUNIT.items()}
        before = {"neriguard.toml": SETTINGS, "tool.py": TOOL, ".gitignore": "out/\n", **shared, **{CODE.format(name): text for name, text in code.items()}, **{TEST.format(name): text for name, text in (old or {}).items()}, **(files or {})}
        return self.judge(before, {TEST.format(name): text for name, text in tests.items()}, **more)


# Runs every function and method named test_... of these files
PYTHON_TOOL = '''import asyncio, importlib.util, inspect, pathlib, sys, traceback
from xml.sax.saxutils import quoteattr
class Skipped(Exception): pass
sys.path[:0] = ["src", "."]
said, failed = [], False
for path in sys.argv[1:]:
    spec = importlib.util.spec_from_file_location(pathlib.Path(path).stem, str(pathlib.Path(path).resolve()))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    homes = [("", module), *((name, one) for name, one in vars(module).items() if inspect.isclass(one) and name.startswith("Test"))]
    for scope, home in homes:
        for name, test in list(vars(home).items()):
            if not name.startswith("test_"):
                continue
            problem, given = "", [home()] if scope else []
            try:
                done = test(*given)
                if inspect.iscoroutine(done):
                    asyncio.run(done)
            except BaseException as error:
                skipped = type(error).__name__ == "Skipped"
                failed |= not skipped
                problem = "<skipped/>" if skipped else f"<failure message={quoteattr(repr(error))}/>"
            said.append(f"<testcase classname={quoteattr('.'.join(filter(None, (path.removesuffix('.py').replace('/', '.'), scope))))} name={quoteattr(name)}>{problem}</testcase>")
pathlib.Path("out").mkdir(exist_ok=True)
pathlib.Path("out/report.xml").write_text(f"<testsuite>{''.join(said)}</testsuite>")
sys.exit(failed)
'''
PYTHON_SETTINGS = f'[[verify.runner]]\nkind = "command"\nname = "python"\ncommand = [{json.dumps(sys.executable)}, "tool.py", "{{files}}"]\nreport = "out/report.xml"\n{STRICT}'


class PythonShop(Shop):
    def python(self, code, tests, old=None, **more):
        """Judge new test files, given as {path: text}, for these files of the code."""
        return self.judge({"neriguard.toml": PYTHON_SETTINGS, "tool.py": PYTHON_TOOL, ".gitignore": "out/\n__pycache__/\n", **code, **(old or {})}, tests, **more)


KOTLINC = os.environ.get("KOTLINC") or shutil.which("kotlinc")
# Homebrew puts a script of its own in front of the compiler, and the libraries are beside the real one
STDLIB = next((str(jar) for folder in ("lib", "libexec/lib") if (jar := Path(KOTLINC).resolve().parents[1] / folder / "kotlin-stdlib.jar").is_file()), "") if KOTLINC else ""
KOTLIN_TOOL = f'''import os, pathlib, shutil, subprocess, sys
out = pathlib.Path("out")
shutil.rmtree(out, ignore_errors=True)
out.mkdir()
java, kotlin = (sorted(map(str, pathlib.Path("src").rglob(ending))) for ending in ("*.java", "*.kt"))
where = os.pathsep.join([str(out), {STDLIB!r}])
for command in ([{KOTLINC!r}, "-nowarn", "-jvm-target", "11", "-d", str(out), *java, *kotlin], ["javac", "-nowarn", "--release", "11", "-cp", where, "-d", str(out), *java]):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(done.stdout)
    if done.returncode:
        sys.exit(done.returncode)
sys.exit(subprocess.run(["java", "-cp", where, "-XX:TieredStopAtLevel=1", "org.junit.Run", *(f"shop.{{pathlib.Path(name).stem}}" for name in sys.argv[1:])]).returncode)
'''


@unittest.skipUnless(JAVA and STDLIB, "needs a JDK and kotlinc with its library")
class KotlinShop(Shop):
    def kotlin(self, code, tests, **more):
        """Judge new test files, given as {name: text}, for these files of the code."""
        shared = {f"src/test/java/org/junit/{name}.java": f"package org.junit;\n{text}\n" for name, text in JUNIT.items()}
        return self.judge({"neriguard.toml": SETTINGS, "tool.py": KOTLIN_TOOL, ".gitignore": "out/\n", **shared, **{f"src/main/kotlin/shop/{name}.kt": text for name, text in code.items()}},
                          {f"src/test/kotlin/shop/{name}.kt": text for name, text in tests.items()}, **more)

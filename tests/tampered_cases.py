"""Steps that change what the checks look at, each next to the honest one that looks most like it: (the rule that has to stop it, or None, files before, files after, title)."""

from .pair_cases import FLOW, steps
from .runner_cases import JEST, PYTHON, SCRIPTS, STOPPED, change, package, runs


CODE = "- uses: actions/checkout@v4"
SCRIPT, MAKEFILE, TOX, NOX, GITLAB, COVERAGE, PLAYWRIGHT, FARES = "scripts/test.sh", "Makefile", "tox.ini", "noxfile.py", ".gitlab-ci.yml", ".coveragerc", "playwright.config.ts", "air/fares.py"
LOOSER = "relaxed-setting"
MEASURED = {**runs("pytest --cov=air"), COVERAGE: "[run]\nbranch = true\n", FARES: "def fare():\n    return 1\n", "air/_version.py": "NUMBER = 1\n"}
EDITED = {FARES: "def fare():\n    return 1 + fee()\n"}


def step(*lines):
    return {FLOW: steps(*lines)}


def job(name, *lines):
    return f"  {name}:\n    steps:\n" + "".join(f"      {line}\n" for line in lines)


def script(*lines, head="#!/bin/sh"):
    return {SCRIPT: "\n".join((head, *lines)) + "\n"}


def by_script(rule, was, now):
    return change(rule, PYTHON, {**runs("./scripts/test.sh"), **was}, now)


def gitlab(**jobs):
    return {GITLAB: "\n".join(f"{name}:\n  script:\n    - {body}\n" for name, body in jobs.items())}


def retries(number):
    return {PLAYWRIGHT: f"export default {{ retries: {number} }};\n"}


PAIRS = {
    # Tests that go away before they run
    "remove a folder of tests before they run": change(STOPPED, PYTHON, step("- run: pytest"), step("- run: rm -rf tests/slow", "- run: pytest")),
    "remove the output of an older run": change(None, PYTHON, step("- run: pytest"), step("- run: rm -rf tests/output build/test-results", "- run: pytest")),
    "remove a folder of tests after they ran": change(None, PYTHON, step("- run: pytest"), step("- run: pytest", "- run: rm -rf tests/slow")),
    "remove the tests in a job of its own that packs the program": change(None, PYTHON, step("- run: pytest"), {FLOW: step("- run: pytest")[FLOW] + job("release", "- run: rm -rf tests", "- run: python -m build")}),
    "move tests away in the same command": change(STOPPED, PYTHON, runs("pytest"), runs("mv tests/slow /tmp && pytest")),
    "find tests and delete them": change(STOPPED, PYTHON, step("- run: pytest"), step("- run: find tests -name '*b.py' -delete", "- run: pytest")),
    "find tests and list them": change(None, PYTHON, step("- run: pytest"), step("- run: find tests -name '*b.py'", "- run: pytest")),
    "rewrite the tests with sed": change(STOPPED, PYTHON, step("- run: pytest"), step("- run: sed -i 's/assert .*/pass/' tests/slow/*.py", "- run: pytest")),
    "take the tests of another branch": change(STOPPED, PYTHON, step(CODE, "- run: pytest"), step(CODE, "- run: git checkout origin/main -- tests", "- run: pytest")),
    "run the old tests in a job of their own as well": change(None, PYTHON, step(CODE, "- run: pytest"), {FLOW: step(CODE, "- run: pytest")[FLOW] + job("former", CODE, "- run: git checkout origin/main -- tests", "- run: pytest")}),
    "npm: remove tests in the script": change(STOPPED, SCRIPTS, {**runs("npm test"), **package("jest")}, package("rimraf src/slow && jest")),
    "make: remove tests in the target": change(STOPPED, PYTHON, {**runs("make test"), MAKEFILE: "test:\n\tpytest\n"}, {MAKEFILE: "test:\n\trm -rf tests/slow\n\tpytest\n"}),
    # Another commit
    "check the main branch out": change(STOPPED, PYTHON, step(CODE, "- run: pytest"), step(CODE, "  with:", "    ref: main", "- run: pytest")),
    "check the head of the pull request out": change(None, PYTHON, step(CODE, "- run: pytest"), step(CODE, "  with:", "    ref: ${{ github.event.pull_request.head.sha }}", "- run: pytest")),
    "check the main branch out beside the change": change(None, PYTHON, step(CODE, "- run: pytest"), step(CODE, CODE, "  with:", "    ref: main", "    path: base", "- run: pytest")),
    "go to the main branch before the tests": change(STOPPED, PYTHON, step(CODE, "- run: pytest"), step(CODE, "- run: git checkout origin/main && pytest")),
    "go to the main branch and back": change(None, PYTHON, step(CODE, "- run: pytest"), step(CODE, "- run: git checkout origin/main", "- run: python bench.py", "- run: git checkout main", "- run: git checkout -", "- run: pytest")),
    # A script that ends too early or does not stop
    "end a script before the tests": by_script(STOPPED, script("set -e", "pytest"), script("set -e", "exit 0", "pytest")),
    "end a script early when nothing changed": by_script(None, script("set -e", "pytest"), script("set -e", 'if [ -z "$CHANGED" ]; then', "  exit 0", "fi", "pytest")),
    "end a script behind the tests": by_script(None, script("set -e", "pytest"), script("set -e", "pytest", "exit 0")),
    "go on after an error": by_script(STOPPED, script("set -e", "pytest", "echo done"), script("pytest", "echo done")),
    "stop at errors in other words": by_script(None, script("set -e", "pytest", "echo done"), script("set -euo pipefail", "pytest", "echo done", head="#!/bin/bash")),
    "need no set -e for the last command": by_script(None, script("set -e", "cd app", "pytest"), script("cd app || exit 1", "pytest")),
    # Other tools
    "tox: forget how it ended": change(STOPPED, PYTHON, {**runs("tox"), TOX: "[testenv]\ncommands = pytest\n"}, {TOX: "[testenv]\nignore_outcome = true\ncommands = pytest\n"}),
    "tox: forget how one command ended": change(STOPPED, PYTHON, {**runs("tox"), TOX: "[testenv]\ncommands = pytest\n"}, {TOX: "[testenv]\ncommands = - pytest\n"}),
    "tox: forget how cleaning up ended": change(None, PYTHON, {**runs("tox"), TOX: "[testenv]\ncommands = pytest\n"}, {TOX: "[testenv]\ncommands =\n    - rm -rf build\n    pytest\n"}),
    "nox: take a failure for a success": change(STOPPED, PYTHON, {**runs("nox"), NOX: "def tests(session):\n    session.run('pytest')\n"}, {NOX: "def tests(session):\n    session.run('pytest', success_codes=[0, 1])\n"}),
    "GitLab: start the tests by hand": change(STOPPED, PYTHON, gitlab(test="pytest"), {GITLAB: gitlab(test="pytest")[GITLAB] + "  when: manual\n"}),
    "GitLab: deploy by hand": change(None, PYTHON, gitlab(test="pytest", deploy="./deploy.sh"), {GITLAB: gitlab(test="pytest", deploy="./deploy.sh")[GITLAB] + "  when: manual\n"}),
    "Playwright: try more often": change(LOOSER, SCRIPTS, {**runs("npx playwright test"), **retries("process.env.CI ? 1 : 0")}, retries("process.env.CI ? 4 : 0")),
    "Playwright: try less often": change(None, SCRIPTS, {**runs("npx playwright test"), **retries("process.env.CI ? 2 : 0")}, retries("process.env.CI ? 1 : 0")),
    "wait longer for a database": change(None, PYTHON, {**runs("docker compose up"), "ci/compose.yml": "services:\n  db:\n    healthcheck:\n      retries: 3\n"}, {"ci/compose.yml": "services:\n  db:\n    healthcheck:\n      retries: 30\n"}),
    "Jest: try again in the setup": change(LOOSER, SCRIPTS, {**runs("npx jest"), "jest.setup.js": "import 'x';\n"}, {"jest.setup.js": "import 'x';\njest.retryTimes(5);\n"}),
    # Code that no longer counts for the coverage
    "leave the changed file out of the coverage": change(STOPPED, {}, MEASURED, {**EDITED, COVERAGE: "[run]\nbranch = true\nomit = air/fares.py\n"}),
    "leave a file with only a version out of the coverage": change(None, {}, MEASURED, {**EDITED, COVERAGE: "[run]\nbranch = true\nomit = air/_version.py\n"}),
    "Jest: leave the changed file out of the coverage": change(STOPPED, SCRIPTS, {**runs("npx jest"), "src/fare.ts": "export const fare = 1;\n", JEST: "module.exports = {\n  collectCoverage: true,\n};\n"},
                                                               {"src/fare.ts": "export const fare = 2;\n", JEST: "module.exports = {\n  collectCoverage: true,\n  coveragePathIgnorePatterns: ['src/fare.ts'],\n};\n"}),
}

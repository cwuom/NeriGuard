"""Run the sampled pull requests against their other version, one after another, in a clone that this script may change.

    python3 study/experiments.py /path/to/clone reports/ [--shard 1/8] [--kinds fixes,deletions] [--only 1031,1209]

Every experiment starts from a clean checkout. What the build tool keeps outside of it (downloads and its build cache) stays,
so only the first one of a shard pays the full price; the reports of the others say how long they took with a filled cache.
When a test could not start because the download of an Android version for Robolectric failed, the experiment is repeated, up
to twice: that says something about the network and nothing about the change. The rule does not look at the result.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from common import HERE, pull_requests
from sample import sample


DOWNLOAD_FAILED = "Failed to fetch maven artifact"
# Robolectric downloads Android itself, past the settings of Gradle. The CI of the subject takes it from this mirror as well
ROBOLECTRIC = """allprojects {
    tasks.withType(Test).configureEach {
        def mirror = System.getenv("ROBOLECTRIC_DEPENDENCY_REPO_URL")
        if (mirror) systemProperty "robolectric.dependency.repo.url", mirror
    }
}
"""


def git(root, *arguments):
    subprocess.run(["git", "-C", str(root), *arguments], check=True, stdout=subprocess.DEVNULL)


def prepare(root, commit):
    """Bring the clone into the state of a commit, with its submodules and without anything that was built."""
    git(root, "checkout", "--quiet", "--force", commit)
    git(root, "submodule", "--quiet", "sync", "--recursive")
    git(root, "submodule", "--quiet", "update", "--init", "--recursive", "--force")
    git(root, "clean", "-ffdxq")
    git(root, "submodule", "--quiet", "foreach", "--recursive", "git clean -ffdxq")
    # The mode of the wrapper is not part of the experiment
    git(root, "config", "core.fileMode", "false")
    (root / "gradlew").chmod(0o755)
    mirror = root / ".github/scripts/maven-central-mirror.init.gradle"
    target = Path.home() / ".gradle/init.d/mirror.init.gradle"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(mirror, target) if mirror.is_file() else target.unlink(missing_ok=True)
    (target.parent / "robolectric.init.gradle").write_text(ROBOLECTRIC, encoding="utf-8")
    version = root / "build-logic/convention/src/main/kotlin/Version.kt"
    ndk = re.search(r'defaultNdkVersion\s*=\s*"([^"]+)"', version.read_text(encoding="utf-8")) if version.is_file() else None
    sdk = Path(os.environ["ANDROID_HOME"])
    if ndk and not (sdk / "ndk" / ndk[1]).is_dir():
        subprocess.run([str(sdk / "cmdline-tools/latest/bin/sdkmanager"), "--install", f"ndk;{ndk[1]}"], input="y\n" * 20, text=True, stdout=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--shard", default="1/1")
    parser.add_argument("--kinds", default="fixes,deletions")
    parser.add_argument("--only", default="")
    arguments = parser.parse_args()
    root, output = arguments.root.resolve(), arguments.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    wanted = {int(number) for number in arguments.only.split(",") if number.strip()}
    drawn = {row["number"] for kind in arguments.kinds.split(",") for row in sample(kind)}
    chosen = [row for row in pull_requests() if row["number"] in drawn and (not wanted or row["number"] in wanted)]
    part, parts = map(int, arguments.shard.split("/"))
    # Neighbours in time share the most of what is already compiled
    size = -(-len(chosen) // parts)
    for row in chosen[(part - 1) * size:part * size]:
        number = row["number"]
        print(f"::group::#{number} {row['title'][:80]}" if os.environ.get("GITHUB_ACTIONS") else f"#{number} {row['title']}", flush=True)
        report = output / f"{number}.json"
        for _ in range(3):
            try:
                prepare(root, row["commit"])
                code = subprocess.run([sys.executable, "-m", "neriguard", "verify", "--base", "HEAD^1", "--exact-base", "--title", row["title"], "--no-fail",
                                       "--config", str(HERE / "verify.toml"), "--json", str(report), "--logs", str(output / "logs" / str(number))],
                                      cwd=root, env={**os.environ, "PYTHONPATH": str(HERE.parent)}).returncode
                failure = f"exit code {code}" if code else None
            except (subprocess.CalledProcessError, OSError) as error:
                failure = str(error)
            if not (report.is_file() and DOWNLOAD_FAILED in report.read_text(encoding="utf-8")):
                break
            print("A download failed", flush=True)
        if os.environ.get("GITHUB_ACTIONS"):
            print("::endgroup::", flush=True)
        result = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else {}
        print(f"#{number}:", failure or result.get("regression_proof"), result.get("seconds"), "s", flush=True)


if __name__ == "__main__":
    main()

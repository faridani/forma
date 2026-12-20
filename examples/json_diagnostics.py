"""Read two expected CLI failures without creating files in the project."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main():
    with TemporaryDirectory() as folder:
        missing = Path(folder, "missing.forma")
        check = subprocess.run(
            [sys.executable, "-m", "forma", "check", "--json", str(missing)],
            capture_output=True,
            check=False,
        )
        report = json.loads(check.stdout)
        print("check", check.returncode, report["code"], Path(report["file"]).name)

    # Invalid UTF-8 on standard input. Lean source has exclusive use of stdout.
    verify = subprocess.run(
        [sys.executable, "-m", "forma", "verify", "--json", "--emit-lean", "-", "-"],
        input=b"\xff",
        capture_output=True,
        check=False,
    )
    report = json.loads(verify.stderr)
    print("verify", verify.returncode, report["code"], report["file"])


if __name__ == "__main__":
    main()

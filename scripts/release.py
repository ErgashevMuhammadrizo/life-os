"""Build the delivery ZIP from an explicit source allowlist."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = ("app", "migrations", "tests", "deploy", "scripts")
DOCUMENTS = (
    ".env.example",
    ".gitignore",
    "Makefile",
    "README_UZ.md",
    "KNOWN_ISSUES.md",
    "RELEASE_REPORT.md",
    "REQUIREMENTS_TRACEABILITY.md",
    "pyproject.toml",
    "requirements.in",
    "requirements.txt",
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    members = [ROOT / name for name in DOCUMENTS]
    for directory in DIRECTORIES:
        members.extend(
            path
            for path in (ROOT / directory).rglob("*")
            if path.is_file() and path.suffix in {".py", ".service"}
        )
    with ZipFile(args.output, "w", ZIP_DEFLATED) as archive:
        for path in sorted(members):
            if path.is_symlink():
                raise ValueError(f"Symlink: {path.name}")
            archive.write(path, Path("life-os") / path.relative_to(ROOT))
    with ZipFile(args.output) as archive:
        if failed := archive.testzip():
            raise ValueError(f"ZIP xatosi: {failed}")


if __name__ == "__main__":
    main()

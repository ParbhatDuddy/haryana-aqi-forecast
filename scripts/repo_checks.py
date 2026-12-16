"""Cross-platform repository hygiene checks for pre-commit without unsigned .exe shims."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

MAX_FILE_BYTES = 1_000_000
PRIVATE_KEY_RE = re.compile(r"-----BEGIN (?:RSA |DSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")
TEXT_EXTENSIONS = {
    ".py",
    ".yml",
    ".yaml",
    ".toml",
    ".md",
    ".json",
    ".txt",
    ".sh",
    ".env",
    ".example",
    ".gitignore",
    ".gitattributes",
}


def check_file(path: Path) -> list[str]:
    """Validate file size, YAML syntax, private-key absence, and text formatting."""
    errors: list[str] = []
    if not path.exists() or path.is_dir():
        return errors

    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        errors.append(f"{path}: file size {size} bytes exceeds {MAX_FILE_BYTES} bytes")
        return errors

    if size == 0:
        return errors

    is_text = path.suffix.lower() in TEXT_EXTENSIONS or path.name in {
        "Makefile",
        "LICENSE",
        ".gitignore",
        ".gitattributes",
        ".python-version",
    }
    if not is_text:
        return errors

    try:
        raw_text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return errors

    if PRIVATE_KEY_RE.search(raw_text):
        errors.append(f"{path}: potential private key header detected")

    if path.suffix.lower() in {".yml", ".yaml"}:
        try:
            list(yaml.safe_load_all(raw_text))
        except yaml.YAMLError as exc:
            errors.append(f"{path}: invalid YAML ({exc})")

    if not raw_text.endswith("\n"):
        errors.append(f"{path}: missing trailing newline")

    for line_no, line in enumerate(raw_text.splitlines(), start=1):
        if line.rstrip(" \t") != line:
            errors.append(f"{path}:{line_no}: trailing whitespace")
            break

    return errors


def main(argv: list[str]) -> int:
    """Run hygiene checks across all file paths passed by pre-commit."""
    all_errors: list[str] = []
    for raw_path in argv:
        all_errors.extend(check_file(Path(raw_path)))

    if all_errors:
        for err in all_errors:
            print(err, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

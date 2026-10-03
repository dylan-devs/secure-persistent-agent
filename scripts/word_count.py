import sys
from pathlib import Path


def main():
    if len(sys.argv) != 2:
        print(f"Usage: python {Path(sys.argv[0]).name} <file_path>")
        sys.exit(1)

    file_path = Path(sys.argv[1])

    if not file_path.is_file():
        print(f"Error: file not found: {file_path}")
        sys.exit(1)

    text = file_path.read_text(encoding="utf-8")
    word_count = len(text.split())

    print(f"Word count: {word_count}")


if __name__ == "__main__":
    main()
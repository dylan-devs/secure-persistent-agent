from __future__ import annotations

import argparse
import subprocess
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the default tool-runner Docker image.")
    parser.add_argument(
        "--image",
        default="secure-persistent-agent-tool-runner:latest",
        help="Docker image tag to produce.",
    )
    parser.add_argument(
        "--dockerfile",
        default="Dockerfile.tool-runner",
        help="Path to Dockerfile used to build the runner image.",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    command = [
        "docker",
        "build",
        "-t",
        args.image,
        "-f",
        str((repo_root / args.dockerfile).resolve()),
        str(repo_root),
    ]
    subprocess.run(command, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Project task runner for common operations."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.resolve()
BUILD_DIR = PROJECT_ROOT / "build"


def find_msvc_link():
    """Find MSVC link.exe path to avoid Git's link.exe."""
    import glob
    patterns = [
        r"C:\Program Files\Microsoft Visual Studio\*\*\VC\Tools\MSVC\*\bin\Hostx64\x64\link.exe",
        r"C:\Program Files (x86)\Microsoft Visual Studio\*\*\VC\Tools\MSVC\*\bin\Hostx64\x64\link.exe",
    ]
    for pattern in patterns:
        matches = glob.glob(pattern)
        if matches:
            return Path(matches[-1]).parent  # Return directory, use newest version
    return None


def get_env_with_msvc_first():
    """Return environment with MSVC tools first in PATH."""
    env = os.environ.copy()
    if sys.platform == "win32":
        msvc_dir = find_msvc_link()
        if msvc_dir:
            env["PATH"] = str(msvc_dir) + os.pathsep + env.get("PATH", "")
    return env


def run(cmd, **kwargs):
    """Run a command with project environment."""
    print(f"+ {' '.join(cmd)}")
    kwargs.setdefault("cwd", PROJECT_ROOT)
    kwargs.setdefault("env", get_env_with_msvc_first())
    return subprocess.run(cmd, **kwargs)


def cmd_build(args):
    """Build the project."""
    setup_args = ["meson", "setup", str(BUILD_DIR)]
    if args.wipe:
        setup_args.append("--wipe")
    if args.release:
        setup_args.extend(["--buildtype", "release"])

    # Setup if needed or requested
    if args.wipe or not (BUILD_DIR / "build.ninja").exists():
        result = run(setup_args)
        if result.returncode != 0:
            return result.returncode

    # Compile
    compile_args = ["meson", "compile", "-C", str(BUILD_DIR)]
    if args.verbose:
        compile_args.append("-v")

    result = run(compile_args)
    return result.returncode


def main():
    parser = argparse.ArgumentParser(
        prog="please",
        description="Project task runner",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # build command
    build_parser = subparsers.add_parser("build", help="Build the project")
    build_parser.add_argument("--wipe", action="store_true", help="Wipe and reconfigure build directory")
    build_parser.add_argument("--release", action="store_true", help="Build in release mode")
    build_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    build_parser.set_defaults(func=cmd_build)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()

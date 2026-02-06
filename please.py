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
    # Run Ruff on epic first (format, then lint in check mode)
    epic_dir = PROJECT_ROOT / "tools" / "epic"
    if epic_dir.exists():
        print("=== Ruff format (epic) ===")
        result = run(["ruff", "format", str(epic_dir)])
        if result.returncode != 0:
            return result.returncode

        print("=== Ruff check (epic) ===")
        result = run(["ruff", "check", str(epic_dir)])
        if result.returncode != 0:
            return result.returncode

        print("=== Mypy (epic) ===")
        result = run(["mypy", str(epic_dir), "--exclude", "selftest_fixtures"])
        if result.returncode != 0:
            return result.returncode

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


def cmd_test(args):
    """Run tests."""
    import tempfile

    # Define available tests
    # C++ tests require build directory
    cpp_tests = {
        "doctest": {"exe": "doctest_runner", "needs_testdb": False},
    }
    # Python tests
    python_tests = ["pytest"]
    all_tests = list(cpp_tests.keys()) + python_tests

    # Handle --list
    if args.list:
        print("Available tests:")
        for name in all_tests:
            print(f"  {name}")
        return 0

    # Determine which tests to run
    if args.filter:
        if args.filter not in all_tests:
            print(f"Unknown test: {args.filter}")
            print(f"Available: {', '.join(all_tests)}")
            return 1
        run_cpp = {k: v for k, v in cpp_tests.items() if k == args.filter}
        run_python = [t for t in python_tests if t == args.filter]
    else:
        run_cpp = cpp_tests
        run_python = python_tests

    failed = []
    passed = []

    # Run pytest if requested
    if "pytest" in run_python:
        epic_dir = PROJECT_ROOT / "tools" / "epic"
        if epic_dir.exists():
            pytest_args = ["pytest", str(epic_dir / "tests")]
            if args.verbose:
                pytest_args.append("-v")
            else:
                pytest_args.append("-q")

            result = run(pytest_args)
            if result.returncode == 0:
                passed.append("pytest")
                print("PASS pytest")
            else:
                failed.append("pytest")
                print(f"FAIL pytest (exit code {result.returncode})")

    # Run C++ tests (require build directory)
    if run_cpp:
        if not (BUILD_DIR / "build.ninja").exists():
            print("Build directory not found. Run 'please build' first.")
            if not run_python:  # Only fail if no Python tests were run
                return 1
        else:
            exe_suffix = ".exe" if sys.platform == "win32" else ""

            for name, info in run_cpp.items():
                exe_path = BUILD_DIR / (info["exe"] + exe_suffix)
                if not exe_path.exists():
                    print(f"SKIP {name}: {exe_path} not found")
                    continue

                output_shown = False
                if info["needs_testdb"]:
                    # Legacy tests need a testdb directory in their working directory
                    with tempfile.TemporaryDirectory(prefix=f"fds_{name}_") as temp_dir:
                        testdb_dir = Path(temp_dir) / "testdb"
                        testdb_dir.mkdir()
                        result = subprocess.run(
                            [str(exe_path)],
                            cwd=temp_dir,
                            env=get_env_with_msvc_first(),
                            capture_output=not args.verbose,
                        )
                else:
                    # For doctest, capture output to show summary with test counts
                    result = subprocess.run(
                        [str(exe_path)],
                        cwd=BUILD_DIR,
                        env=get_env_with_msvc_first(),
                        capture_output=True,
                    )
                    # Filter to show only [doctest] summary lines (skip MESSAGE output and banner)
                    for stream in (result.stdout, result.stderr):
                        if stream:
                            for line in stream.decode(errors="replace").splitlines():
                                if line.startswith("[doctest]") and ("test cases:" in line or "assertions:" in line or "Status:" in line):
                                    print(line)
                                    output_shown = True

                if result.returncode == 0:
                    passed.append(name)
                    print(f"PASS {name}")
                else:
                    failed.append(name)
                    print(f"FAIL {name} (exit code {result.returncode})")
                    if not output_shown and not args.verbose:
                        if result.stdout:
                            print(result.stdout.decode(errors="replace"))
                        if result.stderr:
                            print(result.stderr.decode(errors="replace"))

    # Summary
    print(f"\nPassed: {len(passed)}, Failed: {len(failed)}")
    return 1 if failed else 0


def cmd_lint(args):
    """Run clang-tidy linter."""
    import json

    compile_commands = BUILD_DIR / "compile_commands.json"
    if not compile_commands.exists():
        print("compile_commands.json not found. Run 'please build' first.")
        return 1

    # Get source files from compile_commands.json (only lint what we build)
    with open(compile_commands) as f:
        commands = json.load(f)
    # Resolve paths relative to build directory
    sources = sorted(set((BUILD_DIR / cmd["file"]).resolve() for cmd in commands))

    if not sources:
        print("No source files found in compile_commands.json.")
        return 1

    lint_args = ["clang-tidy", "-p", str(BUILD_DIR)]
    # Suppress MSVC-specific command line args that clang doesn't understand
    lint_args.append("--extra-arg=-Wno-unused-command-line-argument")

    if args.fix:
        lint_args.append("--fix")

    lint_args.extend(str(s) for s in sources)

    result = run(lint_args)
    return result.returncode


def cmd_ruff(args):
    """Run Ruff formatter and linter on epic tool."""
    epic_dir = PROJECT_ROOT / "tools" / "epic"
    if not epic_dir.exists():
        print(f"epic directory not found: {epic_dir}")
        return 1

    # Format first
    print("=== Ruff format ===")
    format_args = ["ruff", "format"]
    if args.check:
        format_args.append("--check")
    format_args.append(str(epic_dir))

    result = run(format_args)
    if result.returncode != 0:
        if args.check:
            print("Formatting issues found. Run 'please ruff' to fix.")
        return result.returncode

    # Then lint
    print("=== Ruff check ===")
    check_args = ["ruff", "check"]
    if args.fix:
        check_args.append("--fix")
    check_args.append(str(epic_dir))

    result = run(check_args)
    if result.returncode != 0:
        print("Lint issues found. Run 'please ruff --fix' to auto-fix where possible.")
    return result.returncode


def cmd_mypy(args):
    """Run Mypy type checker on epic tool."""
    epic_dir = PROJECT_ROOT / "tools" / "epic"
    if not epic_dir.exists():
        print(f"epic directory not found: {epic_dir}")
        return 1

    mypy_args = ["mypy", str(epic_dir), "--exclude", "selftest_fixtures"]

    if args.strict:
        mypy_args.append("--strict")

    result = run(mypy_args)
    if result.returncode != 0:
        print("Type errors found.")
    return result.returncode


def cmd_test_ratio(args):
    """Check test code ratio against production code."""
    epic_dir = PROJECT_ROOT / "tools" / "epic"
    if not epic_dir.exists():
        print(f"epic directory not found: {epic_dir}")
        return 1

    tests_dir = epic_dir / "tests"
    if not tests_dir.exists():
        print(f"tests directory not found: {tests_dir}")
        return 1

    threshold = args.threshold

    def count_python_loc(directory: Path) -> int:
        """Count lines of Python source code (excluding blanks and comments)."""
        total = 0
        for py_file in directory.rglob("*.py"):
            try:
                with open(py_file, encoding="utf-8") as f:
                    for line in f:
                        stripped = line.strip()
                        # Skip blank lines and comments
                        if stripped and not stripped.startswith("#"):
                            total += 1
            except (OSError, UnicodeDecodeError):
                pass
        return total

    # Count production LOC (epic dir minus tests)
    prod_loc = count_python_loc(epic_dir)
    test_loc = count_python_loc(tests_dir)
    prod_loc = prod_loc - test_loc  # Remove test LOC from total

    if prod_loc == 0:
        print("No production code found.")
        return 1

    ratio = (test_loc / prod_loc) * 100

    print(f"Production LOC: {prod_loc}")
    print(f"Test LOC: {test_loc}")
    print(f"Ratio: {ratio:.1f}%")
    print(f"Threshold: {threshold}%")

    if ratio > threshold:
        print(f"FAIL: Test code ({ratio:.1f}%) exceeds {threshold}% threshold")
        return 1

    print(f"OK: Test code within {threshold}% limit")
    return 0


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

    # test command
    test_parser = subparsers.add_parser("test", help="Run tests")
    test_parser.add_argument("filter", nargs="?", help="Test name filter (e.g., 'doctest')")
    test_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    test_parser.add_argument("--list", action="store_true", help="List available tests")
    test_parser.set_defaults(func=cmd_test)

    # lint command
    lint_parser = subparsers.add_parser("lint", help="Run clang-tidy linter")
    lint_parser.add_argument("--fix", action="store_true", help="Apply suggested fixes")
    lint_parser.set_defaults(func=cmd_lint)

    # ruff command
    ruff_parser = subparsers.add_parser("ruff", help="Run Ruff formatter/linter on epic")
    ruff_parser.add_argument("--fix", action="store_true", help="Auto-fix lint issues")
    ruff_parser.add_argument("--check", action="store_true", help="Check only, don't modify files")
    ruff_parser.set_defaults(func=cmd_ruff)

    # mypy command
    mypy_parser = subparsers.add_parser("mypy", help="Run Mypy type checker on epic")
    mypy_parser.add_argument("--strict", action="store_true", help="Enable strict mode")
    mypy_parser.set_defaults(func=cmd_mypy)

    # test-ratio command
    ratio_parser = subparsers.add_parser("test-ratio", help="Check test/production code ratio")
    ratio_parser.add_argument(
        "--threshold", type=int, default=33, help="Max test code percentage (default: 33)"
    )
    ratio_parser.set_defaults(func=cmd_test_ratio)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()

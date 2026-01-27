project('fds', 'c', 'cpp',
  version: '0.9.31',
  default_options: [
    'c_std=c11',
    'cpp_std=c++17',
    'warning_level=3',
    'werror=true',
  ],
  meson_version: '>=0.56.0',
)

cc = meson.get_compiler('c')

# Source directories
src_dir = 'src'
tools_dir = 'tools'
tests_dir = 'tests'

# Library source files
lib_sources = files(
  src_dir / 'internal.cpp',
  src_dir / 'platform.cpp',
  src_dir / 'util.cpp',
  src_dir / 'lock.cpp',
  src_dir / 'meta.cpp',
  src_dir / 'freelist.cpp',
  src_dir / 'page.cpp',
  src_dir / 'node.cpp',
  src_dir / 'btree.cpp',
  src_dir / 'txn.cpp',
  src_dir / 'cursor.cpp',
  src_dir / 'xcursor.cpp',
  src_dir / 'env.cpp',
  src_dir / 'dbi.cpp',
  src_dir / 'copy.cpp',
  src_dir / 'core.cpp',
  src_dir / 'midl.cpp',
  src_dir / 'fds.cpp',
)

lib_headers = files(
  src_dir / 'fds.h',
)

# Compiler arguments
c_args = []
cpp_args = []

# Library-specific args (core library has many C-isms from conversion)
lib_cpp_args = []

# MSVC-specific warnings
if meson.get_compiler('cpp').get_id() == 'msvc'
  # Suppress C4200 for zero-sized arrays (flexible array members) - affects all code
  cpp_args += '/wd4200'

  # Library-specific suppressions for converted C code
  # These are W4-level warnings that are expected in the FDS codebase
  lib_cpp_args += [
    '/wd4127',  # C4127: conditional expression is constant (common in macros)
    '/wd4244',  # C4244: narrowing conversion (common in converted code)
    '/wd4389',  # C4389: signed/unsigned mismatch
    '/wd4456',  # C4456: declaration hides previous local
    '/wd4457',  # C4457: declaration hides function parameter
    '/wd4701',  # C4701: potentially uninitialized local variable
    '/wd4703',  # C4703: potentially uninitialized local pointer variable
  ]
else
  # GCC/Clang-specific warnings
  common_warnings = ['-Wshadow', '-Wformat=2']
  add_project_arguments(common_warnings, language: ['c', 'cpp'])

  # C++ only warnings (-Wold-style-cast is not valid for C)
  cpp_only_warnings = ['-Wold-style-cast']
  add_project_arguments(cpp_only_warnings, language: 'cpp')
endif

# Windows dependencies
if host_machine.system() == 'windows'
  ntdll = cc.find_library('ntdll', required: true)
  lib_deps = [ntdll]
else
  threads = dependency('threads')
  lib_deps = [threads]
endif

# Include directories for library consumers
lib_inc = include_directories(src_dir)

# Build static library
fds_static = static_library('fds',
  lib_sources,
  c_args: c_args,
  cpp_args: cpp_args + lib_cpp_args,
  dependencies: lib_deps,
  include_directories: lib_inc,
  install: true,
)

# Build shared library
fds_shared = shared_library('fds',
  lib_sources,
  c_args: c_args,
  cpp_args: cpp_args + lib_cpp_args,
  dependencies: lib_deps,
  include_directories: lib_inc,
  install: true,
  version: meson.project_version(),
)

# Install headers
install_headers(lib_headers)

# Dependency for internal use and consumers
fds_dep = declare_dependency(
  link_with: fds_static,
  include_directories: lib_inc,
)

# Utility programs
utilities = [
  'fds_stat',
  'copy',
  'dump',
  'load',
  'fds_drop',
]

foreach util : utilities
  executable(util,
    tools_dir / util + '.cpp',
    cpp_args: cpp_args + lib_cpp_args,
    link_with: fds_static,
    include_directories: lib_inc,
    dependencies: lib_deps,
    install: true,
  )
endforeach

# mplay utility - Unix only (uses fork/pipe/signal)
if host_machine.system() != 'windows'
  executable('mplay',
    tools_dir / 'mplay.cpp',
    cpp_args: cpp_args,
    link_with: fds_static,
    include_directories: lib_inc,
    dependencies: lib_deps,
    install: true,
  )
endif

# Doctest-based tests
doctest_inc = include_directories('include', src_dir)

doctest_sources = files(
  tests_dir / 'doctest' / 'test_main.cpp',
  tests_dir / 'doctest' / 'test_basic.cpp',
  tests_dir / 'doctest' / 'test_basic_ops.cpp',
  tests_dir / 'doctest' / 'test_subdbs.cpp',
  tests_dir / 'doctest' / 'test_dupsort.cpp',
  tests_dir / 'doctest' / 'test_dupfixed.cpp',
  tests_dir / 'doctest' / 'test_cursor_put.cpp',
  tests_dir / 'doctest' / 'test_integerkey.cpp',
  tests_dir / 'doctest' / 'test_env_config.cpp',
  tests_dir / 'doctest' / 'test_txn.cpp',
  tests_dir / 'doctest' / 'test_cursor_ops.cpp',
  tests_dir / 'doctest' / 'test_database.cpp',
  tests_dir / 'doctest' / 'test_backup.cpp',
  tests_dir / 'doctest' / 'test_comparison.cpp',
  tests_dir / 'doctest' / 'test_readers.cpp',
  tests_dir / 'doctest' / 'test_errors.cpp',
  tests_dir / 'doctest' / 'test_write_flags.cpp',
)

executable('doctest_runner',
  doctest_sources,
  cpp_args: cpp_args,
  include_directories: doctest_inc,
  link_with: fds_static,
  dependencies: lib_deps,
  install: false,
)

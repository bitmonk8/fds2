project('lmdb', 'c', 'cpp',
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
# Note: mdb_page_search.inc is included from mdb.cpp rather than compiled separately
# because it needs access to internal struct definitions
lib_sources = files(
  src_dir / 'mdb_platform.cpp',
  src_dir / 'mdb_util.cpp',
  src_dir / 'mdb_lock.cpp',
  src_dir / 'mdb_meta.cpp',
  src_dir / 'mdb_freelist.cpp',
  src_dir / 'mdb_page.cpp',
  src_dir / 'mdb_node.cpp',
  src_dir / 'mdb_btree.cpp',
  src_dir / 'mdb_txn.cpp',
  src_dir / 'mdb_cursor.cpp',
  src_dir / 'mdb_xcursor.cpp',
  src_dir / 'mdb_env.cpp',
  src_dir / 'mdb_dbi.cpp',
  src_dir / 'mdb.cpp',
  src_dir / 'midl.cpp',
)

lib_headers = files(
  src_dir / 'lmdb.h',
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
  # These are W4-level warnings that are expected in the LMDB codebase
  lib_cpp_args += [
    '/wd4127',  # C4127: conditional expression is constant (common in macros)
    '/wd4244',  # C4244: narrowing conversion (ubiquitous in LMDB)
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
lmdb_static = static_library('lmdb',
  lib_sources,
  c_args: c_args,
  cpp_args: cpp_args + lib_cpp_args,
  dependencies: lib_deps,
  include_directories: lib_inc,
  install: true,
)

# Build shared library
lmdb_shared = shared_library('lmdb',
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
lmdb_dep = declare_dependency(
  link_with: lmdb_static,
  include_directories: lib_inc,
)

# Utility programs
utilities = [
  'mdb_stat',
  'mdb_copy',
  'mdb_dump',
  'mdb_load',
  'mdb_drop',
]

foreach util : utilities
  executable(util,
    tools_dir / util + '.cpp',
    cpp_args: cpp_args,
    link_with: lmdb_static,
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
    link_with: lmdb_static,
    include_directories: lib_inc,
    dependencies: lib_deps,
    install: true,
  )
endif

# Doctest-based tests
doctest_inc = include_directories('include', src_dir)

doctest_sources = files(
  tests_dir / 'doctest' / 'test_main.cpp',
  tests_dir / 'doctest' / 'test_lmdb_basic.cpp',
  tests_dir / 'doctest' / 'test_mdb_basic_ops.cpp',
  tests_dir / 'doctest' / 'test_mdb_subdbs.cpp',
  tests_dir / 'doctest' / 'test_mdb_dupsort.cpp',
  tests_dir / 'doctest' / 'test_mdb_dupfixed.cpp',
  tests_dir / 'doctest' / 'test_mdb_cursor_put.cpp',
  tests_dir / 'doctest' / 'test_mdb_integerkey.cpp',
  tests_dir / 'doctest' / 'test_mdb_env_config.cpp',
  tests_dir / 'doctest' / 'test_mdb_txn.cpp',
  tests_dir / 'doctest' / 'test_mdb_cursor_ops.cpp',
  tests_dir / 'doctest' / 'test_mdb_database.cpp',
  tests_dir / 'doctest' / 'test_mdb_backup.cpp',
  tests_dir / 'doctest' / 'test_mdb_comparison.cpp',
  tests_dir / 'doctest' / 'test_mdb_readers.cpp',
  tests_dir / 'doctest' / 'test_mdb_errors.cpp',
  tests_dir / 'doctest' / 'test_mdb_write_flags.cpp',
)

executable('doctest_runner',
  doctest_sources,
  include_directories: doctest_inc,
  link_with: lmdb_static,
  dependencies: lib_deps,
  install: false,
)

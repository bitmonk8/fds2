project('lmdb', 'c', 'cpp',
  version: '0.9.31',
  default_options: [
    'c_std=c11',
    'cpp_std=c++17',
    'warning_level=2',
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
  src_dir / 'mdb.c',
  src_dir / 'midl.c',
)

lib_headers = files(
  src_dir / 'lmdb.h',
)

# Compiler arguments
c_args = []

if cc.get_id() == 'msvc'
  c_args += [
    '/wd4996',  # Disable deprecation warnings
    '/wd4100',  # Unreferenced formal parameter
  ]
else
  # GCC/Clang
  c_args += [
    '-Wno-unused-parameter',
  ]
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
  dependencies: lib_deps,
  include_directories: lib_inc,
  install: true,
)

# Build shared library
lmdb_shared = shared_library('lmdb',
  lib_sources,
  c_args: c_args,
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
# Note: mdb_stat, mdb_dump, mdb_load, mdb_drop require getopt() which is not
# available in MSVC. Only mdb_copy works on Windows without modifications.
if host_machine.system() == 'windows' and cc.get_id() == 'msvc'
  utilities = ['mdb_copy']
else
  utilities = [
    'mdb_stat',
    'mdb_copy',
    'mdb_dump',
    'mdb_load',
    'mdb_drop',
  ]
endif

foreach util : utilities
  executable(util,
    tools_dir / util + '.c',
    c_args: c_args,
    link_with: lmdb_static,
    include_directories: lib_inc,
    dependencies: lib_deps,
    install: true,
  )
endforeach

# Legacy tests (not installed)
# Note: mtest6 uses internal debug function mdb_dkey which is not exported
# Tests are run via please.py, not meson test
legacy_tests = [
  'mtest',
  'mtest2',
  'mtest3',
  'mtest4',
  'mtest5',
]

foreach t : legacy_tests
  executable(t,
    tests_dir / 'legacy' / t + '.c',
    c_args: c_args,
    link_with: lmdb_static,
    include_directories: lib_inc,
    dependencies: lib_deps,
    install: false,
  )
endforeach

# Doctest-based tests
doctest_inc = include_directories('include', src_dir)

doctest_sources = files(
  tests_dir / 'doctest' / 'test_main.cpp',
  tests_dir / 'doctest' / 'test_lmdb_basic.cpp',
  tests_dir / 'doctest' / 'test_mdb_basic_ops.cpp',
  tests_dir / 'doctest' / 'test_mdb_subdbs.cpp',
  tests_dir / 'doctest' / 'test_mdb_dupsort.cpp',
  tests_dir / 'doctest' / 'test_mdb_dupfixed.cpp',
)

executable('doctest_runner',
  doctest_sources,
  include_directories: doctest_inc,
  link_with: lmdb_static,
  dependencies: lib_deps,
  install: false,
)

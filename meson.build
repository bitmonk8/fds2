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

# Library source files
lib_sources = files(
  'mdb.c',
  'midl.c',
)

lib_headers = files(
  'lmdb.h',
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

# Build static library
lmdb_static = static_library('lmdb',
  lib_sources,
  c_args: c_args,
  dependencies: lib_deps,
  install: true,
)

# Build shared library
lmdb_shared = shared_library('lmdb',
  lib_sources,
  c_args: c_args,
  dependencies: lib_deps,
  install: true,
  version: meson.project_version(),
)

# Install headers
install_headers(lib_headers)

# Dependency for internal use and consumers
lmdb_dep = declare_dependency(
  link_with: lmdb_static,
  include_directories: include_directories('.'),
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
    util + '.c',
    c_args: c_args,
    link_with: lmdb_static,
    dependencies: lib_deps,
    install: true,
  )
endforeach

# Tests (not installed)
# Note: mtest6 uses internal debug function mdb_dkey which is not exported
tests = [
  'mtest',
  'mtest2',
  'mtest3',
  'mtest4',
  'mtest5',
]

foreach t : tests
  test_exe = executable(t,
    t + '.c',
    c_args: c_args,
    link_with: lmdb_static,
    dependencies: lib_deps,
    install: false,
  )
  test(t, test_exe)
endforeach

# Doctest-based tests
doctest_inc = include_directories('include', '.')

doctest_sources = files(
  'tests/test_main.cpp',
  'tests/test_lmdb_basic.cpp',
)

doctest_exe = executable('doctest_runner',
  doctest_sources,
  include_directories: doctest_inc,
  link_with: lmdb_static,
  dependencies: lib_deps,
  install: false,
)

test('doctest', doctest_exe)

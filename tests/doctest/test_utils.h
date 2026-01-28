/**
 * @file test_utils.h
 * @brief Shared test utilities for FDS doctest suite
 *
 * Provides:
 * - remove_directory_recursive(): Cross-platform directory cleanup
 * - TestEnv: RAII wrapper for FDS environment setup/teardown
 * - Common constants
 */

#ifndef TEST_UTILS_H
#define TEST_UTILS_H

#include "doctest.h"
#include "fds.h"
#include "env.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>

#ifdef _WIN32
#include <direct.h>
#include <windows.h>
// Undefine Windows 'close' macro which conflicts with cursor_handle::close()
#ifdef close
#undef close
#endif
#define rmdir _rmdir
#define mkdir(path, mode) _mkdir(path)
#else
#include <dirent.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace test_utils {

// Common constants
constexpr int FIXED_SEED = 12345;
constexpr size_t DEFAULT_MAP_SIZE = 10485760;  // 10 MB
constexpr unsigned int DEFAULT_MAX_DBS = 4;

/**
 * Recursively remove a directory and all its contents.
 * Cross-platform implementation for Windows and Unix.
 */
inline void remove_directory_recursive(const char *path) {
#ifdef _WIN32
    char search_path[MAX_PATH];
    snprintf(search_path, sizeof(search_path), "%s\\*", path);

    WIN32_FIND_DATAA fd;
    HANDLE hFind = FindFirstFileA(search_path, &fd);
    if (hFind == INVALID_HANDLE_VALUE) {
        RemoveDirectoryA(path);
        return;
    }

    do {
        if (strcmp(fd.cFileName, ".") == 0 || strcmp(fd.cFileName, "..") == 0)
            continue;

        char full_path[MAX_PATH];
        snprintf(full_path, sizeof(full_path), "%s\\%s", path, fd.cFileName);

        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
            remove_directory_recursive(full_path);
        } else {
            DeleteFileA(full_path);
        }
    } while (FindNextFileA(hFind, &fd));

    FindClose(hFind);
    RemoveDirectoryA(path);
#else
    DIR *dir = opendir(path);
    if (!dir) {
        rmdir(path);
        return;
    }

    struct dirent *entry;
    while ((entry = readdir(dir)) != nullptr) {
        if (strcmp(entry->d_name, ".") == 0 || strcmp(entry->d_name, "..") == 0)
            continue;

        char full_path[1024];
        snprintf(full_path, sizeof(full_path), "%s/%s", path, entry->d_name);

        struct stat st;
        if (stat(full_path, &st) == 0 && S_ISDIR(st.st_mode)) {
            remove_directory_recursive(full_path);
        } else {
            unlink(full_path);
        }
    }

    closedir(dir);
    rmdir(path);
#endif
}

/**
 * RAII wrapper for FDS test environment.
 *
 * Handles environment creation, configuration, and cleanup.
 * Automatically removes test directory on destruction.
 *
 * @tparam test_dir  Path to test directory (must be unique per test file)
 */
template <const char *test_dir>
struct TestEnv {
    fds::db *env = nullptr;
    fds::tid dbi = 0;

    /**
     * Create and configure FDS environment.
     *
     * @param maxdbs      Maximum number of named databases
     * @param env_flags   Environment flags (e.g., DbFlags::FixedMap | DbFlags::NoSync)
     * @param map_size    Map size in bytes
     * @param maxreaders  Maximum readers (0 = don't set, use default)
     */
    explicit TestEnv(unsigned int maxdbs = DEFAULT_MAX_DBS,
                     unsigned int env_flags = static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync),
                     size_t map_size = DEFAULT_MAP_SIZE,
                     unsigned int maxreaders = 0) {
        remove_directory_recursive(test_dir);
        REQUIRE(mkdir(test_dir, 0755) == 0);

        REQUIRE(fds::db_create(&env) == 0);
        REQUIRE(env->set_mapsize(map_size) == 0);
        if (maxdbs > 0) {
            REQUIRE(env->set_max_tables(maxdbs) == 0);
        }
        if (maxreaders > 0) {
            REQUIRE(env->set_max_readers(maxreaders) == 0);
        }
        REQUIRE(env->open(test_dir, env_flags, 0664) == 0);
    }

    ~TestEnv() {
        if (dbi)
            fds::table_close(env, dbi);
        if (env)
            env->close_env();
        remove_directory_recursive(test_dir);
    }

    // Non-copyable, non-movable
    TestEnv(const TestEnv &) = delete;
    TestEnv &operator=(const TestEnv &) = delete;
    TestEnv(TestEnv &&) = delete;
    TestEnv &operator=(TestEnv &&) = delete;

    /**
     * Open a database handle within a transaction.
     *
     * @param txn    Transaction handle
     * @param name   Database name (nullptr for main db)
     * @param flags  Database flags (e.g., TableFlags::Create, TableFlags::DupSort)
     */
    void open_dbi(fds::txn *txn, const char *name = nullptr,
                  unsigned int flags = 0) {
        REQUIRE(fds::table_open(txn, name, flags, &dbi) == 0);
    }

    /**
     * Get path to test directory.
     */
    static const char *path() { return test_dir; }
};

}  // namespace test_utils

#endif  // TEST_UTILS_H

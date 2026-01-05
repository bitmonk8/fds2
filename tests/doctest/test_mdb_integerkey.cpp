/* test_mdb_integerkey.cpp - doctest conversion of mtest6.c
 * Tests: MDB_INTEGERKEY flag, B-tree page splits with large values (page_size/4),
 * variable-sized data, integer key ordering.
 */
#include "doctest.h"

extern "C" {
#include "lmdb.h"
}

#include <cstdio>
#include <cstdlib>
#include <cstring>

#ifdef _WIN32
#include <windows.h>
#include <direct.h>
#define rmdir _rmdir
#else
#include <dirent.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace {

void remove_directory_recursive(const char *path) {
#ifdef _WIN32
    WIN32_FIND_DATAA ffd;
    char search_path[MAX_PATH];
    snprintf(search_path, sizeof(search_path), "%s\\*", path);

    HANDLE hFind = FindFirstFileA(search_path, &ffd);
    if (hFind == INVALID_HANDLE_VALUE) {
        rmdir(path);
        return;
    }

    do {
        if (strcmp(ffd.cFileName, ".") == 0 || strcmp(ffd.cFileName, "..") == 0)
            continue;

        char full_path[MAX_PATH];
        snprintf(full_path, sizeof(full_path), "%s\\%s", path, ffd.cFileName);

        if (ffd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
            remove_directory_recursive(full_path);
        } else {
            DeleteFileA(full_path);
        }
    } while (FindNextFileA(hFind, &ffd) != 0);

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

const char *TEST_DIR = "./testdb_integerkey";

struct TestEnv {
    MDB_env *env = nullptr;
    MDB_dbi dbi = 0;

    TestEnv() {
        remove_directory_recursive(TEST_DIR);
#ifdef _WIN32
        _mkdir(TEST_DIR);
#else
        mkdir(TEST_DIR, 0755);
#endif
        REQUIRE(mdb_env_create(&env) == MDB_SUCCESS);
        REQUIRE(mdb_env_set_mapsize(env, 10485760) == MDB_SUCCESS);
        REQUIRE(mdb_env_set_maxdbs(env, 4) == MDB_SUCCESS);
        REQUIRE(mdb_env_open(env, TEST_DIR, MDB_FIXEDMAP | MDB_NOSYNC, 0664) ==
                MDB_SUCCESS);
    }

    ~TestEnv() {
        if (dbi)
            mdb_dbi_close(env, dbi);
        if (env)
            mdb_env_close(env);
        remove_directory_recursive(TEST_DIR);
    }

    void open_dbi(MDB_txn *txn, const char *name, unsigned int flags) {
        REQUIRE(mdb_dbi_open(txn, name, flags, &dbi) == MDB_SUCCESS);
    }
};

} // namespace

TEST_CASE("MDB_INTEGERKEY with large values triggers page splits") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id6", MDB_CREATE | MDB_INTEGERKEY);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_stat mst;
    REQUIRE(mdb_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);

    char *sval = static_cast<char *>(calloc(1, mst.ms_psize / 4));
    REQUIRE(sval != nullptr);

    long kval;
    MDB_val key, data, sdata;
    key.mv_size = sizeof(long);
    key.mv_data = &kval;
    sdata.mv_size = mst.ms_psize / 4 - 30;
    sdata.mv_data = sval;

    // Batch 1: keys 0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55
    for (int i = 0; i < 12; i++) {
        kval = i * 5;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        rc = mdb_cursor_put(cursor, &key, &data, MDB_NOOVERWRITE);
        CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    }

    // Batch 2: keys 4, 9, 14, 19, 24, 29, 34, 39, 44, 49, 54, 59
    for (int i = 0; i < 12; i++) {
        kval = i * 5 + 4;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        rc = mdb_cursor_put(cursor, &key, &data, MDB_NOOVERWRITE);
        CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    }

    // Batch 3: keys 1, 6, 11, 16, 21, 26, 31, 36, 41, 46, 51, 56
    for (int i = 0; i < 12; i++) {
        kval = i * 5 + 1;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        rc = mdb_cursor_put(cursor, &key, &data, MDB_NOOVERWRITE);
        CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    }

    // Verify all entries via cursor iteration
    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_FIRST) == MDB_SUCCESS);

    int count = 1;
    long prev_key = *static_cast<long *>(key.mv_data);

    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        long curr_key = *static_cast<long *>(key.mv_data);
        CHECK(curr_key > prev_key); // Keys must be in ascending order
        prev_key = curr_key;
        count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(count == 36);

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    free(sval);
}

TEST_CASE("MDB_INTEGERKEY verifies integer sort order") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "intsort", MDB_CREATE | MDB_INTEGERKEY);

    long kval;
    MDB_val key, data;
    key.mv_size = sizeof(long);
    key.mv_data = &kval;

    const char *val = "test";
    data.mv_size = 5;
    data.mv_data = const_cast<char *>(val);

    // Insert keys 1, 10, 2, 20, 3 - would sort as "1","10","2","20","3"
    // lexicographically
    long keys[] = {1, 10, 2, 20, 3};
    for (int i = 0; i < 5; i++) {
        kval = keys[i];
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    // Verify sort order is numeric: 1, 2, 3, 10, 20
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    long expected[] = {1, 2, 3, 10, 20};
    int idx = 0;

    rc = mdb_cursor_get(cursor, &key, &data, MDB_FIRST);
    while (rc == MDB_SUCCESS) {
        REQUIRE(idx < 5);
        long got = *static_cast<long *>(key.mv_data);
        CHECK(got == expected[idx]);
        idx++;
        rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT);
    }
    CHECK(idx == 5);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

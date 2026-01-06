/* test_mdb_subdbs.cpp - doctest conversion of mtest2.c
 * Tests: named sub-databases with MDB_CREATE flag, MDB_MAXDBS environment option,
 * cursor navigation in sub-databases.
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

// Recursive directory removal (Windows and Unix compatible)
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

const char *TEST_DIR = "./testdb_subdbs";
const int FIXED_SEED = 12345;

struct TestEnv {
    MDB_env *env = nullptr;
    MDB_dbi dbi = 0;

    explicit TestEnv(unsigned int maxdbs = 4) {
        remove_directory_recursive(TEST_DIR);
#ifdef _WIN32
        _mkdir(TEST_DIR);
#else
        mkdir(TEST_DIR, 0755);
#endif
        REQUIRE(mdb_env_create(&env) == MDB_SUCCESS);
        REQUIRE(mdb_env_set_maxreaders(env, 1) == MDB_SUCCESS);
        REQUIRE(mdb_env_set_mapsize(env, 10485760) == MDB_SUCCESS);
        REQUIRE(mdb_env_set_maxdbs(env, maxdbs) == MDB_SUCCESS);
        REQUIRE(mdb_env_open(env, TEST_DIR, MDB_FIXEDMAP, 0664) == MDB_SUCCESS);
    }

    ~TestEnv() {
        if (dbi)
            mdb_dbi_close(env, dbi);
        if (env)
            mdb_env_close(env);
        remove_directory_recursive(TEST_DIR);
    }

    void open_dbi(MDB_txn *txn, const char *name = nullptr, unsigned int flags = 0) {
        REQUIRE(mdb_dbi_open(txn, name, flags, &dbi) == MDB_SUCCESS);
    }
};

} // namespace

TEST_CASE("Named sub-database creation with MDB_CREATE") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", MDB_CREATE);

    // Verify we can put data in the named database
    MDB_val key, data;
    char kbuf[] = "testkey";
    char dbuf[] = "testdata";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;
    data.mv_size = strlen(dbuf) + 1;
    data.mv_data = dbuf;

    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify data persists
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_val rdata;
    REQUIRE(mdb_get(txn, tenv.dbi, &key, &rdata) == MDB_SUCCESS);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "testdata") == 0);
    mdb_txn_abort(txn);
}

TEST_CASE("Opening sub-database without MDB_CREATE fails") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_dbi dbi = 0;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    // Try to open non-existent database without MDB_CREATE
    int rc = mdb_dbi_open(txn, "nonexistent", 0, &dbi);
    CHECK(rc == MDB_NOTFOUND);

    mdb_txn_abort(txn);
}

TEST_CASE("Put with MDB_NOOVERWRITE in named sub-database") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", MDB_CREATE);

    srand(FIXED_SEED);
    int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    MDB_val key, data;
    char sval[32] = "";
    int duplicates = 0;

    key.mv_size = sizeof(int);
    key.mv_data = sval;

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NOOVERWRITE);
        if (rc == MDB_KEYEXIST) {
            duplicates++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(rc == MDB_SUCCESS);
        }
    }

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify entry count in the named sub-database
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_stat mst;
    REQUIRE(mdb_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == static_cast<size_t>(count - duplicates));
    mdb_txn_abort(txn);

    free(values);
}

TEST_CASE("Cursor forward navigation (MDB_NEXT) in named sub-database") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", MDB_CREATE);

    MDB_val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    int entry_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        entry_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(entry_count == 100);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("Cursor backward navigation (MDB_PREV) in named sub-database") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", MDB_CREATE);

    MDB_val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 50; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Start from end (MDB_LAST) and navigate backwards
    rc = mdb_cursor_get(cursor, &key, &data, MDB_LAST);
    REQUIRE(rc == MDB_SUCCESS);

    int entry_count = 1; // Count the LAST entry
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_PREV)) == MDB_SUCCESS) {
        entry_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(entry_count == 50);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("Deletion in named sub-database") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", MDB_CREATE);

    srand(FIXED_SEED);
    int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    MDB_val key, data;
    char sval[32] = "";
    int j = 0;

    key.mv_size = sizeof(int);
    key.mv_data = sval;

    // Insert values
    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NOOVERWRITE);
        if (rc == MDB_KEYEXIST) {
            j++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(rc == MDB_SUCCESS);
        }
    }
    (void)j;
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Random deletion pattern (matching mtest2.c)
    srand(FIXED_SEED + 1);
    int deleted = 0;
    key.mv_data = sval;
    for (int i = count - 1; i > -1; i -= (rand() % 5) + 1) {
        deleted++;
        txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
        snprintf(sval, sizeof(sval), "%03x ", values[i]);

        rc = mdb_del(txn, tenv.dbi, &key, nullptr);
        if (rc == MDB_NOTFOUND) {
            deleted--;
            mdb_txn_abort(txn);
        } else {
            REQUIRE(rc == MDB_SUCCESS);
            REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
        }
    }

    CHECK(deleted > 0);

    free(values);
}

TEST_CASE("Multiple named sub-databases") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_dbi dbi1 = 0, dbi2 = 0, dbi3 = 0;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    // Open multiple named databases
    REQUIRE(mdb_dbi_open(txn, "db1", MDB_CREATE, &dbi1) == MDB_SUCCESS);
    REQUIRE(mdb_dbi_open(txn, "db2", MDB_CREATE, &dbi2) == MDB_SUCCESS);
    REQUIRE(mdb_dbi_open(txn, "db3", MDB_CREATE, &dbi3) == MDB_SUCCESS);

    // Put different data in each
    MDB_val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    char dbuf1[] = "data_from_db1";
    data.mv_size = strlen(dbuf1) + 1;
    data.mv_data = dbuf1;
    REQUIRE(mdb_put(txn, dbi1, &key, &data, 0) == MDB_SUCCESS);

    char dbuf2[] = "data_from_db2";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(mdb_put(txn, dbi2, &key, &data, 0) == MDB_SUCCESS);

    char dbuf3[] = "data_from_db3";
    data.mv_size = strlen(dbuf3) + 1;
    data.mv_data = dbuf3;
    REQUIRE(mdb_put(txn, dbi3, &key, &data, 0) == MDB_SUCCESS);

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify each database has its own data
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    MDB_val rdata;
    REQUIRE(mdb_get(txn, dbi1, &key, &rdata) == MDB_SUCCESS);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "data_from_db1") == 0);

    REQUIRE(mdb_get(txn, dbi2, &key, &rdata) == MDB_SUCCESS);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "data_from_db2") == 0);

    REQUIRE(mdb_get(txn, dbi3, &key, &rdata) == MDB_SUCCESS);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "data_from_db3") == 0);

    mdb_txn_abort(txn);

    // Cleanup additional dbis
    mdb_dbi_close(tenv.env, dbi1);
    mdb_dbi_close(tenv.env, dbi2);
    mdb_dbi_close(tenv.env, dbi3);
    tenv.dbi = 0; // Prevent double-close in destructor
}

TEST_CASE("MDB_MAXDBS limit enforcement") {
    TestEnv tenv(2); // Only allow 2 named databases
    MDB_txn *txn = nullptr;
    MDB_dbi dbi1 = 0, dbi2 = 0, dbi3 = 0;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    // First two should succeed
    REQUIRE(mdb_dbi_open(txn, "db1", MDB_CREATE, &dbi1) == MDB_SUCCESS);
    REQUIRE(mdb_dbi_open(txn, "db2", MDB_CREATE, &dbi2) == MDB_SUCCESS);

    // Third should fail with MDB_DBS_FULL
    rc = mdb_dbi_open(txn, "db3", MDB_CREATE, &dbi3);
    CHECK(rc == MDB_DBS_FULL);

    mdb_txn_abort(txn);

    mdb_dbi_close(tenv.env, dbi1);
    mdb_dbi_close(tenv.env, dbi2);
    tenv.dbi = 0; // Prevent double-close in destructor
}

TEST_CASE("Full mtest2.c workflow replication") {
    // Replicate exact sequence from mtest2.c for compatibility verification
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;
    int rc;

    srand(FIXED_SEED);
    int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with MDB_NOOVERWRITE in named sub-database
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", MDB_CREATE);

    MDB_val key, data;
    char sval[32] = "";
    int j = 0;

    key.mv_size = sizeof(int);
    key.mv_data = sval;

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NOOVERWRITE);
        if (rc == MDB_KEYEXIST) {
            j++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(rc == MDB_SUCCESS);
        }
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    MDB_stat mst;
    REQUIRE(mdb_env_stat(tenv.env, &mst) == MDB_SUCCESS);

    // Phase 2: Read all with cursor
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    int read_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        read_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(read_count == count - j);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);

    // Phase 3: Random deletion
    srand(FIXED_SEED + 1);
    j = 0;
    key.mv_data = sval;
    for (int i = count - 1; i > -1; i -= (rand() % 5) + 1) {
        j++;
        txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
        snprintf(sval, sizeof(sval), "%03x ", values[i]);

        rc = mdb_del(txn, tenv.dbi, &key, nullptr);
        if (rc == MDB_NOTFOUND) {
            j--;
            mdb_txn_abort(txn);
        } else {
            REQUIRE(rc == MDB_SUCCESS);
            REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
        }
    }

    // Phase 4: Cursor navigation after deletion
    REQUIRE(mdb_env_stat(tenv.env, &mst) == MDB_SUCCESS);
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Forward (MDB_NEXT)
    int forward_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        forward_count++;
    }
    CHECK(rc == MDB_NOTFOUND);

    // Backward (MDB_PREV) - start from last entry
    rc = mdb_cursor_get(cursor, &key, &data, MDB_LAST);
    REQUIRE(rc == MDB_SUCCESS);
    int backward_count = 1; // Count the LAST entry
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_PREV)) == MDB_SUCCESS) {
        backward_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(forward_count == backward_count);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);

    free(values);
}

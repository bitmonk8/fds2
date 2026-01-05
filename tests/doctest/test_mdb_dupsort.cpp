/* test_mdb_dupsort.cpp - doctest conversion of mtest3.c
 * Tests: sorted duplicates (MDB_DUPSORT), MDB_NODUPDATA flag,
 * deletion with key+data specification.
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

const char *TEST_DIR = "./testdb_dupsort";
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
        REQUIRE(mdb_env_set_mapsize(env, 10485760) == MDB_SUCCESS);
        REQUIRE(mdb_env_set_maxdbs(env, maxdbs) == MDB_SUCCESS);
        // Use MDB_NOSYNC like original mtest3.c for faster tests
        REQUIRE(mdb_env_open(env, TEST_DIR, MDB_FIXEDMAP | MDB_NOSYNC, 0664) == MDB_SUCCESS);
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

TEST_CASE("MDB_DUPSORT database creation") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", MDB_CREATE | MDB_DUPSORT);

    // Verify we can put multiple data values for the same key
    MDB_val key, data;
    char kbuf[] = "testkey";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    char dbuf1[] = "data1";
    data.mv_size = strlen(dbuf1) + 1;
    data.mv_data = dbuf1;
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    char dbuf2[] = "data2";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    char dbuf3[] = "data3";
    data.mv_size = strlen(dbuf3) + 1;
    data.mv_data = dbuf3;
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify all three values are stored
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_stat mst;
    REQUIRE(mdb_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == 3);
    mdb_txn_abort(txn);
}

TEST_CASE("MDB_NODUPDATA prevents duplicate data values") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", MDB_CREATE | MDB_DUPSORT);

    MDB_val key, data;
    char kbuf[] = "testkey";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    char dbuf[] = "samedata";
    data.mv_size = strlen(dbuf) + 1;
    data.mv_data = dbuf;

    // First insert should succeed
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA) == MDB_SUCCESS);

    // Second insert with same data should return MDB_KEYEXIST
    rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
    CHECK(rc == MDB_KEYEXIST);

    // Different data should succeed
    char dbuf2[] = "different";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA) == MDB_SUCCESS);

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify only 2 entries exist
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_stat mst;
    REQUIRE(mdb_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == 2);
    mdb_txn_abort(txn);
}

TEST_CASE("Sorted duplicate ordering") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", MDB_CREATE | MDB_DUPSORT);

    MDB_val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    // Insert data values out of order
    const char *values[] = {"zebra", "apple", "mango", "banana"};
    for (int i = 0; i < 4; i++) {
        data.mv_size = strlen(values[i]) + 1;
        data.mv_data = const_cast<char *>(values[i]);
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify they come out in sorted order
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    const char *expected[] = {"apple", "banana", "mango", "zebra"};
    int idx = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        CHECK(strcmp(static_cast<char *>(data.mv_data), expected[idx]) == 0);
        idx++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(idx == 4);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("Deletion with key+data specification") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", MDB_CREATE | MDB_DUPSORT);

    MDB_val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    // Insert multiple data values for same key
    char dbuf1[] = "data1";
    data.mv_size = strlen(dbuf1) + 1;
    data.mv_data = dbuf1;
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    char dbuf2[] = "data2";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    char dbuf3[] = "data3";
    data.mv_size = strlen(dbuf3) + 1;
    data.mv_data = dbuf3;
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Delete only data2 by specifying both key and data
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(mdb_del(txn, tenv.dbi, &key, &data) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify data2 is gone but data1 and data3 remain
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    rc = mdb_cursor_get(cursor, &key, &data, MDB_FIRST);
    REQUIRE(rc == MDB_SUCCESS);
    CHECK(strcmp(static_cast<char *>(data.mv_data), "data1") == 0);

    rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT);
    REQUIRE(rc == MDB_SUCCESS);
    CHECK(strcmp(static_cast<char *>(data.mv_data), "data3") == 0);

    rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT);
    CHECK(rc == MDB_NOTFOUND);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("Deletion without data deletes all duplicates") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", MDB_CREATE | MDB_DUPSORT);

    MDB_val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    // Insert multiple data values
    for (int i = 0; i < 5; i++) {
        char dbuf[16];
        snprintf(dbuf, sizeof(dbuf), "data%d", i);
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Delete with key only (nullptr for data) removes all duplicates
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_del(txn, tenv.dbi, &key, nullptr) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify all entries are gone
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_stat mst;
    REQUIRE(mdb_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == 0);
    mdb_txn_abort(txn);
}

TEST_CASE("Cursor navigation in DUPSORT database") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", MDB_CREATE | MDB_DUPSORT);

    MDB_val key, data;

    // Create multiple keys with multiple data values each
    for (int k = 0; k < 3; k++) {
        char kbuf[16];
        snprintf(kbuf, sizeof(kbuf), "key%d", k);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;

        for (int d = 0; d < 4; d++) {
            char dbuf[16];
            snprintf(dbuf, sizeof(dbuf), "data%d_%d", k, d);
            data.mv_size = strlen(dbuf) + 1;
            data.mv_data = dbuf;
            REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
        }
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Navigate with MDB_NEXT (iterates all key+data pairs)
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    int total_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        total_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(total_count == 12); // 3 keys * 4 data values

    // Navigate backward with MDB_PREV
    rc = mdb_cursor_get(cursor, &key, &data, MDB_LAST);
    REQUIRE(rc == MDB_SUCCESS);
    int backward_count = 1;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_PREV)) == MDB_SUCCESS) {
        backward_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(backward_count == 12);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("Full mtest3.c workflow replication") {
    // Replicate exact sequence from mtest3.c for compatibility verification
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;
    int rc;
    int i, j;

    srand(FIXED_SEED);

    int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with MDB_DUPSORT and MDB_NODUPDATA
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id2", MDB_CREATE | MDB_DUPSORT);

    MDB_val key, data;
    char sval[32];
    char kval[sizeof(int)];
    memset(sval, 0, sizeof(sval));

    key.mv_size = sizeof(int);
    key.mv_data = kval;
    data.mv_size = sizeof(sval);
    data.mv_data = sval;

    j = 0;
    for (i = 0; i < count; i++) {
        // Key changes only every 16 entries (when i & 0x0f == 0)
        if (!(i & 0x0f))
            snprintf(kval, sizeof(kval), "%03x", values[i]);
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);

        rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
        if (rc == MDB_KEYEXIST) {
            j++;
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

    // Phase 3: Random deletion with key+data specification
    // Note: mtest3.c deletes using both key and data, which removes specific duplicates
    srand(FIXED_SEED + 1);
    j = 0;
    for (i = count - 1; i > -1; i -= (rand() % 5)) {
        j++;
        txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

        // Key is based on values[i & ~0x0f] (rounded down to multiple of 16)
        snprintf(kval, sizeof(kval), "%03x", values[i & ~0x0f]);
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);

        key.mv_size = sizeof(int);
        key.mv_data = kval;
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        rc = mdb_del(txn, tenv.dbi, &key, &data);
        if (rc == MDB_NOTFOUND) {
            j--;
            mdb_txn_abort(txn);
        } else {
            REQUIRE(rc == MDB_SUCCESS);
            REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
        }
    }
    CHECK(j > 0);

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
    CHECK(forward_count > 0);

    // Backward (MDB_PREV)
    int backward_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_PREV)) == MDB_SUCCESS) {
        backward_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(backward_count > 0);
    // Note: forward/backward counts may differ by 1 due to cursor positioning after NOTFOUND

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);

    free(values);
}

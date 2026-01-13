/* test_mdb_subdbs.cpp - doctest conversion of mtest2.c
 * Tests: named sub-databases with FDS_CREATE flag, MDB_MAXDBS environment option,
 * cursor navigation in sub-databases.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_subdbs";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("Named sub-database creation with FDS_CREATE") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, FDS_FIXEDMAP,
                 test_utils::DEFAULT_MAP_SIZE, 1);
    FDS_txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", FDS_CREATE);

    // Verify we can put data in the named database
    char kbuf[] = "testkey";
    char dbuf[] = "testdata";
    FDS_val key = {strlen(kbuf) + 1, kbuf};
    FDS_val data = {strlen(dbuf) + 1, dbuf};

    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    // Verify data persists
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == MDB_SUCCESS);
    FDS_val rdata{};
    REQUIRE(fds_get(txn, tenv.dbi, &key, &rdata) == MDB_SUCCESS);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "testdata") == 0);
    fds_txn_abort(txn);
}

TEST_CASE("Opening sub-database without FDS_CREATE fails") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, FDS_FIXEDMAP,
                 test_utils::DEFAULT_MAP_SIZE, 1);
    FDS_txn *txn = nullptr;
    FDS_tid dbi = 0;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    // Try to open non-existent database without FDS_CREATE
    const int rc = fds_table_open(txn, "nonexistent", 0, &dbi);
    CHECK(rc == MDB_NOTFOUND);

    fds_txn_abort(txn);
}

TEST_CASE("Put with FDS_NOOVERWRITE in named sub-database") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, FDS_FIXEDMAP,
                 test_utils::DEFAULT_MAP_SIZE, 1);
    FDS_txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", FDS_CREATE);

    srand(test_utils::FIXED_SEED);
    const int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    char sval[32] = "";
    int duplicates = 0;

    FDS_val key = {sizeof(int), sval};
    FDS_val data{};

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int rc = fds_put(txn, tenv.dbi, &key, &data, FDS_NOOVERWRITE);
        if (rc == MDB_KEYEXIST) {
            duplicates++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(rc == MDB_SUCCESS);
        }
    }

    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    // Verify entry count in the named sub-database
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == MDB_SUCCESS);
    FDS_stat mst;
    REQUIRE(fds_table_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == static_cast<size_t>(count - duplicates));
    fds_txn_abort(txn);

    free(values);
}

TEST_CASE("Cursor forward navigation (MDB_NEXT) in named sub-database") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, FDS_FIXEDMAP,
                 test_utils::DEFAULT_MAP_SIZE, 1);
    FDS_txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", FDS_CREATE);

    char kbuf[32];
    char dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        FDS_val key = {strlen(kbuf) + 1, kbuf};
        FDS_val data = {strlen(dbuf) + 1, dbuf};
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == MDB_SUCCESS);

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    FDS_val key{};
    FDS_val data{};
    int entry_count = 0;
    int rc = 0;
    while ((rc = fds_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        entry_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(entry_count == 100);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("Cursor backward navigation (MDB_PREV) in named sub-database") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, FDS_FIXEDMAP,
                 test_utils::DEFAULT_MAP_SIZE, 1);
    FDS_txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", FDS_CREATE);

    char kbuf[32];
    char dbuf[64];

    for (int i = 0; i < 50; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        FDS_val key = {strlen(kbuf) + 1, kbuf};
        FDS_val data = {strlen(dbuf) + 1, dbuf};
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == MDB_SUCCESS);

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Start from end (MDB_LAST) and navigate backwards
    FDS_val key{};
    FDS_val data{};
    const int lastRc = fds_cursor_get(cursor, &key, &data, MDB_LAST);
    REQUIRE(lastRc == MDB_SUCCESS);

    int entry_count = 1;  // Count the LAST entry
    int rc = 0;
    while ((rc = fds_cursor_get(cursor, &key, &data, MDB_PREV)) == MDB_SUCCESS) {
        entry_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(entry_count == 50);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("Deletion in named sub-database") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, FDS_FIXEDMAP,
                 test_utils::DEFAULT_MAP_SIZE, 1);
    FDS_txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", FDS_CREATE);

    srand(test_utils::FIXED_SEED);
    const int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    char sval[32] = "";
    int duplicateCount = 0;

    FDS_val key = {sizeof(int), sval};
    FDS_val data{};

    // Insert values
    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int rc = fds_put(txn, tenv.dbi, &key, &data, FDS_NOOVERWRITE);
        if (rc == MDB_KEYEXIST) {
            duplicateCount++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(rc == MDB_SUCCESS);
        }
    }
    (void)duplicateCount;
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    // Random deletion pattern (matching mtest2.c)
    srand(test_utils::FIXED_SEED + 1);
    int deleted = 0;
    FDS_val delKey = {sizeof(int), sval};
    for (int i = count - 1; i > -1; i -= (rand() % 5) + 1) {
        deleted++;
        txn = nullptr;
        REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
        snprintf(sval, sizeof(sval), "%03x ", values[i]);

        const int rc = fds_del(txn, tenv.dbi, &delKey, nullptr);
        if (rc == MDB_NOTFOUND) {
            deleted--;
            fds_txn_abort(txn);
        } else {
            REQUIRE(rc == MDB_SUCCESS);
            REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);
        }
    }

    CHECK(deleted > 0);

    free(values);
}

TEST_CASE("Multiple named sub-databases") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, FDS_FIXEDMAP,
                 test_utils::DEFAULT_MAP_SIZE, 1);
    FDS_txn *txn = nullptr;
    FDS_tid dbi1 = 0, dbi2 = 0, dbi3 = 0;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    // Open multiple named databases
    REQUIRE(fds_table_open(txn, "db1", FDS_CREATE, &dbi1) == MDB_SUCCESS);
    REQUIRE(fds_table_open(txn, "db2", FDS_CREATE, &dbi2) == MDB_SUCCESS);
    REQUIRE(fds_table_open(txn, "db3", FDS_CREATE, &dbi3) == MDB_SUCCESS);

    // Put different data in each
    char kbuf[] = "key";
    FDS_val key = {strlen(kbuf) + 1, kbuf};

    char dbuf1[] = "data_from_db1";
    FDS_val data1 = {strlen(dbuf1) + 1, dbuf1};
    REQUIRE(fds_put(txn, dbi1, &key, &data1, 0) == MDB_SUCCESS);

    char dbuf2[] = "data_from_db2";
    FDS_val data2 = {strlen(dbuf2) + 1, dbuf2};
    REQUIRE(fds_put(txn, dbi2, &key, &data2, 0) == MDB_SUCCESS);

    char dbuf3[] = "data_from_db3";
    FDS_val data3 = {strlen(dbuf3) + 1, dbuf3};
    REQUIRE(fds_put(txn, dbi3, &key, &data3, 0) == MDB_SUCCESS);

    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    // Verify each database has its own data
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == MDB_SUCCESS);

    FDS_val rdata{};
    REQUIRE(fds_get(txn, dbi1, &key, &rdata) == MDB_SUCCESS);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "data_from_db1") == 0);

    REQUIRE(fds_get(txn, dbi2, &key, &rdata) == MDB_SUCCESS);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "data_from_db2") == 0);

    REQUIRE(fds_get(txn, dbi3, &key, &rdata) == MDB_SUCCESS);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "data_from_db3") == 0);

    fds_txn_abort(txn);

    // Cleanup additional dbis
    fds_table_close(tenv.env, dbi1);
    fds_table_close(tenv.env, dbi2);
    fds_table_close(tenv.env, dbi3);
    tenv.dbi = 0;  // Prevent double-close in destructor
}

TEST_CASE("MDB_MAXDBS limit enforcement") {
    TestEnv tenv(2, FDS_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE,
                 1);  // Only allow 2 named databases
    FDS_txn *txn = nullptr;
    FDS_tid dbi1 = 0, dbi2 = 0, dbi3 = 0;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    // First two should succeed
    REQUIRE(fds_table_open(txn, "db1", FDS_CREATE, &dbi1) == MDB_SUCCESS);
    REQUIRE(fds_table_open(txn, "db2", FDS_CREATE, &dbi2) == MDB_SUCCESS);

    // Third should fail with MDB_DBS_FULL
    const int rc = fds_table_open(txn, "db3", FDS_CREATE, &dbi3);
    CHECK(rc == MDB_DBS_FULL);

    fds_txn_abort(txn);

    fds_table_close(tenv.env, dbi1);
    fds_table_close(tenv.env, dbi2);
    tenv.dbi = 0;  // Prevent double-close in destructor
}

TEST_CASE("Full mtest2.c workflow replication") {
    // Replicate exact sequence from mtest2.c for compatibility verification
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, FDS_FIXEDMAP,
                 test_utils::DEFAULT_MAP_SIZE, 1);
    FDS_txn *txn = nullptr;
    FDS_cursor *cursor = nullptr;

    srand(test_utils::FIXED_SEED);
    const int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with FDS_NOOVERWRITE in named sub-database
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id1", FDS_CREATE);

    char sval[32] = "";
    int duplicateCount = 0;

    FDS_val key = {sizeof(int), sval};
    FDS_val data{};

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int rc = fds_put(txn, tenv.dbi, &key, &data, FDS_NOOVERWRITE);
        if (rc == MDB_KEYEXIST) {
            duplicateCount++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(rc == MDB_SUCCESS);
        }
    }
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    FDS_stat mst;
    REQUIRE(fds_db_stat(tenv.env, &mst) == MDB_SUCCESS);

    // Phase 2: Read all with cursor
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == MDB_SUCCESS);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    int read_count = 0;
    int rc = 0;
    while ((rc = fds_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        read_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(read_count == count - duplicateCount);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);

    // Phase 3: Random deletion
    srand(test_utils::FIXED_SEED + 1);
    int deleteCount = 0;
    FDS_val delKey = {sizeof(int), sval};
    for (int i = count - 1; i > -1; i -= (rand() % 5) + 1) {
        deleteCount++;
        txn = nullptr;
        REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
        snprintf(sval, sizeof(sval), "%03x ", values[i]);

        const int delRc = fds_del(txn, tenv.dbi, &delKey, nullptr);
        if (delRc == MDB_NOTFOUND) {
            deleteCount--;
            fds_txn_abort(txn);
        } else {
            REQUIRE(delRc == MDB_SUCCESS);
            REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);
        }
    }
    (void)deleteCount;

    // Phase 4: Cursor navigation after deletion
    REQUIRE(fds_db_stat(tenv.env, &mst) == MDB_SUCCESS);
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == MDB_SUCCESS);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Forward (MDB_NEXT)
    FDS_val navKey{};
    FDS_val navData{};
    int forward_count = 0;
    while ((rc = fds_cursor_get(cursor, &navKey, &navData, MDB_NEXT)) == MDB_SUCCESS) {
        forward_count++;
    }
    CHECK(rc == MDB_NOTFOUND);

    // Backward (MDB_PREV) - start from last entry
    const int lastRc = fds_cursor_get(cursor, &navKey, &navData, MDB_LAST);
    REQUIRE(lastRc == MDB_SUCCESS);
    int backward_count = 1;  // Count the LAST entry
    while ((rc = fds_cursor_get(cursor, &navKey, &navData, MDB_PREV)) == MDB_SUCCESS) {
        backward_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(forward_count == backward_count);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);

    free(values);
}

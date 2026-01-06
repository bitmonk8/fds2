/* test_mdb_cursor_put.cpp - doctest conversion of mtest5.c
 * Tests: cursor put operations (mdb_cursor_put), MDB_NODUPDATA with cursors,
 * cursor deletion.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_cursor_put";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("Cursor put with MDB_NODUPDATA") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "cursor_put_db", MDB_CREATE | MDB_DUPSORT);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val key, data;
    char kbuf[] = "testkey";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    char dbuf[] = "testdata";
    data.mv_size = strlen(dbuf) + 1;
    data.mv_data = dbuf;

    // Insert using cursor with MDB_NODUPDATA
    REQUIRE(mdb_cursor_put(cursor, &key, &data, MDB_NODUPDATA) == MDB_SUCCESS);

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify entry exists
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_stat mst;
    REQUIRE(mdb_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == 1);
    mdb_txn_abort(txn);
}

TEST_CASE("Cursor put skips duplicate key-data pairs") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "cursor_put_db", MDB_CREATE | MDB_DUPSORT);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    char dbuf[] = "samedata";
    data.mv_size = strlen(dbuf) + 1;
    data.mv_data = dbuf;

    // First insert should succeed
    REQUIRE(mdb_cursor_put(cursor, &key, &data, MDB_NODUPDATA) == MDB_SUCCESS);

    // Second insert with same key+data should return MDB_KEYEXIST
    rc = mdb_cursor_put(cursor, &key, &data, MDB_NODUPDATA);
    CHECK(rc == MDB_KEYEXIST);

    // Different data with same key should succeed
    char dbuf2[] = "different";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(mdb_cursor_put(cursor, &key, &data, MDB_NODUPDATA) == MDB_SUCCESS);

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify only 2 entries exist
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_stat mst;
    REQUIRE(mdb_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == 2);
    mdb_txn_abort(txn);
}

TEST_CASE("Cursor put with key reuse pattern") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "cursor_put_db", MDB_CREATE | MDB_DUPSORT);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val key, data;
    char kval[sizeof(int)];
    char sval[32];
    memset(sval, 0, sizeof(sval));

    key.mv_size = sizeof(int);
    key.mv_data = kval;
    data.mv_size = sizeof(sval);
    data.mv_data = sval;

    // Insert 32 entries with key changing every 16 entries (like mtest5.c)
    int values[32];
    srand(test_utils::FIXED_SEED);
    for (int i = 0; i < 32; i++) {
        values[i] = rand() % 1024;
    }

    for (int i = 0; i < 32; i++) {
        // Key changes only when (i & 0x0f) == 0 (every 16 entries)
        if (!(i & 0x0f))
            snprintf(kval, sizeof(kval), "%03x", values[i]);
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);

        int rc = mdb_cursor_put(cursor, &key, &data, MDB_NODUPDATA);
        // May get duplicates due to random values
        CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    }

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify entries stored (count depends on duplicates)
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_stat mst;
    REQUIRE(mdb_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries > 0);
    CHECK(mst.ms_entries <= 32);
    mdb_txn_abort(txn);
}

TEST_CASE("Deletion of specific duplicates") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "cursor_put_db", MDB_CREATE | MDB_DUPSORT);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    // Insert three data values for same key using cursor
    char dbuf1[] = "data1";
    data.mv_size = strlen(dbuf1) + 1;
    data.mv_data = dbuf1;
    REQUIRE(mdb_cursor_put(cursor, &key, &data, MDB_NODUPDATA) == MDB_SUCCESS);

    char dbuf2[] = "data2";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(mdb_cursor_put(cursor, &key, &data, MDB_NODUPDATA) == MDB_SUCCESS);

    char dbuf3[] = "data3";
    data.mv_size = strlen(dbuf3) + 1;
    data.mv_data = dbuf3;
    REQUIRE(mdb_cursor_put(cursor, &key, &data, MDB_NODUPDATA) == MDB_SUCCESS);

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Delete only data2 by specifying both key and data
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(mdb_del(txn, tenv.dbi, &key, &data) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify data2 is gone but data1 and data3 remain
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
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

TEST_CASE("Cursor navigation after deletion") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "cursor_put_db", MDB_CREATE | MDB_DUPSORT);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val key, data;

    // Insert entries with multiple keys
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
            REQUIRE(mdb_cursor_put(cursor, &key, &data, MDB_NODUPDATA) ==
                    MDB_SUCCESS);
        }
    }
    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Delete some entries
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    char kbuf[] = "key1";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;
    char dbuf[] = "data1_2";
    data.mv_size = strlen(dbuf) + 1;
    data.mv_data = dbuf;
    REQUIRE(mdb_del(txn, tenv.dbi, &key, &data) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Navigate forward (MDB_NEXT) and backward (MDB_PREV)
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Forward iteration
    int forward_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        forward_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(forward_count == 11);  // 12 - 1 deleted

    // Backward iteration (cursor is unpositioned after forward MDB_NOTFOUND)
    // First MDB_PREV returns last entry, then continues backwards
    // After forward exhaustion, backward count is N-1 because cursor was at
    // last entry when NOTFOUND
    int backward_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_PREV)) == MDB_SUCCESS) {
        backward_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(backward_count == 10);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("Full mtest5.c workflow replication") {
    // Replicate exact sequence from mtest5.c for compatibility verification
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;
    int rc;
    int i, j;

    srand(test_utils::FIXED_SEED);

    int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with mdb_cursor_put() and MDB_NODUPDATA
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id2", MDB_CREATE | MDB_DUPSORT);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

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

        rc = mdb_cursor_put(cursor, &key, &data, MDB_NODUPDATA);
        if (rc == MDB_KEYEXIST) {
            j++;
        } else {
            REQUIRE(rc == MDB_SUCCESS);
        }
    }
    mdb_cursor_close(cursor);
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
    srand(test_utils::FIXED_SEED + 1);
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

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);

    free(values);
}

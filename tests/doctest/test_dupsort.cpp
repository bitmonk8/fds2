/* test_mdb_dupsort.cpp - doctest conversion of mtest3.c
 * Tests: sorted duplicates (FDS_DUPSORT), FDS_NODUPDATA flag,
 * deletion with key+data specification.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_dupsort";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("FDS_DUPSORT database creation") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", FDS_CREATE | FDS_DUPSORT);

    // Verify we can put multiple data values for the same key
    fds::val key, data;
    char kbuf[] = "testkey";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    char dbuf1[] = "data1";
    data.mv_size = strlen(dbuf1) + 1;
    data.mv_data = dbuf1;
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    char dbuf2[] = "data2";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    char dbuf3[] = "data3";
    data.mv_size = strlen(dbuf3) + 1;
    data.mv_data = dbuf3;
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify all three values are stored
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::stat mst;
    REQUIRE(fds_table_stat(txn, tenv.dbi, &mst) == FDS_SUCCESS);
    CHECK(mst.ms_entries == 3);
    fds_txn_abort(txn);
}

TEST_CASE("FDS_NODUPDATA prevents duplicate data values") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", FDS_CREATE | FDS_DUPSORT);

    fds::val key, data;
    char kbuf[] = "testkey";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    char dbuf[] = "samedata";
    data.mv_size = strlen(dbuf) + 1;
    data.mv_data = dbuf;

    // First insert should succeed
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA) == FDS_SUCCESS);

    // Second insert with same data should return FDS_KEYEXIST
    const int rc = fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
    CHECK(rc == FDS_KEYEXIST);

    // Different data should succeed
    char dbuf2[] = "different";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA) == FDS_SUCCESS);

    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify only 2 entries exist
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::stat mst;
    REQUIRE(fds_table_stat(txn, tenv.dbi, &mst) == FDS_SUCCESS);
    CHECK(mst.ms_entries == 2);
    fds_txn_abort(txn);
}

TEST_CASE("Sorted duplicate ordering") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", FDS_CREATE | FDS_DUPSORT);

    fds::val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    // Insert data values out of order
    const char *values[] = {"zebra", "apple", "mango", "banana"};
    for (int i = 0; i < 4; i++) {
        data.mv_size = strlen(values[i]) + 1;
        data.mv_data = const_cast<char *>(values[i]);
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify they come out in sorted order
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    const char *expected[] = {"apple", "banana", "mango", "zebra"};
    int idx = 0;
    int rc = 0;
    while ((rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == FDS_SUCCESS) {
        CHECK(strcmp(static_cast<char *>(data.mv_data), expected[idx]) == 0);
        idx++;
    }
    CHECK(rc == FDS_NOTFOUND);
    CHECK(idx == 4);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("Deletion with key+data specification") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", FDS_CREATE | FDS_DUPSORT);

    fds::val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    // Insert multiple data values for same key
    char dbuf1[] = "data1";
    data.mv_size = strlen(dbuf1) + 1;
    data.mv_data = dbuf1;
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    char dbuf2[] = "data2";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    char dbuf3[] = "data3";
    data.mv_size = strlen(dbuf3) + 1;
    data.mv_data = dbuf3;
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Delete only data2 by specifying both key and data
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(fds_del(txn, tenv.dbi, &key, &data) == FDS_SUCCESS);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify data2 is gone but data1 and data3 remain
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    int rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::First);
    REQUIRE(rc == FDS_SUCCESS);
    CHECK(strcmp(static_cast<char *>(data.mv_data), "data1") == 0);

    rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next);
    REQUIRE(rc == FDS_SUCCESS);
    CHECK(strcmp(static_cast<char *>(data.mv_data), "data3") == 0);

    rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next);
    CHECK(rc == FDS_NOTFOUND);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("Deletion without data deletes all duplicates") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", FDS_CREATE | FDS_DUPSORT);

    fds::val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    // Insert multiple data values
    for (int i = 0; i < 5; i++) {
        char dbuf[16];
        snprintf(dbuf, sizeof(dbuf), "data%d", i);
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Delete with key only (nullptr for data) removes all duplicates
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    REQUIRE(fds_del(txn, tenv.dbi, &key, nullptr) == FDS_SUCCESS);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify all entries are gone
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::stat mst;
    REQUIRE(fds_table_stat(txn, tenv.dbi, &mst) == FDS_SUCCESS);
    CHECK(mst.ms_entries == 0);
    fds_txn_abort(txn);
}

TEST_CASE("Cursor navigation in DUPSORT database") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", FDS_CREATE | FDS_DUPSORT);

    fds::val key, data;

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
            REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
        }
    }
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Navigate with CursorOp::Next (iterates all key+data pairs)
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    int total_count = 0;
    int rc = 0;
    while ((rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == FDS_SUCCESS) {
        total_count++;
    }
    CHECK(rc == FDS_NOTFOUND);
    CHECK(total_count == 12);  // 3 keys * 4 data values

    // Navigate backward with CursorOp::Prev
    rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Last);
    REQUIRE(rc == FDS_SUCCESS);
    int backward_count = 1;
    while ((rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Prev)) == FDS_SUCCESS) {
        backward_count++;
    }
    CHECK(rc == FDS_NOTFOUND);
    CHECK(backward_count == 12);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("Full mtest3.c workflow replication") {
    // Replicate exact sequence from mtest3.c for compatibility verification
    TestEnv tenv;
    fds::txn *txn = nullptr;

    srand(test_utils::FIXED_SEED);

    const int count = (rand() % 384) + 64;
    int *const values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with FDS_DUPSORT and FDS_NODUPDATA
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "id2", FDS_CREATE | FDS_DUPSORT);

    fds::val key, data;
    char sval[32];
    char kval[sizeof(int)];
    memset(sval, 0, sizeof(sval));

    key.mv_size = sizeof(int);
    key.mv_data = kval;
    data.mv_size = sizeof(sval);
    data.mv_data = sval;

    int duplicateCount = 0;
    for (int i = 0; i < count; i++) {
        // Key changes only every 16 entries (when i & 0x0f == 0)
        if (!(i & 0x0f))
            snprintf(kval, sizeof(kval), "%03x", values[i]);
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);

        const int rc = fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
        if (rc == FDS_KEYEXIST) {
            duplicateCount++;
        } else {
            REQUIRE(rc == FDS_SUCCESS);
        }
    }
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    fds::stat mst;
    REQUIRE(fds_db_stat(tenv.env, &mst) == FDS_SUCCESS);

    // Phase 2: Read all with cursor
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    int read_count = 0;
    int rc = 0;
    while ((rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == FDS_SUCCESS) {
        read_count++;
    }
    CHECK(rc == FDS_NOTFOUND);
    CHECK(read_count == count - duplicateCount);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);

    // Phase 3: Random deletion with key+data specification
    // Note: mtest3.c deletes using both key and data, which removes specific
    // duplicates
    srand(test_utils::FIXED_SEED + 1);
    int deleteCount = 0;
    for (int i = count - 1; i > -1; i -= (rand() % 5)) {
        deleteCount++;
        txn = nullptr;
        REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);

        // Key is based on values[i & ~0x0f] (rounded down to multiple of 16)
        snprintf(kval, sizeof(kval), "%03x", values[i & ~0x0f]);
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);

        key.mv_size = sizeof(int);
        key.mv_data = kval;
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int delRc = fds_del(txn, tenv.dbi, &key, &data);
        if (delRc == FDS_NOTFOUND) {
            deleteCount--;
            fds_txn_abort(txn);
        } else {
            REQUIRE(delRc == FDS_SUCCESS);
            REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);
        }
    }
    CHECK(deleteCount > 0);

    // Phase 4: Cursor navigation after deletion
    REQUIRE(fds_db_stat(tenv.env, &mst) == FDS_SUCCESS);
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::cursor *navCursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &navCursor) == FDS_SUCCESS);

    // Forward (CursorOp::Next)
    int forward_count = 0;
    int navRc = 0;
    while ((navRc = fds_cursor_get(navCursor, &key, &data, fds::CursorOp::Next)) == FDS_SUCCESS) {
        forward_count++;
    }
    CHECK(navRc == FDS_NOTFOUND);
    CHECK(forward_count > 0);

    // Backward (CursorOp::Prev)
    int backward_count = 0;
    while ((navRc = fds_cursor_get(navCursor, &key, &data, fds::CursorOp::Prev)) == FDS_SUCCESS) {
        backward_count++;
    }
    CHECK(navRc == FDS_NOTFOUND);
    CHECK(backward_count > 0);
    // Note: forward/backward counts may differ by 1 due to cursor positioning
    // after NOTFOUND

    fds_cursor_close(navCursor);
    fds_txn_abort(txn);

    free(values);
}

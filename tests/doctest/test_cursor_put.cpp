/* test_fds_cursor_put.cpp - doctest conversion of mtest5.c
 * Tests: cursor put operations (fds_cursor_put), FDS_NODUPDATA with cursors,
 * cursor deletion.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_cursor_put";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("Cursor put with FDS_NODUPDATA") {
    TestEnv tenv;
    fds::txn *txn = nullptr;
    fds::cursor *cursor = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "cursor_put_db", FDS_CREATE | FDS_DUPSORT);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    char kbuf[] = "testkey";
    fds::val key = {strlen(kbuf) + 1, kbuf};

    char dbuf[] = "testdata";
    fds::val data = {strlen(dbuf) + 1, dbuf};

    // Insert using cursor with FDS_NODUPDATA
    REQUIRE(fds_cursor_put(cursor, &key, &data, FDS_NODUPDATA) == FDS_SUCCESS);

    fds_cursor_close(cursor);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify entry exists
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::stat mst;
    REQUIRE(fds_table_stat(txn, tenv.dbi, &mst) == FDS_SUCCESS);
    CHECK(mst.ms_entries == 1);
    fds_txn_abort(txn);
}

TEST_CASE("Cursor put skips duplicate key-data pairs") {
    TestEnv tenv;
    fds::txn *txn = nullptr;
    fds::cursor *cursor = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "cursor_put_db", FDS_CREATE | FDS_DUPSORT);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    char kbuf[] = "key";
    fds::val key = {strlen(kbuf) + 1, kbuf};

    char dbuf[] = "samedata";
    fds::val data = {strlen(dbuf) + 1, dbuf};

    // First insert should succeed
    REQUIRE(fds_cursor_put(cursor, &key, &data, FDS_NODUPDATA) == FDS_SUCCESS);

    // Second insert with same key+data should return FDS_KEYEXIST
    const int rc = fds_cursor_put(cursor, &key, &data, FDS_NODUPDATA);
    CHECK(rc == FDS_KEYEXIST);

    // Different data with same key should succeed
    char dbuf2[] = "different";
    fds::val data2 = {strlen(dbuf2) + 1, dbuf2};
    REQUIRE(fds_cursor_put(cursor, &key, &data2, FDS_NODUPDATA) == FDS_SUCCESS);

    fds_cursor_close(cursor);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify only 2 entries exist
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::stat mst;
    REQUIRE(fds_table_stat(txn, tenv.dbi, &mst) == FDS_SUCCESS);
    CHECK(mst.ms_entries == 2);
    fds_txn_abort(txn);
}

TEST_CASE("Cursor put with key reuse pattern") {
    TestEnv tenv;
    fds::txn *txn = nullptr;
    fds::cursor *cursor = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "cursor_put_db", FDS_CREATE | FDS_DUPSORT);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    char kval[sizeof(int)];
    char sval[32];
    memset(sval, 0, sizeof(sval));

    fds::val key = {sizeof(int), kval};
    fds::val data = {sizeof(sval), sval};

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

        const int rc = fds_cursor_put(cursor, &key, &data, FDS_NODUPDATA);
        // May get duplicates due to random values
        CHECK((rc == FDS_SUCCESS || rc == FDS_KEYEXIST));
    }

    fds_cursor_close(cursor);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify entries stored (count depends on duplicates)
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::stat mst;
    REQUIRE(fds_table_stat(txn, tenv.dbi, &mst) == FDS_SUCCESS);
    CHECK(mst.ms_entries > 0);
    CHECK(mst.ms_entries <= 32);
    fds_txn_abort(txn);
}

TEST_CASE("Deletion of specific duplicates") {
    TestEnv tenv;
    fds::txn *txn = nullptr;
    fds::cursor *cursor = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "cursor_put_db", FDS_CREATE | FDS_DUPSORT);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    char kbuf[] = "key";
    fds::val key = {strlen(kbuf) + 1, kbuf};

    // Insert three data values for same key using cursor
    char dbuf1[] = "data1";
    fds::val data1 = {strlen(dbuf1) + 1, dbuf1};
    REQUIRE(fds_cursor_put(cursor, &key, &data1, FDS_NODUPDATA) == FDS_SUCCESS);

    char dbuf2[] = "data2";
    fds::val data2 = {strlen(dbuf2) + 1, dbuf2};
    REQUIRE(fds_cursor_put(cursor, &key, &data2, FDS_NODUPDATA) == FDS_SUCCESS);

    char dbuf3[] = "data3";
    fds::val data3 = {strlen(dbuf3) + 1, dbuf3};
    REQUIRE(fds_cursor_put(cursor, &key, &data3, FDS_NODUPDATA) == FDS_SUCCESS);

    fds_cursor_close(cursor);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Delete only data2 by specifying both key and data
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    fds::val delData = {strlen(dbuf2) + 1, dbuf2};
    REQUIRE(fds_del(txn, tenv.dbi, &key, &delData) == FDS_SUCCESS);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify data2 is gone but data1 and data3 remain
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    fds::val data{};
    const int rc1 = fds_cursor_get(cursor, &key, &data, fds::CursorOp::First);
    REQUIRE(rc1 == FDS_SUCCESS);
    CHECK(strcmp(static_cast<char *>(data.mv_data), "data1") == 0);

    const int rc2 = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next);
    REQUIRE(rc2 == FDS_SUCCESS);
    CHECK(strcmp(static_cast<char *>(data.mv_data), "data3") == 0);

    const int rc3 = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next);
    CHECK(rc3 == FDS_NOTFOUND);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("Cursor navigation after deletion") {
    TestEnv tenv;
    fds::txn *txn = nullptr;
    fds::cursor *cursor = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "cursor_put_db", FDS_CREATE | FDS_DUPSORT);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Insert entries with multiple keys
    for (int k = 0; k < 3; k++) {
        char kbuf[16];
        snprintf(kbuf, sizeof(kbuf), "key%d", k);
        fds::val key = {strlen(kbuf) + 1, kbuf};

        for (int d = 0; d < 4; d++) {
            char dbuf[16];
            snprintf(dbuf, sizeof(dbuf), "data%d_%d", k, d);
            fds::val data = {strlen(dbuf) + 1, dbuf};
            REQUIRE(fds_cursor_put(cursor, &key, &data, FDS_NODUPDATA) ==
                    FDS_SUCCESS);
        }
    }
    fds_cursor_close(cursor);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Delete some entries
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    char delKbuf[] = "key1";
    fds::val delKey = {strlen(delKbuf) + 1, delKbuf};
    char delDbuf[] = "data1_2";
    fds::val delData = {strlen(delDbuf) + 1, delDbuf};
    REQUIRE(fds_del(txn, tenv.dbi, &delKey, &delData) == FDS_SUCCESS);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Navigate forward (CursorOp::Next) and backward (CursorOp::Prev)
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Forward iteration
    fds::val key{};
    fds::val data{};
    int forward_count = 0;
    int rc = 0;
    while ((rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == FDS_SUCCESS) {
        forward_count++;
    }
    CHECK(rc == FDS_NOTFOUND);
    CHECK(forward_count == 11);  // 12 - 1 deleted

    // Backward iteration (cursor is unpositioned after forward NOTFOUND)
    // First CursorOp::Prev returns last entry, then continues backwards
    // After forward exhaustion, backward count is N-1 because cursor was at
    // last entry when NOTFOUND
    int backward_count = 0;
    while ((rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Prev)) == FDS_SUCCESS) {
        backward_count++;
    }
    CHECK(rc == FDS_NOTFOUND);
    CHECK(backward_count == 10);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("Full mtest5.c workflow replication") {
    // Replicate exact sequence from mtest5.c for compatibility verification
    TestEnv tenv;
    fds::txn *txn = nullptr;
    fds::cursor *cursor = nullptr;

    srand(test_utils::FIXED_SEED);

    const int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with fds_cursor_put() and FDS_NODUPDATA
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "id2", FDS_CREATE | FDS_DUPSORT);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    char sval[32];
    char kval[sizeof(int)];
    memset(sval, 0, sizeof(sval));

    fds::val key = {sizeof(int), kval};
    fds::val data = {sizeof(sval), sval};

    int duplicateCount = 0;
    for (int i = 0; i < count; i++) {
        // Key changes only every 16 entries (when i & 0x0f == 0)
        if (!(i & 0x0f))
            snprintf(kval, sizeof(kval), "%03x", values[i]);
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);

        const int rc = fds_cursor_put(cursor, &key, &data, FDS_NODUPDATA);
        if (rc == FDS_KEYEXIST) {
            duplicateCount++;
        } else {
            REQUIRE(rc == FDS_SUCCESS);
        }
    }
    fds_cursor_close(cursor);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    fds::stat mst;
    REQUIRE(fds_db_stat(tenv.env, &mst) == FDS_SUCCESS);

    // Phase 2: Read all with cursor
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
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
    srand(test_utils::FIXED_SEED + 1);
    int deleteCount = 0;
    for (int i = count - 1; i > -1; i -= (rand() % 5)) {
        deleteCount++;
        txn = nullptr;
        REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);

        // Key is based on values[i & ~0x0f] (rounded down to multiple of 16)
        snprintf(kval, sizeof(kval), "%03x", values[i & ~0x0f]);
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);

        fds::val delKey = {sizeof(int), kval};
        fds::val delData = {sizeof(sval), sval};

        const int delRc = fds_del(txn, tenv.dbi, &delKey, &delData);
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
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Forward (CursorOp::Next)
    fds::val navKey{};
    fds::val navData{};
    int forward_count = 0;
    while ((rc = fds_cursor_get(cursor, &navKey, &navData, fds::CursorOp::Next)) == FDS_SUCCESS) {
        forward_count++;
    }
    CHECK(rc == FDS_NOTFOUND);
    CHECK(forward_count > 0);

    // Backward (CursorOp::Prev)
    int backward_count = 0;
    while ((rc = fds_cursor_get(cursor, &navKey, &navData, fds::CursorOp::Prev)) == FDS_SUCCESS) {
        backward_count++;
    }
    CHECK(rc == FDS_NOTFOUND);
    CHECK(backward_count > 0);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);

    free(values);
}

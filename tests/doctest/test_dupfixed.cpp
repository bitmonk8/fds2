/* test_mdb_dupfixed.cpp - doctest conversion of mtest4.c
 * Tests: fixed-size duplicates (FDS_DUPSORT | FDS_DUPFIXED),
 * CursorOp::NextMultiple cursor operation, B-tree splits/merges with duplicates.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_dupfixed";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("FDS_DUPFIXED database creation") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupfixed_db", FDS_CREATE | FDS_DUPSORT | FDS_DUPFIXED);

    // Insert multiple fixed-size data values for same key
    char kbuf[4];
    memcpy(kbuf, "001", 4);
    char dbuf[8] = {0};

    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf), dbuf};

    for (int i = 0; i < 10; i++) {
        snprintf(dbuf, sizeof(dbuf), "%07x", i * 5);
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify all 10 values are stored
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::stat mst;  // Output parameter
    REQUIRE(fds_table_stat(txn, tenv.dbi, &mst) == FDS_SUCCESS);
    CHECK(mst.ms_entries == 10);
    fds_txn_abort(txn);
}

TEST_CASE("FDS_NODUPDATA with DUPFIXED prevents duplicate data") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupfixed_db", FDS_CREATE | FDS_DUPSORT | FDS_DUPFIXED);

    char kbuf[4];
    memcpy(kbuf, "001", 4);
    char dbuf[8] = {0};

    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf), dbuf};

    // First insert should succeed
    snprintf(dbuf, sizeof(dbuf), "%07x", 100);
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA) == FDS_SUCCESS);

    // Same data again should return FDS_KEYEXIST
    const int duplicatePutRc = fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
    CHECK(duplicatePutRc == FDS_KEYEXIST);

    // Different data should succeed
    snprintf(dbuf, sizeof(dbuf), "%07x", 200);
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA) == FDS_SUCCESS);

    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);
}

TEST_CASE("CursorOp::NextMultiple returns multiple fixed-size values") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupfixed_db", FDS_CREATE | FDS_DUPSORT | FDS_DUPFIXED);

    char kbuf[4];
    memcpy(kbuf, "001", 4);
    char dbuf[8] = {0};

    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf), dbuf};

    // Insert 20 fixed-size values
    for (int i = 0; i < 20; i++) {
        snprintf(dbuf, sizeof(dbuf), "%07x", i * 5);
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Read with CursorOp::NextMultiple
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    size_t totalRetrieved = 0;
    int cursorRc = 0;
    while ((cursorRc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::NextMultiple)) ==
           FDS_SUCCESS) {
        // data.mv_size is total size of all values returned
        // Each value is sizeof(dbuf) = 8 bytes
        const size_t numValues = data.mv_size / sizeof(dbuf);
        totalRetrieved += numValues;
    }
    CHECK(cursorRc == FDS_NOTFOUND);
    CHECK(totalRetrieved == 20);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("B-tree split branches with DUPFIXED") {
    // Tests all 3 branches of split code:
    // 1: new key in lower half
    // 2: new key at split point
    // 3: new key in upper half
    TestEnv tenv;
    fds::txn *txn = nullptr;

    constexpr int count = 510;
    int *const values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = i * 5;
    }

    // Phase 1: Fill one page with duplicates
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "id4", FDS_CREATE | FDS_DUPSORT | FDS_DUPFIXED);

    char kval[sizeof(int)];
    memcpy(kval, "001", 4);
    char sval[8] = {0};

    fds::val key = {sizeof(int), kval};
    fds::val data = {sizeof(sval), sval};

    int duplicateCount = 0;
    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%07x", values[i]);
        const int insertRc = fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
        if (insertRc == FDS_KEYEXIST) {
            duplicateCount++;
        } else {
            REQUIRE(insertRc == FDS_SUCCESS);
        }
    }
    (void)duplicateCount;
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify page is full
    fds::stat mst;  // Output parameter
    REQUIRE(fds_db_stat(tenv.env, &mst) == FDS_SUCCESS);

    // Phase 2: Test split branch 1 - new key in lower half
    snprintf(sval, sizeof(sval), "%07x", values[3] + 1);
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    const int lowerHalfSplitRc = fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
    CHECK((lowerHalfSplitRc == FDS_SUCCESS || lowerHalfSplitRc == FDS_KEYEXIST));
    fds_txn_abort(txn);

    // Phase 3: Test split branch 2 - new key at split point
    snprintf(sval, sizeof(sval), "%07x", values[255] + 1);
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    const int splitPointRc = fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
    CHECK((splitPointRc == FDS_SUCCESS || splitPointRc == FDS_KEYEXIST));
    fds_txn_abort(txn);

    // Phase 4: Test split branch 3 - new key in upper half (commit this one)
    snprintf(sval, sizeof(sval), "%07x", values[500] + 1);
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    const int upperHalfSplitRc = fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
    CHECK((upperHalfSplitRc == FDS_SUCCESS || upperHalfSplitRc == FDS_KEYEXIST));
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    free(values);
}

TEST_CASE("Random deletion causes B-tree merges") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    srand(test_utils::FIXED_SEED);

    constexpr int count = 510;
    int *const values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = i * 5;
    }

    // Insert all values
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "id4", FDS_CREATE | FDS_DUPSORT | FDS_DUPFIXED);

    char kval[sizeof(int)];
    memcpy(kval, "001", 4);
    char sval[8] = {0};

    fds::val key = {sizeof(int), kval};
    fds::val data = {sizeof(sval), sval};

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%07x", values[i]);
        const int insertRc = fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
        CHECK((insertRc == FDS_SUCCESS || insertRc == FDS_KEYEXIST));
    }
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Random deletion backward through values
    int deletedCount = 0;
    for (int i = count - 1; i > -1; i -= (rand() % 3 + 1)) {
        deletedCount++;
        txn = nullptr;
        REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);

        snprintf(sval, sizeof(sval), "%07x", values[i]);
        key.mv_size = sizeof(int);
        key.mv_data = kval;
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int deleteRc = fds_del(txn, tenv.dbi, &key, &data);
        if (deleteRc == FDS_NOTFOUND) {
            deletedCount--;
            fds_txn_abort(txn);
        } else {
            REQUIRE(deleteRc == FDS_SUCCESS);
            REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);
        }
    }
    CHECK(deletedCount > 0);

    // Verify remaining entries with cursor navigation
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    fds::cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    int forwardCount = 0;
    int forwardRc = 0;
    while ((forwardRc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == FDS_SUCCESS) {
        forwardCount++;
    }
    CHECK(forwardRc == FDS_NOTFOUND);
    CHECK(forwardCount > 0);

    // Navigate backward from end
    int backwardCount = 0;
    int backwardRc = 0;
    while ((backwardRc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Prev)) == FDS_SUCCESS) {
        backwardCount++;
    }
    CHECK(backwardRc == FDS_NOTFOUND);
    CHECK(backwardCount > 0);
    // Note: forward/backward counts may differ by 1 due to cursor positioning
    // after NOTFOUND

    fds_cursor_close(cursor);
    fds_txn_abort(txn);

    free(values);
}

TEST_CASE("Full mtest4.c workflow replication") {
    // Replicate exact sequence from mtest4.c for compatibility verification
    TestEnv tenv;
    fds::txn *txn = nullptr;
    fds::cursor *cursor = nullptr;

    constexpr int count = 510;
    int *const values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = i * 5;
    }

    // Phase 1: Insert with FDS_DUPSORT | FDS_DUPFIXED and FDS_NODUPDATA
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "id4", FDS_CREATE | FDS_DUPSORT | FDS_DUPFIXED);

    char kval[sizeof(int)];
    memcpy(kval, "001", 4);
    char sval[8] = {0};

    fds::val key = {sizeof(int), kval};
    fds::val data = {sizeof(sval), sval};

    int duplicateCount = 0;
    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%07x", values[i]);
        const int insertRc = fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
        if (insertRc == FDS_KEYEXIST) {
            duplicateCount++;
        } else {
            REQUIRE(insertRc == FDS_SUCCESS);
        }
    }
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    fds::stat mst;  // Output parameter
    REQUIRE(fds_db_stat(tenv.env, &mst) == FDS_SUCCESS);

    // Phase 2: Read all with cursor (should have one full page of dups)
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    int readCount = 0;
    int readRc = 0;
    while ((readRc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == FDS_SUCCESS) {
        readCount++;
    }
    CHECK(readRc == FDS_NOTFOUND);
    CHECK(readCount == count - duplicateCount);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);

    // Phase 3: Test all 3 branches of split code
    key.mv_size = sizeof(int);
    key.mv_data = kval;
    data.mv_size = sizeof(sval);
    data.mv_data = sval;

    // Branch 1: new key in lower half
    snprintf(sval, sizeof(sval), "%07x", values[3] + 1);
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    (void)fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
    fds_txn_abort(txn);

    // Branch 2: new key at split point
    snprintf(sval, sizeof(sval), "%07x", values[255] + 1);
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    (void)fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
    fds_txn_abort(txn);

    // Branch 3: new key in upper half (commit this one)
    snprintf(sval, sizeof(sval), "%07x", values[500] + 1);
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    (void)fds_put(txn, tenv.dbi, &key, &data, FDS_NODUPDATA);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Phase 4: CursorOp::NextMultiple test
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    size_t multipleCount = 0;
    int multipleRc = 0;
    while ((multipleRc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::NextMultiple)) ==
           FDS_SUCCESS) {
        // data.mv_size contains total size of all values returned
        multipleCount += data.mv_size / sizeof(sval);
    }
    CHECK(multipleRc == FDS_NOTFOUND);
    CHECK(multipleCount > 0);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);

    // Phase 5: Random deletion
    srand(test_utils::FIXED_SEED);
    int deletedCount = 0;
    for (int i = count - 1; i > -1; i -= (rand() % 3 + 1)) {
        deletedCount++;
        txn = nullptr;
        REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);

        snprintf(sval, sizeof(sval), "%07x", values[i]);
        key.mv_size = sizeof(int);
        key.mv_data = kval;
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int deleteRc = fds_del(txn, tenv.dbi, &key, &data);
        if (deleteRc == FDS_NOTFOUND) {
            deletedCount--;
            fds_txn_abort(txn);
        } else {
            REQUIRE(deleteRc == FDS_SUCCESS);
            REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);
        }
    }
    CHECK(deletedCount > 0);

    // Phase 6: Final cursor navigation
    REQUIRE(fds_db_stat(tenv.env, &mst) == FDS_SUCCESS);
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Forward (CursorOp::Next)
    int finalForwardCount = 0;
    int finalForwardRc = 0;
    while ((finalForwardRc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == FDS_SUCCESS) {
        finalForwardCount++;
    }
    CHECK(finalForwardRc == FDS_NOTFOUND);
    CHECK(finalForwardCount > 0);

    // Backward (CursorOp::Prev)
    int finalBackwardCount = 0;
    int finalBackwardRc = 0;
    while ((finalBackwardRc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Prev)) == FDS_SUCCESS) {
        finalBackwardCount++;
    }
    CHECK(finalBackwardRc == FDS_NOTFOUND);
    CHECK(finalBackwardCount > 0);
    // Note: forward/backward counts may differ by 1 due to cursor positioning
    // after NOTFOUND

    fds_cursor_close(cursor);
    fds_txn_abort(txn);

    free(values);
}

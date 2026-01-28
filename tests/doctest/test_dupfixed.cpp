/* test_dupfixed.cpp - doctest conversion of mtest4.c
 * Tests: fixed-size duplicates (fds::TableFlags::DupSort | fds::TableFlags::DupFixed),
 * fds::CursorOp::NextMultiple cursor operation, B-tree splits/merges with duplicates.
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
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupfixed_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::DupFixed));

    // Insert multiple fixed-size data values for same key
    char kbuf[4];
    memcpy(kbuf, "001", 4);
    char dbuf[8] = {0};

    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf), dbuf};

    for (int i = 0; i < 10; i++) {
        snprintf(dbuf, sizeof(dbuf), "%07x", i * 5);
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }

    REQUIRE(txn.commit() == 0);

    // Verify all 10 values are stored
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::stat mst;  // Output parameter
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &mst) == 0);
    CHECK(mst.ms_entries == 10);
    txn.abort();
}

TEST_CASE("static_cast<unsigned>(fds::WriteFlags::NoDupData) with DUPFIXED prevents duplicate data") {
    TestEnv tenv;
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupfixed_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::DupFixed));

    char kbuf[4];
    memcpy(kbuf, "001", 4);
    char dbuf[8] = {0};

    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf), dbuf};

    // First insert should succeed
    snprintf(dbuf, sizeof(dbuf), "%07x", 100);
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    // Same data again should return fds::Error::KeyExist
    const int duplicatePutRc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
    CHECK(duplicatePutRc == static_cast<int>(fds::Error::KeyExist));

    // Different data should succeed
    snprintf(dbuf, sizeof(dbuf), "%07x", 200);
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    REQUIRE(txn.commit() == 0);
}

TEST_CASE("CursorOp::NextMultiple returns multiple fixed-size values") {
    TestEnv tenv;
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupfixed_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::DupFixed));

    char kbuf[4];
    memcpy(kbuf, "001", 4);
    char dbuf[8] = {0};

    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf), dbuf};

    // Insert 20 fixed-size values
    for (int i = 0; i < 20; i++) {
        snprintf(dbuf, sizeof(dbuf), "%07x", i * 5);
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(txn.commit() == 0);

    // Read with CursorOp::NextMultiple
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    size_t totalRetrieved = 0;
    int cursorRc = 0;
    while ((cursorRc = cursor.get(&key, &data, fds::CursorOp::NextMultiple)) ==
           0) {
        // data.mv_size is total size of all values returned
        // Each value is sizeof(dbuf) = 8 bytes
        const size_t numValues = data.mv_size / sizeof(dbuf);
        totalRetrieved += numValues;
    }
    CHECK(cursorRc == static_cast<int>(fds::Error::NotFound));
    CHECK(totalRetrieved == 20);

    cursor.close();
    txn.abort();
}

TEST_CASE("B-tree split branches with DUPFIXED") {
    // Tests all 3 branches of split code:
    // 1: new key in lower half
    // 2: new key at split point
    // 3: new key in upper half
    TestEnv tenv;
    fds::txn_handle txn;

    constexpr int count = 510;
    int *const values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = i * 5;
    }

    // Phase 1: Fill one page with duplicates
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id4", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::DupFixed));

    char kval[sizeof(int)];
    memcpy(kval, "001", 4);
    char sval[8] = {0};

    fds::val key = {sizeof(int), kval};
    fds::val data = {sizeof(sval), sval};

    int duplicateCount = 0;
    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%07x", values[i]);
        const int insertRc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
        if (insertRc == static_cast<int>(fds::Error::KeyExist)) {
            duplicateCount++;
        } else {
            REQUIRE(insertRc == 0);
        }
    }
    (void)duplicateCount;
    REQUIRE(txn.commit() == 0);

    // Verify page is full
    fds::stat mst;  // Output parameter
    REQUIRE(tenv.env->stat(&mst) == 0);

    // Phase 2: Test split branch 1 - new key in lower half
    snprintf(sval, sizeof(sval), "%07x", values[3] + 1);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    const int lowerHalfSplitRc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
    CHECK((lowerHalfSplitRc == 0 || lowerHalfSplitRc == static_cast<int>(fds::Error::KeyExist)));
    txn.abort();

    // Phase 3: Test split branch 2 - new key at split point
    snprintf(sval, sizeof(sval), "%07x", values[255] + 1);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    const int splitPointRc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
    CHECK((splitPointRc == 0 || splitPointRc == static_cast<int>(fds::Error::KeyExist)));
    txn.abort();

    // Phase 4: Test split branch 3 - new key in upper half (commit this one)
    snprintf(sval, sizeof(sval), "%07x", values[500] + 1);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    const int upperHalfSplitRc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
    CHECK((upperHalfSplitRc == 0 || upperHalfSplitRc == static_cast<int>(fds::Error::KeyExist)));
    REQUIRE(txn.commit() == 0);

    free(values);
}

TEST_CASE("Random deletion causes B-tree merges") {
    TestEnv tenv;
    fds::txn_handle txn;

    srand(test_utils::FIXED_SEED);

    constexpr int count = 510;
    int *const values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = i * 5;
    }

    // Insert all values
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id4", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::DupFixed));

    char kval[sizeof(int)];
    memcpy(kval, "001", 4);
    char sval[8] = {0};

    fds::val key = {sizeof(int), kval};
    fds::val data = {sizeof(sval), sval};

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%07x", values[i]);
        const int insertRc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
        CHECK((insertRc == 0 || insertRc == static_cast<int>(fds::Error::KeyExist)));
    }
    REQUIRE(txn.commit() == 0);

    // Random deletion backward through values
    int deletedCount = 0;
    for (int i = count - 1; i > -1; i -= (rand() % 3 + 1)) {
        deletedCount++;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);

        snprintf(sval, sizeof(sval), "%07x", values[i]);
        key.mv_size = sizeof(int);
        key.mv_data = kval;
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int deleteRc = fds::del(txn.internal_ptr(), tenv.dbi, &key, &data);
        if (deleteRc == static_cast<int>(fds::Error::NotFound)) {
            deletedCount--;
            txn.abort();
        } else {
            REQUIRE(deleteRc == 0);
            REQUIRE(txn.commit() == 0);
        }
    }
    CHECK(deletedCount > 0);

    // Verify remaining entries with cursor navigation
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    int forwardCount = 0;
    int forwardRc = 0;
    while ((forwardRc = cursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
        forwardCount++;
    }
    CHECK(forwardRc == static_cast<int>(fds::Error::NotFound));
    CHECK(forwardCount > 0);

    // Navigate backward from end
    int backwardCount = 0;
    int backwardRc = 0;
    while ((backwardRc = cursor.get(&key, &data, fds::CursorOp::Prev)) == 0) {
        backwardCount++;
    }
    CHECK(backwardRc == static_cast<int>(fds::Error::NotFound));
    CHECK(backwardCount > 0);
    // Note: forward/backward counts may differ by 1 due to cursor positioning
    // after NOTFOUND

    cursor.close();
    txn.abort();

    free(values);
}

TEST_CASE("Full mtest4.c workflow replication") {
    // Replicate exact sequence from mtest4.c for compatibility verification
    TestEnv tenv;
    fds::txn_handle txn;
    fds::cursor_handle cursor;

    constexpr int count = 510;
    int *const values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = i * 5;
    }

    // Phase 1: Insert with FDS_DUPSORT | FDS_DUPFIXED and static_cast<unsigned>(fds::WriteFlags::NoDupData)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id4", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::DupFixed));

    char kval[sizeof(int)];
    memcpy(kval, "001", 4);
    char sval[8] = {0};

    fds::val key = {sizeof(int), kval};
    fds::val data = {sizeof(sval), sval};

    int duplicateCount = 0;
    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%07x", values[i]);
        const int insertRc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
        if (insertRc == static_cast<int>(fds::Error::KeyExist)) {
            duplicateCount++;
        } else {
            REQUIRE(insertRc == 0);
        }
    }
    REQUIRE(txn.commit() == 0);

    fds::stat mst;  // Output parameter
    REQUIRE(tenv.env->stat(&mst) == 0);

    // Phase 2: Read all with cursor (should have one full page of dups)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    int readCount = 0;
    int readRc = 0;
    while ((readRc = cursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
        readCount++;
    }
    CHECK(readRc == static_cast<int>(fds::Error::NotFound));
    CHECK(readCount == count - duplicateCount);

    cursor.close();
    txn.abort();

    // Phase 3: Test all 3 branches of split code
    key.mv_size = sizeof(int);
    key.mv_data = kval;
    data.mv_size = sizeof(sval);
    data.mv_data = sval;

    // Branch 1: new key in lower half
    snprintf(sval, sizeof(sval), "%07x", values[3] + 1);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    (void)fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
    txn.abort();

    // Branch 2: new key at split point
    snprintf(sval, sizeof(sval), "%07x", values[255] + 1);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    (void)fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
    txn.abort();

    // Branch 3: new key in upper half (commit this one)
    snprintf(sval, sizeof(sval), "%07x", values[500] + 1);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    (void)fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
    REQUIRE(txn.commit() == 0);

    // Phase 4: CursorOp::NextMultiple test
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    size_t multipleCount = 0;
    int multipleRc = 0;
    while ((multipleRc = cursor.get(&key, &data, fds::CursorOp::NextMultiple)) ==
           0) {
        // data.mv_size contains total size of all values returned
        multipleCount += data.mv_size / sizeof(sval);
    }
    CHECK(multipleRc == static_cast<int>(fds::Error::NotFound));
    CHECK(multipleCount > 0);

    cursor.close();
    txn.abort();

    // Phase 5: Random deletion
    srand(test_utils::FIXED_SEED);
    int deletedCount = 0;
    for (int i = count - 1; i > -1; i -= (rand() % 3 + 1)) {
        deletedCount++;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);

        snprintf(sval, sizeof(sval), "%07x", values[i]);
        key.mv_size = sizeof(int);
        key.mv_data = kval;
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int deleteRc = fds::del(txn.internal_ptr(), tenv.dbi, &key, &data);
        if (deleteRc == static_cast<int>(fds::Error::NotFound)) {
            deletedCount--;
            txn.abort();
        } else {
            REQUIRE(deleteRc == 0);
            REQUIRE(txn.commit() == 0);
        }
    }
    CHECK(deletedCount > 0);

    // Phase 6: Final cursor navigation
    REQUIRE(tenv.env->stat(&mst) == 0);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    // Forward (CursorOp::Next)
    int finalForwardCount = 0;
    int finalForwardRc = 0;
    while ((finalForwardRc = cursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
        finalForwardCount++;
    }
    CHECK(finalForwardRc == static_cast<int>(fds::Error::NotFound));
    CHECK(finalForwardCount > 0);

    // Backward (CursorOp::Prev)
    int finalBackwardCount = 0;
    int finalBackwardRc = 0;
    while ((finalBackwardRc = cursor.get(&key, &data, fds::CursorOp::Prev)) == 0) {
        finalBackwardCount++;
    }
    CHECK(finalBackwardRc == static_cast<int>(fds::Error::NotFound));
    CHECK(finalBackwardCount > 0);
    // Note: forward/backward counts may differ by 1 due to cursor positioning
    // after NOTFOUND

    cursor.close();
    txn.abort();

    free(values);
}

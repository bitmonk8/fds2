/* test_fds_cursor_put.cpp - doctest conversion of mtest5.c
 * Tests: cursor put operations (fds_cursor_put), static_cast<unsigned>(fds::WriteFlags::NoDupData) with cursors,
 * cursor deletion.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_cursor_put";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("Cursor put with static_cast<unsigned>(fds::WriteFlags::NoDupData)") {
    TestEnv tenv;
    fds::txn_handle txn;
    fds::cursor_handle cursor;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "cursor_put_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    char kbuf[] = "testkey";
    fds::val key = {strlen(kbuf) + 1, kbuf};

    char dbuf[] = "testdata";
    fds::val data = {strlen(dbuf) + 1, dbuf};

    // Insert using cursor with static_cast<unsigned>(fds::WriteFlags::NoDupData)
    REQUIRE(cursor.put(&key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    cursor.close();
    REQUIRE(txn.commit() == 0);

    // Verify entry exists
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::stat mst;
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &mst) == 0);
    CHECK(mst.ms_entries == 1);
    txn.abort();
}

TEST_CASE("Cursor put skips duplicate key-data pairs") {
    TestEnv tenv;
    fds::txn_handle txn;
    fds::cursor_handle cursor;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "cursor_put_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    char kbuf[] = "key";
    fds::val key = {strlen(kbuf) + 1, kbuf};

    char dbuf[] = "samedata";
    fds::val data = {strlen(dbuf) + 1, dbuf};

    // First insert should succeed
    REQUIRE(cursor.put(&key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    // Second insert with same key+data should return fds::Error::KeyExist
    const int rc = cursor.put(&key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
    CHECK(rc == static_cast<int>(fds::Error::KeyExist));

    // Different data with same key should succeed
    char dbuf2[] = "different";
    fds::val data2 = {strlen(dbuf2) + 1, dbuf2};
    REQUIRE(cursor.put(&key, &data2, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    cursor.close();
    REQUIRE(txn.commit() == 0);

    // Verify only 2 entries exist
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::stat mst;
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &mst) == 0);
    CHECK(mst.ms_entries == 2);
    txn.abort();
}

TEST_CASE("Cursor put with key reuse pattern") {
    TestEnv tenv;
    fds::txn_handle txn;
    fds::cursor_handle cursor;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "cursor_put_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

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

        const int rc = cursor.put(&key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
        // May get duplicates due to random values
        CHECK((rc == 0 || rc == static_cast<int>(fds::Error::KeyExist)));
    }

    cursor.close();
    REQUIRE(txn.commit() == 0);

    // Verify entries stored (count depends on duplicates)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::stat mst;
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &mst) == 0);
    CHECK(mst.ms_entries > 0);
    CHECK(mst.ms_entries <= 32);
    txn.abort();
}

TEST_CASE("Deletion of specific duplicates") {
    TestEnv tenv;
    fds::txn_handle txn;
    fds::cursor_handle cursor;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "cursor_put_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    char kbuf[] = "key";
    fds::val key = {strlen(kbuf) + 1, kbuf};

    // Insert three data values for same key using cursor
    char dbuf1[] = "data1";
    fds::val data1 = {strlen(dbuf1) + 1, dbuf1};
    REQUIRE(cursor.put(&key, &data1, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    char dbuf2[] = "data2";
    fds::val data2 = {strlen(dbuf2) + 1, dbuf2};
    REQUIRE(cursor.put(&key, &data2, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    char dbuf3[] = "data3";
    fds::val data3 = {strlen(dbuf3) + 1, dbuf3};
    REQUIRE(cursor.put(&key, &data3, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    cursor.close();
    REQUIRE(txn.commit() == 0);

    // Delete only data2 by specifying both key and data
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    fds::val delData = {strlen(dbuf2) + 1, dbuf2};
    REQUIRE(fds::del(txn.internal_ptr(), tenv.dbi, &key, &delData) == 0);
    REQUIRE(txn.commit() == 0);

    // Verify data2 is gone but data1 and data3 remain
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    fds::val data{};
    const int rc1 = cursor.get(&key, &data, fds::CursorOp::First);
    REQUIRE(rc1 == 0);
    CHECK(strcmp(static_cast<char *>(data.mv_data), "data1") == 0);

    const int rc2 = cursor.get(&key, &data, fds::CursorOp::Next);
    REQUIRE(rc2 == 0);
    CHECK(strcmp(static_cast<char *>(data.mv_data), "data3") == 0);

    const int rc3 = cursor.get(&key, &data, fds::CursorOp::Next);
    CHECK(rc3 == static_cast<int>(fds::Error::NotFound));

    cursor.close();
    txn.abort();
}

TEST_CASE("Cursor navigation after deletion") {
    TestEnv tenv;
    fds::txn_handle txn;
    fds::cursor_handle cursor;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "cursor_put_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    // Insert entries with multiple keys
    for (int k = 0; k < 3; k++) {
        char kbuf[16];
        snprintf(kbuf, sizeof(kbuf), "key%d", k);
        fds::val key = {strlen(kbuf) + 1, kbuf};

        for (int d = 0; d < 4; d++) {
            char dbuf[16];
            snprintf(dbuf, sizeof(dbuf), "data%d_%d", k, d);
            fds::val data = {strlen(dbuf) + 1, dbuf};
            REQUIRE(cursor.put(&key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData)) ==
                    0);
        }
    }
    cursor.close();
    REQUIRE(txn.commit() == 0);

    // Delete some entries
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    char delKbuf[] = "key1";
    fds::val delKey = {strlen(delKbuf) + 1, delKbuf};
    char delDbuf[] = "data1_2";
    fds::val delData = {strlen(delDbuf) + 1, delDbuf};
    REQUIRE(fds::del(txn.internal_ptr(), tenv.dbi, &delKey, &delData) == 0);
    REQUIRE(txn.commit() == 0);

    // Navigate forward (CursorOp::Next) and backward (CursorOp::Prev)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    // Forward iteration
    fds::val key{};
    fds::val data{};
    int forward_count = 0;
    int rc = 0;
    while ((rc = cursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
        forward_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(forward_count == 11);  // 12 - 1 deleted

    // Backward iteration (cursor is unpositioned after forward NOTFOUND)
    // First CursorOp::Prev returns last entry, then continues backwards
    // After forward exhaustion, backward count is N-1 because cursor was at
    // last entry when NOTFOUND
    int backward_count = 0;
    while ((rc = cursor.get(&key, &data, fds::CursorOp::Prev)) == 0) {
        backward_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(backward_count == 10);

    cursor.close();
    txn.abort();
}

TEST_CASE("Full mtest5.c workflow replication") {
    // Replicate exact sequence from mtest5.c for compatibility verification
    TestEnv tenv;
    fds::txn_handle txn;
    fds::cursor_handle cursor;

    srand(test_utils::FIXED_SEED);

    const int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with cursor.put() and static_cast<unsigned>(fds::WriteFlags::NoDupData)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id2", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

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

        const int rc = cursor.put(&key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
        if (rc == static_cast<int>(fds::Error::KeyExist)) {
            duplicateCount++;
        } else {
            REQUIRE(rc == 0);
        }
    }
    cursor.close();
    REQUIRE(txn.commit() == 0);

    fds::stat mst;
    REQUIRE(tenv.env->stat(&mst) == 0);

    // Phase 2: Read all with cursor
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    int read_count = 0;
    int rc = 0;
    while ((rc = cursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
        read_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(read_count == count - duplicateCount);

    cursor.close();
    txn.abort();

    // Phase 3: Random deletion with key+data specification
    srand(test_utils::FIXED_SEED + 1);
    int deleteCount = 0;
    for (int i = count - 1; i > -1; i -= (rand() % 5)) {
        deleteCount++;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);

        // Key is based on values[i & ~0x0f] (rounded down to multiple of 16)
        snprintf(kval, sizeof(kval), "%03x", values[i & ~0x0f]);
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);

        fds::val delKey = {sizeof(int), kval};
        fds::val delData = {sizeof(sval), sval};

        const int delRc = fds::del(txn.internal_ptr(), tenv.dbi, &delKey, &delData);
        if (delRc == static_cast<int>(fds::Error::NotFound)) {
            deleteCount--;
            txn.abort();
        } else {
            REQUIRE(delRc == 0);
            REQUIRE(txn.commit() == 0);
        }
    }
    CHECK(deleteCount > 0);

    // Phase 4: Cursor navigation after deletion
    REQUIRE(tenv.env->stat(&mst) == 0);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    // Forward (CursorOp::Next)
    fds::val navKey{};
    fds::val navData{};
    int forward_count = 0;
    while ((rc = cursor.get(&navKey, &navData, fds::CursorOp::Next)) == 0) {
        forward_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(forward_count > 0);

    // Backward (CursorOp::Prev)
    int backward_count = 0;
    while ((rc = cursor.get(&navKey, &navData, fds::CursorOp::Prev)) == 0) {
        backward_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(backward_count > 0);

    cursor.close();
    txn.abort();

    free(values);
}

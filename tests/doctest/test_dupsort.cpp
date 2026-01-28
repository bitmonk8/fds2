/* test_dupsort.cpp - doctest conversion of mtest3.c
 * Tests: sorted duplicates (fds::TableFlags::DupSort), fds::WriteFlags::NoDupData flag,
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
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupsort_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    // Verify we can put multiple data values for the same key
    fds::val key, data;
    char kbuf[] = "testkey";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    char dbuf1[] = "data1";
    data.mv_size = strlen(dbuf1) + 1;
    data.mv_data = dbuf1;
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);

    char dbuf2[] = "data2";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);

    char dbuf3[] = "data3";
    data.mv_size = strlen(dbuf3) + 1;
    data.mv_data = dbuf3;
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);

    REQUIRE(txn.commit() == 0);

    // Verify all three values are stored
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::stat mst;
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &mst) == 0);
    CHECK(mst.ms_entries == 3);
    txn.abort();
}

TEST_CASE("static_cast<unsigned>(fds::WriteFlags::NoDupData) prevents duplicate data values") {
    TestEnv tenv;
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupsort_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    fds::val key, data;
    char kbuf[] = "testkey";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    char dbuf[] = "samedata";
    data.mv_size = strlen(dbuf) + 1;
    data.mv_data = dbuf;

    // First insert should succeed
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    // Second insert with same data should return fds::Error::KeyExist
    const int rc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
    CHECK(rc == static_cast<int>(fds::Error::KeyExist));

    // Different data should succeed
    char dbuf2[] = "different";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    REQUIRE(txn.commit() == 0);

    // Verify only 2 entries exist
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::stat mst;
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &mst) == 0);
    CHECK(mst.ms_entries == 2);
    txn.abort();
}

TEST_CASE("Sorted duplicate ordering") {
    TestEnv tenv;
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupsort_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    fds::val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    // Insert data values out of order
    const char *values[] = {"zebra", "apple", "mango", "banana"};
    for (int i = 0; i < 4; i++) {
        data.mv_size = strlen(values[i]) + 1;
        data.mv_data = const_cast<char *>(values[i]);
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }

    REQUIRE(txn.commit() == 0);

    // Verify they come out in sorted order
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    const char *expected[] = {"apple", "banana", "mango", "zebra"};
    int idx = 0;
    int rc = 0;
    while ((rc = cursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
        CHECK(strcmp(static_cast<char *>(data.mv_data), expected[idx]) == 0);
        idx++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(idx == 4);

    cursor.close();
    txn.abort();
}

TEST_CASE("Deletion with key+data specification") {
    TestEnv tenv;
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupsort_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    fds::val key, data;
    char kbuf[] = "key";
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;

    // Insert multiple data values for same key
    char dbuf1[] = "data1";
    data.mv_size = strlen(dbuf1) + 1;
    data.mv_data = dbuf1;
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);

    char dbuf2[] = "data2";
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);

    char dbuf3[] = "data3";
    data.mv_size = strlen(dbuf3) + 1;
    data.mv_data = dbuf3;
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);

    REQUIRE(txn.commit() == 0);

    // Delete only data2 by specifying both key and data
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    data.mv_size = strlen(dbuf2) + 1;
    data.mv_data = dbuf2;
    REQUIRE(fds::del(txn.internal_ptr(), tenv.dbi, &key, &data) == 0);
    REQUIRE(txn.commit() == 0);

    // Verify data2 is gone but data1 and data3 remain
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    int rc = cursor.get(&key, &data, fds::CursorOp::First);
    REQUIRE(rc == 0);
    CHECK(strcmp(static_cast<char *>(data.mv_data), "data1") == 0);

    rc = cursor.get(&key, &data, fds::CursorOp::Next);
    REQUIRE(rc == 0);
    CHECK(strcmp(static_cast<char *>(data.mv_data), "data3") == 0);

    rc = cursor.get(&key, &data, fds::CursorOp::Next);
    CHECK(rc == static_cast<int>(fds::Error::NotFound));

    cursor.close();
    txn.abort();
}

TEST_CASE("Deletion without data deletes all duplicates") {
    TestEnv tenv;
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupsort_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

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
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(txn.commit() == 0);

    // Delete with key only (nullptr for data) removes all duplicates
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    REQUIRE(fds::del(txn.internal_ptr(), tenv.dbi, &key, nullptr) == 0);
    REQUIRE(txn.commit() == 0);

    // Verify all entries are gone
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::stat mst;
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &mst) == 0);
    CHECK(mst.ms_entries == 0);
    txn.abort();
}

TEST_CASE("Cursor navigation in DUPSORT database") {
    TestEnv tenv;
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupsort_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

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
            REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
        }
    }
    REQUIRE(txn.commit() == 0);

    // Navigate with CursorOp::Next (iterates all key+data pairs)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    int total_count = 0;
    int rc = 0;
    while ((rc = cursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
        total_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(total_count == 12);  // 3 keys * 4 data values

    // Navigate backward with CursorOp::Prev
    rc = cursor.get(&key, &data, fds::CursorOp::Last);
    REQUIRE(rc == 0);
    int backward_count = 1;
    while ((rc = cursor.get(&key, &data, fds::CursorOp::Prev)) == 0) {
        backward_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(backward_count == 12);

    cursor.close();
    txn.abort();
}

TEST_CASE("Full mtest3.c workflow replication") {
    // Replicate exact sequence from mtest3.c for compatibility verification
    TestEnv tenv;
    fds::txn_handle txn;

    srand(test_utils::FIXED_SEED);

    const int count = (rand() % 384) + 64;
    int *const values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with FDS_DUPSORT and static_cast<unsigned>(fds::WriteFlags::NoDupData)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id2", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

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

        const int rc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoDupData));
        if (rc == static_cast<int>(fds::Error::KeyExist)) {
            duplicateCount++;
        } else {
            REQUIRE(rc == 0);
        }
    }
    REQUIRE(txn.commit() == 0);

    fds::stat mst;
    REQUIRE(tenv.env->stat(&mst) == 0);

    // Phase 2: Read all with cursor
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::cursor_handle cursor;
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
    // Note: mtest3.c deletes using both key and data, which removes specific
    // duplicates
    srand(test_utils::FIXED_SEED + 1);
    int deleteCount = 0;
    for (int i = count - 1; i > -1; i -= (rand() % 5)) {
        deleteCount++;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);

        // Key is based on values[i & ~0x0f] (rounded down to multiple of 16)
        snprintf(kval, sizeof(kval), "%03x", values[i & ~0x0f]);
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);

        key.mv_size = sizeof(int);
        key.mv_data = kval;
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int delRc = fds::del(txn.internal_ptr(), tenv.dbi, &key, &data);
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
    fds::cursor_handle navCursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, navCursor) == 0);

    // Forward (CursorOp::Next)
    int forward_count = 0;
    int navRc = 0;
    while ((navRc = navCursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
        forward_count++;
    }
    CHECK(navRc == static_cast<int>(fds::Error::NotFound));
    CHECK(forward_count > 0);

    // Backward (CursorOp::Prev)
    int backward_count = 0;
    while ((navRc = navCursor.get(&key, &data, fds::CursorOp::Prev)) == 0) {
        backward_count++;
    }
    CHECK(navRc == static_cast<int>(fds::Error::NotFound));
    CHECK(backward_count > 0);
    // Note: forward/backward counts may differ by 1 due to cursor positioning
    // after NOTFOUND

    navCursor.close();
    txn.abort();

    free(values);
}

/* test_mdb_basic_ops.cpp - doctest conversion of mtest.c
 * Tests: environment/database operations, static_cast<unsigned>(fds::WriteFlags::NoOverwrite), cursor navigation,
 * deletion, cursor restart within/outside transactions.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_basic_ops";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("Basic put with static_cast<unsigned>(fds::WriteFlags::NoOverwrite)") {
    // Use DbFlags::FixedMap only (no DbFlags::NoSync) and maxreaders=1 to match original
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn *txn = nullptr;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn);

    srand(test_utils::FIXED_SEED);
    int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    fds::val key, data;
    char sval[32] = "";
    int duplicates = 0;

    key.mv_size = sizeof(int);
    key.mv_data = sval;

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int putRc = fds::put(txn, tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoOverwrite));
        if (putRc == static_cast<int>(fds::Error::KeyExist)) {
            duplicates++;
            // Reset data after fds::Error::KeyExist (may have been modified)
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(putRc == 0);
        }
    }

    REQUIRE(fds::txn_commit(txn) == 0);

    // Verify stat
    fds::stat mst;
    REQUIRE(fds::db_stat(tenv.env, &mst) == 0);
    CHECK(mst.ms_entries == static_cast<size_t>(count - duplicates));

    free(values);
}

TEST_CASE("Cursor forward navigation (CursorOp::Next)") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn *txn = nullptr;
    int rc;

    // Setup: insert some data
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn);

    fds::val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(fds::txn_commit(txn) == 0);

    // Read with cursor
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn) == 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    int entry_count = 0;
    while ((rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == 0) {
        entry_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(entry_count == 100);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("Cursor backward navigation (CursorOp::Last, CursorOp::Prev)") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn *txn = nullptr;
    int rc;

    // Setup: insert data
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn);

    fds::val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 50; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(fds::txn_commit(txn) == 0);

    // Navigate backwards
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn) == 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Go to last
    key = {};
    data = {};
    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::Last) == 0);
    CHECK(strncmp(static_cast<char *>(key.mv_data), "key049", 6) == 0);

    // Walk backwards
    int entry_count = 1;  // Already at last
    while ((rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Prev)) == 0) {
        entry_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(entry_count == 50);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("Cursor CursorOp::First navigation") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn *txn = nullptr;

    // Setup
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn);

    fds::val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 20; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(fds::txn_commit(txn) == 0);

    // Use CursorOp::First
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn) == 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    key = {};
    data = {};
    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::First) == 0);
    CHECK(strncmp(static_cast<char *>(key.mv_data), "key000", 6) == 0);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("Deletion with fds_del") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn *txn = nullptr;

    // Setup
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn);

    fds::val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(fds::txn_commit(txn) == 0);

    // Delete every other key
    int deleted = 0;
    for (int i = 0; i < 100; i += 2) {
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);

        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;

        const int delRc = fds::del(txn, tenv.dbi, &key, nullptr);
        REQUIRE(delRc == 0);
        deleted++;

        REQUIRE(fds::txn_commit(txn) == 0);
    }
    CHECK(deleted == 50);

    // Verify deletion - try to delete again
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    snprintf(kbuf, sizeof(kbuf), "key%03d", 0);
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;
    const int verifyDelRc = fds::del(txn, tenv.dbi, &key, nullptr);
    CHECK(verifyDelRc == static_cast<int>(fds::Error::NotFound));
    fds::txn_abort(txn);

    // Verify count
    fds::stat mst;
    REQUIRE(fds::db_stat(tenv.env, &mst) == 0);
    CHECK(mst.ms_entries == 50);
}

TEST_CASE("Cursor deletion") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn *txn = nullptr;
    int rc;

    // Setup
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn);

    fds::val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(fds::txn_commit(txn) == 0);

    // Delete first 50 using cursor
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    int deleted = 0;
    for (int i = 0; i < 50; i++) {
        rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Next);
        if (rc == static_cast<int>(fds::Error::NotFound))
            break;
        REQUIRE(rc == 0);

        rc = fds::del(txn, tenv.dbi, &key, nullptr);
        REQUIRE(rc == 0);
        deleted++;
    }
    CHECK(deleted == 50);

    fds::cursor_close(cursor);
    REQUIRE(fds::txn_commit(txn) == 0);

    // Verify remaining
    fds::stat mst;
    REQUIRE(fds::db_stat(tenv.env, &mst) == 0);
    CHECK(mst.ms_entries == 50);
}

TEST_CASE("Cursor restart within transaction") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn *txn = nullptr;
    int rc;

    // Setup
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn);

    fds::val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(fds::txn_commit(txn) == 0);

    // Delete first 50, then restart cursor within same txn
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Delete first 50
    for (int i = 0; i < 50; i++) {
        rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Next);
        if (rc == static_cast<int>(fds::Error::NotFound))
            break;
        REQUIRE(rc == 0);
        REQUIRE(fds::del(txn, tenv.dbi, &key, nullptr) == 0);
    }

    // Restart cursor from beginning within same transaction
    int restart_count = 0;
    fds::CursorOp op = fds::CursorOp::First;
    for (int i = 0; i <= 32; i++) {
        rc = fds::cursor_get(cursor, &key, &data, op);
        if (rc == static_cast<int>(fds::Error::NotFound))
            break;
        REQUIRE(rc == 0);
        restart_count++;
        op = fds::CursorOp::Next;
    }
    // Should see remaining 50 entries (or up to 33 if limited by loop)
    CHECK(restart_count <= 50);
    CHECK(restart_count > 0);

    fds::cursor_close(cursor);
    REQUIRE(fds::txn_commit(txn) == 0);
}

TEST_CASE("Cursor restart outside transaction") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn *txn = nullptr;
    int rc;

    // Setup with initial data
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn);

    fds::val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(fds::txn_commit(txn) == 0);

    // Delete some entries in first transaction
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    for (int i = 0; i < 50; i++) {
        rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Next);
        if (rc == static_cast<int>(fds::Error::NotFound))
            break;
        REQUIRE(rc == 0);
        REQUIRE(fds::del(txn, tenv.dbi, &key, nullptr) == 0);
    }

    fds::cursor_close(cursor);
    REQUIRE(fds::txn_commit(txn) == 0);

    // New transaction - restart cursor outside original transaction
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    int restart_count = 0;
    fds::CursorOp op = fds::CursorOp::First;
    for (int i = 0; i <= 32; i++) {
        rc = fds::cursor_get(cursor, &key, &data, op);
        if (rc == static_cast<int>(fds::Error::NotFound))
            break;
        REQUIRE(rc == 0);
        restart_count++;
        op = fds::CursorOp::Next;
    }

    // Should see up to 33 of the remaining 50 entries
    CHECK(restart_count <= 50);
    CHECK(restart_count > 0);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("Full mtest.c workflow replication") {
    // Replicate exact sequence from mtest.c for compatibility verification
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn *txn = nullptr;
    fds::cursor *cursor = nullptr;
    fds::cursor *cur2 = nullptr;
    fds::CursorOp op;
    int rc;

    srand(test_utils::FIXED_SEED);
    int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with static_cast<unsigned>(fds::WriteFlags::NoOverwrite)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn);

    fds::val key, data;
    char sval[32] = "";
    int duplicateCount = 0;

    key.mv_size = sizeof(int);
    key.mv_data = sval;

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        rc = fds::put(txn, tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoOverwrite));
        if (rc == static_cast<int>(fds::Error::KeyExist)) {
            duplicateCount++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(rc == 0);
        }
    }
    REQUIRE(fds::txn_commit(txn) == 0);

    fds::stat mst;
    REQUIRE(fds::db_stat(tenv.env, &mst) == 0);

    // Phase 2: Read all with cursor
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn) == 0);
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    int read_count = 0;
    while ((rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == 0) {
        read_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(read_count == count - duplicateCount);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);

    // Phase 3: Random deletion
    srand(test_utils::FIXED_SEED + 1);  // Different seed for deletion pattern
    int deletedCount = 0;
    key.mv_data = sval;
    for (int i = count - 1; i > -1; i -= (rand() % 5) + 1) {
        deletedCount++;
        txn = nullptr;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
        snprintf(sval, sizeof(sval), "%03x ", values[i]);

        rc = fds::del(txn, tenv.dbi, &key, nullptr);
        if (rc == static_cast<int>(fds::Error::NotFound)) {
            deletedCount--;
            fds::txn_abort(txn);
        } else {
            REQUIRE(rc == 0);
            REQUIRE(fds::txn_commit(txn) == 0);
        }
    }
    (void)deletedCount;  // Tracked for original mtest.c behavior compatibility

    // Phase 4: Cursor navigation after deletion
    REQUIRE(fds::db_stat(tenv.env, &mst) == 0);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn) == 0);
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Forward
    while ((rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == 0) {
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));

    // Last
    rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Last);
    // May be fds::Error::NotFound if all entries deleted
    CHECK((rc == 0 || rc == static_cast<int>(fds::Error::NotFound)));

    if (rc == 0) {
        // Backward from last
        while ((rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Prev)) ==
               0) {
        }
        CHECK(rc == static_cast<int>(fds::Error::NotFound));

        // Last/prev sequence
        REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::Last) == 0);
        rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Prev);
        // May succeed or NOTFOUND depending on entry count
        CHECK((rc == 0 || rc == static_cast<int>(fds::Error::NotFound)));
    }

    fds::cursor_close(cursor);
    fds::txn_abort(txn);

    // Phase 5: Cursor deletion
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cur2) == 0);

    for (int i = 0; i < 50; i++) {
        rc = fds::cursor_get(cur2, &key, &data, fds::CursorOp::Next);
        if (rc == static_cast<int>(fds::Error::NotFound))
            break;
        REQUIRE(rc == 0);
        REQUIRE(fds::del(txn, tenv.dbi, &key, nullptr) == 0);
    }

    // Phase 6: Restart cursor within txn
    int restart_count = 0;
    op = fds::CursorOp::First;
    for (int i = 0; i <= 32; i++) {
        rc = fds::cursor_get(cur2, &key, &data, op);
        if (rc == static_cast<int>(fds::Error::NotFound))
            break;
        REQUIRE(rc == 0);
        restart_count++;
        op = fds::CursorOp::Next;
    }

    fds::cursor_close(cur2);
    REQUIRE(fds::txn_commit(txn) == 0);

    // Phase 7: Restart cursor outside txn
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    restart_count = 0;
    op = fds::CursorOp::First;
    for (int i = 0; i <= 32; i++) {
        rc = fds::cursor_get(cursor, &key, &data, op);
        if (rc == static_cast<int>(fds::Error::NotFound))
            break;
        REQUIRE(rc == 0);
        restart_count++;
        op = fds::CursorOp::Next;
    }
    (void)restart_count;

    fds::cursor_close(cursor);
    fds::txn_abort(txn);

    free(values);
}

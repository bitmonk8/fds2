/* test_mdb_basic_ops.cpp - doctest conversion of mtest.c
 * Tests: environment/database operations, MDB_NOOVERWRITE, cursor navigation,
 * deletion, cursor restart within/outside transactions.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_basic_ops";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("Basic put with MDB_NOOVERWRITE") {
    // Use MDB_FIXEDMAP only (no MDB_NOSYNC) and maxreaders=1 to match original
    TestEnv tenv(0, MDB_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE, 1);
    MDB_txn *txn = nullptr;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn);

    srand(test_utils::FIXED_SEED);
    int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    MDB_val key, data;
    char sval[32] = "";
    int duplicates = 0;

    key.mv_size = sizeof(int);
    key.mv_data = sval;

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int putRc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NOOVERWRITE);
        if (putRc == MDB_KEYEXIST) {
            duplicates++;
            // Reset data after MDB_KEYEXIST (may have been modified)
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(putRc == MDB_SUCCESS);
        }
    }

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify stat
    MDB_stat mst;
    REQUIRE(mdb_env_stat(tenv.env, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == static_cast<size_t>(count - duplicates));

    free(values);
}

TEST_CASE("Cursor forward navigation (MDB_NEXT)") {
    TestEnv tenv(0, MDB_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE, 1);
    MDB_txn *txn = nullptr;
    int rc;

    // Setup: insert some data
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn);

    MDB_val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Read with cursor
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    int entry_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        entry_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(entry_count == 100);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("Cursor backward navigation (MDB_LAST, MDB_PREV)") {
    TestEnv tenv(0, MDB_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE, 1);
    MDB_txn *txn = nullptr;
    int rc;

    // Setup: insert data
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn);

    MDB_val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 50; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Navigate backwards
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Go to last
    key = {};
    data = {};
    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_LAST) == MDB_SUCCESS);
    CHECK(strncmp(static_cast<char *>(key.mv_data), "key049", 6) == 0);

    // Walk backwards
    int entry_count = 1;  // Already at last
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_PREV)) == MDB_SUCCESS) {
        entry_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(entry_count == 50);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("Cursor MDB_FIRST navigation") {
    TestEnv tenv(0, MDB_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE, 1);
    MDB_txn *txn = nullptr;

    // Setup
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn);

    MDB_val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 20; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Use MDB_FIRST
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    key = {};
    data = {};
    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_FIRST) == MDB_SUCCESS);
    CHECK(strncmp(static_cast<char *>(key.mv_data), "key000", 6) == 0);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("Deletion with mdb_del") {
    TestEnv tenv(0, MDB_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE, 1);
    MDB_txn *txn = nullptr;

    // Setup
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn);

    MDB_val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Delete every other key
    int deleted = 0;
    for (int i = 0; i < 100; i += 2) {
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;

        const int delRc = mdb_del(txn, tenv.dbi, &key, nullptr);
        REQUIRE(delRc == MDB_SUCCESS);
        deleted++;

        REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
    }
    CHECK(deleted == 50);

    // Verify deletion - try to delete again
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    snprintf(kbuf, sizeof(kbuf), "key%03d", 0);
    key.mv_size = strlen(kbuf) + 1;
    key.mv_data = kbuf;
    const int verifyDelRc = mdb_del(txn, tenv.dbi, &key, nullptr);
    CHECK(verifyDelRc == MDB_NOTFOUND);
    mdb_txn_abort(txn);

    // Verify count
    MDB_stat mst;
    REQUIRE(mdb_env_stat(tenv.env, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == 50);
}

TEST_CASE("Cursor deletion") {
    TestEnv tenv(0, MDB_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE, 1);
    MDB_txn *txn = nullptr;
    int rc;

    // Setup
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn);

    MDB_val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Delete first 50 using cursor
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    int deleted = 0;
    for (int i = 0; i < 50; i++) {
        rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT);
        if (rc == MDB_NOTFOUND)
            break;
        REQUIRE(rc == MDB_SUCCESS);

        rc = mdb_del(txn, tenv.dbi, &key, nullptr);
        REQUIRE(rc == MDB_SUCCESS);
        deleted++;
    }
    CHECK(deleted == 50);

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify remaining
    MDB_stat mst;
    REQUIRE(mdb_env_stat(tenv.env, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == 50);
}

TEST_CASE("Cursor restart within transaction") {
    TestEnv tenv(0, MDB_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE, 1);
    MDB_txn *txn = nullptr;
    int rc;

    // Setup
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn);

    MDB_val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Delete first 50, then restart cursor within same txn
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Delete first 50
    for (int i = 0; i < 50; i++) {
        rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT);
        if (rc == MDB_NOTFOUND)
            break;
        REQUIRE(rc == MDB_SUCCESS);
        REQUIRE(mdb_del(txn, tenv.dbi, &key, nullptr) == MDB_SUCCESS);
    }

    // Restart cursor from beginning within same transaction
    int restart_count = 0;
    MDB_cursor_op op = MDB_FIRST;
    for (int i = 0; i <= 32; i++) {
        rc = mdb_cursor_get(cursor, &key, &data, op);
        if (rc == MDB_NOTFOUND)
            break;
        REQUIRE(rc == MDB_SUCCESS);
        restart_count++;
        op = MDB_NEXT;
    }
    // Should see remaining 50 entries (or up to 33 if limited by loop)
    CHECK(restart_count <= 50);
    CHECK(restart_count > 0);

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
}

TEST_CASE("Cursor restart outside transaction") {
    TestEnv tenv(0, MDB_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE, 1);
    MDB_txn *txn = nullptr;
    int rc;

    // Setup with initial data
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn);

    MDB_val key, data;
    char kbuf[32], dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        key.mv_size = strlen(kbuf) + 1;
        key.mv_data = kbuf;
        data.mv_size = strlen(dbuf) + 1;
        data.mv_data = dbuf;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Delete some entries in first transaction
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    for (int i = 0; i < 50; i++) {
        rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT);
        if (rc == MDB_NOTFOUND)
            break;
        REQUIRE(rc == MDB_SUCCESS);
        REQUIRE(mdb_del(txn, tenv.dbi, &key, nullptr) == MDB_SUCCESS);
    }

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // New transaction - restart cursor outside original transaction
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    int restart_count = 0;
    MDB_cursor_op op = MDB_FIRST;
    for (int i = 0; i <= 32; i++) {
        rc = mdb_cursor_get(cursor, &key, &data, op);
        if (rc == MDB_NOTFOUND)
            break;
        REQUIRE(rc == MDB_SUCCESS);
        restart_count++;
        op = MDB_NEXT;
    }

    // Should see up to 33 of the remaining 50 entries
    CHECK(restart_count <= 50);
    CHECK(restart_count > 0);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("Full mtest.c workflow replication") {
    // Replicate exact sequence from mtest.c for compatibility verification
    TestEnv tenv(0, MDB_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE, 1);
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;
    MDB_cursor *cur2 = nullptr;
    MDB_cursor_op op;
    int rc;

    srand(test_utils::FIXED_SEED);
    int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with MDB_NOOVERWRITE
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn);

    MDB_val key, data;
    char sval[32] = "";
    int duplicateCount = 0;

    key.mv_size = sizeof(int);
    key.mv_data = sval;

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NOOVERWRITE);
        if (rc == MDB_KEYEXIST) {
            duplicateCount++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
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
    CHECK(read_count == count - duplicateCount);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);

    // Phase 3: Random deletion
    srand(test_utils::FIXED_SEED + 1);  // Different seed for deletion pattern
    int deletedCount = 0;
    key.mv_data = sval;
    for (int i = count - 1; i > -1; i -= (rand() % 5) + 1) {
        deletedCount++;
        txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
        snprintf(sval, sizeof(sval), "%03x ", values[i]);

        rc = mdb_del(txn, tenv.dbi, &key, nullptr);
        if (rc == MDB_NOTFOUND) {
            deletedCount--;
            mdb_txn_abort(txn);
        } else {
            REQUIRE(rc == MDB_SUCCESS);
            REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
        }
    }
    (void)deletedCount;  // Tracked for original mtest.c behavior compatibility

    // Phase 4: Cursor navigation after deletion
    REQUIRE(mdb_env_stat(tenv.env, &mst) == MDB_SUCCESS);
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Forward
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
    }
    CHECK(rc == MDB_NOTFOUND);

    // Last
    rc = mdb_cursor_get(cursor, &key, &data, MDB_LAST);
    // May be MDB_NOTFOUND if all entries deleted
    CHECK((rc == MDB_SUCCESS || rc == MDB_NOTFOUND));

    if (rc == MDB_SUCCESS) {
        // Backward from last
        while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_PREV)) ==
               MDB_SUCCESS) {
        }
        CHECK(rc == MDB_NOTFOUND);

        // Last/prev sequence
        REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_LAST) == MDB_SUCCESS);
        rc = mdb_cursor_get(cursor, &key, &data, MDB_PREV);
        // May succeed or NOTFOUND depending on entry count
        CHECK((rc == MDB_SUCCESS || rc == MDB_NOTFOUND));
    }

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);

    // Phase 5: Cursor deletion
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cur2) == MDB_SUCCESS);

    for (int i = 0; i < 50; i++) {
        rc = mdb_cursor_get(cur2, &key, &data, MDB_NEXT);
        if (rc == MDB_NOTFOUND)
            break;
        REQUIRE(rc == MDB_SUCCESS);
        REQUIRE(mdb_del(txn, tenv.dbi, &key, nullptr) == MDB_SUCCESS);
    }

    // Phase 6: Restart cursor within txn
    int restart_count = 0;
    op = MDB_FIRST;
    for (int i = 0; i <= 32; i++) {
        rc = mdb_cursor_get(cur2, &key, &data, op);
        if (rc == MDB_NOTFOUND)
            break;
        REQUIRE(rc == MDB_SUCCESS);
        restart_count++;
        op = MDB_NEXT;
    }

    mdb_cursor_close(cur2);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Phase 7: Restart cursor outside txn
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    restart_count = 0;
    op = MDB_FIRST;
    for (int i = 0; i <= 32; i++) {
        rc = mdb_cursor_get(cursor, &key, &data, op);
        if (rc == MDB_NOTFOUND)
            break;
        REQUIRE(rc == MDB_SUCCESS);
        restart_count++;
        op = MDB_NEXT;
    }
    (void)restart_count;

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);

    free(values);
}

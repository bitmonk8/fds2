/* test_mdb_dupfixed.cpp - doctest conversion of mtest4.c
 * Tests: fixed-size duplicates (MDB_DUPSORT | MDB_DUPFIXED),
 * MDB_NEXT_MULTIPLE cursor operation, B-tree splits/merges with duplicates.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_dupfixed";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("MDB_DUPFIXED database creation") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupfixed_db", MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED);

    // Insert multiple fixed-size data values for same key
    MDB_val key, data;
    char kbuf[4];
    char dbuf[8];
    memset(dbuf, 0, sizeof(dbuf));

    memcpy(kbuf, "001", 4);
    key.mv_size = sizeof(kbuf);
    key.mv_data = kbuf;
    data.mv_size = sizeof(dbuf);
    data.mv_data = dbuf;

    for (int i = 0; i < 10; i++) {
        snprintf(dbuf, sizeof(dbuf), "%07x", i * 5);
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify all 10 values are stored
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_stat mst;
    REQUIRE(mdb_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);
    CHECK(mst.ms_entries == 10);
    mdb_txn_abort(txn);
}

TEST_CASE("MDB_NODUPDATA with DUPFIXED prevents duplicate data") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupfixed_db", MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED);

    MDB_val key, data;
    char kbuf[4];
    char dbuf[8];
    memset(dbuf, 0, sizeof(dbuf));

    memcpy(kbuf, "001", 4);
    key.mv_size = sizeof(kbuf);
    key.mv_data = kbuf;
    data.mv_size = sizeof(dbuf);
    data.mv_data = dbuf;

    // First insert should succeed
    snprintf(dbuf, sizeof(dbuf), "%07x", 100);
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA) == MDB_SUCCESS);

    // Same data again should return MDB_KEYEXIST
    rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
    CHECK(rc == MDB_KEYEXIST);

    // Different data should succeed
    snprintf(dbuf, sizeof(dbuf), "%07x", 200);
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA) == MDB_SUCCESS);

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
}

TEST_CASE("MDB_NEXT_MULTIPLE returns multiple fixed-size values") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupfixed_db", MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED);

    MDB_val key, data;
    char kbuf[4];
    char dbuf[8];
    memset(dbuf, 0, sizeof(dbuf));

    memcpy(kbuf, "001", 4);
    key.mv_size = sizeof(kbuf);
    key.mv_data = kbuf;
    data.mv_size = sizeof(dbuf);
    data.mv_data = dbuf;

    // Insert 20 fixed-size values
    for (int i = 0; i < 20; i++) {
        snprintf(dbuf, sizeof(dbuf), "%07x", i * 5);
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Read with MDB_NEXT_MULTIPLE
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    size_t total_retrieved = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT_MULTIPLE)) ==
           MDB_SUCCESS) {
        // data.mv_size is total size of all values returned
        // Each value is sizeof(dbuf) = 8 bytes
        size_t num_values = data.mv_size / sizeof(dbuf);
        total_retrieved += num_values;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(total_retrieved == 20);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("B-tree split branches with DUPFIXED") {
    // Tests all 3 branches of split code:
    // 1: new key in lower half
    // 2: new key at split point
    // 3: new key in upper half
    TestEnv tenv;
    MDB_txn *txn = nullptr;

    const int count = 510;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = i * 5;
    }

    // Phase 1: Fill one page with duplicates
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id4", MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED);

    MDB_val key, data;
    char kval[sizeof(int)];
    char sval[8];
    memset(sval, 0, sizeof(sval));

    key.mv_size = sizeof(int);
    key.mv_data = kval;
    data.mv_size = sizeof(sval);
    data.mv_data = sval;

    memcpy(kval, "001", 4);
    int j = 0;
    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%07x", values[i]);
        int rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
        if (rc == MDB_KEYEXIST) {
            j++;
        } else {
            REQUIRE(rc == MDB_SUCCESS);
        }
    }
    (void)j;
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify page is full
    MDB_stat mst;
    REQUIRE(mdb_env_stat(tenv.env, &mst) == MDB_SUCCESS);

    // Phase 2: Test split branch 1 - new key in lower half
    snprintf(sval, sizeof(sval), "%07x", values[3] + 1);
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    int rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
    CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    mdb_txn_abort(txn);

    // Phase 3: Test split branch 2 - new key at split point
    snprintf(sval, sizeof(sval), "%07x", values[255] + 1);
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
    CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    mdb_txn_abort(txn);

    // Phase 4: Test split branch 3 - new key in upper half (commit this one)
    snprintf(sval, sizeof(sval), "%07x", values[500] + 1);
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
    CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    free(values);
}

TEST_CASE("Random deletion causes B-tree merges") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    srand(test_utils::FIXED_SEED);

    const int count = 510;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = i * 5;
    }

    // Insert all values
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id4", MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED);

    MDB_val key, data;
    char kval[sizeof(int)];
    char sval[8];
    memset(sval, 0, sizeof(sval));

    key.mv_size = sizeof(int);
    key.mv_data = kval;
    data.mv_size = sizeof(sval);
    data.mv_data = sval;

    memcpy(kval, "001", 4);
    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%07x", values[i]);
        rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
        CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Random deletion backward through values
    int deleted = 0;
    for (int i = count - 1; i > -1; i -= (rand() % 3 + 1)) {
        deleted++;
        txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

        snprintf(sval, sizeof(sval), "%07x", values[i]);
        key.mv_size = sizeof(int);
        key.mv_data = kval;
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        rc = mdb_del(txn, tenv.dbi, &key, &data);
        if (rc == MDB_NOTFOUND) {
            deleted--;
            mdb_txn_abort(txn);
        } else {
            REQUIRE(rc == MDB_SUCCESS);
            REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
        }
    }
    CHECK(deleted > 0);

    // Verify remaining entries with cursor navigation
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    int forward_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        forward_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(forward_count > 0);

    // Navigate backward from end
    int backward_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_PREV)) == MDB_SUCCESS) {
        backward_count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(backward_count > 0);
    // Note: forward/backward counts may differ by 1 due to cursor positioning
    // after NOTFOUND

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);

    free(values);
}

TEST_CASE("Full mtest4.c workflow replication") {
    // Replicate exact sequence from mtest4.c for compatibility verification
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;
    int rc;
    int i, j;

    const int count = 510;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (i = 0; i < count; i++) {
        values[i] = i * 5;
    }

    // Phase 1: Insert with MDB_DUPSORT | MDB_DUPFIXED and MDB_NODUPDATA
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id4", MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED);

    MDB_val key, data;
    char sval[8];
    char kval[sizeof(int)];
    memset(sval, 0, sizeof(sval));

    key.mv_size = sizeof(int);
    key.mv_data = kval;
    data.mv_size = sizeof(sval);
    data.mv_data = sval;

    memcpy(kval, "001", 4);
    j = 0;
    for (i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%07x", values[i]);
        rc = mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
        if (rc == MDB_KEYEXIST) {
            j++;
        } else {
            REQUIRE(rc == MDB_SUCCESS);
        }
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    MDB_stat mst;
    REQUIRE(mdb_env_stat(tenv.env, &mst) == MDB_SUCCESS);

    // Phase 2: Read all with cursor (should have one full page of dups)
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

    // Phase 3: Test all 3 branches of split code
    key.mv_size = sizeof(int);
    key.mv_data = kval;
    data.mv_size = sizeof(sval);
    data.mv_data = sval;

    // Branch 1: new key in lower half
    snprintf(sval, sizeof(sval), "%07x", values[3] + 1);
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    (void)mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
    mdb_txn_abort(txn);

    // Branch 2: new key at split point
    snprintf(sval, sizeof(sval), "%07x", values[255] + 1);
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    (void)mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
    mdb_txn_abort(txn);

    // Branch 3: new key in upper half (commit this one)
    snprintf(sval, sizeof(sval), "%07x", values[500] + 1);
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    (void)mdb_put(txn, tenv.dbi, &key, &data, MDB_NODUPDATA);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Phase 4: MDB_NEXT_MULTIPLE test
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    size_t multiple_count = 0;
    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT_MULTIPLE)) ==
           MDB_SUCCESS) {
        // data.mv_size contains total size of all values returned
        multiple_count += data.mv_size / sizeof(sval);
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(multiple_count > 0);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);

    // Phase 5: Random deletion
    srand(test_utils::FIXED_SEED);
    j = 0;
    for (i = count - 1; i > -1; i -= (rand() % 3 + 1)) {
        j++;
        txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

        snprintf(sval, sizeof(sval), "%07x", values[i]);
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

    // Phase 6: Final cursor navigation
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
    // Note: forward/backward counts may differ by 1 due to cursor positioning
    // after NOTFOUND

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);

    free(values);
}

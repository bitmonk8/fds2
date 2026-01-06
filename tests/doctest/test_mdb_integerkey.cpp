/* test_mdb_integerkey.cpp - doctest conversion of mtest6.c
 * Tests: MDB_INTEGERKEY flag, B-tree page splits with large values
 * (page_size/4), variable-sized data, integer key ordering.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_integerkey";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("MDB_INTEGERKEY with large values triggers page splits") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    MDB_cursor *cursor = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "id6", MDB_CREATE | MDB_INTEGERKEY);
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_stat mst{};
    REQUIRE(mdb_stat(txn, tenv.dbi, &mst) == MDB_SUCCESS);

    char *sval = static_cast<char *>(calloc(1, mst.ms_psize / 4));
    REQUIRE(sval != nullptr);

    long kval;
    MDB_val key, data, sdata;
    key.mv_size = sizeof(long);
    key.mv_data = &kval;
    sdata.mv_size = mst.ms_psize / 4 - 30;
    sdata.mv_data = sval;

    // Batch 1: keys 0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55
    for (int i = 0; i < 12; i++) {
        kval = i * 5;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        rc = mdb_cursor_put(cursor, &key, &data, MDB_NOOVERWRITE);
        CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    }

    // Batch 2: keys 4, 9, 14, 19, 24, 29, 34, 39, 44, 49, 54, 59
    for (int i = 0; i < 12; i++) {
        kval = i * 5 + 4;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        rc = mdb_cursor_put(cursor, &key, &data, MDB_NOOVERWRITE);
        CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    }

    // Batch 3: keys 1, 6, 11, 16, 21, 26, 31, 36, 41, 46, 51, 56
    for (int i = 0; i < 12; i++) {
        kval = i * 5 + 1;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        rc = mdb_cursor_put(cursor, &key, &data, MDB_NOOVERWRITE);
        CHECK((rc == MDB_SUCCESS || rc == MDB_KEYEXIST));
    }

    // Verify all entries via cursor iteration
    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_FIRST) == MDB_SUCCESS);

    int count = 1;
    long prev_key = *static_cast<long *>(key.mv_data);

    while ((rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT)) == MDB_SUCCESS) {
        long curr_key = *static_cast<long *>(key.mv_data);
        CHECK(curr_key > prev_key);  // Keys must be in ascending order
        prev_key = curr_key;
        count++;
    }
    CHECK(rc == MDB_NOTFOUND);
    CHECK(count == 36);

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    free(sval);
}

TEST_CASE("MDB_INTEGERKEY verifies integer sort order") {
    TestEnv tenv;
    MDB_txn *txn = nullptr;
    int rc;

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "intsort", MDB_CREATE | MDB_INTEGERKEY);

    long kval;
    MDB_val key, data;
    key.mv_size = sizeof(long);
    key.mv_data = &kval;

    const char *val = "test";
    data.mv_size = 5;
    data.mv_data = const_cast<char *>(val);

    // Insert keys 1, 10, 2, 20, 3 - would sort as "1","10","2","20","3"
    // lexicographically
    long keys[] = {1, 10, 2, 20, 3};
    for (int i = 0; i < 5; i++) {
        kval = keys[i];
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    // Verify sort order is numeric: 1, 2, 3, 10, 20
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    long expected[] = {1, 2, 3, 10, 20};
    int idx = 0;

    rc = mdb_cursor_get(cursor, &key, &data, MDB_FIRST);
    while (rc == MDB_SUCCESS) {
        REQUIRE(idx < 5);
        long got = *static_cast<long *>(key.mv_data);
        CHECK(got == expected[idx]);
        idx++;
        rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT);
    }
    CHECK(idx == 5);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

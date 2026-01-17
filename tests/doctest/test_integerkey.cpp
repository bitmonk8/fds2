/* test_mdb_integerkey.cpp - doctest conversion of mtest6.c
 * Tests: FDS_INTEGERKEY flag, B-tree page splits with large values
 * (page_size/4), variable-sized data, integer key ordering.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_integerkey";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("FDS_INTEGERKEY with large values triggers page splits") {
    TestEnv tenv;
    fds::txn *txn = nullptr;
    fds::cursor *cursor = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "id6", FDS_CREATE | FDS_INTEGERKEY);
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    fds::stat mst{};
    REQUIRE(fds_table_stat(txn, tenv.dbi, &mst) == FDS_SUCCESS);

    char *const sval = static_cast<char *>(calloc(1, mst.ms_psize / 4));
    REQUIRE(sval != nullptr);

    long kval = 0;
    fds::val key = {sizeof(long), &kval};
    const fds::val sdata = {mst.ms_psize / 4 - 30, sval};
    fds::val data{};

    // Batch 1: keys 0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55
    for (int i = 0; i < 12; i++) {
        kval = i * 5;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        const int rc = fds_cursor_put(cursor, &key, &data, FDS_NOOVERWRITE);
        CHECK((rc == FDS_SUCCESS || rc == FDS_KEYEXIST));
    }

    // Batch 2: keys 4, 9, 14, 19, 24, 29, 34, 39, 44, 49, 54, 59
    for (int i = 0; i < 12; i++) {
        kval = i * 5 + 4;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        const int rc = fds_cursor_put(cursor, &key, &data, FDS_NOOVERWRITE);
        CHECK((rc == FDS_SUCCESS || rc == FDS_KEYEXIST));
    }

    // Batch 3: keys 1, 6, 11, 16, 21, 26, 31, 36, 41, 46, 51, 56
    for (int i = 0; i < 12; i++) {
        kval = i * 5 + 1;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        const int rc = fds_cursor_put(cursor, &key, &data, FDS_NOOVERWRITE);
        CHECK((rc == FDS_SUCCESS || rc == FDS_KEYEXIST));
    }

    // Verify all entries via cursor iteration
    REQUIRE(fds_cursor_get(cursor, &key, &data, fds::CursorOp::First) == FDS_SUCCESS);

    int count = 1;
    long prev_key = *static_cast<long *>(key.mv_data);

    int rc = 0;
    while ((rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == FDS_SUCCESS) {
        const long curr_key = *static_cast<long *>(key.mv_data);
        CHECK(curr_key > prev_key);  // Keys must be in ascending order
        prev_key = curr_key;
        count++;
    }
    CHECK(rc == FDS_NOTFOUND);
    CHECK(count == 36);

    fds_cursor_close(cursor);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    free(sval);
}

TEST_CASE("FDS_INTEGERKEY verifies integer sort order") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "intsort", FDS_CREATE | FDS_INTEGERKEY);

    long kval = 0;
    fds::val key = {sizeof(long), &kval};

    const char *const val = "test";
    fds::val data = {5, const_cast<char *>(val)};

    // Insert keys 1, 10, 2, 20, 3 - would sort as "1","10","2","20","3"
    // lexicographically
    const long keys[] = {1, 10, 2, 20, 3};
    for (int i = 0; i < 5; i++) {
        kval = keys[i];
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    // Verify sort order is numeric: 1, 2, 3, 10, 20
    fds::cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    const long expected[] = {1, 2, 3, 10, 20};
    int idx = 0;

    int rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::First);
    while (rc == FDS_SUCCESS) {
        REQUIRE(idx < 5);
        const long got = *static_cast<long *>(key.mv_data);
        CHECK(got == expected[idx]);
        idx++;
        rc = fds_cursor_get(cursor, &key, &data, fds::CursorOp::Next);
    }
    CHECK(idx == 5);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

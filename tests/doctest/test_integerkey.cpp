/* test_integerkey.cpp - doctest conversion of mtest6.c
 * Tests: fds::TableFlags::IntegerKey flag, B-tree page splits with large values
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

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, "id6", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::IntegerKey));
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    fds::stat mst{};
    REQUIRE(fds::table_stat(txn, tenv.dbi, &mst) == 0);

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
        const int rc = fds::cursor_put(cursor, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoOverwrite));
        CHECK((rc == 0 || rc == static_cast<int>(fds::Error::KeyExist)));
    }

    // Batch 2: keys 4, 9, 14, 19, 24, 29, 34, 39, 44, 49, 54, 59
    for (int i = 0; i < 12; i++) {
        kval = i * 5 + 4;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        const int rc = fds::cursor_put(cursor, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoOverwrite));
        CHECK((rc == 0 || rc == static_cast<int>(fds::Error::KeyExist)));
    }

    // Batch 3: keys 1, 6, 11, 16, 21, 26, 31, 36, 41, 46, 51, 56
    for (int i = 0; i < 12; i++) {
        kval = i * 5 + 1;
        snprintf(sval, mst.ms_psize / 4, "%08lx", kval);
        data = sdata;
        const int rc = fds::cursor_put(cursor, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoOverwrite));
        CHECK((rc == 0 || rc == static_cast<int>(fds::Error::KeyExist)));
    }

    // Verify all entries via cursor iteration
    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::First) == 0);

    int count = 1;
    long prev_key = *static_cast<long *>(key.mv_data);

    int rc = 0;
    while ((rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Next)) == 0) {
        const long curr_key = *static_cast<long *>(key.mv_data);
        CHECK(curr_key > prev_key);  // Keys must be in ascending order
        prev_key = curr_key;
        count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(count == 36);

    fds::cursor_close(cursor);
    REQUIRE(fds::txn_commit(txn) == 0);

    free(sval);
}

TEST_CASE("FDS_INTEGERKEY verifies integer sort order") {
    TestEnv tenv;
    fds::txn *txn = nullptr;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, "intsort", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::IntegerKey));

    long kval = 0;
    fds::val key = {sizeof(long), &kval};

    const char *const val = "test";
    fds::val data = {5, const_cast<char *>(val)};

    // Insert keys 1, 10, 2, 20, 3 - would sort as "1","10","2","20","3"
    // lexicographically
    const long keys[] = {1, 10, 2, 20, 3};
    for (int i = 0; i < 5; i++) {
        kval = keys[i];
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    // Verify sort order is numeric: 1, 2, 3, 10, 20
    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    const long expected[] = {1, 2, 3, 10, 20};
    int idx = 0;

    int rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::First);
    while (rc == 0) {
        REQUIRE(idx < 5);
        const long got = *static_cast<long *>(key.mv_data);
        CHECK(got == expected[idx]);
        idx++;
        rc = fds::cursor_get(cursor, &key, &data, fds::CursorOp::Next);
    }
    CHECK(idx == 5);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

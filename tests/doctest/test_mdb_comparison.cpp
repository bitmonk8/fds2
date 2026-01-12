/**
 * @file test_mdb_comparison.cpp
 * @brief Tests for LMDB comparison functions
 *
 * Covers:
 * - mdb_cmp() - compare keys according to database comparator
 * - fds_dcmp() - compare data items in DUPSORT databases
 */

#include "test_utils.h"

#include <cstring>
#include <algorithm>

constexpr char TEST_DIR[] = "./testdb_comparison";

using TestEnv = test_utils::TestEnv<TEST_DIR>;

TEST_CASE("mdb_cmp with default comparator") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    // Need a read txn to use mdb_cmp
    REQUIRE(fds_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal strings") {
        FDS_val a = {5, const_cast<char *>("hello")};
        FDS_val b = {5, const_cast<char *>("hello")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("lexicographic less than") {
        FDS_val a = {5, const_cast<char *>("apple")};
        FDS_val b = {6, const_cast<char *>("banana")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("lexicographic greater than") {
        FDS_val a = {5, const_cast<char *>("zebra")};
        FDS_val b = {5, const_cast<char *>("apple")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) > 0);
    }

    SUBCASE("prefix comparison - shorter is less") {
        FDS_val a = {3, const_cast<char *>("abc")};
        FDS_val b = {6, const_cast<char *>("abcdef")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("prefix comparison - longer is greater") {
        FDS_val a = {6, const_cast<char *>("abcdef")};
        FDS_val b = {3, const_cast<char *>("abc")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) > 0);
    }

    SUBCASE("empty vs non-empty") {
        FDS_val a = {0, const_cast<char *>("")};
        FDS_val b = {3, const_cast<char *>("abc")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
        CHECK(mdb_cmp(txn, tenv.dbi, &b, &a) > 0);
    }

    SUBCASE("both empty") {
        FDS_val a = {0, nullptr};
        FDS_val b = {0, nullptr};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("binary data comparison") {
        unsigned char data_a[] = {0x00, 0x01, 0x02};
        unsigned char data_b[] = {0x00, 0x01, 0x03};
        FDS_val a = {3, data_a};
        FDS_val b = {3, data_b};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
    }

    fds_txn_abort(txn);
}

TEST_CASE("mdb_cmp with MDB_REVERSEKEY") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    // Open with REVERSEKEY - compares from end of keys
    tenv.open_dbi(txn, "reverse", MDB_CREATE | MDB_REVERSEKEY);
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(fds_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal strings") {
        FDS_val a = {5, const_cast<char *>("hello")};
        FDS_val b = {5, const_cast<char *>("hello")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("reverse comparison - suffix differs") {
        // "abc1" vs "abc2" - suffix comparison means '1' < '2'
        FDS_val a = {4, const_cast<char *>("abc1")};
        FDS_val b = {4, const_cast<char *>("abc2")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
    }

    fds_txn_abort(txn);
}

TEST_CASE("mdb_cmp with MDB_INTEGERKEY") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "integer", MDB_CREATE | MDB_INTEGERKEY);
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(fds_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal integers") {
        unsigned int val1 = 42;
        unsigned int val2 = 42;
        FDS_val a = {sizeof(unsigned int), &val1};
        FDS_val b = {sizeof(unsigned int), &val2};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("less than") {
        unsigned int val1 = 10;
        unsigned int val2 = 100;
        FDS_val a = {sizeof(unsigned int), &val1};
        FDS_val b = {sizeof(unsigned int), &val2};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("greater than") {
        unsigned int val1 = 1000;
        unsigned int val2 = 100;
        FDS_val a = {sizeof(unsigned int), &val1};
        FDS_val b = {sizeof(unsigned int), &val2};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) > 0);
    }

    SUBCASE("boundary values") {
        unsigned int val1 = 0;
        unsigned int val2 = UINT_MAX;
        FDS_val a = {sizeof(unsigned int), &val1};
        FDS_val b = {sizeof(unsigned int), &val2};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
        CHECK(mdb_cmp(txn, tenv.dbi, &b, &a) > 0);
    }

    fds_txn_abort(txn);
}

TEST_CASE("fds_dcmp with default comparator") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort", MDB_CREATE | MDB_DUPSORT);
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(fds_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal data") {
        FDS_val a = {5, const_cast<char *>("value")};
        FDS_val b = {5, const_cast<char *>("value")};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("lexicographic comparison") {
        FDS_val a = {5, const_cast<char *>("alpha")};
        FDS_val b = {4, const_cast<char *>("beta")};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("prefix comparison") {
        FDS_val a = {3, const_cast<char *>("abc")};
        FDS_val b = {5, const_cast<char *>("abcde")};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) < 0);
    }

    fds_txn_abort(txn);
}

TEST_CASE("fds_dcmp with MDB_REVERSEDUP") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "revdup", MDB_CREATE | MDB_DUPSORT | MDB_REVERSEDUP);
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(fds_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal data") {
        FDS_val a = {5, const_cast<char *>("value")};
        FDS_val b = {5, const_cast<char *>("value")};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("reverse comparison") {
        FDS_val a = {4, const_cast<char *>("abc1")};
        FDS_val b = {4, const_cast<char *>("abc2")};
        // In REVERSEDUP, comparison is from end of values
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) < 0);
    }

    fds_txn_abort(txn);
}

TEST_CASE("fds_dcmp with MDB_INTEGERDUP") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "intdup",
                  MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED | MDB_INTEGERDUP);
    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(fds_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal integers") {
        unsigned int val1 = 42;
        unsigned int val2 = 42;
        FDS_val a = {sizeof(unsigned int), &val1};
        FDS_val b = {sizeof(unsigned int), &val2};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("less than") {
        unsigned int val1 = 10;
        unsigned int val2 = 100;
        FDS_val a = {sizeof(unsigned int), &val1};
        FDS_val b = {sizeof(unsigned int), &val2};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("greater than") {
        unsigned int val1 = 500;
        unsigned int val2 = 50;
        FDS_val a = {sizeof(unsigned int), &val1};
        FDS_val b = {sizeof(unsigned int), &val2};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) > 0);
    }

    fds_txn_abort(txn);
}

TEST_CASE("mdb_cmp matches actual database ordering") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);

    // Insert keys in arbitrary order
    const char *keys[] = {"zebra", "apple", "banana", "cherry", "date"};
    for (const char *k : keys) {
        FDS_val key = {strlen(k), const_cast<char *>(k)};
        FDS_val val = {4, const_cast<char *>("data")};
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &val, 0) == MDB_SUCCESS);
    }

    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    // Read in order and verify mdb_cmp agrees
    REQUIRE(fds_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    FDS_val prev_key = {0, nullptr};
    FDS_val key{};
    FDS_val val{};
    int count = 0;

    while (fds_cursor_get(cursor, &key, &val, count == 0 ? MDB_FIRST : MDB_NEXT)
           == MDB_SUCCESS) {
        if (prev_key.mv_size > 0) {
            // Previous key should be less than current
            CHECK(mdb_cmp(txn, tenv.dbi, &prev_key, &key) < 0);
        }
        prev_key = key;
        count++;
    }

    CHECK(count == 5);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("fds_dcmp matches actual duplicate ordering") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "duptest", MDB_CREATE | MDB_DUPSORT);

    // Insert duplicates in arbitrary order
    const char *dups[] = {"value_c", "value_a", "value_e", "value_b", "value_d"};
    FDS_val key = {4, const_cast<char *>("key1")};
    for (const char *v : dups) {
        FDS_val val = {strlen(v), const_cast<char *>(v)};
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &val, 0) == MDB_SUCCESS);
    }

    REQUIRE(fds_txn_commit(txn) == MDB_SUCCESS);

    // Read duplicates in order and verify fds_dcmp agrees
    REQUIRE(fds_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    FDS_val prev_val = {0, nullptr};
    FDS_val k = key;
    FDS_val val{};
    int count = 0;

    const int rc = fds_cursor_get(cursor, &k, &val, MDB_SET);
    REQUIRE(rc == MDB_SUCCESS);

    do {
        if (prev_val.mv_size > 0) {
            // Previous value should be less than current
            CHECK(fds_dcmp(txn, tenv.dbi, &prev_val, &val) < 0);
        }
        prev_val = val;
        count++;
    } while (fds_cursor_get(cursor, &k, &val, MDB_NEXT_DUP) == MDB_SUCCESS);

    CHECK(count == 5);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

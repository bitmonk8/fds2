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

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Need a read txn to use mdb_cmp
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal strings") {
        MDB_val a = {5, const_cast<char *>("hello")};
        MDB_val b = {5, const_cast<char *>("hello")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("lexicographic less than") {
        MDB_val a = {5, const_cast<char *>("apple")};
        MDB_val b = {6, const_cast<char *>("banana")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("lexicographic greater than") {
        MDB_val a = {5, const_cast<char *>("zebra")};
        MDB_val b = {5, const_cast<char *>("apple")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) > 0);
    }

    SUBCASE("prefix comparison - shorter is less") {
        MDB_val a = {3, const_cast<char *>("abc")};
        MDB_val b = {6, const_cast<char *>("abcdef")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("prefix comparison - longer is greater") {
        MDB_val a = {6, const_cast<char *>("abcdef")};
        MDB_val b = {3, const_cast<char *>("abc")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) > 0);
    }

    SUBCASE("empty vs non-empty") {
        MDB_val a = {0, const_cast<char *>("")};
        MDB_val b = {3, const_cast<char *>("abc")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
        CHECK(mdb_cmp(txn, tenv.dbi, &b, &a) > 0);
    }

    SUBCASE("both empty") {
        MDB_val a = {0, nullptr};
        MDB_val b = {0, nullptr};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("binary data comparison") {
        unsigned char data_a[] = {0x00, 0x01, 0x02};
        unsigned char data_b[] = {0x00, 0x01, 0x03};
        MDB_val a = {3, data_a};
        MDB_val b = {3, data_b};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
    }

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_cmp with MDB_REVERSEKEY") {
    TestEnv tenv;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    // Open with REVERSEKEY - compares from end of keys
    tenv.open_dbi(txn, "reverse", MDB_CREATE | MDB_REVERSEKEY);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal strings") {
        MDB_val a = {5, const_cast<char *>("hello")};
        MDB_val b = {5, const_cast<char *>("hello")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("reverse comparison - suffix differs") {
        // "abc1" vs "abc2" - suffix comparison means '1' < '2'
        MDB_val a = {4, const_cast<char *>("abc1")};
        MDB_val b = {4, const_cast<char *>("abc2")};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
    }

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_cmp with MDB_INTEGERKEY") {
    TestEnv tenv;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "integer", MDB_CREATE | MDB_INTEGERKEY);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal integers") {
        unsigned int val1 = 42;
        unsigned int val2 = 42;
        MDB_val a = {sizeof(unsigned int), &val1};
        MDB_val b = {sizeof(unsigned int), &val2};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("less than") {
        unsigned int val1 = 10;
        unsigned int val2 = 100;
        MDB_val a = {sizeof(unsigned int), &val1};
        MDB_val b = {sizeof(unsigned int), &val2};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("greater than") {
        unsigned int val1 = 1000;
        unsigned int val2 = 100;
        MDB_val a = {sizeof(unsigned int), &val1};
        MDB_val b = {sizeof(unsigned int), &val2};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) > 0);
    }

    SUBCASE("boundary values") {
        unsigned int val1 = 0;
        unsigned int val2 = UINT_MAX;
        MDB_val a = {sizeof(unsigned int), &val1};
        MDB_val b = {sizeof(unsigned int), &val2};
        CHECK(mdb_cmp(txn, tenv.dbi, &a, &b) < 0);
        CHECK(mdb_cmp(txn, tenv.dbi, &b, &a) > 0);
    }

    mdb_txn_abort(txn);
}

TEST_CASE("fds_dcmp with default comparator") {
    TestEnv tenv;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort", MDB_CREATE | MDB_DUPSORT);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal data") {
        MDB_val a = {5, const_cast<char *>("value")};
        MDB_val b = {5, const_cast<char *>("value")};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("lexicographic comparison") {
        MDB_val a = {5, const_cast<char *>("alpha")};
        MDB_val b = {4, const_cast<char *>("beta")};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("prefix comparison") {
        MDB_val a = {3, const_cast<char *>("abc")};
        MDB_val b = {5, const_cast<char *>("abcde")};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) < 0);
    }

    mdb_txn_abort(txn);
}

TEST_CASE("fds_dcmp with MDB_REVERSEDUP") {
    TestEnv tenv;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "revdup", MDB_CREATE | MDB_DUPSORT | MDB_REVERSEDUP);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal data") {
        MDB_val a = {5, const_cast<char *>("value")};
        MDB_val b = {5, const_cast<char *>("value")};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("reverse comparison") {
        MDB_val a = {4, const_cast<char *>("abc1")};
        MDB_val b = {4, const_cast<char *>("abc2")};
        // In REVERSEDUP, comparison is from end of values
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) < 0);
    }

    mdb_txn_abort(txn);
}

TEST_CASE("fds_dcmp with MDB_INTEGERDUP") {
    TestEnv tenv;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "intdup",
                  MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED | MDB_INTEGERDUP);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    SUBCASE("equal integers") {
        unsigned int val1 = 42;
        unsigned int val2 = 42;
        MDB_val a = {sizeof(unsigned int), &val1};
        MDB_val b = {sizeof(unsigned int), &val2};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("less than") {
        unsigned int val1 = 10;
        unsigned int val2 = 100;
        MDB_val a = {sizeof(unsigned int), &val1};
        MDB_val b = {sizeof(unsigned int), &val2};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("greater than") {
        unsigned int val1 = 500;
        unsigned int val2 = 50;
        MDB_val a = {sizeof(unsigned int), &val1};
        MDB_val b = {sizeof(unsigned int), &val2};
        CHECK(fds_dcmp(txn, tenv.dbi, &a, &b) > 0);
    }

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_cmp matches actual database ordering") {
    TestEnv tenv;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);

    // Insert keys in arbitrary order
    const char *keys[] = {"zebra", "apple", "banana", "cherry", "date"};
    for (const char *k : keys) {
        MDB_val key = {strlen(k), const_cast<char *>(k)};
        MDB_val val = {4, const_cast<char *>("data")};
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &val, 0) == MDB_SUCCESS);
    }

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Read in order and verify mdb_cmp agrees
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val prev_key = {0, nullptr};
    MDB_val key{};
    MDB_val val{};
    int count = 0;

    while (mdb_cursor_get(cursor, &key, &val, count == 0 ? MDB_FIRST : MDB_NEXT)
           == MDB_SUCCESS) {
        if (prev_key.mv_size > 0) {
            // Previous key should be less than current
            CHECK(mdb_cmp(txn, tenv.dbi, &prev_key, &key) < 0);
        }
        prev_key = key;
        count++;
    }

    CHECK(count == 5);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("fds_dcmp matches actual duplicate ordering") {
    TestEnv tenv;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "duptest", MDB_CREATE | MDB_DUPSORT);

    // Insert duplicates in arbitrary order
    const char *dups[] = {"value_c", "value_a", "value_e", "value_b", "value_d"};
    MDB_val key = {4, const_cast<char *>("key1")};
    for (const char *v : dups) {
        MDB_val val = {strlen(v), const_cast<char *>(v)};
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &val, 0) == MDB_SUCCESS);
    }

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Read duplicates in order and verify fds_dcmp agrees
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val prev_val = {0, nullptr};
    MDB_val k = key;
    MDB_val val{};
    int count = 0;

    const int rc = mdb_cursor_get(cursor, &k, &val, MDB_SET);
    REQUIRE(rc == MDB_SUCCESS);

    do {
        if (prev_val.mv_size > 0) {
            // Previous value should be less than current
            CHECK(fds_dcmp(txn, tenv.dbi, &prev_val, &val) < 0);
        }
        prev_val = val;
        count++;
    } while (mdb_cursor_get(cursor, &k, &val, MDB_NEXT_DUP) == MDB_SUCCESS);

    CHECK(count == 5);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

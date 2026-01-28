/**
 * @file test_comparison.cpp
 * @brief Tests for FDS comparison functions
 *
 * Covers:
 * - fds::cmp() - compare keys according to database comparator
 * - fds::dcmp() - compare data items in DUPSORT databases
 */

#include "test_utils.h"

#include <cstring>
#include <algorithm>

constexpr char TEST_DIR[] = "./testdb_comparison";

using TestEnv = test_utils::TestEnv<TEST_DIR>;

TEST_CASE("fds_cmp with default comparator") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(txn.commit() == 0);

    // Need a read txn to use fds_cmp
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    SUBCASE("equal strings") {
        fds::val a = {5, const_cast<char *>("hello")};
        fds::val b = {5, const_cast<char *>("hello")};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("lexicographic less than") {
        fds::val a = {5, const_cast<char *>("apple")};
        fds::val b = {6, const_cast<char *>("banana")};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("lexicographic greater than") {
        fds::val a = {5, const_cast<char *>("zebra")};
        fds::val b = {5, const_cast<char *>("apple")};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) > 0);
    }

    SUBCASE("prefix comparison - shorter is less") {
        fds::val a = {3, const_cast<char *>("abc")};
        fds::val b = {6, const_cast<char *>("abcdef")};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("prefix comparison - longer is greater") {
        fds::val a = {6, const_cast<char *>("abcdef")};
        fds::val b = {3, const_cast<char *>("abc")};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) > 0);
    }

    SUBCASE("empty vs non-empty") {
        fds::val a = {0, const_cast<char *>("")};
        fds::val b = {3, const_cast<char *>("abc")};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &b, &a) > 0);
    }

    SUBCASE("both empty") {
        fds::val a = {0, nullptr};
        fds::val b = {0, nullptr};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("binary data comparison") {
        unsigned char data_a[] = {0x00, 0x01, 0x02};
        unsigned char data_b[] = {0x00, 0x01, 0x03};
        fds::val a = {3, data_a};
        fds::val b = {3, data_b};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
    }

    txn.abort();
}

TEST_CASE("fds_cmp with FDS_REVERSEKEY") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    // Open with REVERSEKEY - compares from end of keys
    tenv.open_dbi(txn.internal_ptr(), "reverse", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::ReverseKey));
    REQUIRE(txn.commit() == 0);

    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    SUBCASE("equal strings") {
        fds::val a = {5, const_cast<char *>("hello")};
        fds::val b = {5, const_cast<char *>("hello")};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("reverse comparison - suffix differs") {
        // "abc1" vs "abc2" - suffix comparison means '1' < '2'
        fds::val a = {4, const_cast<char *>("abc1")};
        fds::val b = {4, const_cast<char *>("abc2")};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
    }

    txn.abort();
}

TEST_CASE("fds_cmp with FDS_INTEGERKEY") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "integer", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::IntegerKey));
    REQUIRE(txn.commit() == 0);

    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    SUBCASE("equal integers") {
        unsigned int val1 = 42;
        unsigned int val2 = 42;
        fds::val a = {sizeof(unsigned int), &val1};
        fds::val b = {sizeof(unsigned int), &val2};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("less than") {
        unsigned int val1 = 10;
        unsigned int val2 = 100;
        fds::val a = {sizeof(unsigned int), &val1};
        fds::val b = {sizeof(unsigned int), &val2};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("greater than") {
        unsigned int val1 = 1000;
        unsigned int val2 = 100;
        fds::val a = {sizeof(unsigned int), &val1};
        fds::val b = {sizeof(unsigned int), &val2};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) > 0);
    }

    SUBCASE("boundary values") {
        unsigned int val1 = 0;
        unsigned int val2 = UINT_MAX;
        fds::val a = {sizeof(unsigned int), &val1};
        fds::val b = {sizeof(unsigned int), &val2};
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
        CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &b, &a) > 0);
    }

    txn.abort();
}

TEST_CASE("fds_dcmp with default comparator") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupsort", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));
    REQUIRE(txn.commit() == 0);

    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    SUBCASE("equal data") {
        fds::val a = {5, const_cast<char *>("value")};
        fds::val b = {5, const_cast<char *>("value")};
        CHECK(fds::dcmp(txn.internal_ptr(), tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("lexicographic comparison") {
        fds::val a = {5, const_cast<char *>("alpha")};
        fds::val b = {4, const_cast<char *>("beta")};
        CHECK(fds::dcmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("prefix comparison") {
        fds::val a = {3, const_cast<char *>("abc")};
        fds::val b = {5, const_cast<char *>("abcde")};
        CHECK(fds::dcmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
    }

    txn.abort();
}

TEST_CASE("fds_dcmp with FDS_REVERSEDUP") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "revdup", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::ReverseDup));
    REQUIRE(txn.commit() == 0);

    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    SUBCASE("equal data") {
        fds::val a = {5, const_cast<char *>("value")};
        fds::val b = {5, const_cast<char *>("value")};
        CHECK(fds::dcmp(txn.internal_ptr(), tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("reverse comparison") {
        fds::val a = {4, const_cast<char *>("abc1")};
        fds::val b = {4, const_cast<char *>("abc2")};
        // In REVERSEDUP, comparison is from end of values
        CHECK(fds::dcmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
    }

    txn.abort();
}

TEST_CASE("fds_dcmp with FDS_INTEGERDUP") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "intdup",
                  static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::DupFixed | fds::TableFlags::IntegerDup));
    REQUIRE(txn.commit() == 0);

    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    SUBCASE("equal integers") {
        unsigned int val1 = 42;
        unsigned int val2 = 42;
        fds::val a = {sizeof(unsigned int), &val1};
        fds::val b = {sizeof(unsigned int), &val2};
        CHECK(fds::dcmp(txn.internal_ptr(), tenv.dbi, &a, &b) == 0);
    }

    SUBCASE("less than") {
        unsigned int val1 = 10;
        unsigned int val2 = 100;
        fds::val a = {sizeof(unsigned int), &val1};
        fds::val b = {sizeof(unsigned int), &val2};
        CHECK(fds::dcmp(txn.internal_ptr(), tenv.dbi, &a, &b) < 0);
    }

    SUBCASE("greater than") {
        unsigned int val1 = 500;
        unsigned int val2 = 50;
        fds::val a = {sizeof(unsigned int), &val1};
        fds::val b = {sizeof(unsigned int), &val2};
        CHECK(fds::dcmp(txn.internal_ptr(), tenv.dbi, &a, &b) > 0);
    }

    txn.abort();
}

TEST_CASE("fds_cmp matches actual database ordering") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));

    // Insert keys in arbitrary order
    const char *keys[] = {"zebra", "apple", "banana", "cherry", "date"};
    for (const char *k : keys) {
        fds::val key = {strlen(k), const_cast<char *>(k)};
        fds::val val = {4, const_cast<char *>("data")};
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &val, 0) == 0);
    }

    REQUIRE(txn.commit() == 0);

    // Read in order and verify fds_cmp agrees
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    fds::val prev_key = {0, nullptr};
    fds::val key{};
    fds::val val{};
    int count = 0;

    while (cursor.get(&key, &val, count == 0 ? fds::CursorOp::First : fds::CursorOp::Next)
           == 0) {
        if (prev_key.mv_size > 0) {
            // Previous key should be less than current
            CHECK(fds::cmp(txn.internal_ptr(), tenv.dbi, &prev_key, &key) < 0);
        }
        prev_key = key;
        count++;
    }

    CHECK(count == 5);

    cursor.close();
    txn.abort();
}

TEST_CASE("fds_dcmp matches actual duplicate ordering") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "duptest", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    // Insert duplicates in arbitrary order
    const char *dups[] = {"value_c", "value_a", "value_e", "value_b", "value_d"};
    fds::val key = {4, const_cast<char *>("key1")};
    for (const char *v : dups) {
        fds::val val = {strlen(v), const_cast<char *>(v)};
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &val, 0) == 0);
    }

    REQUIRE(txn.commit() == 0);

    // Read duplicates in order and verify fds_dcmp agrees
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    fds::val prev_val = {0, nullptr};
    fds::val k = key;
    fds::val val{};
    int count = 0;

    const int rc = cursor.get(&k, &val, fds::CursorOp::Set);
    REQUIRE(rc == 0);

    do {
        if (prev_val.mv_size > 0) {
            // Previous value should be less than current
            CHECK(fds::dcmp(txn.internal_ptr(), tenv.dbi, &prev_val, &val) < 0);
        }
        prev_val = val;
        count++;
    } while (cursor.get(&k, &val, fds::CursorOp::NextDup) == 0);

    CHECK(count == 5);

    cursor.close();
    txn.abort();
}

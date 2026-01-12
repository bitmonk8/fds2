/**
 * @file test_mdb_cursor_ops.cpp
 * @brief Tests for LMDB cursor operations: cursor_del, cursor_count,
 *        cursor_renew, cursor_txn, cursor_dbi, and cursor positioning
 *        (MDB_SET, MDB_SET_KEY, MDB_SET_RANGE, MDB_GET_CURRENT)
 */

#include "doctest.h"
#include "test_utils.h"

#include <algorithm>
#include <cstring>
#include <string>
#include <vector>

constexpr char TEST_DIR[] = "./testdb_cursor_ops";
using TestEnv = test_utils::TestEnv<TEST_DIR>;

// =============================================================================
// mdb_cursor_txn and mdb_cursor_dbi tests
// =============================================================================

TEST_CASE("mdb_cursor_txn returns the cursor's transaction") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    FDS_txn *const returned_txn = mdb_cursor_txn(cursor);
    CHECK(returned_txn == txn);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("mdb_cursor_dbi returns the cursor's database handle") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    const FDS_tid returned_dbi = mdb_cursor_dbi(cursor);
    CHECK(returned_dbi == tenv.dbi);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

// =============================================================================
// mdb_cursor_renew tests
// =============================================================================

TEST_CASE("mdb_cursor_renew reuses cursor in new read-only transaction") {
    TestEnv tenv;

    // Insert some data first
    {
        FDS_txn *txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
        tenv.open_dbi(txn, nullptr, 0);

        FDS_val key, data;
        const char *k = "key1";
        const char *v = "value1";
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = strlen(v);
        data.mv_data = const_cast<char *>(v);

        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
        REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
    }

    // Create a read-only cursor
    FDS_txn *txn1 = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn1) == MDB_SUCCESS);
    tenv.open_dbi(txn1, nullptr, 0);

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn1, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Read data with first transaction
    FDS_val key{}, data{};
    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_FIRST) == MDB_SUCCESS);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "key1");

    // End first transaction
    mdb_txn_abort(txn1);

    // Start new read-only transaction and renew cursor
    FDS_txn *txn2 = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn2) == MDB_SUCCESS);

    REQUIRE(mdb_cursor_renew(txn2, cursor) == MDB_SUCCESS);

    // Verify cursor works with new transaction
    CHECK(mdb_cursor_txn(cursor) == txn2);

    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_FIRST) == MDB_SUCCESS);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "key1");

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn2);
}

// NOTE: Test removed - "mdb_cursor_renew fails on write transaction cursor"
// Write cursors are freed when their transaction ends (documented behavior).
// Calling mdb_cursor_renew on a freed cursor is undefined behavior.

// =============================================================================
// mdb_cursor_del tests
// =============================================================================

TEST_CASE("mdb_cursor_del deletes current record") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert multiple records
    std::vector<std::pair<std::string, std::string>> records = {
        {"key1", "value1"}, {"key2", "value2"}, {"key3", "value3"}};

    for (const auto &rec : records) {
        FDS_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    // Position cursor on key2 and delete
    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    FDS_val key, data;
    const char *k = "key2";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_SET) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_del(cursor, 0) == MDB_SUCCESS);

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify key2 is gone
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    CHECK(mdb_get(txn, tenv.dbi, &key, &data) == MDB_NOTFOUND);

    // key1 and key3 should still exist
    const char *k1 = "key1";
    key.mv_size = strlen(k1);
    key.mv_data = const_cast<char *>(k1);
    CHECK(mdb_get(txn, tenv.dbi, &key, &data) == MDB_SUCCESS);

    const char *k3 = "key3";
    key.mv_size = strlen(k3);
    key.mv_data = const_cast<char *>(k3);
    CHECK(mdb_get(txn, tenv.dbi, &key, &data) == MDB_SUCCESS);

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_cursor_del with MDB_NODUPDATA deletes all duplicates") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", MDB_CREATE | MDB_DUPSORT);

    // Insert key with multiple duplicates
    const char *k = "key1";
    std::vector<std::string> values = {"val1", "val2", "val3"};

    for (const auto &v : values) {
        FDS_val key, data;
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = v.size();
        data.mv_data = const_cast<char *>(v.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    // Position cursor and delete all duplicates with MDB_NODUPDATA
    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    FDS_val key, data;
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_SET) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_del(cursor, MDB_NODUPDATA) == MDB_SUCCESS);

    mdb_cursor_close(cursor);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify all duplicates are gone
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", 0);

    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    CHECK(mdb_get(txn, tenv.dbi, &key, &data) == MDB_NOTFOUND);

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_cursor_del without positioning fails") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a record
    FDS_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    // Open cursor but don't position it
    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Delete should fail - cursor not positioned
    const int rc = mdb_cursor_del(cursor, 0);
    CHECK(rc == EINVAL);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

// =============================================================================
// mdb_cursor_count tests
// =============================================================================

TEST_CASE("mdb_cursor_count returns duplicate count for dupsort DB") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", MDB_CREATE | MDB_DUPSORT);

    // Insert key with 5 duplicate values
    const char *k = "key1";
    std::vector<std::string> values = {"val1", "val2", "val3", "val4", "val5"};

    for (const auto &v : values) {
        FDS_val key, data;
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = v.size();
        data.mv_data = const_cast<char *>(v.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    // Count duplicates
    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    FDS_val key, data;
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_SET) == MDB_SUCCESS);

    mdb_size_t count = 0;
    REQUIRE(mdb_cursor_count(cursor, &count) == MDB_SUCCESS);
    CHECK(count == 5);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("mdb_cursor_count returns MDB_INCOMPATIBLE for non-dupsort DB") {
    // Documentation states: "This call is only valid on databases that
    // support sorted duplicate data items #MDB_DUPSORT"
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a single record
    FDS_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_FIRST) == MDB_SUCCESS);

    mdb_size_t count = 0;
    const int rc = mdb_cursor_count(cursor, &count);
    CHECK(rc == MDB_INCOMPATIBLE);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("mdb_cursor_count fails without positioning") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", MDB_CREATE | MDB_DUPSORT);

    // Insert a record
    FDS_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    // Open cursor without positioning
    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    mdb_size_t count = 0;
    const int rc = mdb_cursor_count(cursor, &count);
    CHECK(rc == EINVAL);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

// =============================================================================
// MDB_SET tests
// =============================================================================

TEST_CASE("MDB_SET positions cursor on exact key match") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"aaa", "val_a"}, {"bbb", "val_b"}, {"ccc", "val_c"}};

    for (const auto &rec : records) {
        FDS_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Find exact key
    FDS_val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_SET) == MDB_SUCCESS);
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_b");

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("MDB_SET returns NOTFOUND for non-existent key") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a record
    FDS_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Try to find non-existent key
    const char *missing = "nonexistent";
    key.mv_size = strlen(missing);
    key.mv_data = const_cast<char *>(missing);

    CHECK(mdb_cursor_get(cursor, &key, &data, MDB_SET) == MDB_NOTFOUND);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

// =============================================================================
// MDB_SET_KEY tests
// =============================================================================

TEST_CASE("MDB_SET_KEY positions and returns key") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"aaa", "val_a"}, {"bbb", "val_b"}, {"ccc", "val_c"}};

    for (const auto &rec : records) {
        FDS_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Use MDB_SET_KEY - key is input and output
    FDS_val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_SET_KEY) == MDB_SUCCESS);

    // Key should now point to DB's key data
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "bbb");
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_b");

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

// =============================================================================
// MDB_SET_RANGE tests
// =============================================================================

TEST_CASE("MDB_SET_RANGE positions on first key >= search key") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records with gaps
    std::vector<std::pair<std::string, std::string>> records = {
        {"aaa", "val_a"}, {"ccc", "val_c"}, {"eee", "val_e"}};

    for (const auto &rec : records) {
        FDS_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Search for "bbb" - should find "ccc"
    FDS_val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_SET_RANGE) == MDB_SUCCESS);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "ccc");
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_c");

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("MDB_SET_RANGE finds exact match") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"aaa", "val_a"}, {"bbb", "val_b"}, {"ccc", "val_c"}};

    for (const auto &rec : records) {
        FDS_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Search for exact key
    FDS_val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_SET_RANGE) == MDB_SUCCESS);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "bbb");
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_b");

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("MDB_SET_RANGE returns NOTFOUND when no key >= search key") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"aaa", "val_a"}, {"bbb", "val_b"}};

    for (const auto &rec : records) {
        FDS_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Search for key larger than all existing
    FDS_val key, data;
    const char *k = "zzz";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    CHECK(mdb_cursor_get(cursor, &key, &data, MDB_SET_RANGE) == MDB_NOTFOUND);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

// =============================================================================
// MDB_GET_CURRENT tests
// =============================================================================

TEST_CASE("MDB_GET_CURRENT returns current cursor position") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"key1", "value1"}, {"key2", "value2"}, {"key3", "value3"}};

    for (const auto &rec : records) {
        FDS_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Position cursor
    FDS_val key{}, data{};
    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_FIRST) == MDB_SUCCESS);

    // Get current should return same position
    FDS_val key2{}, data2{};
    REQUIRE(mdb_cursor_get(cursor, &key2, &data2, MDB_GET_CURRENT) ==
            MDB_SUCCESS);

    CHECK(std::string(static_cast<char *>(key2.mv_data), key2.mv_size) ==
          "key1");
    CHECK(std::string(static_cast<char *>(data2.mv_data), data2.mv_size) ==
          "value1");

    // Move and verify GET_CURRENT updates
    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_NEXT) == MDB_SUCCESS);
    REQUIRE(mdb_cursor_get(cursor, &key2, &data2, MDB_GET_CURRENT) ==
            MDB_SUCCESS);

    CHECK(std::string(static_cast<char *>(key2.mv_data), key2.mv_size) ==
          "key2");
    CHECK(std::string(static_cast<char *>(data2.mv_data), data2.mv_size) ==
          "value2");

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("MDB_GET_CURRENT fails without positioning") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a record
    FDS_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);

    // Open cursor without positioning
    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    FDS_val key2, data2;
    const int rc = mdb_cursor_get(cursor, &key2, &data2, MDB_GET_CURRENT);
    CHECK(rc == EINVAL);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("MDB_GET_CURRENT after delete positions to next record") {
    // LMDB behavior: after mdb_cursor_del, the cursor moves to the
    // next record (if one exists), so MDB_GET_CURRENT returns that
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"key1", "value1"}, {"key2", "value2"}};

    for (const auto &rec : records) {
        FDS_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    // Position on first record and delete it
    FDS_val key{}, data{};
    REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_FIRST) == MDB_SUCCESS);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "key1");
    REQUIRE(mdb_cursor_del(cursor, 0) == MDB_SUCCESS);

    // GET_CURRENT now returns the next record (key2)
    FDS_val key2{}, data2{};
    const int rc = mdb_cursor_get(cursor, &key2, &data2, MDB_GET_CURRENT);
    CHECK(rc == MDB_SUCCESS);
    CHECK(std::string(static_cast<char *>(key2.mv_data), key2.mv_size) ==
          "key2");

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

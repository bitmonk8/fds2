/**
 * @file test_fds_cursor_ops.cpp
 * @brief Tests for LMDB cursor operations: cursor_del, cursor_count,
 *        cursor_renew, cursor_txn, cursor_dbi, and cursor positioning
 *        (FDS_SET, FDS_SET_KEY, FDS_SET_RANGE, FDS_GET_CURRENT)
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
// fds_cursor_txn and fds_cursor_tid tests
// =============================================================================

TEST_CASE("fds_cursor_txn returns the cursor's transaction") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    FDS_txn *const returned_txn = fds_cursor_txn(cursor);
    CHECK(returned_txn == txn);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("fds_cursor_tid returns the cursor's database handle") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    const FDS_tid returned_dbi = fds_cursor_tid(cursor);
    CHECK(returned_dbi == tenv.dbi);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

// =============================================================================
// fds_cursor_renew tests
// =============================================================================

TEST_CASE("fds_cursor_renew reuses cursor in new read-only transaction") {
    TestEnv tenv;

    // Insert some data first
    {
        FDS_txn *txn = nullptr;
        REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
        tenv.open_dbi(txn, nullptr, 0);

        FDS_val key, data;
        const char *k = "key1";
        const char *v = "value1";
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = strlen(v);
        data.mv_data = const_cast<char *>(v);

        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
        REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);
    }

    // Create a read-only cursor
    FDS_txn *txn1 = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn1) == FDS_SUCCESS);
    tenv.open_dbi(txn1, nullptr, 0);

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn1, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Read data with first transaction
    FDS_val key{}, data{};
    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_FIRST) == FDS_SUCCESS);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "key1");

    // End first transaction
    fds_txn_abort(txn1);

    // Start new read-only transaction and renew cursor
    FDS_txn *txn2 = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn2) == FDS_SUCCESS);

    REQUIRE(fds_cursor_renew(txn2, cursor) == FDS_SUCCESS);

    // Verify cursor works with new transaction
    CHECK(fds_cursor_txn(cursor) == txn2);

    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_FIRST) == FDS_SUCCESS);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "key1");

    fds_cursor_close(cursor);
    fds_txn_abort(txn2);
}

// NOTE: Test removed - "fds_cursor_renew fails on write transaction cursor"
// Write cursors are freed when their transaction ends (documented behavior).
// Calling fds_cursor_renew on a freed cursor is undefined behavior.

// =============================================================================
// fds_cursor_del tests
// =============================================================================

TEST_CASE("fds_cursor_del deletes current record") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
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
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    // Position cursor on key2 and delete
    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    FDS_val key, data;
    const char *k = "key2";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_SET) == FDS_SUCCESS);
    REQUIRE(fds_cursor_del(cursor, 0) == FDS_SUCCESS);

    fds_cursor_close(cursor);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify key2 is gone
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    CHECK(fds_get(txn, tenv.dbi, &key, &data) == FDS_NOTFOUND);

    // key1 and key3 should still exist
    const char *k1 = "key1";
    key.mv_size = strlen(k1);
    key.mv_data = const_cast<char *>(k1);
    CHECK(fds_get(txn, tenv.dbi, &key, &data) == FDS_SUCCESS);

    const char *k3 = "key3";
    key.mv_size = strlen(k3);
    key.mv_data = const_cast<char *>(k3);
    CHECK(fds_get(txn, tenv.dbi, &key, &data) == FDS_SUCCESS);

    fds_txn_abort(txn);
}

TEST_CASE("fds_cursor_del with FDS_NODUPDATA deletes all duplicates") {
    TestEnv tenv(4, FDS_FIXEDMAP | FDS_NOSYNC);

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", FDS_CREATE | FDS_DUPSORT);

    // Insert key with multiple duplicates
    const char *k = "key1";
    std::vector<std::string> values = {"val1", "val2", "val3"};

    for (const auto &v : values) {
        FDS_val key, data;
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = v.size();
        data.mv_data = const_cast<char *>(v.c_str());
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    // Position cursor and delete all duplicates with FDS_NODUPDATA
    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    FDS_val key, data;
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_SET) == FDS_SUCCESS);
    REQUIRE(fds_cursor_del(cursor, FDS_NODUPDATA) == FDS_SUCCESS);

    fds_cursor_close(cursor);
    REQUIRE(fds_txn_commit(txn) == FDS_SUCCESS);

    // Verify all duplicates are gone
    REQUIRE(fds_txn_begin(tenv.env, nullptr, FDS_RDONLY, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", 0);

    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    CHECK(fds_get(txn, tenv.dbi, &key, &data) == FDS_NOTFOUND);

    fds_txn_abort(txn);
}

TEST_CASE("fds_cursor_del without positioning fails") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a record
    FDS_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    // Open cursor but don't position it
    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Delete should fail - cursor not positioned
    const int rc = fds_cursor_del(cursor, 0);
    CHECK(rc == EINVAL);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

// =============================================================================
// fds_cursor_count tests
// =============================================================================

TEST_CASE("fds_cursor_count returns duplicate count for dupsort DB") {
    TestEnv tenv(4, FDS_FIXEDMAP | FDS_NOSYNC);

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", FDS_CREATE | FDS_DUPSORT);

    // Insert key with 5 duplicate values
    const char *k = "key1";
    std::vector<std::string> values = {"val1", "val2", "val3", "val4", "val5"};

    for (const auto &v : values) {
        FDS_val key, data;
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = v.size();
        data.mv_data = const_cast<char *>(v.c_str());
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    // Count duplicates
    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    FDS_val key, data;
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_SET) == FDS_SUCCESS);

    fds::size_t count = 0;
    REQUIRE(fds_cursor_count(cursor, &count) == FDS_SUCCESS);
    CHECK(count == 5);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("fds_cursor_count returns FDS_INCOMPATIBLE for non-dupsort DB") {
    // Documentation states: "This call is only valid on databases that
    // support sorted duplicate data items #FDS_DUPSORT"
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a single record
    FDS_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);
    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_FIRST) == FDS_SUCCESS);

    fds::size_t count = 0;
    const int rc = fds_cursor_count(cursor, &count);
    CHECK(rc == FDS_INCOMPATIBLE);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("fds_cursor_count fails without positioning") {
    TestEnv tenv(4, FDS_FIXEDMAP | FDS_NOSYNC);

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", FDS_CREATE | FDS_DUPSORT);

    // Insert a record
    FDS_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    // Open cursor without positioning
    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    fds::size_t count = 0;
    const int rc = fds_cursor_count(cursor, &count);
    CHECK(rc == EINVAL);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

// =============================================================================
// FDS_SET tests
// =============================================================================

TEST_CASE("FDS_SET positions cursor on exact key match") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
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
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Find exact key
    FDS_val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_SET) == FDS_SUCCESS);
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_b");

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("FDS_SET returns NOTFOUND for non-existent key") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a record
    FDS_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Try to find non-existent key
    const char *missing = "nonexistent";
    key.mv_size = strlen(missing);
    key.mv_data = const_cast<char *>(missing);

    CHECK(fds_cursor_get(cursor, &key, &data, FDS_SET) == FDS_NOTFOUND);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

// =============================================================================
// FDS_SET_KEY tests
// =============================================================================

TEST_CASE("FDS_SET_KEY positions and returns key") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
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
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Use FDS_SET_KEY - key is input and output
    FDS_val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_SET_KEY) == FDS_SUCCESS);

    // Key should now point to DB's key data
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "bbb");
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_b");

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

// =============================================================================
// FDS_SET_RANGE tests
// =============================================================================

TEST_CASE("FDS_SET_RANGE positions on first key >= search key") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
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
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Search for "bbb" - should find "ccc"
    FDS_val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_SET_RANGE) == FDS_SUCCESS);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "ccc");
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_c");

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("FDS_SET_RANGE finds exact match") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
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
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Search for exact key
    FDS_val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_SET_RANGE) == FDS_SUCCESS);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "bbb");
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_b");

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("FDS_SET_RANGE returns NOTFOUND when no key >= search key") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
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
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Search for key larger than all existing
    FDS_val key, data;
    const char *k = "zzz";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    CHECK(fds_cursor_get(cursor, &key, &data, FDS_SET_RANGE) == FDS_NOTFOUND);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

// =============================================================================
// FDS_GET_CURRENT tests
// =============================================================================

TEST_CASE("FDS_GET_CURRENT returns current cursor position") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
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
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Position cursor
    FDS_val key{}, data{};
    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_FIRST) == FDS_SUCCESS);

    // Get current should return same position
    FDS_val key2{}, data2{};
    REQUIRE(fds_cursor_get(cursor, &key2, &data2, FDS_GET_CURRENT) ==
            FDS_SUCCESS);

    CHECK(std::string(static_cast<char *>(key2.mv_data), key2.mv_size) ==
          "key1");
    CHECK(std::string(static_cast<char *>(data2.mv_data), data2.mv_size) ==
          "value1");

    // Move and verify GET_CURRENT updates
    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_NEXT) == FDS_SUCCESS);
    REQUIRE(fds_cursor_get(cursor, &key2, &data2, FDS_GET_CURRENT) ==
            FDS_SUCCESS);

    CHECK(std::string(static_cast<char *>(key2.mv_data), key2.mv_size) ==
          "key2");
    CHECK(std::string(static_cast<char *>(data2.mv_data), data2.mv_size) ==
          "value2");

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("FDS_GET_CURRENT fails without positioning") {
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a record
    FDS_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);

    // Open cursor without positioning
    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    FDS_val key2, data2;
    const int rc = fds_cursor_get(cursor, &key2, &data2, FDS_GET_CURRENT);
    CHECK(rc == EINVAL);

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

TEST_CASE("FDS_GET_CURRENT after delete positions to next record") {
    // LMDB behavior: after fds_cursor_del, the cursor moves to the
    // next record (if one exists), so FDS_GET_CURRENT returns that
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(fds_txn_begin(tenv.env, nullptr, 0, &txn) == FDS_SUCCESS);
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
        REQUIRE(fds_put(txn, tenv.dbi, &key, &data, 0) == FDS_SUCCESS);
    }

    FDS_cursor *cursor = nullptr;
    REQUIRE(fds_cursor_open(txn, tenv.dbi, &cursor) == FDS_SUCCESS);

    // Position on first record and delete it
    FDS_val key{}, data{};
    REQUIRE(fds_cursor_get(cursor, &key, &data, FDS_FIRST) == FDS_SUCCESS);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "key1");
    REQUIRE(fds_cursor_del(cursor, 0) == FDS_SUCCESS);

    // GET_CURRENT now returns the next record (key2)
    FDS_val key2{}, data2{};
    const int rc = fds_cursor_get(cursor, &key2, &data2, FDS_GET_CURRENT);
    CHECK(rc == FDS_SUCCESS);
    CHECK(std::string(static_cast<char *>(key2.mv_data), key2.mv_size) ==
          "key2");

    fds_cursor_close(cursor);
    fds_txn_abort(txn);
}

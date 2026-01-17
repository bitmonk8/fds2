/**
 * @file test_fds_cursor_ops.cpp
 * @brief Tests for LMDB cursor operations: cursor_del, cursor_count,
 *        cursor_renew, cursor_txn, cursor_dbi, and cursor positioning
 *        (CursorOp::Set, CursorOp::SetKey, CursorOp::SetRange, CursorOp::GetCurrent)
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

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    fds::txn *const returned_txn = fds::cursor_txn(cursor);
    CHECK(returned_txn == txn);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("fds_cursor_tid returns the cursor's database handle") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    const fds::tid returned_dbi = fds::cursor_tid(cursor);
    CHECK(returned_dbi == tenv.dbi);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

// =============================================================================
// fds_cursor_renew tests
// =============================================================================

TEST_CASE("fds_cursor_renew reuses cursor in new read-only transaction") {
    TestEnv tenv;

    // Insert some data first
    {
        fds::txn *txn = nullptr;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
        tenv.open_dbi(txn, nullptr, 0);

        fds::val key, data;
        const char *k = "key1";
        const char *v = "value1";
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = strlen(v);
        data.mv_data = const_cast<char *>(v);

        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
        REQUIRE(fds::txn_commit(txn) == 0);
    }

    // Create a read-only cursor
    fds::txn *txn1 = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn1) == 0);
    tenv.open_dbi(txn1, nullptr, 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn1, tenv.dbi, &cursor) == 0);

    // Read data with first transaction
    fds::val key{}, data{};
    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::First) == 0);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "key1");

    // End first transaction
    fds::txn_abort(txn1);

    // Start new read-only transaction and renew cursor
    fds::txn *txn2 = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn2) == 0);

    REQUIRE(fds::cursor_renew(txn2, cursor) == 0);

    // Verify cursor works with new transaction
    CHECK(fds::cursor_txn(cursor) == txn2);

    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::First) == 0);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "key1");

    fds::cursor_close(cursor);
    fds::txn_abort(txn2);
}

// NOTE: Test removed - "fds_cursor_renew fails on write transaction cursor"
// Write cursors are freed when their transaction ends (documented behavior).
// Calling fds_cursor_renew on a freed cursor is undefined behavior.

// =============================================================================
// fds_cursor_del tests
// =============================================================================

TEST_CASE("fds_cursor_del deletes current record") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert multiple records
    std::vector<std::pair<std::string, std::string>> records = {
        {"key1", "value1"}, {"key2", "value2"}, {"key3", "value3"}};

    for (const auto &rec : records) {
        fds::val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    // Position cursor on key2 and delete
    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    fds::val key, data;
    const char *k = "key2";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::Set) == 0);
    REQUIRE(fds::cursor_del(cursor, 0) == 0);

    fds::cursor_close(cursor);
    REQUIRE(fds::txn_commit(txn) == 0);

    // Verify key2 is gone
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    CHECK(fds::get(txn, tenv.dbi, &key, &data) == static_cast<int>(fds::Error::NotFound));

    // key1 and key3 should still exist
    const char *k1 = "key1";
    key.mv_size = strlen(k1);
    key.mv_data = const_cast<char *>(k1);
    CHECK(fds::get(txn, tenv.dbi, &key, &data) == 0);

    const char *k3 = "key3";
    key.mv_size = strlen(k3);
    key.mv_data = const_cast<char *>(k3);
    CHECK(fds::get(txn, tenv.dbi, &key, &data) == 0);

    fds::txn_abort(txn);
}

TEST_CASE("fds_cursor_del with static_cast<unsigned>(fds::WriteFlags::NoDupData) deletes all duplicates") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, "dupsort_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    // Insert key with multiple duplicates
    const char *k = "key1";
    std::vector<std::string> values = {"val1", "val2", "val3"};

    for (const auto &v : values) {
        fds::val key, data;
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = v.size();
        data.mv_data = const_cast<char *>(v.c_str());
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    // Position cursor and delete all duplicates with static_cast<unsigned>(fds::WriteFlags::NoDupData)
    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    fds::val key, data;
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::Set) == 0);
    REQUIRE(fds::cursor_del(cursor, static_cast<unsigned>(fds::WriteFlags::NoDupData)) == 0);

    fds::cursor_close(cursor);
    REQUIRE(fds::txn_commit(txn) == 0);

    // Verify all duplicates are gone
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn) == 0);
    tenv.open_dbi(txn, "dupsort_db", 0);

    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    CHECK(fds::get(txn, tenv.dbi, &key, &data) == static_cast<int>(fds::Error::NotFound));

    fds::txn_abort(txn);
}

TEST_CASE("fds_cursor_del without positioning fails") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a record
    fds::val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);

    // Open cursor but don't position it
    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Delete should fail - cursor not positioned
    const int rc = fds::cursor_del(cursor, 0);
    CHECK(rc == EINVAL);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

// =============================================================================
// fds_cursor_count tests
// =============================================================================

TEST_CASE("fds_cursor_count returns duplicate count for dupsort DB") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, "dupsort_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    // Insert key with 5 duplicate values
    const char *k = "key1";
    std::vector<std::string> values = {"val1", "val2", "val3", "val4", "val5"};

    for (const auto &v : values) {
        fds::val key, data;
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = v.size();
        data.mv_data = const_cast<char *>(v.c_str());
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    // Count duplicates
    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    fds::val key, data;
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::Set) == 0);

    fds::size_t count = 0;
    REQUIRE(fds::cursor_count(cursor, &count) == 0);
    CHECK(count == 5);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("fds_cursor_count returns fds::Error::Incompatible for non-dupsort DB") {
    // Documentation states: "This call is only valid on databases that
    // support sorted duplicate data items #FDS_DUPSORT"
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a single record
    fds::val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);
    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::First) == 0);

    fds::size_t count = 0;
    const int rc = fds::cursor_count(cursor, &count);
    CHECK(rc == static_cast<int>(fds::Error::Incompatible));

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("fds_cursor_count fails without positioning") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, "dupsort_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    // Insert a record
    fds::val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);

    // Open cursor without positioning
    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    fds::size_t count = 0;
    const int rc = fds::cursor_count(cursor, &count);
    CHECK(rc == EINVAL);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

// =============================================================================
// CursorOp::Set tests
// =============================================================================

TEST_CASE("CursorOp::Set positions cursor on exact key match") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"aaa", "val_a"}, {"bbb", "val_b"}, {"ccc", "val_c"}};

    for (const auto &rec : records) {
        fds::val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Find exact key
    fds::val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::Set) == 0);
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_b");

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("CursorOp::Set returns NOTFOUND for non-existent key") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a record
    fds::val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Try to find non-existent key
    const char *missing = "nonexistent";
    key.mv_size = strlen(missing);
    key.mv_data = const_cast<char *>(missing);

    CHECK(fds::cursor_get(cursor, &key, &data, fds::CursorOp::Set) == static_cast<int>(fds::Error::NotFound));

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

// =============================================================================
// CursorOp::SetKey tests
// =============================================================================

TEST_CASE("CursorOp::SetKey positions and returns key") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"aaa", "val_a"}, {"bbb", "val_b"}, {"ccc", "val_c"}};

    for (const auto &rec : records) {
        fds::val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Use CursorOp::SetKey - key is input and output
    fds::val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::SetKey) == 0);

    // Key should now point to DB's key data
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "bbb");
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_b");

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

// =============================================================================
// CursorOp::SetRange tests
// =============================================================================

TEST_CASE("CursorOp::SetRange positions on first key >= search key") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records with gaps
    std::vector<std::pair<std::string, std::string>> records = {
        {"aaa", "val_a"}, {"ccc", "val_c"}, {"eee", "val_e"}};

    for (const auto &rec : records) {
        fds::val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Search for "bbb" - should find "ccc"
    fds::val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::SetRange) == 0);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "ccc");
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_c");

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("CursorOp::SetRange finds exact match") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"aaa", "val_a"}, {"bbb", "val_b"}, {"ccc", "val_c"}};

    for (const auto &rec : records) {
        fds::val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Search for exact key
    fds::val key{}, data{};
    const char *k = "bbb";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::SetRange) == 0);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "bbb");
    CHECK(std::string(static_cast<char *>(data.mv_data), data.mv_size) ==
          "val_b");

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("CursorOp::SetRange returns NOTFOUND when no key >= search key") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"aaa", "val_a"}, {"bbb", "val_b"}};

    for (const auto &rec : records) {
        fds::val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Search for key larger than all existing
    fds::val key, data;
    const char *k = "zzz";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    CHECK(fds::cursor_get(cursor, &key, &data, fds::CursorOp::SetRange) == static_cast<int>(fds::Error::NotFound));

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

// =============================================================================
// CursorOp::GetCurrent tests
// =============================================================================

TEST_CASE("CursorOp::GetCurrent returns current cursor position") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"key1", "value1"}, {"key2", "value2"}, {"key3", "value3"}};

    for (const auto &rec : records) {
        fds::val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Position cursor
    fds::val key{}, data{};
    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::First) == 0);

    // Get current should return same position
    fds::val key2{}, data2{};
    REQUIRE(fds::cursor_get(cursor, &key2, &data2, fds::CursorOp::GetCurrent) ==
            0);

    CHECK(std::string(static_cast<char *>(key2.mv_data), key2.mv_size) ==
          "key1");
    CHECK(std::string(static_cast<char *>(data2.mv_data), data2.mv_size) ==
          "value1");

    // Move and verify GetCurrent updates
    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::Next) == 0);
    REQUIRE(fds::cursor_get(cursor, &key2, &data2, fds::CursorOp::GetCurrent) ==
            0);

    CHECK(std::string(static_cast<char *>(key2.mv_data), key2.mv_size) ==
          "key2");
    CHECK(std::string(static_cast<char *>(data2.mv_data), data2.mv_size) ==
          "value2");

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("CursorOp::GetCurrent fails without positioning") {
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert a record
    fds::val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);

    // Open cursor without positioning
    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    fds::val key2, data2;
    const int rc = fds::cursor_get(cursor, &key2, &data2, fds::CursorOp::GetCurrent);
    CHECK(rc == EINVAL);

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

TEST_CASE("CursorOp::GetCurrent after delete positions to next record") {
    // LMDB behavior: after fds_cursor_del, the cursor moves to the
    // next record (if one exists), so CursorOp::GetCurrent returns that
    TestEnv tenv;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"key1", "value1"}, {"key2", "value2"}};

    for (const auto &rec : records) {
        fds::val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    }

    fds::cursor *cursor = nullptr;
    REQUIRE(fds::cursor_open(txn, tenv.dbi, &cursor) == 0);

    // Position on first record and delete it
    fds::val key{}, data{};
    REQUIRE(fds::cursor_get(cursor, &key, &data, fds::CursorOp::First) == 0);
    CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) == "key1");
    REQUIRE(fds::cursor_del(cursor, 0) == 0);

    // GetCurrent now returns the next record (key2)
    fds::val key2{}, data2{};
    const int rc = fds::cursor_get(cursor, &key2, &data2, fds::CursorOp::GetCurrent);
    CHECK(rc == 0);
    CHECK(std::string(static_cast<char *>(key2.mv_data), key2.mv_size) ==
          "key2");

    fds::cursor_close(cursor);
    fds::txn_abort(txn);
}

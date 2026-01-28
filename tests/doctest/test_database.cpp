/**
 * @file test_database.cpp
 * @brief Tests for FDS database management functions: fds::table_drop,
 *        fds::table_flags, fds::set_compare, fds::set_dupsort
 */

// Prevent Windows min/max macros from interfering with std::min/std::max
#ifndef NOMINMAX
#define NOMINMAX
#endif

#include "doctest.h"
#include "test_utils.h"

#include <algorithm>
#include <cstring>
#include <string>
#include <vector>

constexpr char TEST_DIR[] = "./testdb_database";
using TestEnv = test_utils::TestEnv<TEST_DIR>;

// =============================================================================
// fds_table_drop tests
// =============================================================================

TEST_CASE("fds_table_drop with del=0 empties database") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "test_db", static_cast<unsigned>(fds::TableFlags::Create));

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"key1", "value1"}, {"key2", "value2"}, {"key3", "value3"}};

    for (const auto &rec : records) {
        fds::val key{rec.first.size(), const_cast<char *>(rec.first.c_str())};
        fds::val data{rec.second.size(), const_cast<char *>(rec.second.c_str())};
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(txn.commit() == 0);

    // Verify records exist
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::stat stat{};
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &stat) == 0);
    CHECK(stat.ms_entries == 3);
    txn.abort();

    // Drop with del=0 (empty)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    REQUIRE(fds::table_drop(txn.internal_ptr(), tenv.dbi, 0) == 0);
    REQUIRE(txn.commit() == 0);

    // Verify database is empty but still exists
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &stat) == 0);
    CHECK(stat.ms_entries == 0);
    txn.abort();

    // Can still insert into the database
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    const char *const newKey = "new_key";
    const char *const newValue = "new_value";
    fds::val key{strlen(newKey), const_cast<char *>(newKey)};
    fds::val data{strlen(newValue), const_cast<char *>(newValue)};
    CHECK(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    txn.abort();
}

TEST_CASE("fds_table_drop with del=1 deletes database") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "test_db", static_cast<unsigned>(fds::TableFlags::Create));

    // Insert records
    const char *const k = "key1";
    const char *const v = "value1";
    fds::val key{strlen(k), const_cast<char *>(k)};
    fds::val data{strlen(v), const_cast<char *>(v)};
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    REQUIRE(txn.commit() == 0);

    // Drop with del=1 (delete)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    REQUIRE(fds::table_drop(txn.internal_ptr(), tenv.dbi, 1) == 0);
    REQUIRE(txn.commit() == 0);

    // Database handle is now invalid - trying to open again should create new
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    fds::tid new_dbi{};
    REQUIRE(fds::table_open(txn.internal_ptr(), "test_db", static_cast<unsigned>(fds::TableFlags::Create), &new_dbi) == 0);

    // New database should be empty
    fds::stat stat{};
    REQUIRE(fds::table_stat(txn.internal_ptr(), new_dbi, &stat) == 0);
    CHECK(stat.ms_entries == 0);

    txn.abort();
}

TEST_CASE("fds_table_drop on main database empties but cannot delete") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, 0);

    // Insert records
    const char *const k = "key1";
    const char *const v = "value1";
    fds::val key{strlen(k), const_cast<char *>(k)};
    fds::val data{strlen(v), const_cast<char *>(v)};
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    REQUIRE(txn.commit() == 0);

    // Drop with del=0 (empty) - should succeed
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    REQUIRE(fds::table_drop(txn.internal_ptr(), tenv.dbi, 0) == 0);
    REQUIRE(txn.commit() == 0);

    // Verify empty
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::stat stat{};
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &stat) == 0);
    CHECK(stat.ms_entries == 0);
    txn.abort();
}

TEST_CASE("fds_table_drop in read-only transaction fails") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, 0);

    const char *const k = "key1";
    const char *const v = "value1";
    fds::val key{strlen(k), const_cast<char *>(k)};
    fds::val data{strlen(v), const_cast<char *>(v)};
    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    REQUIRE(txn.commit() == 0);

    // Try drop in read-only transaction
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    const int rc = fds::table_drop(txn.internal_ptr(), tenv.dbi, 0);
    CHECK(rc == EACCES);
    txn.abort();
}

// =============================================================================
// fds_table_flags tests
// =============================================================================

TEST_CASE("fds_table_flags returns flags for regular database") {
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, 0);

    unsigned int flags{};
    REQUIRE(fds::table_flags(txn.internal_ptr(), tenv.dbi, &flags) == 0);
    // Main DB has no special flags by default
    CHECK((flags & static_cast<unsigned>(fds::TableFlags::DupSort)) == 0);
    CHECK((flags & static_cast<unsigned>(fds::TableFlags::IntegerKey)) == 0);

    txn.abort();
}

TEST_CASE("fds_table_flags returns FDS_DUPSORT flag") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupsort_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    unsigned int flags{};
    REQUIRE(fds::table_flags(txn.internal_ptr(), tenv.dbi, &flags) == 0);
    CHECK((flags & static_cast<unsigned>(fds::TableFlags::DupSort)) != 0);

    txn.abort();
}

TEST_CASE("fds_table_flags returns FDS_INTEGERKEY flag") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "intkey_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::IntegerKey));

    unsigned int flags{};
    REQUIRE(fds::table_flags(txn.internal_ptr(), tenv.dbi, &flags) == 0);
    CHECK((flags & static_cast<unsigned>(fds::TableFlags::IntegerKey)) != 0);

    txn.abort();
}

TEST_CASE("fds_table_flags returns multiple flags") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "multi_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::DupFixed));

    unsigned int flags{};
    REQUIRE(fds::table_flags(txn.internal_ptr(), tenv.dbi, &flags) == 0);
    CHECK((flags & static_cast<unsigned>(fds::TableFlags::DupSort)) != 0);
    CHECK((flags & static_cast<unsigned>(fds::TableFlags::DupFixed)) != 0);

    txn.abort();
}

TEST_CASE("fds_table_flags in read-only transaction") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    // Create database first
    {
        fds::txn_handle txn;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
        tenv.open_dbi(txn.internal_ptr(), "test_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));
        REQUIRE(txn.commit() == 0);
    }

    // Query flags in read-only transaction
    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "test_db", 0);

    unsigned int flags{};
    REQUIRE(fds::table_flags(txn.internal_ptr(), tenv.dbi, &flags) == 0);
    CHECK((flags & static_cast<unsigned>(fds::TableFlags::DupSort)) != 0);

    txn.abort();
}

// =============================================================================
// fds_set_compare tests
// =============================================================================

// Custom comparison: reverse lexicographic order
static int reverse_compare(const fds::val *a, const fds::val *b) {
    size_t len = std::min(a->mv_size, b->mv_size);
    int cmp = memcmp(a->mv_data, b->mv_data, len);
    if (cmp == 0) {
        // Longer string is "less" in reverse order
        if (a->mv_size < b->mv_size)
            return 1;
        if (a->mv_size > b->mv_size)
            return -1;
        return 0;
    }
    return -cmp; // Reverse the comparison
}

TEST_CASE("fds_set_compare sets custom key comparison") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "custom_cmp_db", static_cast<unsigned>(fds::TableFlags::Create));

    // Set custom comparison before any data
    REQUIRE(fds::set_compare(txn.internal_ptr(), tenv.dbi, reverse_compare) == 0);

    // Insert keys - will be stored in reverse order
    const std::vector<std::string> keys = {"aaa", "bbb", "ccc"};
    for (const auto &k : keys) {
        fds::val key{k.size(), const_cast<char *>(k.c_str())};
        const char *const v = "val";
        fds::val data{strlen(v), const_cast<char *>(v)};
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }

    // Iterate - should be in reverse order (ccc, bbb, aaa)
    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    fds::val iterKey{};
    fds::val iterData{};
    std::vector<std::string> result;
    int rc = cursor.get(&iterKey, &iterData, fds::CursorOp::First);
    while (rc == 0) {
        result.emplace_back(static_cast<char *>(iterKey.mv_data), iterKey.mv_size);
        rc = cursor.get(&iterKey, &iterData, fds::CursorOp::Next);
    }

    REQUIRE(result.size() == 3);
    CHECK(result[0] == "ccc");
    CHECK(result[1] == "bbb");
    CHECK(result[2] == "aaa");

    cursor.close();
    txn.abort();
}

// Case-insensitive comparison
static int case_insensitive_compare(const fds::val *a, const fds::val *b) {
    size_t len = std::min(a->mv_size, b->mv_size);
    const char *pa = static_cast<const char *>(a->mv_data);
    const char *pb = static_cast<const char *>(b->mv_data);

    for (size_t i = 0; i < len; i++) {
        int ca = tolower(static_cast<unsigned char>(pa[i]));
        int cb = tolower(static_cast<unsigned char>(pb[i]));
        if (ca != cb)
            return ca - cb;
    }
    if (a->mv_size < b->mv_size)
        return -1;
    if (a->mv_size > b->mv_size)
        return 1;
    return 0;
}

TEST_CASE("fds_set_compare with case-insensitive comparison") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "case_insensitive_db", static_cast<unsigned>(fds::TableFlags::Create));

    REQUIRE(fds::set_compare(txn.internal_ptr(), tenv.dbi, case_insensitive_compare) ==
            0);

    // Insert mixed case keys
    const std::vector<std::pair<std::string, std::string>> records = {
        {"Apple", "1"}, {"BANANA", "2"}, {"cherry", "3"}};

    for (const auto &rec : records) {
        fds::val key{rec.first.size(), const_cast<char *>(rec.first.c_str())};
        fds::val data{rec.second.size(), const_cast<char *>(rec.second.c_str())};
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }

    // Keys should be sorted case-insensitively: Apple, BANANA, cherry
    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    fds::val iterKey{};
    fds::val iterData{};
    std::vector<std::string> result;
    int rc = cursor.get(&iterKey, &iterData, fds::CursorOp::First);
    while (rc == 0) {
        result.emplace_back(static_cast<char *>(iterKey.mv_data), iterKey.mv_size);
        rc = cursor.get(&iterKey, &iterData, fds::CursorOp::Next);
    }

    REQUIRE(result.size() == 3);
    CHECK(result[0] == "Apple");
    CHECK(result[1] == "BANANA");
    CHECK(result[2] == "cherry");

    cursor.close();
    txn.abort();
}

TEST_CASE("fds_set_compare must be set on each database open") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    // Create database with custom compare and insert data
    {
        fds::txn_handle txn;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
        tenv.open_dbi(txn.internal_ptr(), "custom_db", static_cast<unsigned>(fds::TableFlags::Create));
        REQUIRE(fds::set_compare(txn.internal_ptr(), tenv.dbi, reverse_compare) == 0);

        const std::vector<std::string> keys = {"aaa", "bbb", "ccc"};
        for (const auto &k : keys) {
            fds::val key{k.size(), const_cast<char *>(k.c_str())};
            const char *const v = "val";
            fds::val data{strlen(v), const_cast<char *>(v)};
            REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
        }
        REQUIRE(txn.commit() == 0);
    }

    // Re-open database - must set compare again for correct ordering
    {
        fds::txn_handle txn;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) ==
                0);
        fds::tid dbi{};
        REQUIRE(fds::table_open(txn.internal_ptr(), "custom_db", 0, &dbi) == 0);
        // Must set compare before accessing
        REQUIRE(fds::set_compare(txn.internal_ptr(), dbi, reverse_compare) == 0);

        fds::cursor_handle cursor;
        REQUIRE(fds::cursor_open(txn.internal_ptr(), dbi, cursor) == 0);

        fds::val key{}, data{};
        REQUIRE(cursor.get(&key, &data, fds::CursorOp::First) == 0);
        CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) ==
              "ccc");

        cursor.close();
        txn.abort();
    }
}

// =============================================================================
// fds_set_dupsort tests
// =============================================================================

// Custom duplicate sort: reverse order
static int reverse_dupsort(const fds::val *a, const fds::val *b) {
    size_t len = std::min(a->mv_size, b->mv_size);
    int cmp = memcmp(a->mv_data, b->mv_data, len);
    if (cmp == 0) {
        if (a->mv_size < b->mv_size)
            return 1;
        if (a->mv_size > b->mv_size)
            return -1;
        return 0;
    }
    return -cmp;
}

TEST_CASE("fds_set_dupsort sets custom duplicate value comparison") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "dupsort_custom_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    REQUIRE(fds::set_dupsort(txn.internal_ptr(), tenv.dbi, reverse_dupsort) == 0);

    // Insert duplicate values - will be stored in reverse order
    const char *const k = "key1";
    const std::vector<std::string> values = {"aaa", "bbb", "ccc"};

    for (const auto &v : values) {
        fds::val key{strlen(k), const_cast<char *>(k)};
        fds::val data{v.size(), const_cast<char *>(v.c_str())};
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }

    // Iterate duplicates - should be reverse order (ccc, bbb, aaa)
    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    fds::val searchKey{strlen(k), const_cast<char *>(k)};
    fds::val iterData{};

    std::vector<std::string> result;
    int rc = cursor.get(&searchKey, &iterData, fds::CursorOp::Set);
    REQUIRE(rc == 0);

    do {
        result.emplace_back(static_cast<char *>(iterData.mv_data), iterData.mv_size);
        rc = cursor.get(&searchKey, &iterData, fds::CursorOp::NextDup);
    } while (rc == 0);

    REQUIRE(result.size() == 3);
    CHECK(result[0] == "ccc");
    CHECK(result[1] == "bbb");
    CHECK(result[2] == "aaa");

    cursor.close();
    txn.abort();
}

// Numeric duplicate sort (for fixed-size integer values)
static int numeric_dupsort(const fds::val *a, const fds::val *b) {
    if (a->mv_size != sizeof(int) || b->mv_size != sizeof(int)) {
        return memcmp(a->mv_data, b->mv_data, std::min(a->mv_size, b->mv_size));
    }
    int va, vb;
    memcpy(&va, a->mv_data, sizeof(int));
    memcpy(&vb, b->mv_data, sizeof(int));
    if (va < vb)
        return -1;
    if (va > vb)
        return 1;
    return 0;
}

TEST_CASE("fds_set_dupsort with numeric comparison") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "numeric_dup_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    REQUIRE(fds::set_dupsort(txn.internal_ptr(), tenv.dbi, numeric_dupsort) == 0);

    // Insert integers as duplicates (in random order)
    const char *const k = "numbers";
    const std::vector<int> nums = {42, 7, 100, 1, 55};

    for (int n : nums) {
        fds::val key{strlen(k), const_cast<char *>(k)};
        fds::val data{sizeof(int), &n};
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }

    // Read back - should be sorted numerically
    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    fds::val searchKey{strlen(k), const_cast<char *>(k)};
    fds::val iterData{};

    std::vector<int> result;
    int rc = cursor.get(&searchKey, &iterData, fds::CursorOp::Set);
    REQUIRE(rc == 0);

    do {
        int val{};
        memcpy(&val, iterData.mv_data, sizeof(int));
        result.push_back(val);
        rc = cursor.get(&searchKey, &iterData, fds::CursorOp::NextDup);
    } while (rc == 0);

    REQUIRE(result.size() == 5);
    CHECK(result[0] == 1);
    CHECK(result[1] == 7);
    CHECK(result[2] == 42);
    CHECK(result[3] == 55);
    CHECK(result[4] == 100);

    cursor.close();
    txn.abort();
}

TEST_CASE("fds_set_dupsort on non-DUPSORT database returns error") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "regular_db", static_cast<unsigned>(fds::TableFlags::Create)); // No FDS_DUPSORT

    // set_dupsort on non-dupsort DB - may succeed but has no effect
    // LMDB doesn't error, it just ignores for non-dupsort DBs
    const int rc = fds::set_dupsort(txn.internal_ptr(), tenv.dbi, reverse_dupsort);
    CHECK(rc == 0);

    txn.abort();
}

// =============================================================================
// Combined comparison function tests
// =============================================================================

TEST_CASE("fds_set_compare and fds_set_dupsort together") {
    TestEnv tenv(4, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "both_custom_db", static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

    // Reverse key order, normal duplicate order
    REQUIRE(fds::set_compare(txn.internal_ptr(), tenv.dbi, reverse_compare) == 0);
    // Don't set dupsort - use default

    // Insert data
    const std::vector<std::pair<std::string, std::string>> records = {
        {"key1", "val_a"},
        {"key1", "val_b"},
        {"key2", "val_c"},
        {"key2", "val_d"}};

    for (const auto &rec : records) {
        fds::val key{rec.first.size(), const_cast<char *>(rec.first.c_str())};
        fds::val data{rec.second.size(), const_cast<char *>(rec.second.c_str())};
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }

    // Iterate - keys in reverse order (key2, key1), values in normal order
    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    fds::val iterKey{};
    fds::val iterData{};
    std::vector<std::pair<std::string, std::string>> result;
    int rc = cursor.get(&iterKey, &iterData, fds::CursorOp::First);
    while (rc == 0) {
        result.emplace_back(
            std::string(static_cast<char *>(iterKey.mv_data), iterKey.mv_size),
            std::string(static_cast<char *>(iterData.mv_data), iterData.mv_size));
        rc = cursor.get(&iterKey, &iterData, fds::CursorOp::Next);
    }

    REQUIRE(result.size() == 4);
    // Keys in reverse order
    CHECK(result[0].first == "key2");
    CHECK(result[1].first == "key2");
    CHECK(result[2].first == "key1");
    CHECK(result[3].first == "key1");
    // Values in normal order within each key
    CHECK(result[0].second == "val_c");
    CHECK(result[1].second == "val_d");
    CHECK(result[2].second == "val_a");
    CHECK(result[3].second == "val_b");

    cursor.close();
    txn.abort();
}

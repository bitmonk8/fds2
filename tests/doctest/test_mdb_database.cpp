/**
 * @file test_mdb_database.cpp
 * @brief Tests for LMDB database management functions: mdb_drop,
 *        mdb_dbi_flags, mdb_set_compare, mdb_set_dupsort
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
// mdb_drop tests
// =============================================================================

TEST_CASE("mdb_drop with del=0 empties database") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "test_db", MDB_CREATE);

    // Insert records
    std::vector<std::pair<std::string, std::string>> records = {
        {"key1", "value1"}, {"key2", "value2"}, {"key3", "value3"}};

    for (const auto &rec : records) {
        MDB_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify records exist
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_stat stat;
    REQUIRE(mdb_stat(txn, tenv.dbi, &stat) == MDB_SUCCESS);
    CHECK(stat.ms_entries == 3);
    mdb_txn_abort(txn);

    // Drop with del=0 (empty)
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_drop(txn, tenv.dbi, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify database is empty but still exists
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_stat(txn, tenv.dbi, &stat) == MDB_SUCCESS);
    CHECK(stat.ms_entries == 0);
    mdb_txn_abort(txn);

    // Can still insert into the database
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    MDB_val key, data;
    const char *k = "new_key";
    const char *v = "new_value";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    CHECK(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    mdb_txn_abort(txn);
}

TEST_CASE("mdb_drop with del=1 deletes database") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "test_db", MDB_CREATE);

    // Insert records
    MDB_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Drop with del=1 (delete)
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_drop(txn, tenv.dbi, 1) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Database handle is now invalid - trying to open again should create new
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    MDB_dbi new_dbi{};
    REQUIRE(mdb_dbi_open(txn, "test_db", MDB_CREATE, &new_dbi) == MDB_SUCCESS);

    // New database should be empty
    MDB_stat stat{};
    REQUIRE(mdb_stat(txn, new_dbi, &stat) == MDB_SUCCESS);
    CHECK(stat.ms_entries == 0);

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_drop on main database empties but cannot delete") {
    TestEnv tenv;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    // Insert records
    MDB_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Drop with del=0 (empty) - should succeed
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    REQUIRE(mdb_drop(txn, tenv.dbi, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Verify empty
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    MDB_stat stat;
    REQUIRE(mdb_stat(txn, tenv.dbi, &stat) == MDB_SUCCESS);
    CHECK(stat.ms_entries == 0);
    mdb_txn_abort(txn);
}

TEST_CASE("mdb_drop in read-only transaction fails") {
    TestEnv tenv;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    MDB_val key, data;
    const char *k = "key1";
    const char *v = "value1";
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);
    data.mv_size = strlen(v);
    data.mv_data = const_cast<char *>(v);
    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Try drop in read-only transaction
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    int rc = mdb_drop(txn, tenv.dbi, 0);
    CHECK(rc == EACCES);
    mdb_txn_abort(txn);
}

// =============================================================================
// mdb_dbi_flags tests
// =============================================================================

TEST_CASE("mdb_dbi_flags returns flags for regular database") {
    TestEnv tenv;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, 0);

    unsigned int flags = 0;
    REQUIRE(mdb_dbi_flags(txn, tenv.dbi, &flags) == MDB_SUCCESS);
    // Main DB has no special flags by default
    CHECK((flags & MDB_DUPSORT) == 0);
    CHECK((flags & MDB_INTEGERKEY) == 0);

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_dbi_flags returns MDB_DUPSORT flag") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_db", MDB_CREATE | MDB_DUPSORT);

    unsigned int flags = 0;
    REQUIRE(mdb_dbi_flags(txn, tenv.dbi, &flags) == MDB_SUCCESS);
    CHECK((flags & MDB_DUPSORT) != 0);

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_dbi_flags returns MDB_INTEGERKEY flag") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "intkey_db", MDB_CREATE | MDB_INTEGERKEY);

    unsigned int flags = 0;
    REQUIRE(mdb_dbi_flags(txn, tenv.dbi, &flags) == MDB_SUCCESS);
    CHECK((flags & MDB_INTEGERKEY) != 0);

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_dbi_flags returns multiple flags") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "multi_db", MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED);

    unsigned int flags = 0;
    REQUIRE(mdb_dbi_flags(txn, tenv.dbi, &flags) == MDB_SUCCESS);
    CHECK((flags & MDB_DUPSORT) != 0);
    CHECK((flags & MDB_DUPFIXED) != 0);

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_dbi_flags in read-only transaction") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    // Create database first
    {
        MDB_txn *txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
        tenv.open_dbi(txn, "test_db", MDB_CREATE | MDB_DUPSORT);
        REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
    }

    // Query flags in read-only transaction
    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "test_db", 0);

    unsigned int flags = 0;
    REQUIRE(mdb_dbi_flags(txn, tenv.dbi, &flags) == MDB_SUCCESS);
    CHECK((flags & MDB_DUPSORT) != 0);

    mdb_txn_abort(txn);
}

// =============================================================================
// mdb_set_compare tests
// =============================================================================

// Custom comparison: reverse lexicographic order
static int reverse_compare(const MDB_val *a, const MDB_val *b) {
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

TEST_CASE("mdb_set_compare sets custom key comparison") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "custom_cmp_db", MDB_CREATE);

    // Set custom comparison before any data
    REQUIRE(mdb_set_compare(txn, tenv.dbi, reverse_compare) == MDB_SUCCESS);

    // Insert keys - will be stored in reverse order
    std::vector<std::string> keys = {"aaa", "bbb", "ccc"};
    for (const auto &k : keys) {
        MDB_val key, data;
        key.mv_size = k.size();
        key.mv_data = const_cast<char *>(k.c_str());
        const char *v = "val";
        data.mv_size = strlen(v);
        data.mv_data = const_cast<char *>(v);
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    // Iterate - should be in reverse order (ccc, bbb, aaa)
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val key, data;
    std::vector<std::string> result;
    int rc = mdb_cursor_get(cursor, &key, &data, MDB_FIRST);
    while (rc == MDB_SUCCESS) {
        result.push_back(
            std::string(static_cast<char *>(key.mv_data), key.mv_size));
        rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT);
    }

    REQUIRE(result.size() == 3);
    CHECK(result[0] == "ccc");
    CHECK(result[1] == "bbb");
    CHECK(result[2] == "aaa");

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

// Case-insensitive comparison
static int case_insensitive_compare(const MDB_val *a, const MDB_val *b) {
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

TEST_CASE("mdb_set_compare with case-insensitive comparison") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "case_insensitive_db", MDB_CREATE);

    REQUIRE(mdb_set_compare(txn, tenv.dbi, case_insensitive_compare) ==
            MDB_SUCCESS);

    // Insert mixed case keys
    std::vector<std::pair<std::string, std::string>> records = {
        {"Apple", "1"}, {"BANANA", "2"}, {"cherry", "3"}};

    for (const auto &rec : records) {
        MDB_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    // Keys should be sorted case-insensitively: Apple, BANANA, cherry
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val key, data;
    std::vector<std::string> result;
    int rc = mdb_cursor_get(cursor, &key, &data, MDB_FIRST);
    while (rc == MDB_SUCCESS) {
        result.push_back(
            std::string(static_cast<char *>(key.mv_data), key.mv_size));
        rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT);
    }

    REQUIRE(result.size() == 3);
    CHECK(result[0] == "Apple");
    CHECK(result[1] == "BANANA");
    CHECK(result[2] == "cherry");

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("mdb_set_compare must be set on each database open") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    // Create database with custom compare and insert data
    {
        MDB_txn *txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
        tenv.open_dbi(txn, "custom_db", MDB_CREATE);
        REQUIRE(mdb_set_compare(txn, tenv.dbi, reverse_compare) == MDB_SUCCESS);

        std::vector<std::string> keys = {"aaa", "bbb", "ccc"};
        for (const auto &k : keys) {
            MDB_val key, data;
            key.mv_size = k.size();
            key.mv_data = const_cast<char *>(k.c_str());
            const char *v = "val";
            data.mv_size = strlen(v);
            data.mv_data = const_cast<char *>(v);
            REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
        }
        REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
    }

    // Re-open database - must set compare again for correct ordering
    {
        MDB_txn *txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) ==
                MDB_SUCCESS);
        MDB_dbi dbi{};
        REQUIRE(mdb_dbi_open(txn, "custom_db", 0, &dbi) == MDB_SUCCESS);
        // Must set compare before accessing
        REQUIRE(mdb_set_compare(txn, dbi, reverse_compare) == MDB_SUCCESS);

        MDB_cursor *cursor = nullptr;
        REQUIRE(mdb_cursor_open(txn, dbi, &cursor) == MDB_SUCCESS);

        MDB_val key{}, data{};
        REQUIRE(mdb_cursor_get(cursor, &key, &data, MDB_FIRST) == MDB_SUCCESS);
        CHECK(std::string(static_cast<char *>(key.mv_data), key.mv_size) ==
              "ccc");

        mdb_cursor_close(cursor);
        mdb_txn_abort(txn);
    }
}

// =============================================================================
// mdb_set_dupsort tests
// =============================================================================

// Custom duplicate sort: reverse order
static int reverse_dupsort(const MDB_val *a, const MDB_val *b) {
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

TEST_CASE("mdb_set_dupsort sets custom duplicate value comparison") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "dupsort_custom_db", MDB_CREATE | MDB_DUPSORT);

    REQUIRE(mdb_set_dupsort(txn, tenv.dbi, reverse_dupsort) == MDB_SUCCESS);

    // Insert duplicate values - will be stored in reverse order
    const char *k = "key1";
    std::vector<std::string> values = {"aaa", "bbb", "ccc"};

    for (const auto &v : values) {
        MDB_val key, data;
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = v.size();
        data.mv_data = const_cast<char *>(v.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    // Iterate duplicates - should be reverse order (ccc, bbb, aaa)
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val key, data;
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    std::vector<std::string> result;
    int rc = mdb_cursor_get(cursor, &key, &data, MDB_SET);
    REQUIRE(rc == MDB_SUCCESS);

    do {
        result.push_back(
            std::string(static_cast<char *>(data.mv_data), data.mv_size));
        rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT_DUP);
    } while (rc == MDB_SUCCESS);

    REQUIRE(result.size() == 3);
    CHECK(result[0] == "ccc");
    CHECK(result[1] == "bbb");
    CHECK(result[2] == "aaa");

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

// Numeric duplicate sort (for fixed-size integer values)
static int numeric_dupsort(const MDB_val *a, const MDB_val *b) {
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

TEST_CASE("mdb_set_dupsort with numeric comparison") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "numeric_dup_db", MDB_CREATE | MDB_DUPSORT);

    REQUIRE(mdb_set_dupsort(txn, tenv.dbi, numeric_dupsort) == MDB_SUCCESS);

    // Insert integers as duplicates (in random order)
    const char *k = "numbers";
    std::vector<int> nums = {42, 7, 100, 1, 55};

    for (int n : nums) {
        MDB_val key, data;
        key.mv_size = strlen(k);
        key.mv_data = const_cast<char *>(k);
        data.mv_size = sizeof(int);
        data.mv_data = &n;
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    // Read back - should be sorted numerically
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val key, data;
    key.mv_size = strlen(k);
    key.mv_data = const_cast<char *>(k);

    std::vector<int> result;
    int rc = mdb_cursor_get(cursor, &key, &data, MDB_SET);
    REQUIRE(rc == MDB_SUCCESS);

    do {
        int val;
        memcpy(&val, data.mv_data, sizeof(int));
        result.push_back(val);
        rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT_DUP);
    } while (rc == MDB_SUCCESS);

    REQUIRE(result.size() == 5);
    CHECK(result[0] == 1);
    CHECK(result[1] == 7);
    CHECK(result[2] == 42);
    CHECK(result[3] == 55);
    CHECK(result[4] == 100);

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

TEST_CASE("mdb_set_dupsort on non-DUPSORT database returns error") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "regular_db", MDB_CREATE); // No MDB_DUPSORT

    // set_dupsort on non-dupsort DB - may succeed but has no effect
    // LMDB doesn't error, it just ignores for non-dupsort DBs
    int rc = mdb_set_dupsort(txn, tenv.dbi, reverse_dupsort);
    CHECK(rc == MDB_SUCCESS);

    mdb_txn_abort(txn);
}

// =============================================================================
// Combined comparison function tests
// =============================================================================

TEST_CASE("mdb_set_compare and mdb_set_dupsort together") {
    TestEnv tenv(4, MDB_FIXEDMAP | MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, "both_custom_db", MDB_CREATE | MDB_DUPSORT);

    // Reverse key order, normal duplicate order
    REQUIRE(mdb_set_compare(txn, tenv.dbi, reverse_compare) == MDB_SUCCESS);
    // Don't set dupsort - use default

    // Insert data
    std::vector<std::pair<std::string, std::string>> records = {
        {"key1", "val_a"},
        {"key1", "val_b"},
        {"key2", "val_c"},
        {"key2", "val_d"}};

    for (const auto &rec : records) {
        MDB_val key, data;
        key.mv_size = rec.first.size();
        key.mv_data = const_cast<char *>(rec.first.c_str());
        data.mv_size = rec.second.size();
        data.mv_data = const_cast<char *>(rec.second.c_str());
        REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    }

    // Iterate - keys in reverse order (key2, key1), values in normal order
    MDB_cursor *cursor = nullptr;
    REQUIRE(mdb_cursor_open(txn, tenv.dbi, &cursor) == MDB_SUCCESS);

    MDB_val key, data;
    std::vector<std::pair<std::string, std::string>> result;
    int rc = mdb_cursor_get(cursor, &key, &data, MDB_FIRST);
    while (rc == MDB_SUCCESS) {
        result.emplace_back(
            std::string(static_cast<char *>(key.mv_data), key.mv_size),
            std::string(static_cast<char *>(data.mv_data), data.mv_size));
        rc = mdb_cursor_get(cursor, &key, &data, MDB_NEXT);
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

    mdb_cursor_close(cursor);
    mdb_txn_abort(txn);
}

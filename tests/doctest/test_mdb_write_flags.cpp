/**
 * @file test_mdb_write_flags.cpp
 * @brief Tests for LMDB write flags: MDB_RESERVE, MDB_APPEND, MDB_APPENDDUP, MDB_MULTIPLE
 */

#include "test_utils.h"

#include <algorithm>
#include <vector>

namespace {

constexpr char TEST_DIR[] = "./testdb_write_flags";
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_SUITE("LMDB Write Flags") {

    TEST_CASE("MDB_RESERVE - reserve space without copying data") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE);

        const char* key_str = "reserve_key";
        const size_t data_size = 100;

        MDB_val key = {strlen(key_str), const_cast<char*>(key_str)};
        MDB_val val = {data_size, nullptr}; // Data pointer is nullptr, size specifies reservation

        // MDB_RESERVE returns a pointer to the reserved space
        rc = mdb_put(txn, te.dbi, &key, &val, MDB_RESERVE);
        REQUIRE(rc == MDB_SUCCESS);
        REQUIRE(val.mv_data != nullptr);
        CHECK(val.mv_size == data_size);

        // Write directly to the reserved space
        char* const reserved_ptr = static_cast<char*>(val.mv_data);
        memset(reserved_ptr, 'R', data_size);

        rc = mdb_txn_commit(txn);
        REQUIRE(rc == MDB_SUCCESS);

        // Verify the data was stored correctly
        rc = mdb_txn_begin(te.env, nullptr, MDB_RDONLY, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        MDB_val read_val{};
        rc = mdb_get(txn, te.dbi, &key, &read_val);
        CHECK(rc == MDB_SUCCESS);
        CHECK(read_val.mv_size == data_size);

        // Verify all bytes are 'R'
        const char* const read_ptr = static_cast<const char*>(read_val.mv_data);
        bool all_r = true;
        for (size_t i = 0; i < data_size; i++) {
            if (read_ptr[i] != 'R') {
                all_r = false;
                break;
            }
        }
        CHECK(all_r);

        mdb_txn_abort(txn);
    }

    TEST_CASE("MDB_RESERVE with cursor") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE);

        MDB_cursor* cursor = nullptr;
        rc = mdb_cursor_open(txn, te.dbi, &cursor);
        REQUIRE(rc == MDB_SUCCESS);

        const char* key_str = "cursor_reserve";
        const size_t data_size = 50;

        MDB_val key = {strlen(key_str), const_cast<char*>(key_str)};
        MDB_val val = {data_size, nullptr};

        rc = mdb_cursor_put(cursor, &key, &val, MDB_RESERVE);
        REQUIRE(rc == MDB_SUCCESS);
        REQUIRE(val.mv_data != nullptr);

        // Fill reserved space
        memset(val.mv_data, 'C', data_size);

        mdb_cursor_close(cursor);
        rc = mdb_txn_commit(txn);
        CHECK(rc == MDB_SUCCESS);
    }

    TEST_CASE("MDB_APPEND - append in sorted order") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE);

        // Insert keys in sorted order using MDB_APPEND
        const char* keys[] = {"aaa", "bbb", "ccc", "ddd", "eee"};
        const char* value = "test_value";

        for (const char* k : keys) {
            MDB_val key = {strlen(k), const_cast<char*>(k)};
            MDB_val val = {strlen(value), const_cast<char*>(value)};

            rc = mdb_put(txn, te.dbi, &key, &val, MDB_APPEND);
            CHECK(rc == MDB_SUCCESS);
        }

        rc = mdb_txn_commit(txn);
        REQUIRE(rc == MDB_SUCCESS);

        // Verify all keys were inserted
        rc = mdb_txn_begin(te.env, nullptr, MDB_RDONLY, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        MDB_stat stat{};
        const int statRc = fds_table_stat(txn, te.dbi, &stat);
        REQUIRE(statRc == MDB_SUCCESS);
        CHECK(stat.ms_entries == 5);

        mdb_txn_abort(txn);
    }

    TEST_CASE("MDB_APPEND - fails with out-of-order keys") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE);

        // First insert a key
        const char* key1 = "bbb";
        const char* value = "test";
        MDB_val k1 = {strlen(key1), const_cast<char*>(key1)};
        MDB_val v1 = {strlen(value), const_cast<char*>(value)};

        rc = mdb_put(txn, te.dbi, &k1, &v1, MDB_APPEND);
        REQUIRE(rc == MDB_SUCCESS);

        // Now try to append a key that sorts before the previous one
        const char* key2 = "aaa"; // "aaa" < "bbb"
        MDB_val k2 = {strlen(key2), const_cast<char*>(key2)};
        MDB_val v2 = {strlen(value), const_cast<char*>(value)};

        rc = mdb_put(txn, te.dbi, &k2, &v2, MDB_APPEND);
        CHECK(rc == MDB_KEYEXIST); // Returns KEYEXIST when append order violated

        mdb_txn_abort(txn);
    }

    TEST_CASE("MDB_APPENDDUP - append duplicate in sorted order") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE | MDB_DUPSORT);

        const char* key = "dup_key";
        const char* values[] = {"aaa", "bbb", "ccc", "ddd"};

        // Insert duplicate values in sorted order
        for (const char* v : values) {
            MDB_val k = {strlen(key), const_cast<char*>(key)};
            MDB_val val = {strlen(v), const_cast<char*>(v)};

            rc = mdb_put(txn, te.dbi, &k, &val, MDB_APPENDDUP);
            CHECK(rc == MDB_SUCCESS);
        }

        rc = mdb_txn_commit(txn);
        REQUIRE(rc == MDB_SUCCESS);

        // Verify duplicates
        rc = mdb_txn_begin(te.env, nullptr, MDB_RDONLY, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        MDB_cursor* cursor = nullptr;
        rc = mdb_cursor_open(txn, te.dbi, &cursor);
        REQUIRE(rc == MDB_SUCCESS);

        MDB_val k = {strlen(key), const_cast<char*>(key)};
        MDB_val v{};
        rc = mdb_cursor_get(cursor, &k, &v, MDB_SET);
        REQUIRE(rc == MDB_SUCCESS);

        size_t count = 0;
        const int countRc = mdb_cursor_count(cursor, &count);
        CHECK(countRc == MDB_SUCCESS);
        CHECK(count == 4);

        mdb_cursor_close(cursor);
        mdb_txn_abort(txn);
    }

    TEST_CASE("MDB_APPENDDUP - fails with out-of-order duplicates") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE | MDB_DUPSORT);

        const char* key = "dup_key";

        // First insert a value
        const char* val1 = "bbb";
        MDB_val k = {strlen(key), const_cast<char*>(key)};
        MDB_val v1 = {strlen(val1), const_cast<char*>(val1)};

        rc = mdb_put(txn, te.dbi, &k, &v1, MDB_APPENDDUP);
        REQUIRE(rc == MDB_SUCCESS);

        // Try to append a value that sorts before
        const char* val2 = "aaa"; // "aaa" < "bbb"
        MDB_val v2 = {strlen(val2), const_cast<char*>(val2)};

        rc = mdb_put(txn, te.dbi, &k, &v2, MDB_APPENDDUP);
        CHECK(rc == MDB_KEYEXIST); // Returns KEYEXIST when append order violated

        mdb_txn_abort(txn);
    }

    TEST_CASE("MDB_APPEND - works correctly in DUPSORT database") {
        // Test that MDB_APPEND works in a DUPSORT database
        // Note: MDB_APPEND checks key ordering, not value ordering in DUPSORT
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE | MDB_DUPSORT);

        // Insert different keys in order - each with a value
        const char* entries[][2] = {
            {"key1", "val_a"},
            {"key2", "val_b"},
            {"key3", "val_c"},
        };

        for (const auto& e : entries) {
            MDB_val k = {strlen(e[0]), const_cast<char*>(e[0])};
            MDB_val v = {strlen(e[1]), const_cast<char*>(e[1])};

            rc = mdb_put(txn, te.dbi, &k, &v, MDB_APPEND);
            CHECK(rc == MDB_SUCCESS);
        }

        rc = mdb_txn_commit(txn);
        CHECK(rc == MDB_SUCCESS);

        // Verify data
        rc = mdb_txn_begin(te.env, nullptr, MDB_RDONLY, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        MDB_stat stat{};
        const int statRc = fds_table_stat(txn, te.dbi, &stat);
        REQUIRE(statRc == MDB_SUCCESS);
        CHECK(stat.ms_entries == 3);

        mdb_txn_abort(txn);
    }

    TEST_CASE("MDB_MULTIPLE - store multiple fixed-size data items") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        // MDB_MULTIPLE requires MDB_DUPFIXED
        te.open_dbi(txn, nullptr, MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED);

        const char* key_str = "multi_key";
        MDB_val key = {strlen(key_str), const_cast<char*>(key_str)};

        // Create array of fixed-size data items (8 bytes each)
        constexpr size_t ITEM_SIZE = 8;
        constexpr size_t NUM_ITEMS = 5;

        // Data must be contiguous array of fixed-size items
        char data_array[ITEM_SIZE * NUM_ITEMS];
        for (size_t i = 0; i < NUM_ITEMS; i++) {
            memset(&data_array[i * ITEM_SIZE], static_cast<char>('A' + i), ITEM_SIZE);
        }

        // For MDB_MULTIPLE:
        // val[0].mv_size = size of each data item
        // val[0].mv_data = pointer to array of data items
        // val[1].mv_size = number of items
        MDB_val val[2];
        val[0].mv_size = ITEM_SIZE;
        val[0].mv_data = data_array;
        val[1].mv_size = NUM_ITEMS;

        MDB_cursor* cursor = nullptr;
        rc = mdb_cursor_open(txn, te.dbi, &cursor);
        REQUIRE(rc == MDB_SUCCESS);

        rc = mdb_cursor_put(cursor, &key, val, MDB_MULTIPLE);
        CHECK(rc == MDB_SUCCESS);

        mdb_cursor_close(cursor);
        rc = mdb_txn_commit(txn);
        REQUIRE(rc == MDB_SUCCESS);

        // Verify all items were stored
        rc = mdb_txn_begin(te.env, nullptr, MDB_RDONLY, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        rc = mdb_cursor_open(txn, te.dbi, &cursor);
        REQUIRE(rc == MDB_SUCCESS);

        MDB_val out_key = {strlen(key_str), const_cast<char*>(key_str)};
        MDB_val out_val{};
        rc = mdb_cursor_get(cursor, &out_key, &out_val, MDB_SET);
        REQUIRE(rc == MDB_SUCCESS);

        size_t count = 0;
        const int countRc = mdb_cursor_count(cursor, &count);
        CHECK(countRc == MDB_SUCCESS);
        CHECK(count == NUM_ITEMS);

        // Verify each item
        rc = mdb_cursor_get(cursor, &out_key, &out_val, MDB_FIRST_DUP);
        REQUIRE(rc == MDB_SUCCESS);

        for (size_t i = 0; i < NUM_ITEMS; i++) {
            CHECK(out_val.mv_size == ITEM_SIZE);

            // Check content matches
            const char expected = static_cast<char>('A' + i);
            const char* const data_ptr = static_cast<const char*>(out_val.mv_data);
            bool match = true;
            for (size_t j = 0; j < ITEM_SIZE; j++) {
                if (data_ptr[j] != expected) {
                    match = false;
                    break;
                }
            }
            CHECK(match);

            if (i < NUM_ITEMS - 1) {
                rc = mdb_cursor_get(cursor, &out_key, &out_val, MDB_NEXT_DUP);
                REQUIRE(rc == MDB_SUCCESS);
            }
        }

        mdb_cursor_close(cursor);
        mdb_txn_abort(txn);
    }

    TEST_CASE("MDB_MULTIPLE - requires DUPFIXED database") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        // Open without DUPFIXED - just DUPSORT
        te.open_dbi(txn, nullptr, MDB_CREATE | MDB_DUPSORT);

        const char* key_str = "multi_key";
        MDB_val key = {strlen(key_str), const_cast<char*>(key_str)};

        char data_array[16];
        memset(data_array, 'X', sizeof(data_array));

        MDB_val val[2];
        val[0].mv_size = 8;
        val[0].mv_data = data_array;
        val[1].mv_size = 2;

        MDB_cursor* cursor = nullptr;
        rc = mdb_cursor_open(txn, te.dbi, &cursor);
        REQUIRE(rc == MDB_SUCCESS);

        // MDB_MULTIPLE on non-DUPFIXED database should fail
        rc = mdb_cursor_put(cursor, &key, val, MDB_MULTIPLE);
        CHECK(rc == MDB_INCOMPATIBLE);

        mdb_cursor_close(cursor);
        mdb_txn_abort(txn);
    }

    TEST_CASE("MDB_MULTIPLE - batch insert multiple entries") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE | MDB_DUPSORT | MDB_DUPFIXED);

        // Batch insert for multiple keys
        // Use 8-byte items to have room for formatted strings
        constexpr size_t ITEM_SIZE = 8;

        for (int key_idx = 0; key_idx < 3; key_idx++) {
            char key_buf[16];
            snprintf(key_buf, sizeof(key_buf), "key%d", key_idx);
            MDB_val key = {strlen(key_buf), key_buf};

            // Create 10 items per key
            char items[ITEM_SIZE * 10];
            for (int i = 0; i < 10; i++) {
                // Each item fits in 8 bytes: "K0_I00" style
                snprintf(&items[i * ITEM_SIZE], ITEM_SIZE, "K%d_I%02d", key_idx, i);
            }

            MDB_val val[2];
            val[0].mv_size = ITEM_SIZE;
            val[0].mv_data = items;
            val[1].mv_size = 10;

            MDB_cursor* cursor = nullptr;
            rc = mdb_cursor_open(txn, te.dbi, &cursor);
            REQUIRE(rc == MDB_SUCCESS);

            rc = mdb_cursor_put(cursor, &key, val, MDB_MULTIPLE);
            CHECK(rc == MDB_SUCCESS);

            mdb_cursor_close(cursor);
        }

        rc = mdb_txn_commit(txn);
        REQUIRE(rc == MDB_SUCCESS);

        // Verify total entries
        rc = mdb_txn_begin(te.env, nullptr, MDB_RDONLY, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        MDB_stat stat{};
        const int statRc = fds_table_stat(txn, te.dbi, &stat);
        REQUIRE(statRc == MDB_SUCCESS);
        CHECK(stat.ms_entries == 30); // 3 keys * 10 items each

        mdb_txn_abort(txn);
    }

    TEST_CASE("MDB_RESERVE with existing key updates in place") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE);

        const char* key_str = "update_key";
        MDB_val key = {strlen(key_str), const_cast<char*>(key_str)};

        // First write
        MDB_val val1 = {10, nullptr};
        rc = mdb_put(txn, te.dbi, &key, &val1, MDB_RESERVE);
        REQUIRE(rc == MDB_SUCCESS);
        memset(val1.mv_data, '1', 10);

        // Update with same size using RESERVE
        MDB_val val2 = {10, nullptr};
        rc = mdb_put(txn, te.dbi, &key, &val2, MDB_RESERVE);
        REQUIRE(rc == MDB_SUCCESS);
        memset(val2.mv_data, '2', 10);

        rc = mdb_txn_commit(txn);
        REQUIRE(rc == MDB_SUCCESS);

        // Verify the update
        rc = mdb_txn_begin(te.env, nullptr, MDB_RDONLY, &txn);
        REQUIRE(rc == MDB_SUCCESS);

        MDB_val read_val{};
        rc = mdb_get(txn, te.dbi, &key, &read_val);
        CHECK(rc == MDB_SUCCESS);

        const char* const ptr = static_cast<const char*>(read_val.mv_data);
        CHECK(ptr[0] == '2'); // Should have updated value

        mdb_txn_abort(txn);
    }
}

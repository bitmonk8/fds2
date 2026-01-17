/**
 * @file test_write_flags.cpp
 * @brief Tests for LMDB write flags: FDS_RESERVE, FDS_APPEND, FDS_APPENDDUP, FDS_MULTIPLE
 */

#include "test_utils.h"

#include <algorithm>
#include <vector>

namespace {

constexpr char TEST_DIR[] = "./testdb_write_flags";
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_SUITE("LMDB Write Flags") {

    TEST_CASE("FDS_RESERVE - reserve space without copying data") {
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE);

        const char* key_str = "reserve_key";
        const size_t data_size = 100;

        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};
        fds::val val = {data_size, nullptr}; // Data pointer is nullptr, size specifies reservation

        // FDS_RESERVE returns a pointer to the reserved space
        rc = fds_put(txn, te.dbi, &key, &val, FDS_RESERVE);
        REQUIRE(rc == FDS_SUCCESS);
        REQUIRE(val.mv_data != nullptr);
        CHECK(val.mv_size == data_size);

        // Write directly to the reserved space
        char* const reserved_ptr = static_cast<char*>(val.mv_data);
        memset(reserved_ptr, 'R', data_size);

        rc = fds_txn_commit(txn);
        REQUIRE(rc == FDS_SUCCESS);

        // Verify the data was stored correctly
        rc = fds_txn_begin(te.env, nullptr, FDS_RDONLY, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        fds::val read_val{};
        rc = fds_get(txn, te.dbi, &key, &read_val);
        CHECK(rc == FDS_SUCCESS);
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

        fds_txn_abort(txn);
    }

    TEST_CASE("FDS_RESERVE with cursor") {
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE);

        fds::cursor* cursor = nullptr;
        rc = fds_cursor_open(txn, te.dbi, &cursor);
        REQUIRE(rc == FDS_SUCCESS);

        const char* key_str = "cursor_reserve";
        const size_t data_size = 50;

        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};
        fds::val val = {data_size, nullptr};

        rc = fds_cursor_put(cursor, &key, &val, FDS_RESERVE);
        REQUIRE(rc == FDS_SUCCESS);
        REQUIRE(val.mv_data != nullptr);

        // Fill reserved space
        memset(val.mv_data, 'C', data_size);

        fds_cursor_close(cursor);
        rc = fds_txn_commit(txn);
        CHECK(rc == FDS_SUCCESS);
    }

    TEST_CASE("FDS_APPEND - append in sorted order") {
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE);

        // Insert keys in sorted order using FDS_APPEND
        const char* keys[] = {"aaa", "bbb", "ccc", "ddd", "eee"};
        const char* value = "test_value";

        for (const char* k : keys) {
            fds::val key = {strlen(k), const_cast<char*>(k)};
            fds::val val = {strlen(value), const_cast<char*>(value)};

            rc = fds_put(txn, te.dbi, &key, &val, FDS_APPEND);
            CHECK(rc == FDS_SUCCESS);
        }

        rc = fds_txn_commit(txn);
        REQUIRE(rc == FDS_SUCCESS);

        // Verify all keys were inserted
        rc = fds_txn_begin(te.env, nullptr, FDS_RDONLY, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        fds::stat stat{};
        const int statRc = fds_table_stat(txn, te.dbi, &stat);
        REQUIRE(statRc == FDS_SUCCESS);
        CHECK(stat.ms_entries == 5);

        fds_txn_abort(txn);
    }

    TEST_CASE("FDS_APPEND - fails with out-of-order keys") {
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE);

        // First insert a key
        const char* key1 = "bbb";
        const char* value = "test";
        fds::val k1 = {strlen(key1), const_cast<char*>(key1)};
        fds::val v1 = {strlen(value), const_cast<char*>(value)};

        rc = fds_put(txn, te.dbi, &k1, &v1, FDS_APPEND);
        REQUIRE(rc == FDS_SUCCESS);

        // Now try to append a key that sorts before the previous one
        const char* key2 = "aaa"; // "aaa" < "bbb"
        fds::val k2 = {strlen(key2), const_cast<char*>(key2)};
        fds::val v2 = {strlen(value), const_cast<char*>(value)};

        rc = fds_put(txn, te.dbi, &k2, &v2, FDS_APPEND);
        CHECK(rc == FDS_KEYEXIST); // Returns KEYEXIST when append order violated

        fds_txn_abort(txn);
    }

    TEST_CASE("FDS_APPENDDUP - append duplicate in sorted order") {
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE | FDS_DUPSORT);

        const char* key = "dup_key";
        const char* values[] = {"aaa", "bbb", "ccc", "ddd"};

        // Insert duplicate values in sorted order
        for (const char* v : values) {
            fds::val k = {strlen(key), const_cast<char*>(key)};
            fds::val val = {strlen(v), const_cast<char*>(v)};

            rc = fds_put(txn, te.dbi, &k, &val, FDS_APPENDDUP);
            CHECK(rc == FDS_SUCCESS);
        }

        rc = fds_txn_commit(txn);
        REQUIRE(rc == FDS_SUCCESS);

        // Verify duplicates
        rc = fds_txn_begin(te.env, nullptr, FDS_RDONLY, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        fds::cursor* cursor = nullptr;
        rc = fds_cursor_open(txn, te.dbi, &cursor);
        REQUIRE(rc == FDS_SUCCESS);

        fds::val k = {strlen(key), const_cast<char*>(key)};
        fds::val v{};
        rc = fds_cursor_get(cursor, &k, &v, fds::CursorOp::Set);
        REQUIRE(rc == FDS_SUCCESS);

        size_t count = 0;
        const int countRc = fds_cursor_count(cursor, &count);
        CHECK(countRc == FDS_SUCCESS);
        CHECK(count == 4);

        fds_cursor_close(cursor);
        fds_txn_abort(txn);
    }

    TEST_CASE("FDS_APPENDDUP - fails with out-of-order duplicates") {
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE | FDS_DUPSORT);

        const char* key = "dup_key";

        // First insert a value
        const char* val1 = "bbb";
        fds::val k = {strlen(key), const_cast<char*>(key)};
        fds::val v1 = {strlen(val1), const_cast<char*>(val1)};

        rc = fds_put(txn, te.dbi, &k, &v1, FDS_APPENDDUP);
        REQUIRE(rc == FDS_SUCCESS);

        // Try to append a value that sorts before
        const char* val2 = "aaa"; // "aaa" < "bbb"
        fds::val v2 = {strlen(val2), const_cast<char*>(val2)};

        rc = fds_put(txn, te.dbi, &k, &v2, FDS_APPENDDUP);
        CHECK(rc == FDS_KEYEXIST); // Returns KEYEXIST when append order violated

        fds_txn_abort(txn);
    }

    TEST_CASE("FDS_APPEND - works correctly in DUPSORT database") {
        // Test that FDS_APPEND works in a DUPSORT database
        // Note: FDS_APPEND checks key ordering, not value ordering in DUPSORT
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE | FDS_DUPSORT);

        // Insert different keys in order - each with a value
        const char* entries[][2] = {
            {"key1", "val_a"},
            {"key2", "val_b"},
            {"key3", "val_c"},
        };

        for (const auto& e : entries) {
            fds::val k = {strlen(e[0]), const_cast<char*>(e[0])};
            fds::val v = {strlen(e[1]), const_cast<char*>(e[1])};

            rc = fds_put(txn, te.dbi, &k, &v, FDS_APPEND);
            CHECK(rc == FDS_SUCCESS);
        }

        rc = fds_txn_commit(txn);
        CHECK(rc == FDS_SUCCESS);

        // Verify data
        rc = fds_txn_begin(te.env, nullptr, FDS_RDONLY, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        fds::stat stat{};
        const int statRc = fds_table_stat(txn, te.dbi, &stat);
        REQUIRE(statRc == FDS_SUCCESS);
        CHECK(stat.ms_entries == 3);

        fds_txn_abort(txn);
    }

    TEST_CASE("FDS_MULTIPLE - store multiple fixed-size data items") {
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        // FDS_MULTIPLE requires FDS_DUPFIXED
        te.open_dbi(txn, nullptr, FDS_CREATE | FDS_DUPSORT | FDS_DUPFIXED);

        const char* key_str = "multi_key";
        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};

        // Create array of fixed-size data items (8 bytes each)
        constexpr size_t ITEM_SIZE = 8;
        constexpr size_t NUM_ITEMS = 5;

        // Data must be contiguous array of fixed-size items
        char data_array[ITEM_SIZE * NUM_ITEMS];
        for (size_t i = 0; i < NUM_ITEMS; i++) {
            memset(&data_array[i * ITEM_SIZE], static_cast<char>('A' + i), ITEM_SIZE);
        }

        // For FDS_MULTIPLE:
        // val[0].mv_size = size of each data item
        // val[0].mv_data = pointer to array of data items
        // val[1].mv_size = number of items
        fds::val val[2];
        val[0].mv_size = ITEM_SIZE;
        val[0].mv_data = data_array;
        val[1].mv_size = NUM_ITEMS;

        fds::cursor* cursor = nullptr;
        rc = fds_cursor_open(txn, te.dbi, &cursor);
        REQUIRE(rc == FDS_SUCCESS);

        rc = fds_cursor_put(cursor, &key, val, FDS_MULTIPLE);
        CHECK(rc == FDS_SUCCESS);

        fds_cursor_close(cursor);
        rc = fds_txn_commit(txn);
        REQUIRE(rc == FDS_SUCCESS);

        // Verify all items were stored
        rc = fds_txn_begin(te.env, nullptr, FDS_RDONLY, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        rc = fds_cursor_open(txn, te.dbi, &cursor);
        REQUIRE(rc == FDS_SUCCESS);

        fds::val out_key = {strlen(key_str), const_cast<char*>(key_str)};
        fds::val out_val{};
        rc = fds_cursor_get(cursor, &out_key, &out_val, fds::CursorOp::Set);
        REQUIRE(rc == FDS_SUCCESS);

        size_t count = 0;
        const int countRc = fds_cursor_count(cursor, &count);
        CHECK(countRc == FDS_SUCCESS);
        CHECK(count == NUM_ITEMS);

        // Verify each item
        rc = fds_cursor_get(cursor, &out_key, &out_val, fds::CursorOp::FirstDup);
        REQUIRE(rc == FDS_SUCCESS);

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
                rc = fds_cursor_get(cursor, &out_key, &out_val, fds::CursorOp::NextDup);
                REQUIRE(rc == FDS_SUCCESS);
            }
        }

        fds_cursor_close(cursor);
        fds_txn_abort(txn);
    }

    TEST_CASE("FDS_MULTIPLE - requires DUPFIXED database") {
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        // Open without DUPFIXED - just DUPSORT
        te.open_dbi(txn, nullptr, FDS_CREATE | FDS_DUPSORT);

        const char* key_str = "multi_key";
        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};

        char data_array[16];
        memset(data_array, 'X', sizeof(data_array));

        fds::val val[2];
        val[0].mv_size = 8;
        val[0].mv_data = data_array;
        val[1].mv_size = 2;

        fds::cursor* cursor = nullptr;
        rc = fds_cursor_open(txn, te.dbi, &cursor);
        REQUIRE(rc == FDS_SUCCESS);

        // FDS_MULTIPLE on non-DUPFIXED database should fail
        rc = fds_cursor_put(cursor, &key, val, FDS_MULTIPLE);
        CHECK(rc == FDS_INCOMPATIBLE);

        fds_cursor_close(cursor);
        fds_txn_abort(txn);
    }

    TEST_CASE("FDS_MULTIPLE - batch insert multiple entries") {
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE | FDS_DUPSORT | FDS_DUPFIXED);

        // Batch insert for multiple keys
        // Use 8-byte items to have room for formatted strings
        constexpr size_t ITEM_SIZE = 8;

        for (int key_idx = 0; key_idx < 3; key_idx++) {
            char key_buf[16];
            snprintf(key_buf, sizeof(key_buf), "key%d", key_idx);
            fds::val key = {strlen(key_buf), key_buf};

            // Create 10 items per key
            char items[ITEM_SIZE * 10];
            for (int i = 0; i < 10; i++) {
                // Each item fits in 8 bytes: "K0_I00" style
                snprintf(&items[i * ITEM_SIZE], ITEM_SIZE, "K%d_I%02d", key_idx, i);
            }

            fds::val val[2];
            val[0].mv_size = ITEM_SIZE;
            val[0].mv_data = items;
            val[1].mv_size = 10;

            fds::cursor* cursor = nullptr;
            rc = fds_cursor_open(txn, te.dbi, &cursor);
            REQUIRE(rc == FDS_SUCCESS);

            rc = fds_cursor_put(cursor, &key, val, FDS_MULTIPLE);
            CHECK(rc == FDS_SUCCESS);

            fds_cursor_close(cursor);
        }

        rc = fds_txn_commit(txn);
        REQUIRE(rc == FDS_SUCCESS);

        // Verify total entries
        rc = fds_txn_begin(te.env, nullptr, FDS_RDONLY, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        fds::stat stat{};
        const int statRc = fds_table_stat(txn, te.dbi, &stat);
        REQUIRE(statRc == FDS_SUCCESS);
        CHECK(stat.ms_entries == 30); // 3 keys * 10 items each

        fds_txn_abort(txn);
    }

    TEST_CASE("FDS_RESERVE with existing key updates in place") {
        TestEnv te(1, FDS_NOSYNC);

        fds::txn* txn = nullptr;
        int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE);

        const char* key_str = "update_key";
        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};

        // First write
        fds::val val1 = {10, nullptr};
        rc = fds_put(txn, te.dbi, &key, &val1, FDS_RESERVE);
        REQUIRE(rc == FDS_SUCCESS);
        memset(val1.mv_data, '1', 10);

        // Update with same size using RESERVE
        fds::val val2 = {10, nullptr};
        rc = fds_put(txn, te.dbi, &key, &val2, FDS_RESERVE);
        REQUIRE(rc == FDS_SUCCESS);
        memset(val2.mv_data, '2', 10);

        rc = fds_txn_commit(txn);
        REQUIRE(rc == FDS_SUCCESS);

        // Verify the update
        rc = fds_txn_begin(te.env, nullptr, FDS_RDONLY, &txn);
        REQUIRE(rc == FDS_SUCCESS);

        fds::val read_val{};
        rc = fds_get(txn, te.dbi, &key, &read_val);
        CHECK(rc == FDS_SUCCESS);

        const char* const ptr = static_cast<const char*>(read_val.mv_data);
        CHECK(ptr[0] == '2'); // Should have updated value

        fds_txn_abort(txn);
    }
}

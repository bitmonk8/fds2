/**
 * @file test_write_flags.cpp
 * @brief Tests for FDS write flags: fds::WriteFlags::Reserve, fds::WriteFlags::Append,
 *        fds::WriteFlags::AppendDup, fds::WriteFlags::Multiple
 */

#include "test_utils.h"

#include <algorithm>
#include <vector>

namespace {

constexpr char TEST_DIR[] = "./testdb_write_flags";
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_SUITE("FDS Write Flags") {

    TEST_CASE("WriteFlags::Reserve - reserve space without copying data") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));

        const char* key_str = "reserve_key";
        const size_t data_size = 100;

        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};
        fds::val val = {data_size, nullptr}; // Data pointer is nullptr, size specifies reservation

        // WriteFlags::Reserve returns a pointer to the reserved space
        rc = fds::put(txn.internal_ptr(), te.dbi, &key, &val, static_cast<unsigned>(fds::WriteFlags::Reserve));
        REQUIRE(rc == 0);
        REQUIRE(val.mv_data != nullptr);
        CHECK(val.mv_size == data_size);

        // Write directly to the reserved space
        char* const reserved_ptr = static_cast<char*>(val.mv_data);
        memset(reserved_ptr, 'R', data_size);

        rc = txn.commit();
        REQUIRE(rc == 0);

        // Verify the data was stored correctly
        rc = fds::txn_begin(te.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn);
        REQUIRE(rc == 0);

        fds::val read_val{};
        rc = fds::get(txn.internal_ptr(), te.dbi, &key, &read_val);
        CHECK(rc == 0);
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

        txn.abort();
    }

    TEST_CASE("WriteFlags::Reserve with cursor") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));

        fds::cursor_handle cursor;
        rc = fds::cursor_open(txn.internal_ptr(), te.dbi, cursor);
        REQUIRE(rc == 0);

        const char* key_str = "cursor_reserve";
        const size_t data_size = 50;

        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};
        fds::val val = {data_size, nullptr};

        rc = cursor.put(&key, &val, static_cast<unsigned>(fds::WriteFlags::Reserve));
        REQUIRE(rc == 0);
        REQUIRE(val.mv_data != nullptr);

        // Fill reserved space
        memset(val.mv_data, 'C', data_size);

        cursor.close();
        rc = txn.commit();
        CHECK(rc == 0);
    }

    TEST_CASE("WriteFlags::Append - append in sorted order") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));

        // Insert keys in sorted order using WriteFlags::Append
        const char* keys[] = {"aaa", "bbb", "ccc", "ddd", "eee"};
        const char* value = "test_value";

        for (const char* k : keys) {
            fds::val key = {strlen(k), const_cast<char*>(k)};
            fds::val val = {strlen(value), const_cast<char*>(value)};

            rc = fds::put(txn.internal_ptr(), te.dbi, &key, &val, static_cast<unsigned>(fds::WriteFlags::Append));
            CHECK(rc == 0);
        }

        rc = txn.commit();
        REQUIRE(rc == 0);

        // Verify all keys were inserted
        rc = fds::txn_begin(te.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn);
        REQUIRE(rc == 0);

        fds::stat stat{};
        const int statRc = fds::table_stat(txn.internal_ptr(), te.dbi, &stat);
        REQUIRE(statRc == 0);
        CHECK(stat.ms_entries == 5);

        txn.abort();
    }

    TEST_CASE("WriteFlags::Append - fails with out-of-order keys") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));

        // First insert a key
        const char* key1 = "bbb";
        const char* value = "test";
        fds::val k1 = {strlen(key1), const_cast<char*>(key1)};
        fds::val v1 = {strlen(value), const_cast<char*>(value)};

        rc = fds::put(txn.internal_ptr(), te.dbi, &k1, &v1, static_cast<unsigned>(fds::WriteFlags::Append));
        REQUIRE(rc == 0);

        // Now try to append a key that sorts before the previous one
        const char* key2 = "aaa"; // "aaa" < "bbb"
        fds::val k2 = {strlen(key2), const_cast<char*>(key2)};
        fds::val v2 = {strlen(value), const_cast<char*>(value)};

        rc = fds::put(txn.internal_ptr(), te.dbi, &k2, &v2, static_cast<unsigned>(fds::WriteFlags::Append));
        CHECK(rc == static_cast<int>(fds::Error::KeyExist)); // Returns KeyExist when append order violated

        txn.abort();
    }

    TEST_CASE("WriteFlags::AppendDup - append duplicate in sorted order") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

        const char* key = "dup_key";
        const char* values[] = {"aaa", "bbb", "ccc", "ddd"};

        // Insert duplicate values in sorted order
        for (const char* v : values) {
            fds::val k = {strlen(key), const_cast<char*>(key)};
            fds::val val = {strlen(v), const_cast<char*>(v)};

            rc = fds::put(txn.internal_ptr(), te.dbi, &k, &val, static_cast<unsigned>(fds::WriteFlags::AppendDup));
            CHECK(rc == 0);
        }

        rc = txn.commit();
        REQUIRE(rc == 0);

        // Verify duplicates
        rc = fds::txn_begin(te.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn);
        REQUIRE(rc == 0);

        fds::cursor_handle cursor;
        rc = fds::cursor_open(txn.internal_ptr(), te.dbi, cursor);
        REQUIRE(rc == 0);

        fds::val k = {strlen(key), const_cast<char*>(key)};
        fds::val v{};
        rc = cursor.get(&k, &v, fds::CursorOp::Set);
        REQUIRE(rc == 0);

        size_t count = 0;
        const int countRc = cursor.count(&count);
        CHECK(countRc == 0);
        CHECK(count == 4);

        cursor.close();
        txn.abort();
    }

    TEST_CASE("WriteFlags::AppendDup - fails with out-of-order duplicates") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

        const char* key = "dup_key";

        // First insert a value
        const char* val1 = "bbb";
        fds::val k = {strlen(key), const_cast<char*>(key)};
        fds::val v1 = {strlen(val1), const_cast<char*>(val1)};

        rc = fds::put(txn.internal_ptr(), te.dbi, &k, &v1, static_cast<unsigned>(fds::WriteFlags::AppendDup));
        REQUIRE(rc == 0);

        // Try to append a value that sorts before
        const char* val2 = "aaa"; // "aaa" < "bbb"
        fds::val v2 = {strlen(val2), const_cast<char*>(val2)};

        rc = fds::put(txn.internal_ptr(), te.dbi, &k, &v2, static_cast<unsigned>(fds::WriteFlags::AppendDup));
        CHECK(rc == static_cast<int>(fds::Error::KeyExist)); // Returns KeyExist when append order violated

        txn.abort();
    }

    TEST_CASE("WriteFlags::Append - works correctly in DupSort database") {
        // Test that WriteFlags::Append works in a DupSort database
        // Note: WriteFlags::Append checks key ordering, not value ordering in DupSort
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

        // Insert different keys in order - each with a value
        const char* entries[][2] = {
            {"key1", "val_a"},
            {"key2", "val_b"},
            {"key3", "val_c"},
        };

        for (const auto& e : entries) {
            fds::val k = {strlen(e[0]), const_cast<char*>(e[0])};
            fds::val v = {strlen(e[1]), const_cast<char*>(e[1])};

            rc = fds::put(txn.internal_ptr(), te.dbi, &k, &v, static_cast<unsigned>(fds::WriteFlags::Append));
            CHECK(rc == 0);
        }

        rc = txn.commit();
        CHECK(rc == 0);

        // Verify data
        rc = fds::txn_begin(te.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn);
        REQUIRE(rc == 0);

        fds::stat stat{};
        const int statRc = fds::table_stat(txn.internal_ptr(), te.dbi, &stat);
        REQUIRE(statRc == 0);
        CHECK(stat.ms_entries == 3);

        txn.abort();
    }

    TEST_CASE("WriteFlags::Multiple - store multiple fixed-size data items") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        // WriteFlags::Multiple requires TableFlags::DupFixed
        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::DupFixed));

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

        fds::cursor_handle cursor;
        rc = fds::cursor_open(txn.internal_ptr(), te.dbi, cursor);
        REQUIRE(rc == 0);

        rc = cursor.put(&key, val, static_cast<unsigned>(fds::WriteFlags::Multiple));
        CHECK(rc == 0);

        cursor.close();
        rc = txn.commit();
        REQUIRE(rc == 0);

        // Verify all items were stored
        rc = fds::txn_begin(te.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn);
        REQUIRE(rc == 0);

        rc = fds::cursor_open(txn.internal_ptr(), te.dbi, cursor);
        REQUIRE(rc == 0);

        fds::val out_key = {strlen(key_str), const_cast<char*>(key_str)};
        fds::val out_val{};
        rc = cursor.get(&out_key, &out_val, fds::CursorOp::Set);
        REQUIRE(rc == 0);

        size_t count = 0;
        const int countRc = cursor.count(&count);
        CHECK(countRc == 0);
        CHECK(count == NUM_ITEMS);

        // Verify each item
        rc = cursor.get(&out_key, &out_val, fds::CursorOp::FirstDup);
        REQUIRE(rc == 0);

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
                rc = cursor.get(&out_key, &out_val, fds::CursorOp::NextDup);
                REQUIRE(rc == 0);
            }
        }

        cursor.close();
        txn.abort();
    }

    TEST_CASE("WriteFlags::Multiple - requires DupFixed database") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        // Open without DupFixed - just DupSort
        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

        const char* key_str = "multi_key";
        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};

        char data_array[16];
        memset(data_array, 'X', sizeof(data_array));

        fds::val val[2];
        val[0].mv_size = 8;
        val[0].mv_data = data_array;
        val[1].mv_size = 2;

        fds::cursor_handle cursor;
        rc = fds::cursor_open(txn.internal_ptr(), te.dbi, cursor);
        REQUIRE(rc == 0);

        // WriteFlags::Multiple on non-DupFixed database should fail
        rc = cursor.put(&key, val, static_cast<unsigned>(fds::WriteFlags::Multiple));
        CHECK(rc == static_cast<int>(fds::Error::Incompatible));

        cursor.close();
        txn.abort();
    }

    TEST_CASE("WriteFlags::Multiple - batch insert multiple entries") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort | fds::TableFlags::DupFixed));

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

            fds::cursor_handle cursor;
            rc = fds::cursor_open(txn.internal_ptr(), te.dbi, cursor);
            REQUIRE(rc == 0);

            rc = cursor.put(&key, val, static_cast<unsigned>(fds::WriteFlags::Multiple));
            CHECK(rc == 0);

            cursor.close();
        }

        rc = txn.commit();
        REQUIRE(rc == 0);

        // Verify total entries
        rc = fds::txn_begin(te.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn);
        REQUIRE(rc == 0);

        fds::stat stat{};
        const int statRc = fds::table_stat(txn.internal_ptr(), te.dbi, &stat);
        REQUIRE(statRc == 0);
        CHECK(stat.ms_entries == 30); // 3 keys * 10 items each

        txn.abort();
    }

    TEST_CASE("WriteFlags::Reserve with existing key updates in place") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn_handle txn;
        int rc = fds::txn_begin(te.env, nullptr, 0, txn);
        REQUIRE(rc == 0);

        te.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));

        const char* key_str = "update_key";
        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};

        // First write
        fds::val val1 = {10, nullptr};
        rc = fds::put(txn.internal_ptr(), te.dbi, &key, &val1, static_cast<unsigned>(fds::WriteFlags::Reserve));
        REQUIRE(rc == 0);
        memset(val1.mv_data, '1', 10);

        // Update with same size using Reserve
        fds::val val2 = {10, nullptr};
        rc = fds::put(txn.internal_ptr(), te.dbi, &key, &val2, static_cast<unsigned>(fds::WriteFlags::Reserve));
        REQUIRE(rc == 0);
        memset(val2.mv_data, '2', 10);

        rc = txn.commit();
        REQUIRE(rc == 0);

        // Verify the update
        rc = fds::txn_begin(te.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn);
        REQUIRE(rc == 0);

        fds::val read_val{};
        rc = fds::get(txn.internal_ptr(), te.dbi, &key, &read_val);
        CHECK(rc == 0);

        const char* const ptr = static_cast<const char*>(read_val.mv_data);
        CHECK(ptr[0] == '2'); // Should have updated value

        txn.abort();
    }
}

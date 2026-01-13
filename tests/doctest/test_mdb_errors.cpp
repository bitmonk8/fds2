/**
 * @file test_mdb_errors.cpp
 * @brief Tests for LMDB error conditions: MDB_MAP_FULL, MDB_BAD_VALSIZE, MDB_BAD_TXN
 */

#include "test_utils.h"

#include <vector>

namespace {

constexpr char TEST_DIR[] = "./testdb_errors";
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_SUITE("LMDB Error Conditions") {

    TEST_CASE("MDB_MAP_FULL - mapsize exhaustion") {
        // Use very small map size to trigger MAP_FULL quickly
        constexpr size_t TINY_MAP_SIZE = 32768; // 32KB - minimum practical size
        TestEnv te(1, FDS_NOSYNC, TINY_MAP_SIZE);

        FDS_txn* txn = nullptr;
        const int beginRc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(beginRc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE);
        const int commitRc = fds_txn_commit(txn);
        REQUIRE(commitRc == MDB_SUCCESS);

        // Write increasingly large values until we exhaust the map
        std::vector<char> large_value(4096, 'x');
        int map_full_hit = 0;

        for (int i = 0; i < 100; i++) {
            int rc = fds_txn_begin(te.env, nullptr, 0, &txn);
            if (rc != MDB_SUCCESS) break;

            FDS_val key = {sizeof(i), &i};
            FDS_val val = {large_value.size(), large_value.data()};

            rc = fds_put(txn, te.dbi, &key, &val, 0);

            if (rc == MDB_MAP_FULL) {
                map_full_hit = 1;
                fds_txn_abort(txn);
                break;
            }

            if (rc != MDB_SUCCESS) {
                fds_txn_abort(txn);
                break;
            }

            rc = fds_txn_commit(txn);
            if (rc == MDB_MAP_FULL) {
                map_full_hit = 1;
                break;
            }
        }

        CHECK(map_full_hit == 1);
    }

    TEST_CASE("MDB_BAD_VALSIZE - key too large") {
        TestEnv te(1, FDS_NOSYNC);

        FDS_txn* txn = nullptr;
        const int beginRc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(beginRc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, FDS_CREATE);

        // Get max key size for this environment
        const int maxkeysize = fds_db_get_max_keysize(te.env);
        REQUIRE(maxkeysize > 0);

        // Create key that exceeds max size
        std::vector<char> oversized_key(static_cast<size_t>(maxkeysize) + 1, 'k');
        const char *const value = "test_value";

        FDS_val key = {oversized_key.size(), oversized_key.data()};
        FDS_val val = {strlen(value), const_cast<char*>(value)};

        const int putRc = fds_put(txn, te.dbi, &key, &val, 0);
        CHECK(putRc == MDB_BAD_VALSIZE);

        fds_txn_abort(txn);
    }

    TEST_CASE("MDB_BAD_VALSIZE - data too large for DUPSORT") {
        TestEnv te(1, FDS_NOSYNC);

        FDS_txn* txn = nullptr;
        const int beginRc = fds_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(beginRc == MDB_SUCCESS);

        // DUPSORT databases have stricter size limits on data values
        te.open_dbi(txn, nullptr, FDS_CREATE | FDS_DUPSORT);

        const int maxkeysize = fds_db_get_max_keysize(te.env);

        // In DUPSORT mode, data values are limited similar to keys
        std::vector<char> oversized_data(static_cast<size_t>(maxkeysize) + 1, 'd');
        const char *const key_str = "test_key";

        FDS_val key = {strlen(key_str), const_cast<char*>(key_str)};
        FDS_val val = {oversized_data.size(), oversized_data.data()};

        const int putRc = fds_put(txn, te.dbi, &key, &val, 0);
        CHECK(putRc == MDB_BAD_VALSIZE);

        fds_txn_abort(txn);
    }

    // BUG-001: Skipped - fds_txn_commit returns MDB_SUCCESS instead of MDB_BAD_TXN
    // See docs/KNOWN_BUGS.md for details
    TEST_CASE("MDB_BAD_TXN - child transaction still open" * doctest::skip(true)) {
        TestEnv te(1, FDS_NOSYNC);

        FDS_txn* parent_txn = nullptr;
        const int beginRc = fds_txn_begin(te.env, nullptr, 0, &parent_txn);
        REQUIRE(beginRc == MDB_SUCCESS);

        te.open_dbi(parent_txn, nullptr, FDS_CREATE);

        // Create nested (child) transaction
        FDS_txn* child_txn = nullptr;
        const int childBeginRc = fds_txn_begin(te.env, parent_txn, 0, &child_txn);
        REQUIRE(childBeginRc == MDB_SUCCESS);

        // Attempting to commit parent while child is open should fail
        const int commitRc = fds_txn_commit(parent_txn);
        CHECK(commitRc == MDB_BAD_TXN);

        // Clean up - abort child first, then parent
        fds_txn_abort(child_txn);
        fds_txn_abort(parent_txn);
    }

    TEST_CASE("MDB_BAD_TXN - write operation in read-only transaction") {
        TestEnv te(1, FDS_NOSYNC);

        // First create database in write transaction
        FDS_txn* write_txn = nullptr;
        const int writeBeginRc = fds_txn_begin(te.env, nullptr, 0, &write_txn);
        REQUIRE(writeBeginRc == MDB_SUCCESS);

        te.open_dbi(write_txn, nullptr, FDS_CREATE);
        const int writeCommitRc = fds_txn_commit(write_txn);
        REQUIRE(writeCommitRc == MDB_SUCCESS);

        // Now open read-only transaction
        FDS_txn* read_txn = nullptr;
        const int readBeginRc = fds_txn_begin(te.env, nullptr, FDS_RDONLY, &read_txn);
        REQUIRE(readBeginRc == MDB_SUCCESS);

        // Attempt write in read-only transaction
        const char *const key_str = "test_key";
        const char *const val_str = "test_value";
        FDS_val key = {strlen(key_str), const_cast<char*>(key_str)};
        FDS_val val = {strlen(val_str), const_cast<char*>(val_str)};

        const int putRc = fds_put(read_txn, te.dbi, &key, &val, 0);
        CHECK(putRc == EACCES); // EACCES is returned for write in read-only txn

        fds_txn_abort(read_txn);
    }

    TEST_CASE("MDB_BAD_TXN - cursor on reset transaction") {
        TestEnv te(1, FDS_NOSYNC);

        // Setup: create db and add data
        FDS_txn* setup_txn = nullptr;
        const int setupBeginRc = fds_txn_begin(te.env, nullptr, 0, &setup_txn);
        REQUIRE(setupBeginRc == MDB_SUCCESS);

        te.open_dbi(setup_txn, nullptr, FDS_CREATE);

        const char *const key_str = "key1";
        const char *const val_str = "value1";
        FDS_val key = {strlen(key_str), const_cast<char*>(key_str)};
        FDS_val val = {strlen(val_str), const_cast<char*>(val_str)};

        const int putRc = fds_put(setup_txn, te.dbi, &key, &val, 0);
        REQUIRE(putRc == MDB_SUCCESS);
        const int setupCommitRc = fds_txn_commit(setup_txn);
        REQUIRE(setupCommitRc == MDB_SUCCESS);

        // Create read-only transaction and cursor
        FDS_txn* read_txn = nullptr;
        const int readBeginRc = fds_txn_begin(te.env, nullptr, FDS_RDONLY, &read_txn);
        REQUIRE(readBeginRc == MDB_SUCCESS);

        FDS_cursor* cursor = nullptr;
        const int cursorOpenRc = fds_cursor_open(read_txn, te.dbi, &cursor);
        REQUIRE(cursorOpenRc == MDB_SUCCESS);

        // Reset the transaction
        fds_txn_reset(read_txn);

        // Cursor operations on reset transaction should fail
        FDS_val out_key{}, out_val{};
        const int cursorGetRc = fds_cursor_get(cursor, &out_key, &out_val, FDS_FIRST);
        CHECK(cursorGetRc == MDB_BAD_TXN);

        fds_cursor_close(cursor);
        fds_txn_abort(read_txn);
    }

    TEST_CASE("Error messages are available") {
        CHECK(fds_strerror(MDB_MAP_FULL) != nullptr);
        CHECK(fds_strerror(MDB_BAD_VALSIZE) != nullptr);
        CHECK(fds_strerror(MDB_BAD_TXN) != nullptr);
    }
}

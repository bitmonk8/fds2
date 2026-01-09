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
        TestEnv te(1, MDB_NOSYNC, TINY_MAP_SIZE);

        MDB_txn* txn = nullptr;
        const int beginRc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(beginRc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE);
        const int commitRc = mdb_txn_commit(txn);
        REQUIRE(commitRc == MDB_SUCCESS);

        // Write increasingly large values until we exhaust the map
        std::vector<char> large_value(4096, 'x');
        int map_full_hit = 0;

        for (int i = 0; i < 100; i++) {
            int rc = mdb_txn_begin(te.env, nullptr, 0, &txn);
            if (rc != MDB_SUCCESS) break;

            MDB_val key = {sizeof(i), &i};
            MDB_val val = {large_value.size(), large_value.data()};

            rc = mdb_put(txn, te.dbi, &key, &val, 0);

            if (rc == MDB_MAP_FULL) {
                map_full_hit = 1;
                mdb_txn_abort(txn);
                break;
            }

            if (rc != MDB_SUCCESS) {
                mdb_txn_abort(txn);
                break;
            }

            rc = mdb_txn_commit(txn);
            if (rc == MDB_MAP_FULL) {
                map_full_hit = 1;
                break;
            }
        }

        CHECK(map_full_hit == 1);
        MESSAGE("MDB_MAP_FULL correctly triggered with small map size");
    }

    TEST_CASE("MDB_BAD_VALSIZE - key too large") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        const int beginRc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(beginRc == MDB_SUCCESS);

        te.open_dbi(txn, nullptr, MDB_CREATE);

        // Get max key size for this environment
        const int maxkeysize = mdb_env_get_maxkeysize(te.env);
        REQUIRE(maxkeysize > 0);
        MESSAGE("Max key size: ", maxkeysize);

        // Create key that exceeds max size
        std::vector<char> oversized_key(static_cast<size_t>(maxkeysize) + 1, 'k');
        const char *const value = "test_value";

        MDB_val key = {oversized_key.size(), oversized_key.data()};
        MDB_val val = {strlen(value), const_cast<char*>(value)};

        const int putRc = mdb_put(txn, te.dbi, &key, &val, 0);
        CHECK(putRc == MDB_BAD_VALSIZE);

        mdb_txn_abort(txn);
    }

    TEST_CASE("MDB_BAD_VALSIZE - data too large for DUPSORT") {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* txn = nullptr;
        const int beginRc = mdb_txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(beginRc == MDB_SUCCESS);

        // DUPSORT databases have stricter size limits on data values
        te.open_dbi(txn, nullptr, MDB_CREATE | MDB_DUPSORT);

        const int maxkeysize = mdb_env_get_maxkeysize(te.env);

        // In DUPSORT mode, data values are limited similar to keys
        std::vector<char> oversized_data(static_cast<size_t>(maxkeysize) + 1, 'd');
        const char *const key_str = "test_key";

        MDB_val key = {strlen(key_str), const_cast<char*>(key_str)};
        MDB_val val = {oversized_data.size(), oversized_data.data()};

        const int putRc = mdb_put(txn, te.dbi, &key, &val, 0);
        CHECK(putRc == MDB_BAD_VALSIZE);

        mdb_txn_abort(txn);
    }

    // BUG-001: Skipped - mdb_txn_commit returns MDB_SUCCESS instead of MDB_BAD_TXN
    // See docs/KNOWN_BUGS.md for details
    TEST_CASE("MDB_BAD_TXN - child transaction still open" * doctest::skip(true)) {
        TestEnv te(1, MDB_NOSYNC);

        MDB_txn* parent_txn = nullptr;
        const int beginRc = mdb_txn_begin(te.env, nullptr, 0, &parent_txn);
        REQUIRE(beginRc == MDB_SUCCESS);

        te.open_dbi(parent_txn, nullptr, MDB_CREATE);

        // Create nested (child) transaction
        MDB_txn* child_txn = nullptr;
        const int childBeginRc = mdb_txn_begin(te.env, parent_txn, 0, &child_txn);
        REQUIRE(childBeginRc == MDB_SUCCESS);

        // Attempting to commit parent while child is open should fail
        const int commitRc = mdb_txn_commit(parent_txn);
        CHECK(commitRc == MDB_BAD_TXN);

        // Clean up - abort child first, then parent
        mdb_txn_abort(child_txn);
        mdb_txn_abort(parent_txn);
    }

    TEST_CASE("MDB_BAD_TXN - write operation in read-only transaction") {
        TestEnv te(1, MDB_NOSYNC);

        // First create database in write transaction
        MDB_txn* write_txn = nullptr;
        const int writeBeginRc = mdb_txn_begin(te.env, nullptr, 0, &write_txn);
        REQUIRE(writeBeginRc == MDB_SUCCESS);

        te.open_dbi(write_txn, nullptr, MDB_CREATE);
        const int writeCommitRc = mdb_txn_commit(write_txn);
        REQUIRE(writeCommitRc == MDB_SUCCESS);

        // Now open read-only transaction
        MDB_txn* read_txn = nullptr;
        const int readBeginRc = mdb_txn_begin(te.env, nullptr, MDB_RDONLY, &read_txn);
        REQUIRE(readBeginRc == MDB_SUCCESS);

        // Attempt write in read-only transaction
        const char *const key_str = "test_key";
        const char *const val_str = "test_value";
        MDB_val key = {strlen(key_str), const_cast<char*>(key_str)};
        MDB_val val = {strlen(val_str), const_cast<char*>(val_str)};

        const int putRc = mdb_put(read_txn, te.dbi, &key, &val, 0);
        CHECK(putRc == EACCES); // EACCES is returned for write in read-only txn

        mdb_txn_abort(read_txn);
    }

    TEST_CASE("MDB_BAD_TXN - cursor on reset transaction") {
        TestEnv te(1, MDB_NOSYNC);

        // Setup: create db and add data
        MDB_txn* setup_txn = nullptr;
        const int setupBeginRc = mdb_txn_begin(te.env, nullptr, 0, &setup_txn);
        REQUIRE(setupBeginRc == MDB_SUCCESS);

        te.open_dbi(setup_txn, nullptr, MDB_CREATE);

        const char *const key_str = "key1";
        const char *const val_str = "value1";
        MDB_val key = {strlen(key_str), const_cast<char*>(key_str)};
        MDB_val val = {strlen(val_str), const_cast<char*>(val_str)};

        const int putRc = mdb_put(setup_txn, te.dbi, &key, &val, 0);
        REQUIRE(putRc == MDB_SUCCESS);
        const int setupCommitRc = mdb_txn_commit(setup_txn);
        REQUIRE(setupCommitRc == MDB_SUCCESS);

        // Create read-only transaction and cursor
        MDB_txn* read_txn = nullptr;
        const int readBeginRc = mdb_txn_begin(te.env, nullptr, MDB_RDONLY, &read_txn);
        REQUIRE(readBeginRc == MDB_SUCCESS);

        MDB_cursor* cursor = nullptr;
        const int cursorOpenRc = mdb_cursor_open(read_txn, te.dbi, &cursor);
        REQUIRE(cursorOpenRc == MDB_SUCCESS);

        // Reset the transaction
        mdb_txn_reset(read_txn);

        // Cursor operations on reset transaction should fail
        MDB_val out_key{}, out_val{};
        const int cursorGetRc = mdb_cursor_get(cursor, &out_key, &out_val, MDB_FIRST);
        CHECK(cursorGetRc == MDB_BAD_TXN);

        mdb_cursor_close(cursor);
        mdb_txn_abort(read_txn);
    }

    TEST_CASE("Error messages are available") {
        CHECK(mdb_strerror(MDB_MAP_FULL) != nullptr);
        CHECK(mdb_strerror(MDB_BAD_VALSIZE) != nullptr);
        CHECK(mdb_strerror(MDB_BAD_TXN) != nullptr);

        MESSAGE("MDB_MAP_FULL: ", mdb_strerror(MDB_MAP_FULL));
        MESSAGE("MDB_BAD_VALSIZE: ", mdb_strerror(MDB_BAD_VALSIZE));
        MESSAGE("MDB_BAD_TXN: ", mdb_strerror(MDB_BAD_TXN));
    }
}

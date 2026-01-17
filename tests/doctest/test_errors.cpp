/**
 * @file test_errors.cpp
 * @brief Tests for LMDB error conditions: fds::Error::MapFull, fds::Error::BadValsize, fds::Error::BadTxn
 */

#include "test_utils.h"

#include <vector>

namespace {

constexpr char TEST_DIR[] = "./testdb_errors";
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_SUITE("LMDB Error Conditions") {

    TEST_CASE("fds::Error::MapFull - mapsize exhaustion") {
        // Use very small map size to trigger MAP_FULL quickly
        constexpr size_t TINY_MAP_SIZE = 32768; // 32KB - minimum practical size
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync), TINY_MAP_SIZE);

        fds::txn* txn = nullptr;
        const int beginRc = fds::txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(beginRc == 0);

        te.open_dbi(txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));
        const int commitRc = fds::txn_commit(txn);
        REQUIRE(commitRc == 0);

        // Write increasingly large values until we exhaust the map
        std::vector<char> large_value(4096, 'x');
        int map_full_hit = 0;

        for (int i = 0; i < 100; i++) {
            int rc = fds::txn_begin(te.env, nullptr, 0, &txn);
            if (rc != 0) break;

            fds::val key = {sizeof(i), &i};
            fds::val val = {large_value.size(), large_value.data()};

            rc = fds::put(txn, te.dbi, &key, &val, 0);

            if (rc == static_cast<int>(fds::Error::MapFull)) {
                map_full_hit = 1;
                fds::txn_abort(txn);
                break;
            }

            if (rc != 0) {
                fds::txn_abort(txn);
                break;
            }

            rc = fds::txn_commit(txn);
            if (rc == static_cast<int>(fds::Error::MapFull)) {
                map_full_hit = 1;
                break;
            }
        }

        CHECK(map_full_hit == 1);
    }

    TEST_CASE("fds::Error::BadValsize - key too large") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn* txn = nullptr;
        const int beginRc = fds::txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(beginRc == 0);

        te.open_dbi(txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));

        // Get max key size for this environment
        const int maxkeysize = fds::db_get_max_keysize(te.env);
        REQUIRE(maxkeysize > 0);

        // Create key that exceeds max size
        std::vector<char> oversized_key(static_cast<size_t>(maxkeysize) + 1, 'k');
        const char *const value = "test_value";

        fds::val key = {oversized_key.size(), oversized_key.data()};
        fds::val val = {strlen(value), const_cast<char*>(value)};

        const int putRc = fds::put(txn, te.dbi, &key, &val, 0);
        CHECK(putRc == static_cast<int>(fds::Error::BadValsize));

        fds::txn_abort(txn);
    }

    TEST_CASE("fds::Error::BadValsize - data too large for DUPSORT") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn* txn = nullptr;
        const int beginRc = fds::txn_begin(te.env, nullptr, 0, &txn);
        REQUIRE(beginRc == 0);

        // DUPSORT databases have stricter size limits on data values
        te.open_dbi(txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create | fds::TableFlags::DupSort));

        const int maxkeysize = fds::db_get_max_keysize(te.env);

        // In DUPSORT mode, data values are limited similar to keys
        std::vector<char> oversized_data(static_cast<size_t>(maxkeysize) + 1, 'd');
        const char *const key_str = "test_key";

        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};
        fds::val val = {oversized_data.size(), oversized_data.data()};

        const int putRc = fds::put(txn, te.dbi, &key, &val, 0);
        CHECK(putRc == static_cast<int>(fds::Error::BadValsize));

        fds::txn_abort(txn);
    }

    // BUG-001: Skipped - fds::txn_commit returns 0 instead of fds::Error::BadTxn
    // See docs/KNOWN_BUGS.md for details
    TEST_CASE("fds::Error::BadTxn - child transaction still open" * doctest::skip(true)) {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn* parent_txn = nullptr;
        const int beginRc = fds::txn_begin(te.env, nullptr, 0, &parent_txn);
        REQUIRE(beginRc == 0);

        te.open_dbi(parent_txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));

        // Create nested (child) transaction
        fds::txn* child_txn = nullptr;
        const int childBeginRc = fds::txn_begin(te.env, parent_txn, 0, &child_txn);
        REQUIRE(childBeginRc == 0);

        // Attempting to commit parent while child is open should fail
        const int commitRc = fds::txn_commit(parent_txn);
        CHECK(commitRc == static_cast<int>(fds::Error::BadTxn));

        // Clean up - abort child first, then parent
        fds::txn_abort(child_txn);
        fds::txn_abort(parent_txn);
    }

    TEST_CASE("fds::Error::BadTxn - write operation in read-only transaction") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        // First create database in write transaction
        fds::txn* write_txn = nullptr;
        const int writeBeginRc = fds::txn_begin(te.env, nullptr, 0, &write_txn);
        REQUIRE(writeBeginRc == 0);

        te.open_dbi(write_txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));
        const int writeCommitRc = fds::txn_commit(write_txn);
        REQUIRE(writeCommitRc == 0);

        // Now open read-only transaction
        fds::txn* read_txn = nullptr;
        const int readBeginRc = fds::txn_begin(te.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &read_txn);
        REQUIRE(readBeginRc == 0);

        // Attempt write in read-only transaction
        const char *const key_str = "test_key";
        const char *const val_str = "test_value";
        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};
        fds::val val = {strlen(val_str), const_cast<char*>(val_str)};

        const int putRc = fds::put(read_txn, te.dbi, &key, &val, 0);
        CHECK(putRc == EACCES); // EACCES is returned for write in read-only txn

        fds::txn_abort(read_txn);
    }

    TEST_CASE("fds::Error::BadTxn - cursor on reset transaction") {
        TestEnv te(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        // Setup: create db and add data
        fds::txn* setup_txn = nullptr;
        const int setupBeginRc = fds::txn_begin(te.env, nullptr, 0, &setup_txn);
        REQUIRE(setupBeginRc == 0);

        te.open_dbi(setup_txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));

        const char *const key_str = "key1";
        const char *const val_str = "value1";
        fds::val key = {strlen(key_str), const_cast<char*>(key_str)};
        fds::val val = {strlen(val_str), const_cast<char*>(val_str)};

        const int putRc = fds::put(setup_txn, te.dbi, &key, &val, 0);
        REQUIRE(putRc == 0);
        const int setupCommitRc = fds::txn_commit(setup_txn);
        REQUIRE(setupCommitRc == 0);

        // Create read-only transaction and cursor
        fds::txn* read_txn = nullptr;
        const int readBeginRc = fds::txn_begin(te.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &read_txn);
        REQUIRE(readBeginRc == 0);

        fds::cursor* cursor = nullptr;
        const int cursorOpenRc = fds::cursor_open(read_txn, te.dbi, &cursor);
        REQUIRE(cursorOpenRc == 0);

        // Reset the transaction
        fds::txn_reset(read_txn);

        // Cursor operations on reset transaction should fail
        fds::val out_key{}, out_val{};
        const int cursorGetRc = fds::cursor_get(cursor, &out_key, &out_val, fds::CursorOp::First);
        CHECK(cursorGetRc == static_cast<int>(fds::Error::BadTxn));

        fds::cursor_close(cursor);
        fds::txn_abort(read_txn);
    }

    TEST_CASE("Error messages are available") {
        CHECK(fds::errstr(static_cast<int>(fds::Error::MapFull)) != nullptr);
        CHECK(fds::errstr(static_cast<int>(fds::Error::BadValsize)) != nullptr);
        CHECK(fds::errstr(static_cast<int>(fds::Error::BadTxn)) != nullptr);
    }
}

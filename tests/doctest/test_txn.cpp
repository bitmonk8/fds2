/**
 * Tests for LMDB transaction functions:
 * - fds::txn_db
 * - fds::txn_id
 * - fds::txn_reset
 * - fds::txn_renew
 * - nested transactions
 */

#include "doctest.h"
#include "test_utils.h"

#include <cstring>
#include <vector>

constexpr char TEST_DIR[] = "./testdb_txn";
using TestEnv = test_utils::TestEnv<TEST_DIR>;

TEST_CASE("fds::txn_db returns the transaction's environment") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);

    fds::db *const txn_env = fds::txn_db(txn);
    CHECK(txn_env == tenv.env);

    fds::txn_abort(txn);
}

TEST_CASE("fds::txn_db works for read-only transactions") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn) == 0);

    fds::db *const txn_env = fds::txn_db(txn);
    CHECK(txn_env == tenv.env);

    fds::txn_abort(txn);
}

TEST_CASE("fds::txn_id returns unique transaction IDs") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *txn1 = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn1) == 0);
    tenv.open_dbi(txn1);

    const fds::size_t id1 = fds::txn_id(txn1);
    CHECK(id1 > 0);

    char kbuf[] = "key1";
    char dbuf[] = "data1";
    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf), dbuf};

    REQUIRE(fds::put(txn1, tenv.dbi, &key, &data, 0) == 0);
    REQUIRE(fds::txn_commit(txn1) == 0);

    fds::txn *txn2 = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn2) == 0);

    const fds::size_t id2 = fds::txn_id(txn2);
    CHECK(id2 > id1);

    fds::txn_abort(txn2);
}

TEST_CASE("fds::txn_id is consistent within a transaction") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);

    const fds::size_t id_first = fds::txn_id(txn);
    const fds::size_t id_second = fds::txn_id(txn);

    CHECK(id_first == id_second);

    fds::txn_abort(txn);
}

TEST_CASE("fds::txn_reset and fds::txn_renew for read-only transactions") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *write_txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &write_txn) == 0);
    tenv.open_dbi(write_txn);

    char kbuf[] = "test_key";
    char dbuf[] = "test_value";
    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf), dbuf};

    REQUIRE(fds::put(write_txn, tenv.dbi, &key, &data, 0) == 0);
    REQUIRE(fds::txn_commit(write_txn) == 0);

    fds::txn *read_txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &read_txn) == 0);

    fds::val retrieved{};
    REQUIRE(fds::get(read_txn, tenv.dbi, &key, &retrieved) == 0);
    CHECK(std::memcmp(retrieved.mv_data, dbuf, sizeof(dbuf)) == 0);

    fds::txn_reset(read_txn);

    REQUIRE(fds::txn_renew(read_txn) == 0);

    REQUIRE(fds::get(read_txn, tenv.dbi, &key, &retrieved) == 0);
    CHECK(std::memcmp(retrieved.mv_data, dbuf, sizeof(dbuf)) == 0);

    fds::txn_abort(read_txn);
}

TEST_CASE("fds::txn_renew sees updates made after reset") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *write_txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &write_txn) == 0);
    tenv.open_dbi(write_txn);

    char kbuf[] = "key1";
    char dbuf1[] = "value1";
    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf1), dbuf1};

    REQUIRE(fds::put(write_txn, tenv.dbi, &key, &data, 0) == 0);
    REQUIRE(fds::txn_commit(write_txn) == 0);

    fds::txn *read_txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &read_txn) == 0);

    fds::val retrieved{};
    REQUIRE(fds::get(read_txn, tenv.dbi, &key, &retrieved) == 0);
    CHECK(std::memcmp(retrieved.mv_data, dbuf1, sizeof(dbuf1)) == 0);

    fds::txn_reset(read_txn);

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &write_txn) == 0);
    char dbuf2[] = "value2_updated";
    fds::val updatedData = {sizeof(dbuf2), dbuf2};
    REQUIRE(fds::put(write_txn, tenv.dbi, &key, &updatedData, 0) == 0);
    REQUIRE(fds::txn_commit(write_txn) == 0);

    REQUIRE(fds::txn_renew(read_txn) == 0);

    REQUIRE(fds::get(read_txn, tenv.dbi, &key, &retrieved) == 0);
    CHECK(std::memcmp(retrieved.mv_data, dbuf2, sizeof(dbuf2)) == 0);

    fds::txn_abort(read_txn);
}

TEST_CASE("fds::txn_renew fails on write transactions") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);

    const int rc = fds::txn_renew(txn);
    CHECK(rc == EINVAL);

    fds::txn_abort(txn);
}

TEST_CASE("nested transaction shares ID with parent") {
    // LMDB behavior: nested transactions share the same transaction ID
    // as their parent because they operate on the same database version
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *parent = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &parent) == 0);
    const fds::size_t parent_id = fds::txn_id(parent);

    fds::txn *child = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, parent, 0, &child) == 0);
    const fds::size_t child_id = fds::txn_id(child);

    CHECK(child_id == parent_id);

    fds::txn_abort(child);
    fds::txn_abort(parent);
}

TEST_CASE("nested transaction fds::txn_db returns same environment") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *parent = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &parent) == 0);

    fds::txn *child = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, parent, 0, &child) == 0);

    CHECK(fds::txn_db(child) == tenv.env);
    CHECK(fds::txn_db(parent) == tenv.env);

    fds::txn_abort(child);
    fds::txn_abort(parent);
}

TEST_CASE("nested transaction commit makes changes visible to parent") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *parent = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &parent) == 0);
    tenv.open_dbi(parent);

    fds::txn *child = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, parent, 0, &child) == 0);

    char kbuf[] = "nested_key";
    char dbuf[] = "nested_value";
    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf), dbuf};

    REQUIRE(fds::put(child, tenv.dbi, &key, &data, 0) == 0);
    REQUIRE(fds::txn_commit(child) == 0);

    fds::val retrieved{};
    REQUIRE(fds::get(parent, tenv.dbi, &key, &retrieved) == 0);
    CHECK(std::memcmp(retrieved.mv_data, dbuf, sizeof(dbuf)) == 0);

    fds::txn_abort(parent);
}

TEST_CASE("nested transaction abort does not affect parent") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *parent = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &parent) == 0);
    tenv.open_dbi(parent);

    char kbuf1[] = "parent_key";
    char dbuf1[] = "parent_value";
    fds::val key1 = {sizeof(kbuf1), kbuf1};
    fds::val data1 = {sizeof(dbuf1), dbuf1};

    REQUIRE(fds::put(parent, tenv.dbi, &key1, &data1, 0) == 0);

    fds::txn *child = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, parent, 0, &child) == 0);

    char kbuf2[] = "child_key";
    char dbuf2[] = "child_value";
    fds::val key2 = {sizeof(kbuf2), kbuf2};
    fds::val data2 = {sizeof(dbuf2), dbuf2};

    REQUIRE(fds::put(child, tenv.dbi, &key2, &data2, 0) == 0);
    fds::txn_abort(child);

    fds::val retrieved{};
    REQUIRE(fds::get(parent, tenv.dbi, &key1, &retrieved) == 0);
    CHECK(std::memcmp(retrieved.mv_data, dbuf1, sizeof(dbuf1)) == 0);

    CHECK(fds::get(parent, tenv.dbi, &key2, &retrieved) == static_cast<int>(fds::Error::NotFound));

    fds::txn_abort(parent);
}

TEST_CASE("multiple nested transaction levels share same ID") {
    // LMDB behavior: all nested transactions share the same transaction ID
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::txn *t0 = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &t0) == 0);
    tenv.open_dbi(t0);

    fds::txn *t1 = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, t0, 0, &t1) == 0);

    fds::txn *t2 = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, t1, 0, &t2) == 0);

    CHECK(fds::txn_db(t0) == tenv.env);
    CHECK(fds::txn_db(t1) == tenv.env);
    CHECK(fds::txn_db(t2) == tenv.env);

    const fds::size_t id0 = fds::txn_id(t0);
    const fds::size_t id1 = fds::txn_id(t1);
    const fds::size_t id2 = fds::txn_id(t2);

    CHECK(id0 == id1);
    CHECK(id1 == id2);

    fds::txn_abort(t2);
    fds::txn_abort(t1);
    fds::txn_abort(t0);
}

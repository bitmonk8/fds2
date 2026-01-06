/**
 * Tests for LMDB transaction functions:
 * - mdb_txn_env
 * - mdb_txn_id
 * - mdb_txn_reset
 * - mdb_txn_renew
 * - nested transactions
 */

#include "doctest.h"
#include "test_utils.h"

#include <cstring>
#include <vector>

constexpr char TEST_DIR[] = "./testdb_txn";
using TestEnv = test_utils::TestEnv<TEST_DIR>;

TEST_CASE("mdb_txn_env returns the transaction's environment") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    MDB_env *txn_env = mdb_txn_env(txn);
    CHECK(txn_env == tenv.env);

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_txn_env works for read-only transactions") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    MDB_env *txn_env = mdb_txn_env(txn);
    CHECK(txn_env == tenv.env);

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_txn_id returns unique transaction IDs") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *txn1 = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn1) == MDB_SUCCESS);
    tenv.open_dbi(txn1);

    mdb_size_t id1 = mdb_txn_id(txn1);
    CHECK(id1 > 0);

    MDB_val key, data;
    char kbuf[] = "key1";
    char dbuf[] = "data1";
    key.mv_size = sizeof(kbuf);
    key.mv_data = kbuf;
    data.mv_size = sizeof(dbuf);
    data.mv_data = dbuf;

    REQUIRE(mdb_put(txn1, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn1) == MDB_SUCCESS);

    MDB_txn *txn2 = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn2) == MDB_SUCCESS);

    mdb_size_t id2 = mdb_txn_id(txn2);
    CHECK(id2 > id1);

    mdb_txn_abort(txn2);
}

TEST_CASE("mdb_txn_id is consistent within a transaction") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    mdb_size_t id_first = mdb_txn_id(txn);
    mdb_size_t id_second = mdb_txn_id(txn);

    CHECK(id_first == id_second);

    mdb_txn_abort(txn);
}

TEST_CASE("mdb_txn_reset and mdb_txn_renew for read-only transactions") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *write_txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &write_txn) == MDB_SUCCESS);
    tenv.open_dbi(write_txn);

    MDB_val key, data;
    char kbuf[] = "test_key";
    char dbuf[] = "test_value";
    key.mv_size = sizeof(kbuf);
    key.mv_data = kbuf;
    data.mv_size = sizeof(dbuf);
    data.mv_data = dbuf;

    REQUIRE(mdb_put(write_txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(write_txn) == MDB_SUCCESS);

    MDB_txn *read_txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &read_txn) == MDB_SUCCESS);

    MDB_val retrieved{};
    REQUIRE(mdb_get(read_txn, tenv.dbi, &key, &retrieved) == MDB_SUCCESS);
    CHECK(std::memcmp(retrieved.mv_data, dbuf, sizeof(dbuf)) == 0);

    mdb_txn_reset(read_txn);

    REQUIRE(mdb_txn_renew(read_txn) == MDB_SUCCESS);

    REQUIRE(mdb_get(read_txn, tenv.dbi, &key, &retrieved) == MDB_SUCCESS);
    CHECK(std::memcmp(retrieved.mv_data, dbuf, sizeof(dbuf)) == 0);

    mdb_txn_abort(read_txn);
}

TEST_CASE("mdb_txn_renew sees updates made after reset") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *write_txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &write_txn) == MDB_SUCCESS);
    tenv.open_dbi(write_txn);

    MDB_val key, data;
    char kbuf[] = "key1";
    char dbuf1[] = "value1";
    key.mv_size = sizeof(kbuf);
    key.mv_data = kbuf;
    data.mv_size = sizeof(dbuf1);
    data.mv_data = dbuf1;

    REQUIRE(mdb_put(write_txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(write_txn) == MDB_SUCCESS);

    MDB_txn *read_txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &read_txn) == MDB_SUCCESS);

    MDB_val retrieved{};
    REQUIRE(mdb_get(read_txn, tenv.dbi, &key, &retrieved) == MDB_SUCCESS);
    CHECK(std::memcmp(retrieved.mv_data, dbuf1, sizeof(dbuf1)) == 0);

    mdb_txn_reset(read_txn);

    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &write_txn) == MDB_SUCCESS);
    char dbuf2[] = "value2_updated";
    data.mv_size = sizeof(dbuf2);
    data.mv_data = dbuf2;
    REQUIRE(mdb_put(write_txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(write_txn) == MDB_SUCCESS);

    REQUIRE(mdb_txn_renew(read_txn) == MDB_SUCCESS);

    REQUIRE(mdb_get(read_txn, tenv.dbi, &key, &retrieved) == MDB_SUCCESS);
    CHECK(std::memcmp(retrieved.mv_data, dbuf2, sizeof(dbuf2)) == 0);

    mdb_txn_abort(read_txn);
}

TEST_CASE("mdb_txn_renew fails on write transactions") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

    int rc = mdb_txn_renew(txn);
    CHECK(rc == EINVAL);

    mdb_txn_abort(txn);
}

TEST_CASE("nested transaction shares ID with parent") {
    // LMDB behavior: nested transactions share the same transaction ID
    // as their parent because they operate on the same database version
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *parent = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &parent) == MDB_SUCCESS);
    mdb_size_t parent_id = mdb_txn_id(parent);

    MDB_txn *child = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, parent, 0, &child) == MDB_SUCCESS);
    mdb_size_t child_id = mdb_txn_id(child);

    CHECK(child_id == parent_id);

    mdb_txn_abort(child);
    mdb_txn_abort(parent);
}

TEST_CASE("nested transaction mdb_txn_env returns same environment") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *parent = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &parent) == MDB_SUCCESS);

    MDB_txn *child = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, parent, 0, &child) == MDB_SUCCESS);

    CHECK(mdb_txn_env(child) == tenv.env);
    CHECK(mdb_txn_env(parent) == tenv.env);

    mdb_txn_abort(child);
    mdb_txn_abort(parent);
}

TEST_CASE("nested transaction commit makes changes visible to parent") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *parent = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &parent) == MDB_SUCCESS);
    tenv.open_dbi(parent);

    MDB_txn *child = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, parent, 0, &child) == MDB_SUCCESS);

    MDB_val key, data;
    char kbuf[] = "nested_key";
    char dbuf[] = "nested_value";
    key.mv_size = sizeof(kbuf);
    key.mv_data = kbuf;
    data.mv_size = sizeof(dbuf);
    data.mv_data = dbuf;

    REQUIRE(mdb_put(child, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(child) == MDB_SUCCESS);

    MDB_val retrieved{};
    REQUIRE(mdb_get(parent, tenv.dbi, &key, &retrieved) == MDB_SUCCESS);
    CHECK(std::memcmp(retrieved.mv_data, dbuf, sizeof(dbuf)) == 0);

    mdb_txn_abort(parent);
}

TEST_CASE("nested transaction abort does not affect parent") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *parent = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &parent) == MDB_SUCCESS);
    tenv.open_dbi(parent);

    MDB_val key1, data1;
    char kbuf1[] = "parent_key";
    char dbuf1[] = "parent_value";
    key1.mv_size = sizeof(kbuf1);
    key1.mv_data = kbuf1;
    data1.mv_size = sizeof(dbuf1);
    data1.mv_data = dbuf1;

    REQUIRE(mdb_put(parent, tenv.dbi, &key1, &data1, 0) == MDB_SUCCESS);

    MDB_txn *child = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, parent, 0, &child) == MDB_SUCCESS);

    MDB_val key2, data2;
    char kbuf2[] = "child_key";
    char dbuf2[] = "child_value";
    key2.mv_size = sizeof(kbuf2);
    key2.mv_data = kbuf2;
    data2.mv_size = sizeof(dbuf2);
    data2.mv_data = dbuf2;

    REQUIRE(mdb_put(child, tenv.dbi, &key2, &data2, 0) == MDB_SUCCESS);
    mdb_txn_abort(child);

    MDB_val retrieved{};
    REQUIRE(mdb_get(parent, tenv.dbi, &key1, &retrieved) == MDB_SUCCESS);
    CHECK(std::memcmp(retrieved.mv_data, dbuf1, sizeof(dbuf1)) == 0);

    CHECK(mdb_get(parent, tenv.dbi, &key2, &retrieved) == MDB_NOTFOUND);

    mdb_txn_abort(parent);
}

TEST_CASE("multiple nested transaction levels share same ID") {
    // LMDB behavior: all nested transactions share the same transaction ID
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_txn *t0 = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &t0) == MDB_SUCCESS);
    tenv.open_dbi(t0);

    MDB_txn *t1 = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, t0, 0, &t1) == MDB_SUCCESS);

    MDB_txn *t2 = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, t1, 0, &t2) == MDB_SUCCESS);

    CHECK(mdb_txn_env(t0) == tenv.env);
    CHECK(mdb_txn_env(t1) == tenv.env);
    CHECK(mdb_txn_env(t2) == tenv.env);

    mdb_size_t id0 = mdb_txn_id(t0);
    mdb_size_t id1 = mdb_txn_id(t1);
    mdb_size_t id2 = mdb_txn_id(t2);

    CHECK(id0 == id1);
    CHECK(id1 == id2);

    mdb_txn_abort(t2);
    mdb_txn_abort(t1);
    mdb_txn_abort(t0);
}

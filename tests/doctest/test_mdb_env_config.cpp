/**
 * Tests for LMDB environment configuration functions:
 * - mdb_env_info
 * - mdb_env_get_flags / mdb_env_set_flags
 * - mdb_env_get_path
 * - mdb_env_get_fd
 * - mdb_env_get_maxreaders
 * - mdb_env_get_maxkeysize
 * - mdb_env_set_userctx / mdb_env_get_userctx
 */

#include "doctest.h"
#include "test_utils.h"

#include <cstring>

#ifdef _WIN32
#include <io.h>
#else
#include <unistd.h>
#endif

constexpr char TEST_DIR[] = "./testdb_env_config";
using TestEnv = test_utils::TestEnv<TEST_DIR>;

TEST_CASE("mdb_env_info returns valid environment information") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 126);

    MDB_envinfo info;
    REQUIRE(mdb_env_info(tenv.env, &info) == MDB_SUCCESS);

    CHECK(info.me_mapsize == test_utils::DEFAULT_MAP_SIZE);
    CHECK(info.me_maxreaders == 126);
    CHECK(info.me_numreaders >= 0);
    CHECK(info.me_last_txnid >= 0);
}

TEST_CASE("mdb_env_info tracks transaction ID after writes") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    MDB_envinfo info_before;
    REQUIRE(mdb_env_info(tenv.env, &info_before) == MDB_SUCCESS);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn);

    MDB_val key, data;
    char kbuf[] = "test_key";
    char dbuf[] = "test_data";
    key.mv_size = sizeof(kbuf);
    key.mv_data = kbuf;
    data.mv_size = sizeof(dbuf);
    data.mv_data = dbuf;

    REQUIRE(mdb_put(txn, tenv.dbi, &key, &data, 0) == MDB_SUCCESS);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    MDB_envinfo info_after;
    REQUIRE(mdb_env_info(tenv.env, &info_after) == MDB_SUCCESS);

    CHECK(info_after.me_last_txnid > info_before.me_last_txnid);
}

TEST_CASE("mdb_env_get_flags returns environment flags") {
    unsigned int open_flags = MDB_FIXEDMAP | MDB_NOSYNC;
    TestEnv tenv(0, open_flags, test_utils::DEFAULT_MAP_SIZE, 1);

    unsigned int flags = 0;
    REQUIRE(mdb_env_get_flags(tenv.env, &flags) == MDB_SUCCESS);

    CHECK((flags & MDB_NOSYNC) != 0);
}

TEST_CASE("mdb_env_set_flags enables and disables runtime flags") {
    TestEnv tenv(0, MDB_FIXEDMAP, test_utils::DEFAULT_MAP_SIZE, 1);

    unsigned int flags = 0;
    REQUIRE(mdb_env_get_flags(tenv.env, &flags) == MDB_SUCCESS);
    unsigned int nosync_initial = flags & MDB_NOSYNC;

    REQUIRE(mdb_env_set_flags(tenv.env, MDB_NOSYNC, 1) == MDB_SUCCESS);

    REQUIRE(mdb_env_get_flags(tenv.env, &flags) == MDB_SUCCESS);
    CHECK((flags & MDB_NOSYNC) != 0);

    REQUIRE(mdb_env_set_flags(tenv.env, MDB_NOSYNC, 0) == MDB_SUCCESS);

    REQUIRE(mdb_env_get_flags(tenv.env, &flags) == MDB_SUCCESS);
    CHECK((flags & MDB_NOSYNC) == 0);

    (void)nosync_initial;
}

TEST_CASE("mdb_env_set_flags rejects non-changeable flags") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    int rc = mdb_env_set_flags(tenv.env, MDB_RDONLY, 1);
    CHECK(rc == EINVAL);
}

TEST_CASE("mdb_env_get_path returns environment path") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    const char *path = nullptr;
    REQUIRE(mdb_env_get_path(tenv.env, &path) == MDB_SUCCESS);
    REQUIRE(path != nullptr);

    CHECK(std::strstr(path, "testdb_env_config") != nullptr);
}

TEST_CASE("mdb_env_get_fd returns valid file descriptor") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    mdb_filehandle_t fd;
    REQUIRE(mdb_env_get_fd(tenv.env, &fd) == MDB_SUCCESS);

#ifdef _WIN32
    CHECK(fd != INVALID_HANDLE_VALUE);
#else
    CHECK(fd >= 0);
#endif
}

TEST_CASE("mdb_env_get_maxreaders returns configured value") {
    constexpr unsigned int expected_readers = 42;
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, expected_readers);

    unsigned int readers = 0;
    REQUIRE(mdb_env_get_maxreaders(tenv.env, &readers) == MDB_SUCCESS);

    CHECK(readers == expected_readers);
}

TEST_CASE("mdb_env_get_maxkeysize returns positive value") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    int maxkeysize = mdb_env_get_maxkeysize(tenv.env);

    CHECK(maxkeysize > 0);
    CHECK(maxkeysize <= 511);
}

TEST_CASE("mdb_env_set_userctx and mdb_env_get_userctx roundtrip") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 1);

    void *initial_ctx = mdb_env_get_userctx(tenv.env);
    CHECK(initial_ctx == nullptr);

    int user_data = 12345;
    REQUIRE(mdb_env_set_userctx(tenv.env, &user_data) == MDB_SUCCESS);

    void *retrieved_ctx = mdb_env_get_userctx(tenv.env);
    CHECK(retrieved_ctx == &user_data);
    CHECK(*static_cast<int *>(retrieved_ctx) == 12345);

    REQUIRE(mdb_env_set_userctx(tenv.env, nullptr) == MDB_SUCCESS);
    CHECK(mdb_env_get_userctx(tenv.env) == nullptr);
}

TEST_CASE("mdb_env_info tracks reader count") {
    TestEnv tenv(0, MDB_FIXEDMAP | MDB_NOSYNC, test_utils::DEFAULT_MAP_SIZE, 4);

    MDB_envinfo info{};
    REQUIRE(mdb_env_info(tenv.env, &info) == MDB_SUCCESS);
    unsigned int readers_before = info.me_numreaders;

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    REQUIRE(mdb_env_info(tenv.env, &info) == MDB_SUCCESS);
    CHECK(info.me_numreaders >= readers_before);

    mdb_txn_abort(txn);
}

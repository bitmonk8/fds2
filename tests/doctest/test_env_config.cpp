/**
 * Tests for FDS environment configuration functions:
 * - fds::db_info
 * - fds::db_get_flags / fds::db_set_flags
 * - fds::db_get_path
 * - fds::db_get_fd
 * - fds::db_get_max_readers
 * - fds::db_get_max_keysize
 * - fds::db_set_userctx / fds::db_get_userctx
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

TEST_CASE("fds::db_info returns valid environment information") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 126);

    fds::dbinfo info;
    REQUIRE(fds::db_info(tenv.env, &info) == 0);

    CHECK(info.me_mapsize == test_utils::DEFAULT_MAP_SIZE);
    CHECK(info.me_maxreaders == 126);
    CHECK(info.me_numreaders >= 0);
    CHECK(info.me_last_txnid >= 0);
}

TEST_CASE("fds::db_info tracks transaction ID after writes") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::dbinfo info_before{};
    REQUIRE(fds::db_info(tenv.env, &info_before) == 0);

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn);

    char kbuf[] = "test_key";
    char dbuf[] = "test_data";
    fds::val key = {sizeof(kbuf), kbuf};
    fds::val data = {sizeof(dbuf), dbuf};

    REQUIRE(fds::put(txn, tenv.dbi, &key, &data, 0) == 0);
    REQUIRE(fds::txn_commit(txn) == 0);

    fds::dbinfo info_after{};
    REQUIRE(fds::db_info(tenv.env, &info_after) == 0);

    CHECK(info_after.me_last_txnid > info_before.me_last_txnid);
}

TEST_CASE("fds::db_get_flags returns environment flags") {
    constexpr unsigned int open_flags = static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync);
    TestEnv tenv(0, open_flags, test_utils::DEFAULT_MAP_SIZE, 1);

    unsigned int flags = 0;
    REQUIRE(fds::db_get_flags(tenv.env, &flags) == 0);

    CHECK((flags & static_cast<unsigned>(fds::DbFlags::NoSync)) != 0);
}

TEST_CASE("fds::db_set_flags enables and disables runtime flags") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE, 1);

    unsigned int flags = 0;
    REQUIRE(fds::db_get_flags(tenv.env, &flags) == 0);
    const unsigned int nosync_initial = flags & static_cast<unsigned>(fds::DbFlags::NoSync);

    REQUIRE(fds::db_set_flags(tenv.env, static_cast<unsigned>(fds::DbFlags::NoSync), 1) == 0);

    REQUIRE(fds::db_get_flags(tenv.env, &flags) == 0);
    CHECK((flags & static_cast<unsigned>(fds::DbFlags::NoSync)) != 0);

    REQUIRE(fds::db_set_flags(tenv.env, static_cast<unsigned>(fds::DbFlags::NoSync), 0) == 0);

    REQUIRE(fds::db_get_flags(tenv.env, &flags) == 0);
    CHECK((flags & static_cast<unsigned>(fds::DbFlags::NoSync)) == 0);

    (void)nosync_initial;
}

TEST_CASE("fds::db_set_flags rejects non-changeable flags") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    const int rc = fds::db_set_flags(tenv.env, static_cast<unsigned>(fds::DbFlags::RdOnly), 1);
    CHECK(rc == EINVAL);
}

TEST_CASE("fds::db_get_path returns environment path") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    const char *path = nullptr;
    REQUIRE(fds::db_get_path(tenv.env, &path) == 0);
    REQUIRE(path != nullptr);

    CHECK(std::strstr(path, "testdb_env_config") != nullptr);
}

TEST_CASE("fds::db_get_fd returns valid file descriptor") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    fds::filehandle_t fd;
    REQUIRE(fds::db_get_fd(tenv.env, &fd) == 0);

#ifdef _WIN32
    CHECK(fd != INVALID_HANDLE_VALUE);
#else
    CHECK(fd >= 0);
#endif
}

TEST_CASE("fds::db_get_max_readers returns configured value") {
    constexpr unsigned int expected_readers = 42;
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, expected_readers);

    unsigned int readers = 0;
    REQUIRE(fds::db_get_max_readers(tenv.env, &readers) == 0);

    CHECK(readers == expected_readers);
}

TEST_CASE("fds::db_get_max_keysize returns positive value") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    const int maxkeysize = fds::db_get_max_keysize(tenv.env);

    // Max key size is computed at runtime from page size (approx pagesize/4)
    // For default 4096 byte pages, this is approximately 1982 bytes
    CHECK(maxkeysize > 0);
    CHECK(maxkeysize > 511);  // Now computed, not hardcoded to 511
}

TEST_CASE("fds::db_set_userctx and fds::db_get_userctx roundtrip") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 1);

    void *const initial_ctx = fds::db_get_userctx(tenv.env);
    CHECK(initial_ctx == nullptr);

    int user_data = 12345;
    REQUIRE(fds::db_set_userctx(tenv.env, &user_data) == 0);

    void *const retrieved_ctx = fds::db_get_userctx(tenv.env);
    CHECK(retrieved_ctx == &user_data);
    CHECK(*static_cast<int *>(retrieved_ctx) == 12345);

    REQUIRE(fds::db_set_userctx(tenv.env, nullptr) == 0);
    CHECK(fds::db_get_userctx(tenv.env) == nullptr);
}

TEST_CASE("fds::db_info tracks reader count") {
    TestEnv tenv(0, static_cast<unsigned>(fds::DbFlags::FixedMap | fds::DbFlags::NoSync), test_utils::DEFAULT_MAP_SIZE, 4);

    fds::dbinfo info{};
    REQUIRE(fds::db_info(tenv.env, &info) == 0);
    const unsigned int readers_before = info.me_numreaders;

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn) == 0);

    REQUIRE(fds::db_info(tenv.env, &info) == 0);
    CHECK(info.me_numreaders >= readers_before);

    fds::txn_abort(txn);
}

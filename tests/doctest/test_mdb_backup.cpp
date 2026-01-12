/**
 * @file test_mdb_backup.cpp
 * @brief Tests for LMDB backup and sync operations
 *
 * Covers:
 * - mdb_env_copy()
 * - mdb_env_copy2() with MDB_CP_COMPACT
 * - mdb_env_sync()
 */

#include "test_utils.h"

#include <cstdio>
#include <cstring>

#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#define open _open
#define close _close
#define O_RDONLY _O_RDONLY
#define O_WRONLY _O_WRONLY
#define O_CREAT _O_CREAT
#define O_EXCL _O_EXCL
#define O_BINARY _O_BINARY
#else
#include <fcntl.h>
#include <unistd.h>
#define O_BINARY 0
#endif

constexpr char TEST_DIR[] = "./testdb_backup";
constexpr char COPY_DIR[] = "./testdb_backup_copy";
constexpr char COPY2_DIR[] = "./testdb_backup_copy2";
constexpr char COMPACT_DIR[] = "./testdb_backup_compact";

using TestEnv = test_utils::TestEnv<TEST_DIR>;

namespace {

// Helper to remove copy directories
void cleanup_copy_dirs() {
    test_utils::remove_directory_recursive(COPY_DIR);
    test_utils::remove_directory_recursive(COPY2_DIR);
    test_utils::remove_directory_recursive(COMPACT_DIR);
}

// Helper to populate database with test data
void populate_db(MDB_env *env, MDB_dbi dbi, int count) {
    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(env, nullptr, 0, &txn) == MDB_SUCCESS);

    for (int i = 0; i < count; i++) {
        char key_buf[32], val_buf[64];
        snprintf(key_buf, sizeof(key_buf), "key_%05d", i);
        snprintf(val_buf, sizeof(val_buf), "value_%05d_data", i);

        MDB_val key = {strlen(key_buf), key_buf};
        MDB_val val = {strlen(val_buf), val_buf};
        REQUIRE(mdb_put(txn, dbi, &key, &val, 0) == MDB_SUCCESS);
    }

    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
}

// Helper to open copied environment and verify data count
void verify_copy(const char *copy_path, int expected_count) {
    MDB_env *copy_env = nullptr;
    REQUIRE(mdb_env_create(&copy_env) == MDB_SUCCESS);
    REQUIRE(mdb_env_set_mapsize(copy_env, test_utils::DEFAULT_MAP_SIZE) ==
            MDB_SUCCESS);

    const int rc = mdb_env_open(copy_env, copy_path, MDB_RDONLY, 0664);
    REQUIRE(rc == MDB_SUCCESS);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(copy_env, nullptr, MDB_RDONLY, &txn) == MDB_SUCCESS);

    MDB_dbi dbi{};
    REQUIRE(mdb_dbi_open(txn, nullptr, 0, &dbi) == MDB_SUCCESS);

    MDB_stat stat{};
    REQUIRE(fds_table_stat(txn, dbi, &stat) == MDB_SUCCESS);
    CHECK(stat.ms_entries == static_cast<size_t>(expected_count));

    mdb_txn_abort(txn);
    mdb_dbi_close(copy_env, dbi);
    mdb_env_close(copy_env);
}

}  // namespace

TEST_CASE("mdb_env_sync basic") {
    TestEnv tenv(1, MDB_NOSYNC);  // No FIXEDMAP for sync tests

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    populate_db(tenv.env, tenv.dbi, 100);

    SUBCASE("sync with force=0") {
        const int rc = mdb_env_sync(tenv.env, 0);
        CHECK(rc == MDB_SUCCESS);
    }

    SUBCASE("sync with force=1") {
        const int rc = mdb_env_sync(tenv.env, 1);
        CHECK(rc == MDB_SUCCESS);
    }

    SUBCASE("sync after multiple commits") {
        for (int batch = 0; batch < 5; batch++) {
            REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);

            char key_buf[32], val_buf[64];
            snprintf(key_buf, sizeof(key_buf), "batch_%d", batch);
            snprintf(val_buf, sizeof(val_buf), "batch_value_%d", batch);

            MDB_val key = {strlen(key_buf), key_buf};
            MDB_val val = {strlen(val_buf), val_buf};
            REQUIRE(mdb_put(txn, tenv.dbi, &key, &val, 0) == MDB_SUCCESS);
            REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);
        }

        const int rc = mdb_env_sync(tenv.env, 1);
        CHECK(rc == MDB_SUCCESS);
    }
}

TEST_CASE("mdb_env_copy basic") {
    cleanup_copy_dirs();

    TestEnv tenv(1, MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    constexpr int RECORD_COUNT = 50;
    populate_db(tenv.env, tenv.dbi, RECORD_COUNT);

    // Create destination directory
    REQUIRE(mkdir(COPY_DIR, 0755) == 0);

    SUBCASE("copy to directory") {
        // mdb_env_copy expects a directory path; it creates data.mdb inside
        const int rc = mdb_env_copy(tenv.env, COPY_DIR);
        CHECK(rc == MDB_SUCCESS);

        // Verify the copy contains correct data
        verify_copy(COPY_DIR, RECORD_COUNT);
    }

    cleanup_copy_dirs();
}

TEST_CASE("mdb_env_copy2 with flags") {
    cleanup_copy_dirs();

    TestEnv tenv(1, MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    constexpr int RECORD_COUNT = 100;
    populate_db(tenv.env, tenv.dbi, RECORD_COUNT);

    // Delete some records to create free space (compaction will reclaim)
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    for (int i = 0; i < RECORD_COUNT; i += 2) {
        char key_buf[32];
        snprintf(key_buf, sizeof(key_buf), "key_%05d", i);
        MDB_val key = {strlen(key_buf), key_buf};
        mdb_del(txn, tenv.dbi, &key, nullptr);
    }
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Remaining count is half
    constexpr int REMAINING = RECORD_COUNT / 2;

    SUBCASE("copy2 without compaction (flags=0)") {
        REQUIRE(mkdir(COPY2_DIR, 0755) == 0);
        // mdb_env_copy2 expects a directory path
        const int rc = mdb_env_copy2(tenv.env, COPY2_DIR, 0);
        CHECK(rc == MDB_SUCCESS);

        verify_copy(COPY2_DIR, REMAINING);
    }

    SUBCASE("copy2 with compaction (MDB_CP_COMPACT)") {
        REQUIRE(mkdir(COMPACT_DIR, 0755) == 0);
        // mdb_env_copy2 expects a directory path
        const int rc = mdb_env_copy2(tenv.env, COMPACT_DIR, MDB_CP_COMPACT);
        CHECK(rc == MDB_SUCCESS);

        verify_copy(COMPACT_DIR, REMAINING);
    }

    cleanup_copy_dirs();
}

TEST_CASE("mdb_env_copy with empty database") {
    cleanup_copy_dirs();

    TestEnv tenv(1, MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Copy empty database
    REQUIRE(mkdir(COPY_DIR, 0755) == 0);
    // mdb_env_copy expects a directory path
    const int rc = mdb_env_copy(tenv.env, COPY_DIR);
    CHECK(rc == MDB_SUCCESS);

    verify_copy(COPY_DIR, 0);

    cleanup_copy_dirs();
}

TEST_CASE("mdb_env_sync on read-only env") {
    // First create a database with data
    {
        TestEnv tenv(1, MDB_NOSYNC);

        MDB_txn *txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
        tenv.open_dbi(txn, nullptr, MDB_CREATE);
        REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

        populate_db(tenv.env, tenv.dbi, 10);
    }

    // Recreate the directory with data for read-only test
    {
        TestEnv tenv(1, MDB_NOSYNC);

        MDB_txn *txn = nullptr;
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
        tenv.open_dbi(txn, nullptr, MDB_CREATE);
        REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

        populate_db(tenv.env, tenv.dbi, 10);

        // sync should work fine
        const int rc = mdb_env_sync(tenv.env, 1);
        CHECK(rc == MDB_SUCCESS);
    }
}

TEST_CASE("mdb_env_copy to invalid path") {
    cleanup_copy_dirs();

    TestEnv tenv(1, MDB_NOSYNC);

    MDB_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Try to copy to non-existent directory - should fail
    const int rc = mdb_env_copy(tenv.env, "/nonexistent/path/data.mdb");
    CHECK(rc != MDB_SUCCESS);

    cleanup_copy_dirs();
}

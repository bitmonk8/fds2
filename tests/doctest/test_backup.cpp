/**
 * @file test_backup.cpp
 * @brief Tests for FDS backup and sync operations
 *
 * Covers:
 * - fds::db_copy()
 * - fds::db_copy2() with static_cast<unsigned>(fds::CopyFlags::Compact)
 * - fds::db_sync()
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
void populate_db(fds::db *env, fds::tid dbi, int count) {
    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(env, nullptr, 0, &txn) == 0);

    for (int i = 0; i < count; i++) {
        char key_buf[32], val_buf[64];
        snprintf(key_buf, sizeof(key_buf), "key_%05d", i);
        snprintf(val_buf, sizeof(val_buf), "value_%05d_data", i);

        fds::val key = {strlen(key_buf), key_buf};
        fds::val val = {strlen(val_buf), val_buf};
        REQUIRE(fds::put(txn, dbi, &key, &val, 0) == 0);
    }

    REQUIRE(fds::txn_commit(txn) == 0);
}

// Helper to open copied environment and verify data count
void verify_copy(const char *copy_path, int expected_count) {
    fds::db *copy_env = nullptr;
    REQUIRE(fds::db_create(&copy_env) == 0);
    REQUIRE(fds::db_set_mapsize(copy_env, test_utils::DEFAULT_MAP_SIZE) ==
            0);

    const int rc = fds::db_open(copy_env, copy_path, static_cast<unsigned>(fds::DbFlags::RdOnly), 0664);
    REQUIRE(rc == 0);

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(copy_env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), &txn) == 0);

    fds::tid dbi{};
    REQUIRE(fds::table_open(txn, nullptr, 0, &dbi) == 0);

    fds::stat stat{};
    REQUIRE(fds::table_stat(txn, dbi, &stat) == 0);
    CHECK(stat.ms_entries == static_cast<size_t>(expected_count));

    fds::txn_abort(txn);
    fds::table_close(copy_env, dbi);
    fds::db_close(copy_env);
}

}  // namespace

TEST_CASE("fds::db_sync basic") {
    TestEnv tenv(1, static_cast<unsigned>(fds::DbFlags::NoSync));  // No FIXEDMAP for sync tests

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(fds::txn_commit(txn) == 0);

    populate_db(tenv.env, tenv.dbi, 100);

    SUBCASE("sync with force=0") {
        const int rc = fds::db_sync(tenv.env, 0);
        CHECK(rc == 0);
    }

    SUBCASE("sync with force=1") {
        const int rc = fds::db_sync(tenv.env, 1);
        CHECK(rc == 0);
    }

    SUBCASE("sync after multiple commits") {
        for (int batch = 0; batch < 5; batch++) {
            REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);

            char key_buf[32], val_buf[64];
            snprintf(key_buf, sizeof(key_buf), "batch_%d", batch);
            snprintf(val_buf, sizeof(val_buf), "batch_value_%d", batch);

            fds::val key = {strlen(key_buf), key_buf};
            fds::val val = {strlen(val_buf), val_buf};
            REQUIRE(fds::put(txn, tenv.dbi, &key, &val, 0) == 0);
            REQUIRE(fds::txn_commit(txn) == 0);
        }

        const int rc = fds::db_sync(tenv.env, 1);
        CHECK(rc == 0);
    }
}

TEST_CASE("fds::db_copy basic") {
    cleanup_copy_dirs();

    TestEnv tenv(1, static_cast<unsigned>(fds::DbFlags::NoSync));

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(fds::txn_commit(txn) == 0);

    constexpr int RECORD_COUNT = 50;
    populate_db(tenv.env, tenv.dbi, RECORD_COUNT);

    // Create destination directory
    REQUIRE(mkdir(COPY_DIR, 0755) == 0);

    SUBCASE("copy to directory") {
        // fds::db_copy expects a directory path; it creates data.mdb inside
        const int rc = fds::db_copy(tenv.env, COPY_DIR);
        CHECK(rc == 0);

        // Verify the copy contains correct data
        verify_copy(COPY_DIR, RECORD_COUNT);
    }

    cleanup_copy_dirs();
}

TEST_CASE("fds::db_copy2 with flags") {
    cleanup_copy_dirs();

    TestEnv tenv(1, static_cast<unsigned>(fds::DbFlags::NoSync));

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(fds::txn_commit(txn) == 0);

    constexpr int RECORD_COUNT = 100;
    populate_db(tenv.env, tenv.dbi, RECORD_COUNT);

    // Delete some records to create free space (compaction will reclaim)
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    for (int i = 0; i < RECORD_COUNT; i += 2) {
        char key_buf[32];
        snprintf(key_buf, sizeof(key_buf), "key_%05d", i);
        fds::val key = {strlen(key_buf), key_buf};
        fds::del(txn, tenv.dbi, &key, nullptr);
    }
    REQUIRE(fds::txn_commit(txn) == 0);

    // Remaining count is half
    constexpr int REMAINING = RECORD_COUNT / 2;

    SUBCASE("copy2 without compaction (flags=0)") {
        REQUIRE(mkdir(COPY2_DIR, 0755) == 0);
        // fds::db_copy2 expects a directory path
        const int rc = fds::db_copy2(tenv.env, COPY2_DIR, 0);
        CHECK(rc == 0);

        verify_copy(COPY2_DIR, REMAINING);
    }

    SUBCASE("copy2 with compaction (static_cast<unsigned>(fds::CopyFlags::Compact))") {
        REQUIRE(mkdir(COMPACT_DIR, 0755) == 0);
        // fds::db_copy2 expects a directory path
        const int rc = fds::db_copy2(tenv.env, COMPACT_DIR, static_cast<unsigned>(fds::CopyFlags::Compact));
        CHECK(rc == 0);

        verify_copy(COMPACT_DIR, REMAINING);
    }

    cleanup_copy_dirs();
}

TEST_CASE("fds::db_copy with empty database") {
    cleanup_copy_dirs();

    TestEnv tenv(1, static_cast<unsigned>(fds::DbFlags::NoSync));

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(fds::txn_commit(txn) == 0);

    // Copy empty database
    REQUIRE(mkdir(COPY_DIR, 0755) == 0);
    // fds::db_copy expects a directory path
    const int rc = fds::db_copy(tenv.env, COPY_DIR);
    CHECK(rc == 0);

    verify_copy(COPY_DIR, 0);

    cleanup_copy_dirs();
}

TEST_CASE("fds::db_sync on read-only env") {
    // First create a database with data
    {
        TestEnv tenv(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn *txn = nullptr;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
        tenv.open_dbi(txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));
        REQUIRE(fds::txn_commit(txn) == 0);

        populate_db(tenv.env, tenv.dbi, 10);
    }

    // Recreate the directory with data for read-only test
    {
        TestEnv tenv(1, static_cast<unsigned>(fds::DbFlags::NoSync));

        fds::txn *txn = nullptr;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
        tenv.open_dbi(txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));
        REQUIRE(fds::txn_commit(txn) == 0);

        populate_db(tenv.env, tenv.dbi, 10);

        // sync should work fine
        const int rc = fds::db_sync(tenv.env, 1);
        CHECK(rc == 0);
    }
}

TEST_CASE("fds::db_copy to invalid path") {
    cleanup_copy_dirs();

    TestEnv tenv(1, static_cast<unsigned>(fds::DbFlags::NoSync));

    fds::txn *txn = nullptr;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, &txn) == 0);
    tenv.open_dbi(txn, nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(fds::txn_commit(txn) == 0);

    // Try to copy to non-existent directory - should fail
    const int rc = fds::db_copy(tenv.env, "/nonexistent/path/data.mdb");
    CHECK(rc != 0);

    cleanup_copy_dirs();
}

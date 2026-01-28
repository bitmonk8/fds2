/* test_subdbs.cpp - doctest conversion of mtest2.c
 * Tests: named sub-databases with fds::TableFlags::Create flag, fds::db_set_max_tables() option,
 * cursor navigation in sub-databases.
 */
#include "test_utils.h"

namespace {

// Unique test directory for this file
constexpr char TEST_DIR[] = "./testdb_subdbs";

// TestEnv instantiation for this test file
using TestEnv = test_utils::TestEnv<TEST_DIR>;

}  // namespace

TEST_CASE("Named sub-database creation with static_cast<unsigned>(fds::TableFlags::Create)") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, static_cast<unsigned>(fds::DbFlags::FixedMap),
                 test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id1", static_cast<unsigned>(fds::TableFlags::Create));

    // Verify we can put data in the named database
    char kbuf[] = "testkey";
    char dbuf[] = "testdata";
    fds::val key = {strlen(kbuf) + 1, kbuf};
    fds::val data = {strlen(dbuf) + 1, dbuf};

    REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    REQUIRE(txn.commit() == 0);

    // Verify data persists
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::val rdata{};
    REQUIRE(fds::get(txn.internal_ptr(), tenv.dbi, &key, &rdata) == 0);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "testdata") == 0);
    txn.abort();
}

TEST_CASE("Opening sub-database without static_cast<unsigned>(fds::TableFlags::Create) fails") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, static_cast<unsigned>(fds::DbFlags::FixedMap),
                 test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn_handle txn;
    fds::tid dbi = 0;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);

    // Try to open non-existent database without static_cast<unsigned>(fds::TableFlags::Create)
    const int rc = fds::table_open(txn.internal_ptr(), "nonexistent", 0, &dbi);
    CHECK(rc == static_cast<int>(fds::Error::NotFound));

    txn.abort();
}

TEST_CASE("Put with static_cast<unsigned>(fds::WriteFlags::NoOverwrite) in named sub-database") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, static_cast<unsigned>(fds::DbFlags::FixedMap),
                 test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id1", static_cast<unsigned>(fds::TableFlags::Create));

    srand(test_utils::FIXED_SEED);
    const int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    char sval[32] = "";
    int duplicates = 0;

    fds::val key = {sizeof(int), sval};
    fds::val data{};

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int rc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoOverwrite));
        if (rc == static_cast<int>(fds::Error::KeyExist)) {
            duplicates++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(rc == 0);
        }
    }

    REQUIRE(txn.commit() == 0);

    // Verify entry count in the named sub-database
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    fds::stat mst;
    REQUIRE(fds::table_stat(txn.internal_ptr(), tenv.dbi, &mst) == 0);
    CHECK(mst.ms_entries == static_cast<size_t>(count - duplicates));
    txn.abort();

    free(values);
}

TEST_CASE("Cursor forward navigation (CursorOp::Next) in named sub-database") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, static_cast<unsigned>(fds::DbFlags::FixedMap),
                 test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id1", static_cast<unsigned>(fds::TableFlags::Create));

    char kbuf[32];
    char dbuf[64];

    for (int i = 0; i < 100; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        fds::val key = {strlen(kbuf) + 1, kbuf};
        fds::val data = {strlen(dbuf) + 1, dbuf};
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(txn.commit() == 0);

    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    fds::val key{};
    fds::val data{};
    int entry_count = 0;
    int rc = 0;
    while ((rc = cursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
        entry_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(entry_count == 100);

    cursor.close();
    txn.abort();
}

TEST_CASE("Cursor backward navigation (CursorOp::Prev) in named sub-database") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, static_cast<unsigned>(fds::DbFlags::FixedMap),
                 test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id1", static_cast<unsigned>(fds::TableFlags::Create));

    char kbuf[32];
    char dbuf[64];

    for (int i = 0; i < 50; i++) {
        snprintf(kbuf, sizeof(kbuf), "key%03d", i);
        snprintf(dbuf, sizeof(dbuf), "data%03d", i);
        fds::val key = {strlen(kbuf) + 1, kbuf};
        fds::val data = {strlen(dbuf) + 1, dbuf};
        REQUIRE(fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, 0) == 0);
    }
    REQUIRE(txn.commit() == 0);

    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    fds::cursor_handle cursor;
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    // Start from end (CursorOp::Last) and navigate backwards
    fds::val key{};
    fds::val data{};
    const int lastRc = cursor.get(&key, &data, fds::CursorOp::Last);
    REQUIRE(lastRc == 0);

    int entry_count = 1;  // Count the LAST entry
    int rc = 0;
    while ((rc = cursor.get(&key, &data, fds::CursorOp::Prev)) == 0) {
        entry_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(entry_count == 50);

    cursor.close();
    txn.abort();
}

TEST_CASE("Deletion in named sub-database") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, static_cast<unsigned>(fds::DbFlags::FixedMap),
                 test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn_handle txn;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id1", static_cast<unsigned>(fds::TableFlags::Create));

    srand(test_utils::FIXED_SEED);
    const int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    char sval[32] = "";
    int duplicateCount = 0;

    fds::val key = {sizeof(int), sval};
    fds::val data{};

    // Insert values
    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int rc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoOverwrite));
        if (rc == static_cast<int>(fds::Error::KeyExist)) {
            duplicateCount++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(rc == 0);
        }
    }
    (void)duplicateCount;
    REQUIRE(txn.commit() == 0);

    // Random deletion pattern (matching mtest2.c)
    srand(test_utils::FIXED_SEED + 1);
    int deleted = 0;
    fds::val delKey = {sizeof(int), sval};
    for (int i = count - 1; i > -1; i -= (rand() % 5) + 1) {
        deleted++;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
        snprintf(sval, sizeof(sval), "%03x ", values[i]);

        const int rc = fds::del(txn.internal_ptr(), tenv.dbi, &delKey, nullptr);
        if (rc == static_cast<int>(fds::Error::NotFound)) {
            deleted--;
            txn.abort();
        } else {
            REQUIRE(rc == 0);
            REQUIRE(txn.commit() == 0);
        }
    }

    CHECK(deleted > 0);

    free(values);
}

TEST_CASE("Multiple named sub-databases") {
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, static_cast<unsigned>(fds::DbFlags::FixedMap),
                 test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn_handle txn;
    fds::tid dbi1 = 0, dbi2 = 0, dbi3 = 0;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);

    // Open multiple named databases
    REQUIRE(fds::table_open(txn.internal_ptr(), "db1", static_cast<unsigned>(fds::TableFlags::Create), &dbi1) == 0);
    REQUIRE(fds::table_open(txn.internal_ptr(), "db2", static_cast<unsigned>(fds::TableFlags::Create), &dbi2) == 0);
    REQUIRE(fds::table_open(txn.internal_ptr(), "db3", static_cast<unsigned>(fds::TableFlags::Create), &dbi3) == 0);

    // Put different data in each
    char kbuf[] = "key";
    fds::val key = {strlen(kbuf) + 1, kbuf};

    char dbuf1[] = "data_from_db1";
    fds::val data1 = {strlen(dbuf1) + 1, dbuf1};
    REQUIRE(fds::put(txn.internal_ptr(), dbi1, &key, &data1, 0) == 0);

    char dbuf2[] = "data_from_db2";
    fds::val data2 = {strlen(dbuf2) + 1, dbuf2};
    REQUIRE(fds::put(txn.internal_ptr(), dbi2, &key, &data2, 0) == 0);

    char dbuf3[] = "data_from_db3";
    fds::val data3 = {strlen(dbuf3) + 1, dbuf3};
    REQUIRE(fds::put(txn.internal_ptr(), dbi3, &key, &data3, 0) == 0);

    REQUIRE(txn.commit() == 0);

    // Verify each database has its own data
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);

    fds::val rdata{};
    REQUIRE(fds::get(txn.internal_ptr(), dbi1, &key, &rdata) == 0);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "data_from_db1") == 0);

    REQUIRE(fds::get(txn.internal_ptr(), dbi2, &key, &rdata) == 0);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "data_from_db2") == 0);

    REQUIRE(fds::get(txn.internal_ptr(), dbi3, &key, &rdata) == 0);
    CHECK(strcmp(static_cast<char *>(rdata.mv_data), "data_from_db3") == 0);

    txn.abort();

    // Cleanup additional dbis
    fds::table_close(tenv.env, dbi1);
    fds::table_close(tenv.env, dbi2);
    fds::table_close(tenv.env, dbi3);
    tenv.dbi = 0;  // Prevent double-close in destructor
}

TEST_CASE("FDS_MAXDBS limit enforcement") {
    TestEnv tenv(2, static_cast<unsigned>(fds::DbFlags::FixedMap), test_utils::DEFAULT_MAP_SIZE,
                 1);  // Only allow 2 named databases
    fds::txn_handle txn;
    fds::tid dbi1 = 0, dbi2 = 0, dbi3 = 0;

    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);

    // First two should succeed
    REQUIRE(fds::table_open(txn.internal_ptr(), "db1", static_cast<unsigned>(fds::TableFlags::Create), &dbi1) == 0);
    REQUIRE(fds::table_open(txn.internal_ptr(), "db2", static_cast<unsigned>(fds::TableFlags::Create), &dbi2) == 0);

    // Third should fail with fds::Error::DbsFull
    const int rc = fds::table_open(txn.internal_ptr(), "db3", static_cast<unsigned>(fds::TableFlags::Create), &dbi3);
    CHECK(rc == static_cast<int>(fds::Error::DbsFull));

    txn.abort();

    fds::table_close(tenv.env, dbi1);
    fds::table_close(tenv.env, dbi2);
    tenv.dbi = 0;  // Prevent double-close in destructor
}

TEST_CASE("Full mtest2.c workflow replication") {
    // Replicate exact sequence from mtest2.c for compatibility verification
    TestEnv tenv(test_utils::DEFAULT_MAX_DBS, static_cast<unsigned>(fds::DbFlags::FixedMap),
                 test_utils::DEFAULT_MAP_SIZE, 1);
    fds::txn_handle txn;
    fds::cursor_handle cursor;

    srand(test_utils::FIXED_SEED);
    const int count = (rand() % 384) + 64;
    int *values = static_cast<int *>(malloc(count * sizeof(int)));
    REQUIRE(values != nullptr);

    for (int i = 0; i < count; i++) {
        values[i] = rand() % 1024;
    }

    // Phase 1: Insert with static_cast<unsigned>(fds::WriteFlags::NoOverwrite) in named sub-database
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), "id1", static_cast<unsigned>(fds::TableFlags::Create));

    char sval[32] = "";
    int duplicateCount = 0;

    fds::val key = {sizeof(int), sval};
    fds::val data{};

    for (int i = 0; i < count; i++) {
        snprintf(sval, sizeof(sval), "%03x %d foo bar", values[i], values[i]);
        data.mv_size = sizeof(sval);
        data.mv_data = sval;

        const int rc = fds::put(txn.internal_ptr(), tenv.dbi, &key, &data, static_cast<unsigned>(fds::WriteFlags::NoOverwrite));
        if (rc == static_cast<int>(fds::Error::KeyExist)) {
            duplicateCount++;
            data.mv_size = sizeof(sval);
            data.mv_data = sval;
        } else {
            REQUIRE(rc == 0);
        }
    }
    REQUIRE(txn.commit() == 0);

    fds::stat mst;
    REQUIRE(tenv.env->stat(&mst) == 0);

    // Phase 2: Read all with cursor
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    int read_count = 0;
    int rc = 0;
    while ((rc = cursor.get(&key, &data, fds::CursorOp::Next)) == 0) {
        read_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(read_count == count - duplicateCount);

    cursor.close();
    txn.abort();

    // Phase 3: Random deletion
    srand(test_utils::FIXED_SEED + 1);
    int deleteCount = 0;
    fds::val delKey = {sizeof(int), sval};
    for (int i = count - 1; i > -1; i -= (rand() % 5) + 1) {
        deleteCount++;
        REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
        snprintf(sval, sizeof(sval), "%03x ", values[i]);

        const int delRc = fds::del(txn.internal_ptr(), tenv.dbi, &delKey, nullptr);
        if (delRc == static_cast<int>(fds::Error::NotFound)) {
            deleteCount--;
            txn.abort();
        } else {
            REQUIRE(delRc == 0);
            REQUIRE(txn.commit() == 0);
        }
    }
    (void)deleteCount;

    // Phase 4: Cursor navigation after deletion
    REQUIRE(tenv.env->stat(&mst) == 0);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), txn) == 0);
    REQUIRE(fds::cursor_open(txn.internal_ptr(), tenv.dbi, cursor) == 0);

    // Forward (CursorOp::Next)
    fds::val navKey{};
    fds::val navData{};
    int forward_count = 0;
    while ((rc = cursor.get(&navKey, &navData, fds::CursorOp::Next)) == 0) {
        forward_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));

    // Backward (CursorOp::Prev) - start from last entry
    const int lastRc = cursor.get(&navKey, &navData, fds::CursorOp::Last);
    REQUIRE(lastRc == 0);
    int backward_count = 1;  // Count the LAST entry
    while ((rc = cursor.get(&navKey, &navData, fds::CursorOp::Prev)) == 0) {
        backward_count++;
    }
    CHECK(rc == static_cast<int>(fds::Error::NotFound));
    CHECK(forward_count == backward_count);

    cursor.close();
    txn.abort();

    free(values);
}

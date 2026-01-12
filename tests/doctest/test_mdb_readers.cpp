/**
 * @file test_mdb_readers.cpp
 * @brief Tests for LMDB reader management functions
 *
 * Covers:
 * - mdb_reader_list() - enumerate active readers
 * - mdb_reader_check() - check for stale readers
 */

#include "test_utils.h"

#include <cstring>
#include <vector>
#include <string>

// Different directories for different test cases to ensure isolation
constexpr char TEST_DIR_BASIC[] = "./testdb_readers_basic";
constexpr char TEST_DIR_ACTIVE[] = "./testdb_readers_active";
constexpr char TEST_DIR_MULTI[] = "./testdb_readers_multi";
constexpr char TEST_DIR_STOP[] = "./testdb_readers_stop";
constexpr char TEST_DIR_NULL_CB[] = "./testdb_readers_null_cb";
constexpr char TEST_DIR_CHECK[] = "./testdb_readers_check";
constexpr char TEST_DIR_CHECK_ACTIVE[] = "./testdb_readers_check_active";
constexpr char TEST_DIR_CHECK_NULL[] = "./testdb_readers_check_null";
constexpr char TEST_DIR_CLOSE[] = "./testdb_readers_close";
constexpr char TEST_DIR_IDEMPOTENT[] = "./testdb_readers_idempotent";
constexpr char TEST_DIR_REUSE[] = "./testdb_readers_reuse";

namespace {

// Callback context for reader_list
struct ReaderListContext {
    std::vector<std::string> messages;
    int call_count = 0;
};

// Callback function for mdb_reader_list
int reader_list_callback(const char *msg, void *ctx) {
    auto *context = static_cast<ReaderListContext *>(ctx);
    if (msg) {
        context->messages.emplace_back(msg);
    }
    context->call_count++;
    return 0;  // Continue enumeration
}

// Callback that stops enumeration early
// Note: mdb_reader_list only stops on negative return values
int reader_list_stop_callback(const char *msg, void *ctx) {
    auto *context = static_cast<ReaderListContext *>(ctx);
    context->call_count++;
    if (msg) {
        context->messages.emplace_back(msg);
    }
    if (context->call_count >= 2) {
        return -1;  // Stop enumeration (must be negative)
    }
    return 0;
}

}  // namespace

TEST_CASE("mdb_reader_list with no readers") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_BASIC>;
    TestEnv tenv;

    ReaderListContext ctx;
    const int rc = mdb_reader_list(tenv.env, reader_list_callback, &ctx);

    CHECK(rc >= 0);
    // With no active readers, may still get header message
}

TEST_CASE("mdb_reader_list with active reader") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_ACTIVE>;
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Start a read transaction (creates a reader slot)
    FDS_txn *read_txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &read_txn) ==
            MDB_SUCCESS);

    ReaderListContext ctx;
    const int rc = mdb_reader_list(tenv.env, reader_list_callback, &ctx);

    CHECK(rc >= 0);
    // Should have at least one reader entry
    CHECK(ctx.call_count >= 1);

    mdb_txn_abort(read_txn);
}

TEST_CASE("mdb_reader_list with multiple readers") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_MULTI>;
    // Use MDB_NOTLS to allow multiple concurrent read transactions in same thread
    TestEnv tenv(1, MDB_NOSYNC | MDB_NOTLS);

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Start multiple read transactions
    constexpr int NUM_READERS = 3;
    FDS_txn *read_txns[NUM_READERS];

    for (int i = 0; i < NUM_READERS; i++) {
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &read_txns[i]) ==
                MDB_SUCCESS);
    }

    ReaderListContext ctx;
    const int rc = mdb_reader_list(tenv.env, reader_list_callback, &ctx);

    CHECK(rc >= 0);
    // Should have entries for readers plus header
    CHECK(ctx.call_count >= NUM_READERS);

    // Clean up
    for (int i = 0; i < NUM_READERS; i++) {
        mdb_txn_abort(read_txns[i]);
    }
}

TEST_CASE("mdb_reader_list callback can stop enumeration") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_STOP>;
    // Use MDB_NOTLS to allow multiple concurrent read transactions in same thread
    TestEnv tenv(1, MDB_NOSYNC | MDB_NOTLS);

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Start multiple read transactions
    constexpr int NUM_READERS = 5;
    FDS_txn *read_txns[NUM_READERS];

    for (int i = 0; i < NUM_READERS; i++) {
        REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &read_txns[i]) ==
                MDB_SUCCESS);
    }

    ReaderListContext ctx;
    const int rc = mdb_reader_list(tenv.env, reader_list_stop_callback, &ctx);

    // Callback stopped after 2 calls
    CHECK(ctx.call_count == 2);
    // rc should be the negative value returned by callback
    CHECK(rc == -1);

    // Clean up
    for (int i = 0; i < NUM_READERS; i++) {
        mdb_txn_abort(read_txns[i]);
    }
}

TEST_CASE("mdb_reader_list with null callback") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_NULL_CB>;
    TestEnv tenv;

    // null callback should be handled gracefully
    const int rc = mdb_reader_list(tenv.env, nullptr, nullptr);
    // LMDB may return error or handle gracefully
    (void)rc;  // Just checking it doesn't crash
}

TEST_CASE("mdb_reader_check with no stale readers") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_CHECK>;
    TestEnv tenv;

    int dead = -1;  // Initialize to non-zero
    const int rc = mdb_reader_check(tenv.env, &dead);

    CHECK(rc == MDB_SUCCESS);
    CHECK(dead == 0);  // No stale readers
}

TEST_CASE("mdb_reader_check with active readers") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_CHECK_ACTIVE>;
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Start an active read transaction
    FDS_txn *read_txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &read_txn) ==
            MDB_SUCCESS);

    int dead = -1;
    const int rc = mdb_reader_check(tenv.env, &dead);

    CHECK(rc == MDB_SUCCESS);
    // Active reader from same process shouldn't be marked dead
    CHECK(dead == 0);

    mdb_txn_abort(read_txn);

    // After aborting, check again
    int deadAfterAbort = -1;
    const int rcAfterAbort = mdb_reader_check(tenv.env, &deadAfterAbort);
    CHECK(rcAfterAbort == MDB_SUCCESS);
    CHECK(deadAfterAbort == 0);
}

TEST_CASE("mdb_reader_check with null dead pointer") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_CHECK_NULL>;
    TestEnv tenv;

    // Should work with null dead pointer
    const int rc = mdb_reader_check(tenv.env, nullptr);
    CHECK(rc == MDB_SUCCESS);
}

TEST_CASE("mdb_reader_check with null env") {
    int dead = 0;
    const int rc = mdb_reader_check(nullptr, &dead);
    CHECK(rc == EINVAL);
}

TEST_CASE("mdb_reader_list after reader closes") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_CLOSE>;
    TestEnv tenv;

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Start and immediately abort a read transaction
    FDS_txn *read_txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &read_txn) ==
            MDB_SUCCESS);
    mdb_txn_abort(read_txn);

    // Reader slot should be freed
    ReaderListContext ctx;
    const int rc = mdb_reader_list(tenv.env, reader_list_callback, &ctx);
    CHECK(rc >= 0);
}

TEST_CASE("mdb_reader_check idempotent") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_IDEMPOTENT>;
    TestEnv tenv;

    // Multiple calls should be safe and return same result
    for (int i = 0; i < 3; i++) {
        int dead = -1;
        const int rc = mdb_reader_check(tenv.env, &dead);
        CHECK(rc == MDB_SUCCESS);
        CHECK(dead == 0);
    }
}

TEST_CASE("reader slot reuse after abort") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_REUSE>;
    // Use MDB_NOTLS to allow multiple concurrent read transactions in same thread
    TestEnv tenv(1, MDB_NOSYNC | MDB_NOTLS);

    FDS_txn *txn = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, 0, &txn) == MDB_SUCCESS);
    tenv.open_dbi(txn, nullptr, MDB_CREATE);
    REQUIRE(mdb_txn_commit(txn) == MDB_SUCCESS);

    // Create and abort multiple readers, then create new ones
    // to verify slot reuse works
    FDS_txn *read_txn1 = nullptr;
    FDS_txn *read_txn2 = nullptr;
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &read_txn1) ==
            MDB_SUCCESS);
    REQUIRE(mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &read_txn2) ==
            MDB_SUCCESS);

    // Abort one reader
    mdb_txn_abort(read_txn1);

    // Should be able to create another reader (slot reused)
    FDS_txn *read_txn3 = nullptr;
    const int rc = mdb_txn_begin(tenv.env, nullptr, MDB_RDONLY, &read_txn3);
    CHECK(rc == MDB_SUCCESS);

    if (read_txn3)
        mdb_txn_abort(read_txn3);
    mdb_txn_abort(read_txn2);
}

/**
 * @file test_readers.cpp
 * @brief Tests for FDS reader management functions
 *
 * Covers:
 * - fds::reader_list() - enumerate active readers
 * - fds::reader_check() - check for stale readers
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

// Callback function for fds::reader_list
int reader_list_callback(const char *msg, void *ctx) {
    auto *context = static_cast<ReaderListContext *>(ctx);
    if (msg) {
        context->messages.emplace_back(msg);
    }
    context->call_count++;
    return 0;  // Continue enumeration
}

// Callback that stops enumeration early
// Note: fds::reader_list only stops on negative return values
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

TEST_CASE("fds::reader_list with no readers") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_BASIC>;
    TestEnv tenv;

    ReaderListContext ctx;
    const int rc = fds::reader_list(tenv.env, reader_list_callback, &ctx);

    CHECK(rc >= 0);
    // With no active readers, may still get header message
}

TEST_CASE("fds::reader_list with active reader") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_ACTIVE>;
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(txn.commit() == 0);

    // Start a read transaction (creates a reader slot)
    fds::txn_handle read_txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), read_txn) ==
            0);

    ReaderListContext ctx;
    const int rc = fds::reader_list(tenv.env, reader_list_callback, &ctx);

    CHECK(rc >= 0);
    // Should have at least one reader entry
    CHECK(ctx.call_count >= 1);

    read_txn.abort();
}

TEST_CASE("fds::reader_list with multiple readers") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_MULTI>;
    // Use DbFlags::NoTls to allow multiple concurrent read transactions in same thread
    TestEnv tenv(1, static_cast<unsigned>(fds::DbFlags::NoSync | fds::DbFlags::NoTls));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(txn.commit() == 0);

    // Start multiple read transactions
    constexpr int NUM_READERS = 3;
    fds::txn_handle read_txns[NUM_READERS];

    for (int i = 0; i < NUM_READERS; i++) {
        REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), read_txns[i]) ==
                0);
    }

    ReaderListContext ctx;
    const int rc = fds::reader_list(tenv.env, reader_list_callback, &ctx);

    CHECK(rc >= 0);
    // Should have entries for readers plus header
    CHECK(ctx.call_count >= NUM_READERS);

    // Clean up
    for (int i = 0; i < NUM_READERS; i++) {
        read_txns[i].abort();
    }
}

TEST_CASE("fds::reader_list callback can stop enumeration") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_STOP>;
    // Use DbFlags::NoTls to allow multiple concurrent read transactions in same thread
    TestEnv tenv(1, static_cast<unsigned>(fds::DbFlags::NoSync | fds::DbFlags::NoTls));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(txn.commit() == 0);

    // Start multiple read transactions
    constexpr int NUM_READERS = 5;
    fds::txn_handle read_txns[NUM_READERS];

    for (int i = 0; i < NUM_READERS; i++) {
        REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), read_txns[i]) ==
                0);
    }

    ReaderListContext ctx;
    const int rc = fds::reader_list(tenv.env, reader_list_stop_callback, &ctx);

    // Callback stopped after 2 calls
    CHECK(ctx.call_count == 2);
    // rc should be the negative value returned by callback
    CHECK(rc == -1);

    // Clean up
    for (int i = 0; i < NUM_READERS; i++) {
        read_txns[i].abort();
    }
}

TEST_CASE("fds::reader_list with null callback") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_NULL_CB>;
    TestEnv tenv;

    // null callback should be handled gracefully
    const int rc = fds::reader_list(tenv.env, nullptr, nullptr);
    // FDS may return error or handle gracefully
    (void)rc;  // Just checking it doesn't crash
}

TEST_CASE("fds::reader_check with no stale readers") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_CHECK>;
    TestEnv tenv;

    int dead = -1;  // Initialize to non-zero
    const int rc = fds::reader_check(tenv.env, &dead);

    CHECK(rc == 0);
    CHECK(dead == 0);  // No stale readers
}

TEST_CASE("fds::reader_check with active readers") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_CHECK_ACTIVE>;
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(txn.commit() == 0);

    // Start an active read transaction
    fds::txn_handle read_txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), read_txn) ==
            0);

    int dead = -1;
    const int rc = fds::reader_check(tenv.env, &dead);

    CHECK(rc == 0);
    // Active reader from same process shouldn't be marked dead
    CHECK(dead == 0);

    read_txn.abort();

    // After aborting, check again
    int deadAfterAbort = -1;
    const int rcAfterAbort = fds::reader_check(tenv.env, &deadAfterAbort);
    CHECK(rcAfterAbort == 0);
    CHECK(deadAfterAbort == 0);
}

TEST_CASE("fds::reader_check with null dead pointer") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_CHECK_NULL>;
    TestEnv tenv;

    // Should work with null dead pointer
    const int rc = fds::reader_check(tenv.env, nullptr);
    CHECK(rc == 0);
}

TEST_CASE("fds::reader_check with null env") {
    int dead = 0;
    fds::db_handle null_env;  // Default-constructed handle has null internal pointer
    const int rc = fds::reader_check(null_env, &dead);
    CHECK(rc == EINVAL);
}

TEST_CASE("fds::reader_list after reader closes") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_CLOSE>;
    TestEnv tenv;

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(txn.commit() == 0);

    // Start and immediately abort a read transaction
    fds::txn_handle read_txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), read_txn) ==
            0);
    read_txn.abort();

    // Reader slot should be freed
    ReaderListContext ctx;
    const int rc = fds::reader_list(tenv.env, reader_list_callback, &ctx);
    CHECK(rc >= 0);
}

TEST_CASE("fds::reader_check idempotent") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_IDEMPOTENT>;
    TestEnv tenv;

    // Multiple calls should be safe and return same result
    for (int i = 0; i < 3; i++) {
        int dead = -1;
        const int rc = fds::reader_check(tenv.env, &dead);
        CHECK(rc == 0);
        CHECK(dead == 0);
    }
}

TEST_CASE("reader slot reuse after abort") {
    using TestEnv = test_utils::TestEnv<TEST_DIR_REUSE>;
    // Use DbFlags::NoTls to allow multiple concurrent read transactions in same thread
    TestEnv tenv(1, static_cast<unsigned>(fds::DbFlags::NoSync | fds::DbFlags::NoTls));

    fds::txn_handle txn;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, 0, txn) == 0);
    tenv.open_dbi(txn.internal_ptr(), nullptr, static_cast<unsigned>(fds::TableFlags::Create));
    REQUIRE(txn.commit() == 0);

    // Create and abort multiple readers, then create new ones
    // to verify slot reuse works
    fds::txn_handle read_txn1;
    fds::txn_handle read_txn2;
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), read_txn1) ==
            0);
    REQUIRE(fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), read_txn2) ==
            0);

    // Abort one reader
    read_txn1.abort();

    // Should be able to create another reader (slot reused)
    fds::txn_handle read_txn3;
    const int rc = fds::txn_begin(tenv.env, nullptr, static_cast<unsigned>(fds::DbFlags::RdOnly), read_txn3);
    CHECK(rc == 0);

    if (rc == 0)
        read_txn3.abort();
    read_txn2.abort();
}

#include "doctest.h"
#include "fds.h"

#include <cstdio>
#include <cstring>

TEST_CASE("MDB environment creation and destruction") {
    fds::db *env = nullptr;

    SUBCASE("fds_db_create succeeds") {
        int rc = fds_db_create(&env);
        REQUIRE(rc == 0);
        REQUIRE(env != nullptr);
        fds_db_close(env);
    }
}

TEST_CASE("MDB version info") {
    int major = 0, minor = 0, patch = 0;
    const char *const version = fds_version(&major, &minor, &patch);

    CHECK(version != nullptr);
    CHECK(major >= 0);
    CHECK(minor >= 0);
    CHECK(patch >= 0);
}

TEST_CASE("MDB error strings") {
    SUBCASE("0 returns success message") {
        const char *msg = fds_strerror(0);
        CHECK(msg != nullptr);
    }

    SUBCASE("fds::Error::NotFound returns meaningful message") {
        const char *msg = fds_strerror(static_cast<int>(fds::Error::NotFound));
        CHECK(msg != nullptr);
        CHECK(std::strlen(msg) > 0);
    }

    SUBCASE("fds::Error::KeyExist returns meaningful message") {
        const char *msg = fds_strerror(static_cast<int>(fds::Error::KeyExist));
        CHECK(msg != nullptr);
    }
}

#include "doctest.h"
#include "fds.h"

#include <cstdio>
#include <cstring>

TEST_CASE("MDB environment creation and destruction") {
    fds::db *env = nullptr;

    SUBCASE("fds::db_create succeeds") {
        int rc = fds::db_create(&env);
        REQUIRE(rc == 0);
        REQUIRE(env != nullptr);
        fds::db_close(env);
    }
}

TEST_CASE("MDB version info") {
    int major = 0, minor = 0, patch = 0;
    const char *const version = fds::lib_version(&major, &minor, &patch);

    CHECK(version != nullptr);
    CHECK(major >= 0);
    CHECK(minor >= 0);
    CHECK(patch >= 0);
}

TEST_CASE("MDB error strings") {
    SUBCASE("0 returns success message") {
        const char *msg = fds::errstr(0);
        CHECK(msg != nullptr);
    }

    SUBCASE("fds::Error::NotFound returns meaningful message") {
        const char *msg = fds::errstr(static_cast<int>(fds::Error::NotFound));
        CHECK(msg != nullptr);
        CHECK(std::strlen(msg) > 0);
    }

    SUBCASE("fds::Error::KeyExist returns meaningful message") {
        const char *msg = fds::errstr(static_cast<int>(fds::Error::KeyExist));
        CHECK(msg != nullptr);
    }
}

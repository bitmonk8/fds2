#include "doctest.h"
#include "fds.h"
#include "env.h"

#include <cstdio>
#include <cstring>

// On Windows, platform.h defines close(fd) as a macro for CloseHandle.
// This conflicts with db_handle::close() calls. Undef it.
#ifdef close
#undef close
#endif

TEST_CASE("FDS environment creation and destruction") {
    fds::db_handle env;

    SUBCASE("fds::db_create succeeds") {
        int rc = fds::db_create(env);
        REQUIRE(rc == 0);
        REQUIRE(env);
        env.close();
    }
}

TEST_CASE("FDS version info") {
    int major = 0, minor = 0, patch = 0;
    const char *const version = fds::lib_version(&major, &minor, &patch);

    CHECK(version != nullptr);
    CHECK(major >= 0);
    CHECK(minor >= 0);
    CHECK(patch >= 0);
}

TEST_CASE("FDS error strings") {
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

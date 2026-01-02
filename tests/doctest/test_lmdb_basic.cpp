#include "doctest.h"

extern "C" {
#include "lmdb.h"
}

#include <cstdio>
#include <cstring>

TEST_CASE("MDB environment creation and destruction") {
    MDB_env *env = nullptr;

    SUBCASE("mdb_env_create succeeds") {
        int rc = mdb_env_create(&env);
        REQUIRE(rc == MDB_SUCCESS);
        REQUIRE(env != nullptr);
        mdb_env_close(env);
    }
}

TEST_CASE("MDB version info") {
    int major, minor, patch;
    const char *version = mdb_version(&major, &minor, &patch);

    CHECK(version != nullptr);
    CHECK(major >= 0);
    CHECK(minor >= 0);
    CHECK(patch >= 0);

    MESSAGE("LMDB version: ", version);
}

TEST_CASE("MDB error strings") {
    SUBCASE("MDB_SUCCESS returns success message") {
        const char *msg = mdb_strerror(MDB_SUCCESS);
        CHECK(msg != nullptr);
    }

    SUBCASE("MDB_NOTFOUND returns meaningful message") {
        const char *msg = mdb_strerror(MDB_NOTFOUND);
        CHECK(msg != nullptr);
        CHECK(std::strlen(msg) > 0);
    }

    SUBCASE("MDB_KEYEXIST returns meaningful message") {
        const char *msg = mdb_strerror(MDB_KEYEXIST);
        CHECK(msg != nullptr);
    }
}

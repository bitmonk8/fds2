// fds.cpp - FDS Public API Handle Implementations
//
// This file contains implementations of handle wrapper classes that provide
// member function interfaces for FDS operations.
//
// Classes implemented here:
// - txn_handle: Non-owning wrapper for transaction operations
// - cursor_handle: Non-owning wrapper for cursor operations
/*
 * Copyright 2011-2021 Howard Chu, Symas Corp.
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted only as authorized by the OpenLDAP
 * Public License.
 *
 * A copy of this license is available in the file LICENSE in the
 * top-level directory of the distribution or, alternatively, at
 * <http://www.OpenLDAP.org/license.html>.
 */

#include "fds.h"
#include "cursor.h"
#include "txn.h"
#include "env.h"
#include "dbi.h"

namespace fds {

// cursor_handle member function implementations

int cursor_handle::get(val* key, val* data, CursorOp op) {
	if (!ptr_) return EINVAL;
	return ptr_->get(key, data, op);
}

int cursor_handle::put(val* key, val* data, unsigned int flags) {
	if (!ptr_) return EINVAL;
	return ptr_->put(key, data, flags);
}

int cursor_handle::del(unsigned int flags) {
	if (!ptr_) return EINVAL;
	return ptr_->del(flags);
}

int cursor_handle::count(size_t* countp) {
	if (!ptr_) return EINVAL;
	return ptr_->count(countp);
}

#ifdef _WIN32
#pragma push_macro("close")
#undef close
#endif
void cursor_handle::close() {
	if (ptr_) {
		ptr_->close();
		ptr_ = nullptr;
	}
}
#ifdef _WIN32
#pragma pop_macro("close")
#endif

int cursor_handle::renew(internal::txn* t) {
	if (!ptr_) return EINVAL;
	return ptr_->renew(t);
}

txn_handle cursor_handle::get_txn() {
	if (!ptr_) return txn_handle();
	return txn_handle(ptr_->get_txn());
}

tid cursor_handle::get_tid() {
	if (!ptr_) return 0;
	return ptr_->get_tid();
}

// txn_handle member function implementations

int txn_handle::commit() {
	if (!ptr_) return EINVAL;
	return ptr_->commit();
}

void txn_handle::abort() {
	if (ptr_) {
		ptr_->abort();
		ptr_ = nullptr;
	}
}

void txn_handle::reset() {
	if (ptr_) {
		ptr_->reset();
	}
}

int txn_handle::renew() {
	if (!ptr_) return EINVAL;
	return ptr_->renew();
}

db_handle txn_handle::get_db() {
	if (!ptr_) return db_handle(nullptr);
	return db_handle(ptr_->db());
}

size_t txn_handle::get_id() {
	if (!ptr_) return 0;
	return ptr_->id();
}

int txn_handle::table_open(const char *name, unsigned int flags, tid *dbi) {
	if (!ptr_) return EINVAL;
	return ptr_->table_open(name, flags, dbi);
}

int txn_handle::table_stat(tid dbi, stat *stat) {
	if (!ptr_) return EINVAL;
	return ptr_->table_stat(dbi, stat);
}

int txn_handle::table_flags(tid dbi, unsigned int *flags) {
	if (!ptr_) return EINVAL;
	return ptr_->table_flags(dbi, flags);
}

int txn_handle::table_drop(tid dbi, int del) {
	if (!ptr_) return EINVAL;
	return ptr_->table_drop(dbi, del);
}

int txn_handle::get(tid dbi, val *key, val *data) {
	if (!ptr_) return EINVAL;
	return ptr_->get(dbi, key, data);
}

int txn_handle::put(tid dbi, val *key, val *data, unsigned int flags) {
	if (!ptr_) return EINVAL;
	return ptr_->put(dbi, key, data, flags);
}

int txn_handle::del(tid dbi, val *key, val *data) {
	if (!ptr_) return EINVAL;
	return ptr_->del(dbi, key, data);
}

int txn_handle::cmp(tid dbi, const val *a, const val *b) {
	if (!ptr_) return EINVAL;
	return ptr_->cmp(dbi, a, b);
}

int txn_handle::dcmp(tid dbi, const val *a, const val *b) {
	if (!ptr_) return EINVAL;
	return ptr_->dcmp(dbi, a, b);
}

int txn_handle::cursor_open(tid dbi, cursor_handle& cursor) {
	if (!ptr_) return EINVAL;
	fds::internal::cursor *mc = nullptr;
	int rc = fds::internal::cursor_open_raw(ptr_, dbi, &mc);
	if (rc == 0) {
		cursor = cursor_handle(mc);
	}
	return rc;
}

// db_handle member function implementations

int db_handle::open(const char *path, unsigned int flags, mode_t mode) {
	if (!ptr_) return EINVAL;
	return ptr_->open(path, flags, mode);
}

#ifdef _WIN32
#pragma push_macro("close")
#undef close
#endif
void db_handle::close() {
	if (ptr_) {
		ptr_->close_env();
		ptr_ = nullptr;
	}
}
#ifdef _WIN32
#pragma pop_macro("close")
#endif

int db_handle::sync(int force) {
	if (!ptr_) return EINVAL;
	return ptr_->sync(force);
}

int db_handle::copy(const char *path) {
	if (!ptr_) return EINVAL;
	return ptr_->copy(path);
}

int db_handle::copyfd(filehandle_t fd) {
	if (!ptr_) return EINVAL;
	return ptr_->copyfd(fd);
}

int db_handle::copy2(const char *path, unsigned int flags) {
	if (!ptr_) return EINVAL;
	return ptr_->copy2(path, flags);
}

int db_handle::copyfd2(filehandle_t fd, unsigned int flags) {
	if (!ptr_) return EINVAL;
	return ptr_->copyfd2(fd, flags);
}

int db_handle::stat(fds::stat *stat) {
	if (!ptr_) return EINVAL;
	return ptr_->stat(stat);
}

int db_handle::info(dbinfo *stat) {
	if (!ptr_) return EINVAL;
	return ptr_->info(stat);
}

int db_handle::set_flags(unsigned int flags, int onoff) {
	if (!ptr_) return EINVAL;
	return ptr_->set_flags(flags, onoff);
}

int db_handle::get_flags(unsigned int *flags) {
	if (!ptr_) return EINVAL;
	return ptr_->get_flags(flags);
}

int db_handle::get_path(const char **path) {
	if (!ptr_) return EINVAL;
	return ptr_->get_path(path);
}

int db_handle::get_fd(filehandle_t *fd) {
	if (!ptr_) return EINVAL;
	return ptr_->get_fd(fd);
}

int db_handle::set_mapsize(size_t size) {
	if (!ptr_) return EINVAL;
	return ptr_->set_mapsize(size);
}

int db_handle::set_max_readers(unsigned int readers) {
	if (!ptr_) return EINVAL;
	return ptr_->set_max_readers(readers);
}

int db_handle::get_max_readers(unsigned int *readers) {
	if (!ptr_) return EINVAL;
	return ptr_->get_max_readers(readers);
}

int db_handle::set_max_tables(tid dbs) {
	if (!ptr_) return EINVAL;
	return ptr_->set_max_tables(dbs);
}

int db_handle::get_max_keysize() {
	if (!ptr_) return 0;
	return ptr_->get_max_keysize();
}

int db_handle::set_userctx(void *ctx) {
	if (!ptr_) return EINVAL;
	return ptr_->set_userctx(ctx);
}

void *db_handle::get_userctx() {
	if (!ptr_) return nullptr;
	return ptr_->get_userctx();
}

int db_handle::set_assert(assert_func *func) {
	if (!ptr_) return EINVAL;
	return ptr_->set_assert(func);
}

int db_handle::reader_list(msg_func *func, void *ctx) {
	if (!ptr_) return EINVAL;
	return fds::reader_list(*this, func, ctx);
}

int db_handle::reader_check(int *dead) {
	if (!ptr_) return EINVAL;
	return fds::reader_check(*this, dead);
}

void db_handle::table_close(tid dbi) {
	if (ptr_) {
		fds::table_close(*this, dbi);
	}
}

// Transaction operation wrappers - forward to txn member functions

int get(internal::txn *t, tid dbi, val *key, val *data) {
	return t ? t->get(dbi, key, data) : EINVAL;
}

int put(internal::txn *t, tid dbi, val *key, val *data, unsigned int flags) {
	return t ? t->put(dbi, key, data, flags) : EINVAL;
}

int del(internal::txn *t, tid dbi, val *key, val *data) {
	return t ? t->del(dbi, key, data) : EINVAL;
}

int cmp(internal::txn *t, tid dbi, const val *a, const val *b) {
	return t ? t->cmp(dbi, a, b) : EINVAL;
}

int dcmp(internal::txn *t, tid dbi, const val *a, const val *b) {
	return t ? t->dcmp(dbi, a, b) : EINVAL;
}

} // namespace fds

// Internal namespace implementations
namespace fds::internal {

int table_open(txn *t, const char *name, unsigned int flags, tid *dbi) {
	return t ? t->table_open(name, flags, dbi) : EINVAL;
}

int table_stat(txn *t, tid dbi, stat *stat) {
	return t ? t->table_stat(dbi, stat) : EINVAL;
}

int table_flags(txn *t, tid dbi, unsigned int *flags) {
	return t ? t->table_flags(dbi, flags) : EINVAL;
}

int table_drop(txn *t, tid dbi, int del) {
	return t ? t->table_drop(dbi, del) : EINVAL;
}

} // namespace fds::internal

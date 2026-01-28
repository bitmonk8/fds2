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

int cursor_handle::renew(txn* t) {
	if (!ptr_) return EINVAL;
	return ptr_->renew(t);
}

txn* cursor_handle::get_txn() {
	if (!ptr_) return nullptr;
	return ptr_->get_txn();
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

db* txn_handle::get_db() {
	if (!ptr_) return nullptr;
	return ptr_->db();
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

// Transaction operation wrappers - forward to txn member functions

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

int get(txn *t, tid dbi, val *key, val *data) {
	return t ? t->get(dbi, key, data) : EINVAL;
}

int put(txn *t, tid dbi, val *key, val *data, unsigned int flags) {
	return t ? t->put(dbi, key, data, flags) : EINVAL;
}

int del(txn *t, tid dbi, val *key, val *data) {
	return t ? t->del(dbi, key, data) : EINVAL;
}

int cmp(txn *t, tid dbi, const val *a, const val *b) {
	return t ? t->cmp(dbi, a, b) : EINVAL;
}

int dcmp(txn *t, tid dbi, const val *a, const val *b) {
	return t ? t->dcmp(dbi, a, b) : EINVAL;
}

} // namespace fds

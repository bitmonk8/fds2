// fds.cpp - FDS Public API Handle Implementations
//
// This file contains implementations of handle wrapper classes that provide
// member function interfaces for FDS operations.
//
// Classes implemented here:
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
	return cursor_put(ptr_, key, data, flags);
}

int cursor_handle::del(unsigned int flags) {
	if (!ptr_) return EINVAL;
	return cursor_del(ptr_, flags);
}

int cursor_handle::count(size_t* countp) {
	if (!ptr_) return EINVAL;
	return cursor_count(ptr_, countp);
}

#ifdef _WIN32
#pragma push_macro("close")
#undef close
#endif
void cursor_handle::close() {
	if (ptr_) {
		cursor_close(ptr_);
		ptr_ = nullptr;
	}
}
#ifdef _WIN32
#pragma pop_macro("close")
#endif

int cursor_handle::renew(txn* t) {
	if (!ptr_) return EINVAL;
	return cursor_renew(t, ptr_);
}

txn* cursor_handle::get_txn() {
	if (!ptr_) return nullptr;
	return cursor_txn(ptr_);
}

tid cursor_handle::get_tid() {
	if (!ptr_) return 0;
	return cursor_tid(ptr_);
}

} // namespace fds

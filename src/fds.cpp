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

} // namespace fds

/** @file mdb_scope_exit.h
 *	@brief RAII scope_exit class for deterministic cleanup.
 *
 *	Provides a C++23-compatible scope_exit template that executes a cleanup
 *	function when the scope_exit object is destroyed, unless release() is
 *	called to cancel the cleanup. This enables replacing goto-based cleanup
 *	patterns with exception-safe RAII.
 *
 *	Usage:
 *	@code
 *	int func() {
 *	    Resource* r = acquire();
 *	    if (!r) return ENOMEM;
 *	    auto guard = fds::internal::make_scope_exit([&]{ release(r); });
 *
 *	    int rc = do_work(r);
 *	    if (rc) return rc;  // guard executes cleanup automatically
 *
 *	    guard.release();    // Success - cancel cleanup
 *	    return 0;
 *	}
 *	@endcode
 */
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
#pragma once

#include <type_traits>
#include <utility>

namespace fds::internal {

/**
 * @brief RAII wrapper that executes a cleanup function on scope exit.
 *
 * Compatible with C++23 std::experimental::scope_exit. The exit function
 * is executed when the scope_exit object is destroyed, unless release()
 * has been called.
 *
 * @tparam EF Exit function type (typically a lambda or function object)
 */
template<class EF>
class scope_exit {
	EF exit_function_;
	bool active_;

public:
	/**
	 * @brief Construct a scope_exit with the given exit function.
	 *
	 * The exit function will be executed when this object is destroyed,
	 * unless release() is called first.
	 *
	 * @tparam Fn Deduced exit function type (enables perfect forwarding)
	 * @param fn The function to execute on scope exit
	 */
	template<class Fn,
		class = std::enable_if_t<std::is_constructible_v<EF, Fn>>>
	explicit scope_exit(Fn&& fn)
		noexcept(std::is_nothrow_constructible_v<EF, Fn>)
		: exit_function_(std::forward<Fn>(fn))
		, active_(true)
	{}

	/**
	 * @brief Move constructor - transfers ownership of the exit function.
	 *
	 * After move, the source object will not execute its exit function.
	 *
	 * @param other The scope_exit to move from
	 */
	scope_exit(scope_exit&& other)
		noexcept(std::is_nothrow_move_constructible_v<EF>)
		: exit_function_(std::move(other.exit_function_))
		, active_(other.active_)
	{
		other.active_ = false;
	}

	/**
	 * @brief Destructor - executes the exit function if still active.
	 *
	 * If release() was not called, the exit function will be executed.
	 * The exit function should not throw exceptions.
	 */
	~scope_exit() {
		if (active_) {
			exit_function_();
		}
	}

	/**
	 * @brief Cancel the scope exit - the exit function will not be executed.
	 *
	 * Call this on success paths where cleanup should be skipped.
	 */
	void release() noexcept {
		active_ = false;
	}

	// Non-copyable, non-move-assignable (per C++23 spec)
	scope_exit(const scope_exit&) = delete;
	scope_exit& operator=(const scope_exit&) = delete;
	scope_exit& operator=(scope_exit&&) = delete;
};

// C++17 deduction guide - enables: scope_exit guard([]{ ... });
template<class EF>
scope_exit(EF) -> scope_exit<EF>;

/**
 * @brief Factory function to create a scope_exit with type deduction.
 *
 * Preferred way to create scope_exit objects as it handles type deduction
 * and decay automatically.
 *
 * @tparam EF Exit function type (deduced)
 * @param fn The function to execute on scope exit
 * @return A scope_exit object that will execute fn when destroyed
 *
 * @code
 * auto guard = fds::internal::make_scope_exit([&]{ cleanup(); });
 * @endcode
 */
template<class EF>
[[nodiscard]] auto make_scope_exit(EF&& fn)
	noexcept(std::is_nothrow_constructible_v<std::decay_t<EF>, EF>)
	-> scope_exit<std::decay_t<EF>>
{
	return scope_exit<std::decay_t<EF>>(std::forward<EF>(fn));
}

} // namespace fds::internal

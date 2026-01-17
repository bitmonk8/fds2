#!/usr/bin/env python3
"""
Convert Doxygen comments in fds.h lines 573-1042 to // style comments.
"""

import re
import sys

def convert_lib_version_errstr(content):
    """Convert lib_version and errstr function comments"""

    # lib_version comment (lines 573-581)
    old_lib_version = '''\t/** @brief Return the LMDB library version information.
\t *
\t * @param[out] major if non-NULL, the library major version number is copied here
\t * @param[out] minor if non-NULL, the library minor version number is copied here
\t * @param[out] patch if non-NULL, the library patch version number is copied here
\t * @retval "version string" The library version as a string
\t * @note Named lib_version instead of version to avoid conflict with common variable names.
\t */
char *lib_version(int *major, int *minor, int *patch);'''

    new_lib_version = '''// Return the library version information.
//
// Params:
//   major - if non-NULL, the library major version number is copied here (output)
//   minor - if non-NULL, the library minor version number is copied here (output)
//   patch - if non-NULL, the library patch version number is copied here (output)
// Returns: The library version as a string
// Note: Named lib_version instead of version to avoid conflict with common variable names.
char *lib_version(int *major, int *minor, int *patch);'''

    content = content.replace(old_lib_version, new_lib_version)

    # errstr comment (lines 583-594)
    old_errstr = '''\t/** @brief Return a string describing a given error code.
\t *
\t * This function is a superset of the ANSI C X3.159-1989 (ANSI C) strerror(3)
\t * function. If the error code is greater than or equal to 0, then the string
\t * returned by the system function strerror(3) is returned. If the error code
\t * is less than 0, an error string corresponding to the LMDB library error is
\t * returned. See @ref errors for a list of LMDB-specific error codes.
\t * @param[in] err The error code
\t * @retval "error message" The description of the error
\t * @note Named errstr instead of strerror to avoid conflict with C library.
\t */
char *errstr(int err);'''

    new_errstr = '''// Return a string describing a given error code.
//
// This function is a superset of the ANSI C X3.159-1989 (ANSI C) strerror(3)
// function. If the error code is greater than or equal to 0, then the string
// returned by the system function strerror(3) is returned. If the error code
// is less than 0, an error string corresponding to the FDS library error is
// returned. See the error enum for a list of FDS-specific error codes.
//
// Params:
//   err - The error code
// Returns: The description of the error
// Note: Named errstr instead of strerror to avoid conflict with C library.
char *errstr(int err);'''

    content = content.replace(old_errstr, new_errstr)

    return content

def convert_db_create(content):
    """Convert db_create function comment"""

    old = '''\t/** @brief Create an LMDB database handle.
\t *
\t * This function allocates memory for a #fds::db structure. To release
\t * the allocated memory and discard the handle, call #fds::db_close().
\t * Before the handle may be used, it must be opened using #fds::db_open().
\t * Various other options may also need to be set before opening the handle,
\t * e.g. #fds::db_set_mapsize(), #fds::db_set_max_readers(), #fds::db_set_max_tables(),
\t * depending on usage requirements.
\t * @param[out] env The address where the new handle will be stored
\t * @return A non-zero error value on failure and 0 on success.
\t */
int  db_create(db **env);'''

    new = '''// Create a database handle.
//
// This function allocates memory for a fds::db structure. To release
// the allocated memory and discard the handle, call fds::db_close().
// Before the handle may be used, it must be opened using fds::db_open().
// Various other options may also need to be set before opening the handle,
// e.g. fds::db_set_mapsize(), fds::db_set_max_readers(), fds::db_set_max_tables(),
// depending on usage requirements.
//
// Params:
//   env - The address where the new handle will be stored (output)
// Returns: A non-zero error value on failure and 0 on success.
int  db_create(db **env);'''

    return content.replace(old, new)

def convert_db_open(content):
    """Convert db_open function comment - this is a large one"""

    old = '''\t/** @brief Open a database handle.
\t *
\t * If this function fails, #fds_db_close() must be called to discard the #FDS_db handle.
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[in] path The directory in which the database files reside. This
\t * directory must already exist and be writable.
\t * @param[in] flags Special options for this database. This parameter
\t * must be set to 0 or by bitwise OR'ing together one or more of the
\t * values described here.
\t * Flags set by fds_db_set_flags() are also used.
\t * <ul>
\t *\t<li>#FDS_FIXEDMAP
\t *      use a fixed address for the mmap region. This flag must be specified
\t *      when creating the database, and is stored persistently in the database.
\t *\t\tIf successful, the memory map will always reside at the same virtual address
\t *\t\tand pointers used to reference data items in the database will be constant
\t *\t\tacross multiple invocations. This option may not always work, depending on
\t *\t\thow the operating system has allocated memory to shared libraries and other uses.
\t *\t\tThe feature is highly experimental.
\t *\t<li>#FDS_NOSUBDIR
\t *\t\tBy default, LMDB creates its database in a directory whose
\t *\t\tpathname is given in \\b path, and creates its data and lock files
\t *\t\tunder that directory. With this option, \\b path is used as-is for
\t *\t\tthe database main data file. The database lock file is the \\b path
\t *\t\twith "-lock" appended.
\t *\t<li>#FDS_RDONLY
\t *\t\tOpen the database in read-only mode. No write operations will be
\t *\t\tallowed. LMDB will still modify the lock file - except on read-only
\t *\t\tfilesystems, where LMDB does not use locks.
\t *\t<li>#FDS_WRITEMAP
\t *\t\tUse a writeable memory map unless FDS_RDONLY is set. This uses
\t *\t\tfewer mallocs but loses protection from application bugs
\t *\t\tlike wild pointer writes and other bad updates into the database.
\t *\t\tThis may be slightly faster for DBs that fit entirely in RAM, but
\t *\t\tis slower for DBs larger than RAM.
\t *\t\tIncompatible with nested transactions.
\t *\t\tDo not mix processes with and without FDS_WRITEMAP on the same
\t *\t\tdatabase.  This can defeat durability (#fds_db_sync etc).
\t *\t<li>#FDS_NOMETASYNC
\t *\t\tFlush system buffers to disk only once per transaction, omit the
\t *\t\tmetadata flush. Defer that until the system flushes files to disk,
\t *\t\tor next non-FDS_RDONLY commit or #fds_db_sync(). This optimization
\t *\t\tmaintains database integrity, but a system crash may undo the last
\t *\t\tcommitted transaction. I.e. it preserves the ACI (atomicity,
\t *\t\tconsistency, isolation) but not D (durability) database property.
\t *\t\tThis flag may be changed at any time using #fds_db_set_flags().
\t *\t<li>#FDS_NOSYNC
\t *\t\tDon't flush system buffers to disk when committing a transaction.
\t *\t\tThis optimization means a system crash can corrupt the database or
\t *\t\tlose the last transactions if buffers are not yet flushed to disk.
\t *\t\tThe risk is governed by how often the system flushes dirty buffers
\t *\t\tto disk and how often #fds_db_sync() is called.  However, if the
\t *\t\tfilesystem preserves write order and the #FDS_WRITEMAP flag is not
\t *\t\tused, transactions exhibit ACI (atomicity, consistency, isolation)
\t *\t\tproperties and only lose D (durability).  I.e. database integrity
\t *\t\tis maintained, but a system crash may undo the final transactions.
\t *\t\tNote that (#FDS_NOSYNC | #FDS_WRITEMAP) leaves the system with no
\t *\t\thint for when to write transactions to disk, unless #fds_db_sync()
\t *\t\tis called. (#FDS_MAPASYNC | #FDS_WRITEMAP) may be preferable.
\t *\t\tThis flag may be changed at any time using #fds_db_set_flags().
\t *\t<li>#FDS_MAPASYNC
\t *\t\tWhen using #FDS_WRITEMAP, use asynchronous flushes to disk.
\t *\t\tAs with #FDS_NOSYNC, a system crash can then corrupt the
\t *\t\tdatabase or lose the last transactions. Calling #fds_db_sync()
\t *\t\tensures on-disk database integrity until next commit.
\t *\t\tThis flag may be changed at any time using #fds_db_set_flags().
\t *\t<li>#FDS_NOTLS
\t *\t\tDon't use Thread-Local Storage. Tie reader locktable slots to
\t *\t\t#FDS_txn objects instead of to threads. I.e. #fds_txn_reset() keeps
\t *\t\tthe slot reserved for the #FDS_txn object. A thread may use parallel
\t *\t\tread-only transactions. A read-only transaction may span threads if
\t *\t\tthe user synchronizes its use. Applications that multiplex many
\t *\t\tuser threads over individual OS threads need this option. Such an
\t *\t\tapplication must also serialize the write transactions in an OS
\t *\t\tthread, since LMDB's write locking is unaware of the user threads.
\t *\t<li>#FDS_NOLOCK
\t *\t\tDon't do any locking. If concurrent access is anticipated, the
\t *\t\tcaller must manage all concurrency itself. For proper operation
\t *\t\tthe caller must enforce single-writer semantics, and must ensure
\t *\t\tthat no readers are using old transactions while a writer is
\t *\t\tactive. The simplest approach is to use an exclusive lock so that
\t *\t\tno readers may be active at all when a writer begins.
\t *\t<li>#FDS_NORDAHEAD
\t *\t\tTurn off readahead. Most operating systems perform readahead on
\t *\t\tread requests by default. This option turns it off if the OS
\t *\t\tsupports it. Turning it off may help random read performance
\t *\t\twhen the DB is larger than RAM and system RAM is full.
\t *\t\tThe option is not implemented on Windows.
\t *\t<li>#FDS_NOMEMINIT
\t *\t\tDon't initialize malloc'd memory before writing to unused spaces
\t *\t\tin the data file. By default, memory for pages written to the data
\t *\t\tfile is obtained using malloc. While these pages may be reused in
\t *\t\tsubsequent transactions, freshly malloc'd pages will be initialized
\t *\t\tto zeroes before use. This avoids persisting leftover data from other
\t *\t\tcode (that used the heap and subsequently freed the memory) into the
\t *\t\tdata file. Note that many other system libraries may allocate
\t *\t\tand free memory from the heap for arbitrary uses. E.g., stdio may
\t *\t\tuse the heap for file I/O buffers. This initialization step has a
\t *\t\tmodest performance cost so some applications may want to disable
\t *\t\tit using this flag. This option can be a problem for applications
\t *\t\twhich handle sensitive data like passwords, and it makes memory
\t *\t\tcheckers like Valgrind noisy. This flag is not needed with #FDS_WRITEMAP,
\t *\t\twhich writes directly to the mmap instead of using malloc for pages. The
\t *\t\tinitialization is also skipped if #FDS_RESERVE is used; the
\t *\t\tcaller is expected to overwrite all of the memory that was
\t *\t\treserved in that case.
\t *\t\tThis flag may be changed at any time using #fds_db_set_flags().
\t *\t<li>#FDS_PREVSNAPSHOT
\t *\t\tOpen the database with the previous snapshot rather than the latest
\t *\t\tone. This loses the latest transaction, but may help work around some
\t *\t\ttypes of corruption. If opened with write access, this must be the
\t *\t\tonly process using the database. This flag is automatically reset
\t *\t\tafter a write transaction is successfully committed.
\t * </ul>
\t * @param[in] mode The UNIX permissions to set on created files and semaphores.
\t * This parameter is ignored on Windows.
\t * @return A non-zero error value on failure and 0 on success. Some possible
\t * errors are:
\t * <ul>
\t *\t<li>#fds::Error::VersionMismatch - the version of the LMDB library doesn't match the
\t *\tversion that created the database.
\t *\t<li>#fds::Error::Invalid - the database file headers are corrupted.
\t *\t<li>ENOENT - the directory specified by the path parameter doesn't exist.
\t *\t<li>EACCES - the user didn't have permission to access the database files.
\t *\t<li>EAGAIN - the database was locked by another process.
\t * </ul>
\t */
int  db_open(db *env, const char *path, unsigned int flags, mode_t mode);'''

    new = '''// Open a database handle.
//
// If this function fails, fds_db_close() must be called to discard the db handle.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   path - The directory in which the database files reside. This directory must
//          already exist and be writable.
//   flags - Special options for this database. This parameter must be set to 0 or
//           by bitwise OR'ing together one or more of the values described below.
//           Flags set by fds_db_set_flags() are also used.
//   mode - The UNIX permissions to set on created files and semaphores.
//          This parameter is ignored on Windows.
//
// Flags:
//   FDS_FIXEDMAP - Use a fixed address for the mmap region. This flag must be
//       specified when creating the database, and is stored persistently.
//       If successful, the memory map will always reside at the same virtual
//       address and pointers used to reference data items will be constant
//       across multiple invocations. This option may not always work, depending
//       on how the operating system has allocated memory to shared libraries
//       and other uses. The feature is highly experimental.
//   FDS_NOSUBDIR - By default, the database is created in a directory whose
//       pathname is given in path, and creates its data and lock files under
//       that directory. With this option, path is used as-is for the database
//       main data file. The database lock file is the path with "-lock" appended.
//   FDS_RDONLY - Open the database in read-only mode. No write operations will
//       be allowed. The library will still modify the lock file - except on
//       read-only filesystems, where it does not use locks.
//   FDS_WRITEMAP - Use a writeable memory map unless FDS_RDONLY is set. This uses
//       fewer mallocs but loses protection from application bugs like wild pointer
//       writes and other bad updates into the database. This may be slightly faster
//       for DBs that fit entirely in RAM, but is slower for DBs larger than RAM.
//       Incompatible with nested transactions. Do not mix processes with and without
//       FDS_WRITEMAP on the same database. This can defeat durability (fds_db_sync etc).
//   FDS_NOMETASYNC - Flush system buffers to disk only once per transaction, omit
//       the metadata flush. Defer that until the system flushes files to disk, or
//       next non-FDS_RDONLY commit or fds_db_sync(). This optimization maintains
//       database integrity, but a system crash may undo the last committed transaction.
//       I.e. it preserves ACI (atomicity, consistency, isolation) but not D (durability).
//       This flag may be changed at any time using fds_db_set_flags().
//   FDS_NOSYNC - Don't flush system buffers to disk when committing a transaction.
//       This optimization means a system crash can corrupt the database or lose the
//       last transactions if buffers are not yet flushed to disk. The risk is governed
//       by how often the system flushes dirty buffers to disk and how often fds_db_sync()
//       is called. However, if the filesystem preserves write order and FDS_WRITEMAP is
//       not used, transactions exhibit ACI properties and only lose D (durability).
//       Note that (FDS_NOSYNC | FDS_WRITEMAP) leaves the system with no hint for when
//       to write transactions to disk, unless fds_db_sync() is called.
//       (FDS_MAPASYNC | FDS_WRITEMAP) may be preferable.
//       This flag may be changed at any time using fds_db_set_flags().
//   FDS_MAPASYNC - When using FDS_WRITEMAP, use asynchronous flushes to disk. As with
//       FDS_NOSYNC, a system crash can then corrupt the database or lose the last
//       transactions. Calling fds_db_sync() ensures on-disk database integrity until
//       next commit. This flag may be changed at any time using fds_db_set_flags().
//   FDS_NOTLS - Don't use Thread-Local Storage. Tie reader locktable slots to txn
//       objects instead of to threads. I.e. fds_txn_reset() keeps the slot reserved
//       for the txn object. A thread may use parallel read-only transactions. A
//       read-only transaction may span threads if the user synchronizes its use.
//       Applications that multiplex many user threads over individual OS threads need
//       this option. Such an application must also serialize the write transactions
//       in an OS thread, since the write locking is unaware of user threads.
//   FDS_NOLOCK - Don't do any locking. If concurrent access is anticipated, the caller
//       must manage all concurrency itself. For proper operation the caller must
//       enforce single-writer semantics, and must ensure that no readers are using
//       old transactions while a writer is active. The simplest approach is to use
//       an exclusive lock so that no readers may be active at all when a writer begins.
//   FDS_NORDAHEAD - Turn off readahead. Most operating systems perform readahead on
//       read requests by default. This option turns it off if the OS supports it.
//       Turning it off may help random read performance when the DB is larger than
//       RAM and system RAM is full. The option is not implemented on Windows.
//   FDS_NOMEMINIT - Don't initialize malloc'd memory before writing to unused spaces
//       in the data file. By default, memory for pages written to the data file is
//       obtained using malloc. While these pages may be reused in subsequent
//       transactions, freshly malloc'd pages will be initialized to zeroes before use.
//       This avoids persisting leftover data from other code into the data file.
//       Note that many other system libraries may allocate and free memory from the
//       heap for arbitrary uses. This initialization step has a modest performance
//       cost so some applications may want to disable it using this flag. This option
//       can be a problem for applications which handle sensitive data like passwords,
//       and it makes memory checkers like Valgrind noisy. This flag is not needed
//       with FDS_WRITEMAP, which writes directly to the mmap instead of using malloc
//       for pages. The initialization is also skipped if FDS_RESERVE is used; the
//       caller is expected to overwrite all of the memory that was reserved in that case.
//       This flag may be changed at any time using fds_db_set_flags().
//   FDS_PREVSNAPSHOT - Open the database with the previous snapshot rather than the
//       latest one. This loses the latest transaction, but may help work around some
//       types of corruption. If opened with write access, this must be the only
//       process using the database. This flag is automatically reset after a write
//       transaction is successfully committed.
//
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   fds::Error::VersionMismatch - the version of the library doesn't match the version
//       that created the database.
//   fds::Error::Invalid - the database file headers are corrupted.
//   ENOENT - the directory specified by the path parameter doesn't exist.
//   EACCES - the user didn't have permission to access the database files.
//   EAGAIN - the database was locked by another process.
int  db_open(db *env, const char *path, unsigned int flags, mode_t mode);'''

    return content.replace(old, new)

def convert_db_copy_functions(content):
    """Convert db_copy, db_copyfd, db_copy2, db_copyfd2 function comments"""

    # db_copy
    old = '''\t/** @brief Copy an LMDB database to the specified path.
\t *
\t * This function may be used to make a backup of an existing database.
\t * No lockfile is created, since it gets recreated at need.
\t * @note This call can trigger significant file size growth if run in
\t * parallel with write transactions, because it employs a read-only
\t * transaction. See long-lived transactions under @ref caveats_sec.
\t * @param[in] env A database handle returned by #fds_db_create(). It
\t * must have already been opened successfully.
\t * @param[in] path The directory in which the copy will reside. This
\t * directory must already exist and be writable but must otherwise be
\t * empty.
\t * @return A non-zero error value on failure and 0 on success.
\t */
int  db_copy(db *env, const char *path);'''

    new = '''// Copy a database to the specified path.
//
// This function may be used to make a backup of an existing database.
// No lockfile is created, since it gets recreated at need.
//
// Params:
//   env - A database handle returned by fds_db_create(). It must have already
//         been opened successfully.
//   path - The directory in which the copy will reside. This directory must
//          already exist and be writable but must otherwise be empty.
// Returns: A non-zero error value on failure and 0 on success.
// Note: This call can trigger significant file size growth if run in parallel
//       with write transactions, because it employs a read-only transaction.
//       See long-lived transactions under caveats.
int  db_copy(db *env, const char *path);'''

    content = content.replace(old, new)

    # db_copyfd
    old = '''\t/** @brief Copy an LMDB database to the specified file descriptor.
\t *
\t * This function may be used to make a backup of an existing database.
\t * No lockfile is created, since it gets recreated at need.
\t * @note This call can trigger significant file size growth if run in
\t * parallel with write transactions, because it employs a read-only
\t * transaction. See long-lived transactions under @ref caveats_sec.
\t * @param[in] env A database handle returned by #fds_db_create(). It
\t * must have already been opened successfully.
\t * @param[in] fd The filedescriptor to write the copy to. It must
\t * have already been opened for Write access.
\t * @return A non-zero error value on failure and 0 on success.
\t */
int  db_copyfd(db *env, filehandle_t fd);'''

    new = '''// Copy a database to the specified file descriptor.
//
// This function may be used to make a backup of an existing database.
// No lockfile is created, since it gets recreated at need.
//
// Params:
//   env - A database handle returned by fds_db_create(). It must have already
//         been opened successfully.
//   fd - The filedescriptor to write the copy to. It must have already been
//        opened for Write access.
// Returns: A non-zero error value on failure and 0 on success.
// Note: This call can trigger significant file size growth if run in parallel
//       with write transactions, because it employs a read-only transaction.
//       See long-lived transactions under caveats.
int  db_copyfd(db *env, filehandle_t fd);'''

    content = content.replace(old, new)

    # db_copy2
    old = '''\t/** @brief Copy an LMDB database to the specified path, with options.
\t *
\t * This function may be used to make a backup of an existing database.
\t * No lockfile is created, since it gets recreated at need.
\t * @note This call can trigger significant file size growth if run in
\t * parallel with write transactions, because it employs a read-only
\t * transaction. See long-lived transactions under @ref caveats_sec.
\t * @param[in] env A database handle returned by #fds_db_create(). It
\t * must have already been opened successfully.
\t * @param[in] path The directory in which the copy will reside. This
\t * directory must already exist and be writable but must otherwise be
\t * empty.
\t * @param[in] flags Special options for this operation. This parameter
\t * must be set to 0 or by bitwise OR'ing together one or more of the
\t * values described here.
\t * <ul>
\t *\t<li>#FDS_CP_COMPACT - Perform compaction while copying: omit free
\t *\t\tpages and sequentially renumber all pages in output. This option
\t *\t\tconsumes more CPU and runs more slowly than the default.
\t *\t\tCurrently it fails if the database has suffered a page leak.
\t * </ul>
\t * @return A non-zero error value on failure and 0 on success.
\t */
int  db_copy2(db *env, const char *path, unsigned int flags);'''

    new = '''// Copy a database to the specified path, with options.
//
// This function may be used to make a backup of an existing database.
// No lockfile is created, since it gets recreated at need.
//
// Params:
//   env - A database handle returned by fds_db_create(). It must have already
//         been opened successfully.
//   path - The directory in which the copy will reside. This directory must
//          already exist and be writable but must otherwise be empty.
//   flags - Special options for this operation. This parameter must be set to 0
//           or by bitwise OR'ing together one or more of the following:
//           FDS_CP_COMPACT - Perform compaction while copying: omit free pages
//               and sequentially renumber all pages in output. This option
//               consumes more CPU and runs more slowly than the default.
//               Currently it fails if the database has suffered a page leak.
// Returns: A non-zero error value on failure and 0 on success.
// Note: This call can trigger significant file size growth if run in parallel
//       with write transactions, because it employs a read-only transaction.
//       See long-lived transactions under caveats.
int  db_copy2(db *env, const char *path, unsigned int flags);'''

    content = content.replace(old, new)

    # db_copyfd2
    old = '''\t/** @brief Copy an LMDB database to the specified file descriptor,
\t *\twith options.
\t *
\t * This function may be used to make a backup of an existing database.
\t * No lockfile is created, since it gets recreated at need. See
\t * #fds_db_copy2() for further details.
\t * @note This call can trigger significant file size growth if run in
\t * parallel with write transactions, because it employs a read-only
\t * transaction. See long-lived transactions under @ref caveats_sec.
\t * @param[in] env A database handle returned by #fds_db_create(). It
\t * must have already been opened successfully.
\t * @param[in] fd The filedescriptor to write the copy to. It must
\t * have already been opened for Write access.
\t * @param[in] flags Special options for this operation.
\t * See #fds_db_copy2() for options.
\t * @return A non-zero error value on failure and 0 on success.
\t */
int  db_copyfd2(db *env, filehandle_t fd, unsigned int flags);'''

    new = '''// Copy a database to the specified file descriptor, with options.
//
// This function may be used to make a backup of an existing database.
// No lockfile is created, since it gets recreated at need. See db_copy2()
// for further details.
//
// Params:
//   env - A database handle returned by fds_db_create(). It must have already
//         been opened successfully.
//   fd - The filedescriptor to write the copy to. It must have already been
//        opened for Write access.
//   flags - Special options for this operation. See db_copy2() for options.
// Returns: A non-zero error value on failure and 0 on success.
// Note: This call can trigger significant file size growth if run in parallel
//       with write transactions, because it employs a read-only transaction.
//       See long-lived transactions under caveats.
int  db_copyfd2(db *env, filehandle_t fd, unsigned int flags);'''

    content = content.replace(old, new)

    return content

def convert_db_stat_info(content):
    """Convert db_stat and db_info function comments"""

    # db_stat
    old = '''\t/** @brief Return statistics about the LMDB database.
\t *
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[out] stat The address of an #fds::stat structure
\t * \twhere the statistics will be copied
\t */
int  db_stat(db *env, stat *stat);'''

    new = '''// Return statistics about the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   stat - The address of a fds::stat structure where the statistics will be copied (output)
int  db_stat(db *env, stat *stat);'''

    content = content.replace(old, new)

    # db_info
    old = '''\t/** @brief Return information about the LMDB database.
\t *
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[out] stat The address of an #fds::dbinfo structure
\t * \twhere the information will be copied
\t */
int  db_info(db *env, dbinfo *stat);'''

    new = '''// Return information about the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   stat - The address of a fds::dbinfo structure where the information will be copied (output)
int  db_info(db *env, dbinfo *stat);'''

    content = content.replace(old, new)

    return content

def convert_db_sync_close(content):
    """Convert db_sync and db_close function comments"""

    # db_sync
    old = '''\t/** @brief Flush the data buffers to disk.
\t *
\t * Data is always written to disk when #fds_txn_commit() is called,
\t * but the operating system may keep it buffered. LMDB always flushes
\t * the OS buffers upon commit as well, unless the database was
\t * opened with #FDS_NOSYNC or in part #FDS_NOMETASYNC. This call is
\t * not valid if the database was opened with #FDS_RDONLY.
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[in] force If non-zero, force a synchronous flush.  Otherwise
\t *  if the database has the #FDS_NOSYNC flag set the flushes
\t *\twill be omitted, and with #FDS_MAPASYNC they will be asynchronous.
\t * @return A non-zero error value on failure and 0 on success. Some possible
\t * errors are:
\t * <ul>
\t *\t<li>EACCES - the database is read-only.
\t *\t<li>EINVAL - an invalid parameter was specified.
\t *\t<li>EIO - an error occurred during synchronization.
\t * </ul>
\t */
int  db_sync(db *env, int force);'''

    new = '''// Flush the data buffers to disk.
//
// Data is always written to disk when fds_txn_commit() is called, but the
// operating system may keep it buffered. The library always flushes the OS
// buffers upon commit as well, unless the database was opened with FDS_NOSYNC
// or in part FDS_NOMETASYNC. This call is not valid if the database was opened
// with FDS_RDONLY.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   force - If non-zero, force a synchronous flush. Otherwise if the database
//           has the FDS_NOSYNC flag set the flushes will be omitted, and with
//           FDS_MAPASYNC they will be asynchronous.
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EACCES - the database is read-only.
//   EINVAL - an invalid parameter was specified.
//   EIO - an error occurred during synchronization.
int  db_sync(db *env, int force);'''

    content = content.replace(old, new)

    # db_close
    old = '''\t/** @brief Close the database and release the memory map.
\t *
\t * Only a single thread may call this function. All transactions, tables,
\t * and cursors must already be closed before calling this function. Attempts to
\t * use any such handles after calling this function will cause a SIGSEGV.
\t * The database handle will be freed and must not be used again after this call.
\t * @param[in] env A database handle returned by #fds_db_create()
\t */
void db_close(db *env);'''

    new = '''// Close the database and release the memory map.
//
// Only a single thread may call this function. All transactions, tables,
// and cursors must already be closed before calling this function. Attempts
// to use any such handles after calling this function will cause a SIGSEGV.
// The database handle will be freed and must not be used again after this call.
//
// Params:
//   env - A database handle returned by fds_db_create()
void db_close(db *env);'''

    content = content.replace(old, new)

    return content

def convert_db_flags(content):
    """Convert db_set_flags and db_get_flags function comments"""

    # db_set_flags
    old = '''\t/** @brief Set database flags.
\t *
\t * This may be used to set some flags in addition to those from
\t * #fds_db_open(), or to unset these flags.  If several threads
\t * change the flags at the same time, the result is undefined.
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[in] flags The flags to change, bitwise OR'ed together
\t * @param[in] onoff A non-zero value sets the flags, zero clears them.
\t * @return A non-zero error value on failure and 0 on success. Some possible
\t * errors are:
\t * <ul>
\t *\t<li>EINVAL - an invalid parameter was specified.
\t * </ul>
\t */
int  db_set_flags(db *env, unsigned int flags, int onoff);'''

    new = '''// Set database flags.
//
// This may be used to set some flags in addition to those from fds_db_open(),
// or to unset these flags. If several threads change the flags at the same
// time, the result is undefined.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   flags - The flags to change, bitwise OR'ed together
//   onoff - A non-zero value sets the flags, zero clears them.
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_set_flags(db *env, unsigned int flags, int onoff);'''

    content = content.replace(old, new)

    # db_get_flags
    old = '''\t/** @brief Get database flags.
\t *
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[out] flags The address of an integer to store the flags
\t * @return A non-zero error value on failure and 0 on success. Some possible
\t * errors are:
\t * <ul>
\t *\t<li>EINVAL - an invalid parameter was specified.
\t * </ul>
\t */
int  db_get_flags(db *env, unsigned int *flags);'''

    new = '''// Get database flags.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   flags - The address of an integer to store the flags (output)
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_get_flags(db *env, unsigned int *flags);'''

    content = content.replace(old, new)

    return content

def convert_db_get_path_fd(content):
    """Convert db_get_path and db_get_fd function comments"""

    # db_get_path
    old = '''\t/** @brief Return the path that was used in #fds_db_open().
\t *
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[out] path Address of a string pointer to contain the path. This
\t * is the actual string in the database, not a copy. It should not be
\t * altered in any way.
\t * @return A non-zero error value on failure and 0 on success. Some possible
\t * errors are:
\t * <ul>
\t *\t<li>EINVAL - an invalid parameter was specified.
\t * </ul>
\t */
int  db_get_path(db *env, const char **path);'''

    new = '''// Return the path that was used in fds_db_open().
//
// Params:
//   env - A database handle returned by fds_db_create()
//   path - Address of a string pointer to contain the path (output). This is the
//          actual string in the database, not a copy. It should not be altered
//          in any way.
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_get_path(db *env, const char **path);'''

    content = content.replace(old, new)

    # db_get_fd
    old = '''\t/** @brief Return the filedescriptor for the given database.
\t *
\t * This function may be called after fork(), so the descriptor can be
\t * closed before exec*().  Other LMDB file descriptors have FD_CLOEXEC.
\t * (Until LMDB 0.9.18, only the lockfile had that.)
\t *
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[out] fd Address of a fds_filehandle_t to contain the descriptor.
\t * @return A non-zero error value on failure and 0 on success. Some possible
\t * errors are:
\t * <ul>
\t *\t<li>EINVAL - an invalid parameter was specified.
\t * </ul>
\t */
int  db_get_fd(db *env, filehandle_t *fd);'''

    new = '''// Return the filedescriptor for the given database.
//
// This function may be called after fork(), so the descriptor can be closed
// before exec*(). Other file descriptors have FD_CLOEXEC.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   fd - Address of a filehandle_t to contain the descriptor (output)
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_get_fd(db *env, filehandle_t *fd);'''

    content = content.replace(old, new)

    return content

def convert_db_set_mapsize(content):
    """Convert db_set_mapsize function comment"""

    old = '''\t/** @brief Set the size of the memory map to use for this database.
\t *
\t * The size should be a multiple of the OS page size. The default is
\t * 10485760 bytes. The size of the memory map is also the maximum size
\t * of the database. The value should be chosen as large as possible,
\t * to accommodate future growth of the database.
\t * This function should be called after #fds_db_create() and before #fds_db_open().
\t * It may be called at later times if no transactions are active in
\t * this process. Note that the library does not check for this condition,
\t * the caller must ensure it explicitly.
\t *
\t * The new size takes effect immediately for the current process but
\t * will not be persisted to any others until a write transaction has been
\t * committed by the current process. Also, only mapsize increases are
\t * persisted into the database.
\t *
\t * If the mapsize is increased by another process, and data has grown
\t * beyond the range of the current mapsize, #fds_txn_begin() will
\t * return #fds::Error::MapResized. This function may be called with a size
\t * of zero to adopt the new size.
\t *
\t * Any attempt to set a size smaller than the space already consumed
\t * by the database will be silently changed to the current size of the used space.
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[in] size The size in bytes
\t * @return A non-zero error value on failure and 0 on success. Some possible
\t * errors are:
\t * <ul>
\t *\t<li>EINVAL - an invalid parameter was specified, or the database has
\t *   \tan active write transaction.
\t * </ul>
\t */
int  db_set_mapsize(db *env, size_t size);'''

    new = '''// Set the size of the memory map to use for this database.
//
// The size should be a multiple of the OS page size. The default is 10485760
// bytes. The size of the memory map is also the maximum size of the database.
// The value should be chosen as large as possible, to accommodate future growth
// of the database.
//
// This function should be called after fds_db_create() and before fds_db_open().
// It may be called at later times if no transactions are active in this process.
// Note that the library does not check for this condition, the caller must
// ensure it explicitly.
//
// The new size takes effect immediately for the current process but will not be
// persisted to any others until a write transaction has been committed by the
// current process. Also, only mapsize increases are persisted into the database.
//
// If the mapsize is increased by another process, and data has grown beyond the
// range of the current mapsize, fds_txn_begin() will return fds::Error::MapResized.
// This function may be called with a size of zero to adopt the new size.
//
// Any attempt to set a size smaller than the space already consumed by the
// database will be silently changed to the current size of the used space.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   size - The size in bytes
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified, or the database has an active
//            write transaction.
int  db_set_mapsize(db *env, size_t size);'''

    return content.replace(old, new)

def convert_db_max_readers(content):
    """Convert db_set_max_readers and db_get_max_readers function comments"""

    # db_set_max_readers
    old = '''\t/** @brief Set the maximum number of threads/reader slots for the database.
\t *
\t * This defines the number of slots in the lock table that is used to track readers in the
\t * the database. The default is 126.
\t * Starting a read-only transaction normally ties a lock table slot to the
\t * current thread until the database closes or the thread exits. If
\t * FDS_NOTLS is in use, #fds_txn_begin() instead ties the slot to the
\t * FDS_txn object until it or the #FDS_db object is destroyed.
\t * This function may only be called after #fds_db_create() and before #fds_db_open().
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[in] readers The maximum number of reader lock table slots
\t * @return A non-zero error value on failure and 0 on success. Some possible
\t * errors are:
\t * <ul>
\t *\t<li>EINVAL - an invalid parameter was specified, or the database is already open.
\t * </ul>
\t */
int  db_set_max_readers(db *env, unsigned int readers);'''

    new = '''// Set the maximum number of threads/reader slots for the database.
//
// This defines the number of slots in the lock table that is used to track
// readers in the database. The default is 126.
//
// Starting a read-only transaction normally ties a lock table slot to the
// current thread until the database closes or the thread exits. If FDS_NOTLS
// is in use, fds_txn_begin() instead ties the slot to the txn object until
// it or the db object is destroyed.
//
// This function may only be called after fds_db_create() and before fds_db_open().
//
// Params:
//   env - A database handle returned by fds_db_create()
//   readers - The maximum number of reader lock table slots
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified, or the database is already open.
int  db_set_max_readers(db *env, unsigned int readers);'''

    content = content.replace(old, new)

    # db_get_max_readers
    old = '''\t/** @brief Get the maximum number of threads/reader slots for the database.
\t *
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[out] readers Address of an integer to store the number of readers
\t * @return A non-zero error value on failure and 0 on success. Some possible
\t * errors are:
\t * <ul>
\t *\t<li>EINVAL - an invalid parameter was specified.
\t * </ul>
\t */
int  db_get_max_readers(db *env, unsigned int *readers);'''

    new = '''// Get the maximum number of threads/reader slots for the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   readers - Address of an integer to store the number of readers (output)
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified.
int  db_get_max_readers(db *env, unsigned int *readers);'''

    content = content.replace(old, new)

    return content

def convert_db_max_tables_keysize(content):
    """Convert db_set_max_tables and db_get_max_keysize function comments"""

    # db_set_max_tables
    old = '''\t/** @brief Set the maximum number of named tables for the database.
\t *
\t * This function is only needed if multiple tables will be used in the
\t * database. Simpler applications that use the database as a single
\t * unnamed table can ignore this option.
\t * This function may only be called after #fds_db_create() and before #fds_db_open().
\t *
\t * Currently a moderate number of slots are cheap but a huge number gets
\t * expensive: 7-120 words per transaction, and every #fds_table_open()
\t * does a linear search of the opened slots.
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[in] dbs The maximum number of tables
\t * @return A non-zero error value on failure and 0 on success. Some possible
\t * errors are:
\t * <ul>
\t *\t<li>EINVAL - an invalid parameter was specified, or the database is already open.
\t * </ul>
\t */
int  db_set_max_tables(db *env, tid dbs);'''

    new = '''// Set the maximum number of named tables for the database.
//
// This function is only needed if multiple tables will be used in the database.
// Simpler applications that use the database as a single unnamed table can
// ignore this option.
//
// This function may only be called after fds_db_create() and before fds_db_open().
//
// Currently a moderate number of slots are cheap but a huge number gets
// expensive: 7-120 words per transaction, and every fds_table_open() does
// a linear search of the opened slots.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   dbs - The maximum number of tables
// Returns: A non-zero error value on failure and 0 on success. Possible errors:
//   EINVAL - an invalid parameter was specified, or the database is already open.
int  db_set_max_tables(db *env, tid dbs);'''

    content = content.replace(old, new)

    # db_get_max_keysize
    old = '''\t/** @brief Get the maximum size of keys and #FDS_DUPSORT data we can write.
\t *
\t * Depends on the compile-time constant #FDS_MAXKEYSIZE. Default 511.
\t * See @ref FDS_val.
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @return The maximum size of a key we can write
\t */
int  db_get_max_keysize(db *env);'''

    new = '''// Get the maximum size of keys and FDS_DUPSORT data we can write.
//
// Depends on the compile-time constant FDS_MAXKEYSIZE. Default 511.
// See fds::val documentation.
//
// Params:
//   env - A database handle returned by fds_db_create()
// Returns: The maximum size of a key we can write
int  db_get_max_keysize(db *env);'''

    content = content.replace(old, new)

    return content

def convert_db_userctx(content):
    """Convert db_set_userctx and db_get_userctx function comments"""

    # db_set_userctx
    old = '''\t/** @brief Set application information associated with the #FDS_db.
\t *
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @param[in] ctx An arbitrary pointer for whatever the application needs.
\t * @return A non-zero error value on failure and 0 on success.
\t */
int  db_set_userctx(db *env, void *ctx);'''

    new = '''// Set application information associated with the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   ctx - An arbitrary pointer for whatever the application needs.
// Returns: A non-zero error value on failure and 0 on success.
int  db_set_userctx(db *env, void *ctx);'''

    content = content.replace(old, new)

    # db_get_userctx
    old = '''\t/** @brief Get the application information associated with the #FDS_db.
\t *
\t * @param[in] env A database handle returned by #fds_db_create()
\t * @return The pointer set by #fds_db_set_userctx().
\t */
void *db_get_userctx(db *env);'''

    new = '''// Get the application information associated with the database.
//
// Params:
//   env - A database handle returned by fds_db_create()
// Returns: The pointer set by fds_db_set_userctx().
void *db_get_userctx(db *env);'''

    content = content.replace(old, new)

    return content

def convert_assert_func(content):
    """Convert assert_func typedef and db_set_assert function comments"""

    # assert_func typedef
    old = '''\t/** @brief A callback function for most LMDB assert() failures,
\t * called before printing the message and aborting.
\t *
\t * @param[in] env A database handle returned by #fds_db_create().
\t * @param[in] msg The assertion message, not including newline.
\t */
typedef void assert_func(db *env, const char *msg);'''

    new = '''// A callback function for most assert() failures, called before printing
// the message and aborting.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   msg - The assertion message, not including newline.
typedef void assert_func(db *env, const char *msg);'''

    content = content.replace(old, new)

    # db_set_assert
    old = '''\t/** Set or reset the assert() callback of the database.
\t * Disabled if liblmdb is built with NDEBUG.
\t * @note This hack should become obsolete as lmdb's error handling matures.
\t * @param[in] env A database handle returned by #fds_db_create().
\t * @param[in] func An #fds::assert_func function, or 0.
\t * @return A non-zero error value on failure and 0 on success.
\t */
int  db_set_assert(db *env, assert_func *func);'''

    new = '''// Set or reset the assert() callback of the database.
//
// Disabled if the library is built with NDEBUG.
//
// Params:
//   env - A database handle returned by fds_db_create()
//   func - An assert_func function, or 0.
// Returns: A non-zero error value on failure and 0 on success.
// Note: This hack should become obsolete as error handling matures.
int  db_set_assert(db *env, assert_func *func);'''

    content = content.replace(old, new)

    return content

def main():
    if len(sys.argv) != 2:
        print("Usage: python convert_doxygen.py <input_file>")
        sys.exit(1)

    input_file = sys.argv[1]

    with open(input_file, 'r', encoding='utf-8') as f:
        content = f.read()

    # Apply all conversions
    content = convert_lib_version_errstr(content)
    content = convert_db_create(content)
    content = convert_db_open(content)
    content = convert_db_copy_functions(content)
    content = convert_db_stat_info(content)
    content = convert_db_sync_close(content)
    content = convert_db_flags(content)
    content = convert_db_get_path_fd(content)
    content = convert_db_set_mapsize(content)
    content = convert_db_max_readers(content)
    content = convert_db_max_tables_keysize(content)
    content = convert_db_userctx(content)
    content = convert_assert_func(content)

    with open(input_file, 'w', encoding='utf-8') as f:
        f.write(content)

    print(f"Converted Doxygen comments in {input_file}")

if __name__ == "__main__":
    main()

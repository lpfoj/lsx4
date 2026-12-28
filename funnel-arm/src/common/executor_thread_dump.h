// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

namespace Common {

// Root-free diagnostic thread dump (Android only). When the marker
// files/lsx4-home/run-diag-thread-dump-watch exists at start-up, a watcher
// thread polls for files/lsx4-home/run-dump-threads; each time it appears the
// watcher signals every thread of the process with a realtime signal whose
// handler records the interrupted thread's program counters, then symbolizes
// and logs them as [EXECUTOR_THREAD_DUMP] lines and deletes the trigger file.
// No-op off Android or without the watch marker.
void ExecutorThreadDumpStart();

} // namespace Common

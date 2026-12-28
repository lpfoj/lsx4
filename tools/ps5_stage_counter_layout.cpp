

#include "../src/executor/ps5_desktop/ps5_stage_accounting_runtime.h"
#include <cstddef>
#include <type_traits>
using S = Lsx4::Ps5Desktop::Ps5StageAccountingState;
using A = Lsx4::Ps5Desktop::Ps5BoundedStageAccounting;
static_assert(std::is_standard_layout_v<S> && std::is_standard_layout_v<A>);
static_assert(sizeof(std::atomic<bool>) == 1 && sizeof(std::atomic<std::uint64_t>) == 8);
extern "C" [[gnu::used]] const std::uint64_t lsx4_stage_counter_layout[] = {
    sizeof(S), sizeof(A), A::KeyCount,
    offsetof(S, accounting), offsetof(S, eligible), offsetof(S, arm_attempted),
    offsetof(S, stamp_reads), offsetof(S, stamp_failures), offsetof(S, arm_failures),
    offsetof(A, phase_), offsetof(A, reason_), offsetof(A, start_ns_), offsetof(A, deadline_ns_),
    offsetof(A, admission_closed_ns_), offsetof(A, gate_), offsetof(A, admissions_),
    offsetof(A, invalid_starts_), offsetof(A, invalid_parents_), offsetof(A, capacity_refusals_),
    offsetof(A, keys_), sizeof(A::Slot),
    offsetof(A::Slot, admitted), offsetof(A::Slot, closed), offsetof(A::Slot, completed),
    offsetof(A::Slot, open), offsetof(A::Slot, late), offsetof(A::Slot, invalid_clock),
    offsetof(A::Slot, wrong_thread), offsetof(A::Slot, abandoned), offsetof(A::Slot, wall_ns),
    offsetof(A::Slot, thread_cpu_ns), offsetof(A::Slot, max_wall_ns), offsetof(A::Slot, max_thread_cpu_ns)
};

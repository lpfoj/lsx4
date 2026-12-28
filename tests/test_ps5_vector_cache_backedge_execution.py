"""Execute the production residency boundary guard for mixed native/helper loops."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5VectorCacheBackedge(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_partial_cache_cannot_be_reentered_after_helper_suffix(self):
        text = (ROOT / 'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text(encoding='utf-8')
        guard = execution.block(text, 'if (generic_local_backedge_index.has_value() &&\n                    *generic_local_backedge_index < generic_vector_cache_instruction_limit')
        self.execute(r'''
#include <cassert>
#include <cstddef>
#include <optional>
int main() {
    auto eligible = [](std::optional<std::size_t> generic_local_backedge_index,
                       std::size_t generic_vector_cache_instruction_limit,
                       std::size_t generic_scalar_instruction_count,
                       bool generic_vector_cache_eligible = true) {
''' + guard + r'''
        return generic_vector_cache_eligible;
    };
    // Original tiling loop: cached loop header, helper then memory-only updates.
    assert(!eligible(7, 8, 40));
    assert(!eligible(0, 1, 40));
    assert(!eligible(0, 39, 40));
    // Fully resident loops and straight-line prefixes retain their fast path.
    assert(eligible(7, 40, 40));
    assert(eligible(0, 40, 40));
    assert(eligible(std::nullopt, 8, 40));
    // Flush is emitted BEFORE a loop header at/after the cache cutoff.
    assert(eligible(8, 8, 40));
    assert(eligible(9, 8, 40));
    assert(eligible(0, 0, 40));
    // The guard must never revive an already-ineligible cache.
    assert(!eligible(7, 40, 40, false));
    assert(!eligible(std::nullopt, 8, 40, false));
}
''')
        position = text.index(guard)
        self.assertGreater(text.rfind('#if defined(LSX4_PS5_DESKTOP_PATH)', 0, position),
                           text.rfind('#endif', 0, position))
        self.assertLess(position, text.index('generic_vector_writeback_enabled =\n                    generic_vector_writeback_enabled &&'))
        flush = text.index('i == generic_vector_cache_instruction_limit)')
        self.assertLess(flush, text.index('code->L(local_loop_body);', flush))


if __name__ == '__main__':
    unittest.main()

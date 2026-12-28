"""Execute the exact opt-in placement policy; defaults and unequal islands stay unchanged."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class ComputeClusterPolicy(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_equal_island_only_and_empty_safe(self):
        header = (ROOT/'funnel-arm/src/common/compute_cluster_policy.h').read_text()
        self.execute(header.replace('#pragma once', '') + r'''
#include <array>
#include <cassert>
int main() {
 using Common::UseFullEqualComputeCluster;
 constexpr std::array<uint64_t,6> equal{762,762,762,762,762,762};
 constexpr std::array<uint64_t,6> mixed{450,450,762,762,762,762};
 constexpr std::array<uint64_t,6> zero{};
 static_assert(UseFullEqualComputeCluster(true,1,4,equal));
 static_assert(!UseFullEqualComputeCluster(false,1,4,equal));
 static_assert(!UseFullEqualComputeCluster(true,0,4,equal));
 static_assert(!UseFullEqualComputeCluster(true,2,4,equal));
 static_assert(!UseFullEqualComputeCluster(true,1,6,equal));
 static_assert(!UseFullEqualComputeCluster(true,1,7,equal));
 static_assert(!UseFullEqualComputeCluster(true,1,0,equal));
 static_assert(!UseFullEqualComputeCluster(true,1,4,mixed));
 static_assert(!UseFullEqualComputeCluster(true,1,4,zero));
 static_assert(!UseFullEqualComputeCluster(true,1,4,{}));
}
''')

    def test_integration_is_ps4_guest_compute_only_and_not_a_default(self):
        source = (ROOT/'funnel-arm/src/common/thread.cpp').read_text()
        begin = source.index('    bool use_full_compute_cluster = false;')
        end = source.index('    const cpu_set_t& role_cpus', begin)
        decision = source[begin:end]
        self.assertIn('#if !defined(LSX4_PS5_DESKTOP_PATH)', decision)
        self.assertIn('affinity_class == ThreadAffinityClass::GuestCompute', decision)
        self.assertIn('TitleScopedOptimizationMarkerEnabled("run-enable-full-compute-cluster")', decision)
        self.assertIn('CPU_ISSET(cpu, &topology.compute_cpus)', decision)
        self.assertIn('scheduler_mode, requested_heavy', decision)
        roles = source[end:source.index('    cpu_set_t requested;', end)]
        guest = roles[roles.index('case ThreadAffinityClass::GuestCompute:'):roles.index('case ThreadAffinityClass::GraphicsDriver:')]
        self.assertIn('if (use_full_compute_cluster) {\n                return topology.compute_cpus;', guest)
        self.assertEqual(roles.count('use_full_compute_cluster'), 1)
        presets = (ROOT/'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text()
        self.assertNotIn('run-enable-full-compute-cluster', presets)


if __name__ == '__main__':
    unittest.main()

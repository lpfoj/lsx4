"""Exercise production opt-in resolution; legacy global markers cannot leak."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class ArenaScope(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_current_title_and_managed_route_required(self):
        source = (ROOT/'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text()
        body = execution.block(source, 'bool ExecutorDescriptorSnapshotArenaEnabled()')
        header = (ROOT/'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text()
        header = header.replace('#pragma once', '').replace('#include "common/memory_patcher.h"', '')
        header = header.replace('#include <unistd.h>', '')
        prefix = r'''
#include <cassert>
#include <string>
#include <set>
#define __ANDROID__ 1
#define F_OK 0
std::set<std::string> markers;
int access(const char* path,int){return markers.contains(path)?0:-1;}
namespace Common::MemoryPatcher {std::string g_game_serial;}
namespace Config {bool fast=true; bool managedGpuFastPath(){return fast;}}
'''


        functions = '\n'.join(body.replace('ExecutorDescriptorSnapshotArenaEnabled', 'route'+str(i))
                              for i in range(5))
        self.execute(prefix + header + functions + r'''
int main(){
 const std::string root="/data/data/app.lsx4.android/files/lsx4-home/";
 const std::string marker="run-enable-descriptor-snapshot-arena";
 markers.insert(root+marker); // Old global opt-in must have NO effect.
 Common::MemoryPatcher::g_game_serial="CUSA00785"; assert(!route0());
 markers.insert(root+"title-markers/CUSA00785/"+marker); assert(route1());
 Config::fast=false; assert(!route1()); Config::fast=true;
 Common::MemoryPatcher::g_game_serial="CUSA01715"; assert(!route2());
 Common::MemoryPatcher::g_game_serial="../CUSA00785"; assert(!route3());
 Common::MemoryPatcher::g_game_serial="CUSA00785";
 markers.erase(root+"title-markers/CUSA00785/"+marker); assert(!route4());
}
''')


if __name__ == '__main__':
    unittest.main()

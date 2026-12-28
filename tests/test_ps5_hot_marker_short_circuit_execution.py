import unittest
from tests import test_exact_snapshot_retry_execution as support


class HotMarkerShortCircuit(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_selected_marker_skips_only_irrelevant_environment_reads(self):
        root=support.ROOT
        text=(root/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        body=support.block(text,'bool UseFullGen5Graphics()').replace('std::getenv(', 'ReadEnvironment(')
        self.execute(r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#define LSX4_PS5_HOT_MARKER_SHORT_CIRCUIT 1
#include <atomic>
#include <cassert>
#include <cstring>
#include <string>
std::atomic<bool>g_ps5_marker_title_ready{true};std::string g_ps5_marker_title="PPSA28997";
bool selected{};unsigned environment_reads{};const char* environment_value{};
bool Ps5MarkerAppliesToTitle(const char*,const std::string&){return selected;}
void Ps5DiagnosticFileLine(const std::string&){}
const char* ReadEnvironment(const char*key){assert(!std::strcmp(key,"PS5_FULL_GEN5_GRAPHICS"));++environment_reads;return environment_value;}
''' + body.replace('UseFullGen5Graphics()', 'SelectedMarker()') + '\n' +
            body.replace('UseFullGen5Graphics()', 'UnselectedMarker()') + r'''
int main(){
 selected=true;
 for(auto value:{static_cast<const char*>(nullptr),"0","1","other"}){
  environment_value=value;assert(SelectedMarker()&&environment_reads==0);
 }
 selected=false;environment_value=nullptr;assert(!UnselectedMarker()&&environment_reads==1);
 environment_value="1";assert(UnselectedMarker()&&environment_reads==2);
 environment_value="0";assert(!UnselectedMarker()&&environment_reads==3);
 // Marker remains latched exactly as before; environment is still live when
 // that marker was not selected. No app-wide or cross-title default changes.
 selected=true;assert(!UnselectedMarker()&&environment_reads==4);
 environment_value="1";assert(UnselectedMarker()&&environment_reads==5);
}
''')


if __name__=='__main__':unittest.main()

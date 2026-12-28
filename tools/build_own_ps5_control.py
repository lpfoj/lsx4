"""Extend the retained own-core build recipe to R64 without editing its history."""
from pathlib import Path
import sys

assert len(sys.argv) == 2 and sys.argv[1] in tuple('r'+str(n) for n in range(64,145))
original = Path(r'D:\LProj\PetProj\artifacts\sons-resume-20261028\build_r33.py')
source = original.read_text(encoding='utf-8')
assert source.count('6[0-3]') == 1
source = source.replace('6[0-3]', '(?:6[0-9]|7[0-9]|8[0-9]|9[0-9]|10[0-9]|11[0-9]|12[0-9]|13[0-9]|14[0-4])')
if sys.argv[1] in ('r92','r105','r106','r107','r108','r109','r110','r111','r142','r143','r144'):
    needle="out=Path(r'C:\\Users\\Litesav\\AppData\\Local\\Temp')/('lsx4-sons-'+tag+'-20261028')"
    assert source.count(needle)==1
    source=source.replace(needle,"out=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')/('lsx4-sons-'+tag+'-20261028')")
if int(sys.argv[1][1:]) >= 79:


    assert source.count("(out/'thinlto-cache').as_posix()") == 1
    source = source.replace("(out/'thinlto-cache').as_posix()",
        "Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-sons-r78-20261028/thinlto-cache').as_posix()")
if int(sys.argv[1][1:]) >= 90:


    needle="block=re.sub(r'(^  FLAGS = .*?)$',r'\\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_LOCK_STAGE_DIAGNOSTIC=1 ',1)")
if int(sys.argv[1][1:])>=102:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_COMPACT_AGC_REGISTERS=1 ',1)")
if int(sys.argv[1][1:])>=103:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_UNCHANGED_DEPTH_EPOCH=1 ',1)")
if int(sys.argv[1][1:])>=104:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_ASYNC_TILE_QUERY=1 ',1)")
if int(sys.argv[1][1:])>=105:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_WIDE_READONLY_RETENTION=1 ',1)\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_HOT_MARKER_SHORT_CIRCUIT=1 ',1)")
if int(sys.argv[1][1:])>=106:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_INCREMENTAL_LOOKUP_PRUNE=1 ',1)")
if int(sys.argv[1][1:])>=107:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_PROGRAM_UPLOAD_ARENA=1 ',1)")
if int(sys.argv[1][1:])>=108:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_OLDEST_READY_POLL=1 ',1)")
if int(sys.argv[1][1:])>=109:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_DEVICE_SAMPLERS=1 ',1)")
if int(sys.argv[1][1:])>=111:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name in ('runtime_api','vulkan_presenter'):block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_IMMUTABLE_PIPELINE_MODULES=1 ',1)")
if int(sys.argv[1][1:])>=112:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_INERT_STENCIL_CONTINUITY=1 ',1)")
if int(sys.argv[1][1:])>=113:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_IMAGE_IDLE_SHAPES=1 ',1)\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_FRAGMENT_ACTIVITY_AUDIT=1 ',1)")
if int(sys.argv[1][1:])>=114:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_FRESH_READONLY_STREAM=1 ',1)")
if int(sys.argv[1][1:])>=115:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_FRESH_INDEX_STREAM=1 ',1)")
if int(sys.argv[1][1:])>=116:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_NATIVE_OBSERVER_STACKS=1 ',1)")
if int(sys.argv[1][1:])>=117:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_PASSIVE_COMPLETION_RETIREMENT=1 ',1)")
if int(sys.argv[1][1:])>=118:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_COMPLETION_BOUNDARY_SUBMIT=1 ',1)")
if int(sys.argv[1][1:])>=119:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_DRAIN_BOUNDARY_SUBMIT=1 ',1)")
if int(sys.argv[1][1:])>=120:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_COALESCED_DCB_COMPLETIONS=1 ',1)")
if int(sys.argv[1][1:])>=121:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_CONSTANT_RELEASE_LABELS=1 ',1)")
if int(sys.argv[1][1:])>=122:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_REFERENCE_EOP_HANDOFF=1 ',1)")
if int(sys.argv[1][1:])>=124:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_REFERENCE_CP_DATA_WRITES=1 ',1)")
if int(sys.argv[1][1:])>=125:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name in ('runtime_api','vulkan_presenter'):block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_REFERENCE_DISJOINT_CP_WRITES=1 ',1)")
if int(sys.argv[1][1:])==126:


    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_EXPLICIT_PACKET_INTERRUPTS_ONLY=1 ',1)")
if int(sys.argv[1][1:])>=127:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_DESCRIPTOR_SLAB_ARENA=1 ',1)")
if int(sys.argv[1][1:])>=128:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_DISJOINT_COMPUTE_BOUNDARY=1 ',1)")
if int(sys.argv[1][1:])>=130:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name in ('runtime_api','vulkan_presenter'):block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_OWNED_FLIP_HANDOFF=1 ',1)")
if int(sys.argv[1][1:])>=135:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='gen5_compute_recompiler':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_COMPACT_RESOURCE_PLAN=1 ',1)")
if int(sys.argv[1][1:])>=136:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_RECORDED_WORK_CENSUS=1 ',1)")
if int(sys.argv[1][1:])>=137:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_SMALL_READONLY_SAMPLED=1 ',1)")
if int(sys.argv[1][1:])>=138:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_RETIRED_SECONDARY_COMMANDS=1 ',1)\n    if name=='gen5_compute_recompiler':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_RESERVED_SHADER_KEY=1 ',1)")
if int(sys.argv[1][1:])>=139:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_COMPLETE_COMMAND_REUSE=1 ',1)")
if int(sys.argv[1][1:])>=140:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_UNIFIED_COMPUTE_FIFO=1 ',1)")
if int(sys.argv[1][1:])>=141:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_INLINE_RASTER_PACKETS=1 ',1)")
if int(sys.argv[1][1:])>=142:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='vulkan_presenter':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_INLINE_RASTER_STATE_CACHE=1 ',1)")
if int(sys.argv[1][1:])>=143:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_PRIVATE_CP_HOST_WRITES=1 ',1)")
if int(sys.argv[1][1:])>=144:
    needle=r"block=re.sub(r'(^  FLAGS = .*?)$',r'\1 -g0',match.group(),flags=re.M)"
    assert source.count(needle)==1
    source=source.replace(needle,needle+"\n    if name=='runtime_api':block=block.replace('  DEFINES = ','  DEFINES = -DLSX4_PS5_UNALIASED_CP_HOST_WRITES=1 ',1)")
exec(compile(source, str(original), 'exec'), {'__name__': '__main__'})

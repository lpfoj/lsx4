"""Retry debug-only R92 link, preserved objects; no device mutation."""
import os
from pathlib import Path
import build_ps5_r82_line_symbols as build

ROOT=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')
if __name__=='__main__':
    build.CANDIDATE=ROOT/'lsx4-sons-r92-20261028'
    build.OUT=ROOT/'R92-line-symbols-final'
    build.OBJECT_OUT=ROOT/'R92-line-symbols'
    build.LINK_CACHE=ROOT/'R92-line-link-cache'
    linked_root=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-R92-exact-symbols')
    linked_root.mkdir(exist_ok=False)
    build.LINKED_OUT=linked_root/'liblsx4_executor_ps5_android.so.linked'
    scratch=ROOT/'R92-line-compiler-temp'
    assert scratch.is_dir()
    os.environ['TMP']=str(scratch);os.environ['TEMP']=str(scratch)
    build.main()

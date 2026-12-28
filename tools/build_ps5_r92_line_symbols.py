"""Diagnostic-only exact R92 line tables. Never deploy the resulting ELF."""
import os
from pathlib import Path
import build_ps5_r82_line_symbols as build

ROOT=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')
if __name__=='__main__':
    build.CANDIDATE=ROOT/'lsx4-sons-r92-20261028'
    build.OUT=ROOT/'R92-line-symbols'
    scratch=ROOT/'R92-line-compiler-temp'
    scratch.mkdir(exist_ok=False)
    os.environ['TMP']=str(scratch)
    os.environ['TEMP']=str(scratch)
    build.main()

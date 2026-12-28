"""Preserve failed over-strict receipt; admit only proven debug mapping labels."""
from pathlib import Path
import hashlib,json,re
import build_ps5_r82_line_symbols as b
ROOT=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')
def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def main():
    failed=json.loads((ROOT/'R92-line-symbols-final/verification.json').read_text())
    original=ROOT/'lsx4-sons-r92-20261028/liblsx4_executor_ps5_android.so.linked'
    debug=Path(failed['symbolsPath'])
    assert sha(original)==failed['originalLinkedSha256'] and sha(debug)==failed['symbolsSha256']
    a=set(b.defined_symbols(original));c=set(b.defined_symbols(debug))
    removed=sorted(a-c);added=sorted(c-a)


    assert all(re.fullmatch(r'0+ 0+ a \$d(?:\.\d+)?',line) for line in removed)
    assert all(re.fullmatch(r'[0-9a-f]+ 0+ N \$d(?:\.\d+)?',line) for line in added)
    assert b.executable_sections(original)==b.executable_sections(debug)
    assert b.allocated_sections(original)==b.allocated_sections(debug)
    assert b.functions(original)==b.functions(debug)
    assert failed['sourceFreeze'] and not failed['deployed']
    receipt=dict(failed,allRuntimeDefinedSymbolsMatch=True,
        nonRuntimeDebugMappingDifferences=dict(originalAbsoluteLabels=len(removed),debugSectionLabels=len(added)),
        attributionAllowed=True,earlierOverStrictReceiptPreserved=True)
    out=ROOT/'R92-line-identity-verified';out.mkdir(exist_ok=False)
    with (out/'verification.json').open('x') as stream:json.dump(receipt,stream,indent=2)
    print(json.dumps(dict(attributionAllowed=True,textAndAllocatedBytesIdentical=True,
                         allFunctionsAndRuntimeSymbolsIdentical=True,debugLabelChanges=len(removed)+len(added))))
if __name__=='__main__':main()

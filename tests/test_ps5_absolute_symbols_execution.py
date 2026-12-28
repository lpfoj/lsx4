"""Execute PS5 ELF absolute-symbol relocation semantics on the host.

Related upstream evidence: AnyPS5 #698 (Silksong PRX SHN_ABS markers).
Production loader functions are compiled unchanged, with synthetic ELF tables.
No emulator process or device is used.
"""
from pathlib import Path
import unittest

from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
LOADER = ROOT / 'funnel-arm/src/ps5_desktop/nextgen_loader.cpp'


class Ps5AbsoluteSymbols(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_production_relocations_and_bounds(self):
        text = LOADER.read_text(encoding='utf-8')
        constants = text.split('namespace {', 1)[1].split('#pragma pack', 1)[0]
        structs = '\n'.join(support.block(text, 'struct ' + name) + ';'
                            for name in ('Symbol', 'Rela', 'DynamicView'))
        functions = '\n'.join(support.block(text, signature) for signature in (
            'bool AddFits(', 'bool AddressInImage(',
            'bool AddressInDynamicMetadata(', 'bool AddressInLoaderData(',
            'bool ReadDynamicString(', 'bool ResolveDefinedSymbolValue(',
            'bool DecodeScopeId(', 'bool ResolveSymbolScope(', 'int BindLoaderImport(',
            'bool ReadDynamicSymbol(', 'bool ResolveSymbol(',
            'bool EncodeTlsImport(', 'int BindTlsImport(',
            'bool ResolveTlsSymbolOffset(', 'std::size_t RelocationWriteSize(',
            'bool WriteRelocationValue(', 'bool ApplyRelaTable(',
        ))
        header = (ROOT / 'funnel-arm/src/ps5_desktop/nextgen_loader.h').as_posix()
        self.execute(r'''
#include <algorithm>
#include <array>
#include <bit>
#include <cassert>
#include <cstring>
#include <limits>
#include <vector>
#include "HEADER"
using namespace Funnel::Ps5Desktop;
'''.replace('HEADER', header) + constants + structs + functions + r'''
int main() {
    alignas(16) std::array<std::uint8_t, 1024> backing{};
    LoadedImage image{};
    image.base = reinterpret_cast<std::uint64_t>(backing.data());
    image.mapped_size = backing.size();
    DynamicView dynamic{};
    dynamic.symbol_table = image.base + 128;
    dynamic.symbol_table_size = 2 * sizeof(Symbol);
    auto* symbols = reinterpret_cast<Symbol*>(dynamic.symbol_table);
    symbols[1] = {0, 0x10, 0, SectionIndexAbsolute, 0x1234, 0};
    const auto table = image.base + 256;
    auto* record = reinterpret_cast<Rela*>(table);
    *record = {512, (std::uint64_t{1} << 32) | Reloc64, 0x10};
    LoaderHost host{};
    std::string error;
    auto stored = [&] {
        std::uint64_t value{};
        std::memcpy(&value, backing.data() + 512, sizeof(value));
        return value;
    };
    auto apply = [&] { error.clear(); return ApplyRelaTable(
        image, dynamic, host, table, sizeof(Rela), error); };
    assert(apply() && stored() == 0x1244);
    assert(image.deferred_imports.empty());
    record->info = (std::uint64_t{1} << 32) | RelocGlobDat;
    assert(apply() && stored() == 0x1234); // x86-64 GLOB_DAT writes S.
    record->info = (std::uint64_t{1} << 32) | RelocJumpSlot;
    assert(apply() && stored() == 0x1234);
    record->info = (std::uint64_t{1} << 32) | Reloc64;
    record->addend = 0;
    symbols[1].value = 0;
    assert(apply() && stored() == 0); // ABS zero is a definition, not an import.
    symbols[1].value = 1;
    assert(apply() && stored() == 1); // Actual library-marker shape.
    symbols[1].section = 1;
    symbols[1].value = 64;
    assert(apply() && stored() == image.base + 64);
    symbols[1].value = backing.size();
    assert(!apply()); // ordinary definitions remain inside the image.
    symbols[1].section = SectionIndexAbsolute;
    symbols[1].value = image.base + 512 + 12;
    record->info = (std::uint64_t{1} << 32) | RelocPc32;
    assert(apply());
    std::int32_t pc{};
    std::memcpy(&pc, backing.data() + 512, sizeof(pc));
    assert(pc == 12);
    symbols[1].value = std::uint64_t{1} << 32;
    record->info = (std::uint64_t{1} << 32) | RelocUnsigned32;
    assert(!apply());
    record->info = (std::uint64_t{1} << 32) | RelocSigned32;
    assert(!apply());
    record->info = (std::uint64_t{1} << 32) | Reloc64;
    symbols[1].section = 0xfff2; // COMMON cannot masquerade as image-relative.
    symbols[1].value = 64;
    assert(!apply());
    symbols[1].section = 0xffff; // unresolved XINDEX is unsupported.
    assert(!apply());
    symbols[1].section = SectionIndexAbsolute;
    symbols[1].info = (SymbolBindGlobal << 4) | SymbolTypeTls;
    assert(!apply());
    symbols[1].info = 0x10;
    record->offset = backing.size() - 4;
    assert(!apply()); // ABS does not waive the 8-byte destination range check.
    assert(!ApplyRelaTable(image, dynamic, host, table, sizeof(Rela)-1, error));
    LoadedImage overflow{};
    overflow.base = UINT64_MAX - 8;
    overflow.mapped_size = 32;
    symbols[1].section = 1;
    std::uint64_t value{};
    assert(!ResolveDefinedSymbolValue(overflow, symbols[1], value, error));
}
''')

    def test_both_export_routes_use_same_value_contract(self):
        text = LOADER.read_text(encoding='utf-8')
        for signature in ('bool CollectDynamicMetadata(', 'void CollectSectionExports('):
            body = support.block(text, signature)
            self.assertIn('ResolveDefinedSymbolValue(image, symbol, address,', body)
            self.assertNotIn('AddFits(image.base, symbol.value, address)', body)
        self.assertIn('return ResolveDefinedSymbolValue(image, symbol, value, error);',
                      support.block(text, 'bool ResolveSymbol('))


if __name__ == '__main__':
    unittest.main()

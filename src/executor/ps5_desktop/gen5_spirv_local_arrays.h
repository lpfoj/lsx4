// SPDX-License-Identifier: GPL-2.0-only
// Adapted from the upstream GPL-2.0 shader translator 106c9a814c5befa2a953a6bc07940fc431e386bd (U59 int18).
// src/graphics/host_gpu/spirvLocalArrays.{h,cpp}; see LICENSES/GEN5-TRANSLATOR-GPL-2.0.txt.


#ifndef LSX4_GEN5_SPIRV_LOCAL_ARRAYS_H_
#define LSX4_GEN5_SPIRV_LOCAL_ARRAYS_H_

#include <cstdint>
#include <span>
#include <string>
#include <vector>


















namespace Lsx4::Ps5Desktop::SpirvLocalArrays {

struct Shrunk {
	uint32_t    variable   = 0;
	std::string name;
	uint32_t    old_length = 0;
	uint32_t    new_length = 0;
	uint32_t    element_bytes = 0;
};

struct Result {
	bool                changed = false;
	std::vector<Shrunk> arrays;
	uint32_t            unbounded_arrays = 0;
	uint64_t            bytes_before     = 0;
	uint64_t            bytes_after      = 0;
};




Result Shrink(std::span<const uint32_t> module, std::vector<uint32_t>& out);

}

#endif                                      

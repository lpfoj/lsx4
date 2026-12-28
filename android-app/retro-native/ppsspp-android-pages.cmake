# Old PPSSPP's private driver helper predates NDK flexible-page support.
# Keep its algorithm, but use the actual kernel page size rather than hardcode 4096.
function(lsx4_retro_flexible_pages)
    foreach(target adrenotools linkernsbypass)
        if(TARGET ${target})
            target_compile_definitions(${target} PRIVATE "PAGE_SIZE=sysconf(_SC_PAGESIZE)")
            target_compile_options(${target} PRIVATE "-include" "unistd.h")
        endif()
    endforeach()
endfunction()
cmake_language(DEFER CALL lsx4_retro_flexible_pages)



function(lsx4_retro_flexible_pages)
    foreach(target adrenotools linkernsbypass)
        if(TARGET ${target})
            target_compile_definitions(${target} PRIVATE "PAGE_SIZE=sysconf(_SC_PAGESIZE)")
            target_compile_options(${target} PRIVATE "-include" "unistd.h")
        endif()
    endforeach()
endfunction()
cmake_language(DEFER CALL lsx4_retro_flexible_pages)

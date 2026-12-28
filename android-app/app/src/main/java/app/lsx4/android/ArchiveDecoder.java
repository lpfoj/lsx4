package app.lsx4.android;

import java.io.File;
import java.io.IOException;
import org.apache.commons.compress.archivers.sevenz.SevenZFile;

final class ArchiveDecoder {
    private ArchiveDecoder() { }

    static int memoryLimitKiB(long maxHeapBytes, long usedHeapBytes) {
        long available = Math.max(0L, maxHeapBytes - Math.max(0L, usedHeapBytes));
        return (int) Math.max(1L, Math.min(128L * 1024, available / (4L * 1024)));
    }

    static SevenZFile openSevenZip(File file) throws IOException {
        Runtime runtime = Runtime.getRuntime();
        return openSevenZip(file, memoryLimitKiB(runtime.maxMemory(),
                runtime.totalMemory() - runtime.freeMemory()));
    }

    static SevenZFile openSevenZip(File file, int memoryLimitKiB) throws IOException {
        if (memoryLimitKiB < 1) throw new IllegalArgumentException("Invalid decoder memory limit");
        return SevenZFile.builder().setFile(file)
                .setMaxMemoryLimitKiB(memoryLimitKiB).get();
    }
}

package app.lsx4.android;

import org.junit.Test;
import java.io.File;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import static org.junit.Assert.*;

public final class ElfVulkanDependencyTest {
    private static byte[] fixture(String needed) {
        ByteBuffer b=ByteBuffer.allocate(4096).order(ByteOrder.LITTLE_ENDIAN);
        b.put(new byte[]{0x7f,'E','L','F',2,1,1});
        b.putShort(16,(short)3); b.putShort(18,(short)0xb7);
        b.putLong(32,64); b.putLong(40,512);
        b.putShort(54,(short)56); b.putShort(56,(short)1);
        b.putShort(58,(short)64); b.putShort(60,(short)4);
        b.putInt(64,1); b.putLong(72,0); b.putLong(80,0x10000);
        b.putLong(96,4096); b.putLong(104,4096);
        section(b,576,3,1024,256,0,0);
        section(b,640,11,1280,48,1,24);
        section(b,704,6,1408,32,1,16);
        b.position(1025); b.put("HMI\0".getBytes(StandardCharsets.US_ASCII));
        b.position(1040); b.put((needed+"\0").getBytes(StandardCharsets.US_ASCII));
        b.putInt(1304,1); b.put(1308,(byte)0x11); b.putShort(1310,(short)3);
        b.putLong(1312,0x10000+1600); b.putLong(1320,248);
        b.putLong(1408,1); b.putLong(1416,16);
        b.putInt(1600,0x48574d54); b.putShort(1604,(short)1);

        b.position(3000); b.put("libxcb.so libc.so.6 libstdc++.so.6 libX11.so".getBytes(StandardCharsets.US_ASCII));
        return b.array();
    }
    private static void section(ByteBuffer b,int p,int type,int offset,int size,int link,int stride){
        b.putInt(p+4,type);b.putLong(p+24,offset);b.putLong(p+32,size);
        b.putInt(p+40,link);b.putLong(p+56,stride);
    }
    private static void validate(byte[] data) throws Exception {
        File file=File.createTempFile("lsx4-elf-dependency-",".so");
        try {Files.write(file.toPath(),data);ElfVulkanDriverValidator.validate(file);}
        finally {Files.deleteIfExists(file.toPath());}
    }
    @Test public void androidDependenciesAllowUnreferencedDesktopStrings() throws Exception {
        validate(fixture("libc.so")); validate(fixture("liblog.so"));
    }
    @Test public void realDesktopDependenciesStillFail() throws Exception {
        for(String needed:new String[]{"libc.so.6","libstdc++.so.6","libxcb.so","libX11.so","ld-linux-aarch64.so.1"}) {
            try {validate(fixture(needed));fail("Accepted real dependency "+needed);}
            catch(IOException expected){assertTrue(expected.getMessage().contains("dependency"));}
        }
    }
}

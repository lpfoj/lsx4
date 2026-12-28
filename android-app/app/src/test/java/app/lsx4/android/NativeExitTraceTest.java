package app.lsx4.android;

import org.junit.Test;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.List;
import static org.junit.Assert.*;

public final class NativeExitTraceTest {
    private static byte[] number(long value) {
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        do {int part=(int)(value&127);value>>>=7;out.write(part|(value!=0?128:0));}while(value!=0);
        return out.toByteArray();
    }
    private static byte[] join(byte[]... parts)throws IOException{ByteArrayOutputStream out=new ByteArrayOutputStream();for(byte[] p:parts)out.write(p);return out.toByteArray();}
    private static byte[] field(int tag,byte[] content)throws IOException{return join(number(tag),number(content.length),content);}
    private static byte[] frame(String path,long pc)throws IOException{
        return join(number(8),number(pc),number(16),number(0x7fff12345678L),
            field(50,path.getBytes(StandardCharsets.UTF_8)),field(66,"12345678abcdef00".getBytes(StandardCharsets.UTF_8)),
            field(34,"private_function_name".getBytes(StandardCharsets.UTF_8)));
    }
    private static byte[] thread(int tid,String path,long pc)throws IOException {
        return field(130,join(number(8),number(tid),field(18,field(34,frame(path,pc)))));
    }
    @Test public void onlyFaultThreadRelativeFramesAndBuildIds()throws Exception{
        byte[] input=join(number(48),number(71),thread(70,"/data/private/libother.so",3),
                thread(71,"/data/user/0/private/liblsx4_executor_android.so",0x23456));
        List<NativeExitTrace.Frame> frames=NativeExitTrace.read(new ByteArrayInputStream(input));
        assertEquals(1,frames.size());assertEquals(0x23456,frames.get(0).relativePc);
        assertEquals("liblsx4_executor_android.so",frames.get(0).module);
        assertEquals("12345678abcdef00",frames.get(0).buildId);
        assertFalse(frames.get(0).stack().toString().contains("private"));
        assertFalse(frames.get(0).stack().toString().contains("7fff"));
    }
    @Test public void unknownFileNamesAreNotUploaded()throws Exception{
        List<NativeExitTrace.Frame> frames=NativeExitTrace.read(new ByteArrayInputStream(
            join(number(48),number(71),thread(71,"/storage/secret-game.elf",4))));
        assertEquals("unknown",frames.get(0).module);
    }
    @Test public void malformedMessagesFailBounded()throws Exception{
        for(byte[] bad:new byte[][]{{(byte)130,1,127},{(byte)130,127,8},
                {48,(byte)128},{(byte)130,(byte)255,(byte)255,(byte)255,(byte)255,127}}){
            try{NativeExitTrace.read(new ByteArrayInputStream(bad));fail("malformed input accepted");}
            catch(IOException expected){}
        }
    }
}

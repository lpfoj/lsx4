package app.lsx4.android;
import java.util.List;
import org.junit.Test;
import static org.junit.Assert.*;

public final class DriverLicenseDialogTest {
    @Test public void pageBoundariesAreLosslessBoundedAndSurrogateSafe() {
        StringBuilder original = new StringBuilder();
        for (int i=0;i<4000;i++) original.append("Copyright © Example 😺. Permission is hereby granted.\n");
        String text=original.toString();
        List<Integer> starts=DriverLicenseDialog.pageStarts(text);
        StringBuilder rebuilt=new StringBuilder();
        for(int i=0;i+1<starts.size();i++) {
            int a=starts.get(i),b=starts.get(i+1);
            assertTrue(b>a); assertTrue(b-a<=16384);
            if(b<text.length()) assertFalse(Character.isHighSurrogate(text.charAt(b-1)));
            rebuilt.append(text.substring(a,b));
        }
        assertEquals(text,rebuilt.toString());
    }
    @Test public void emptyAndSmallNoticesHaveOnePage() {
        assertEquals(2,DriverLicenseDialog.pageStarts("").size());
        assertEquals(2,DriverLicenseDialog.pageStarts("MIT License").size());
    }
}

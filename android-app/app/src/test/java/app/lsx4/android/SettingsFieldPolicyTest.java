package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public class SettingsFieldPolicyTest {
    @Test public void phoneAndHalfWidthColumnsStackLabelsWithoutFixedControlWidth() {
        for (int width : new int[]{180,240,320,360,411,419}) assertFalse(SettingsFieldPolicy.inline(width));
        assertTrue(SettingsFieldPolicy.inline(420)); assertTrue(SettingsFieldPolicy.inline(480));
        assertTrue(SettingsFieldPolicy.inline(800));
    }
    @Test public void onlyMatchingVisibleCellTypesCanShareALandscapeRow() {
        assertTrue(SettingsFieldPolicy.canPair("field","field",true,true));
        assertTrue(SettingsFieldPolicy.canPair("toggle","toggle",true,true));
        assertFalse(SettingsFieldPolicy.canPair("field","toggle",true,true));
        assertFalse(SettingsFieldPolicy.canPair(null,null,true,true));
        assertFalse(SettingsFieldPolicy.canPair("field","field",true,false));
    }
}

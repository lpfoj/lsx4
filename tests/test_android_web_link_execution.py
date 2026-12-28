"""Run the production link handler with missing/blocked Android intent handlers."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
JAVA = Path(r'C:\Program Files\Android\Android Studio\jbr\bin')
APP = ROOT / 'android-app/app/src/main/java/app/lsx4/android'


class WebLinkExecution(unittest.TestCase):
    def test_real_handler_keeps_browser_failures_out_of_the_activity(self):
        files = {
            'android/R.java': '''package android; public class R { public static class string {
public static final int copy=1,cancel=2; }}''',
            'android/content/ActivityNotFoundException.java': '''package android.content;
public class ActivityNotFoundException extends RuntimeException {}''',
            'android/content/DialogInterface.java': '''package android.content;
public interface DialogInterface { interface OnClickListener { void onClick(DialogInterface d,int w); }}''',
            'android/content/ClipData.java': '''package android.content; public class ClipData {
public String text; public static ClipData newPlainText(String label,String value) {
ClipData c=new ClipData(); c.text=value; return c; }}''',
            'android/content/ClipboardManager.java': '''package android.content;
public class ClipboardManager { public ClipData clip; public void setPrimaryClip(ClipData c) {clip=c;} }''',
            'android/content/Context.java': '''package android.content; public class Context {
public static final String CLIPBOARD_SERVICE="clipboard";
public final ClipboardManager clipboard=new ClipboardManager();
public Object getSystemService(String key) {return clipboard;} }''',
            'android/net/Uri.java': '''package android.net; public class Uri {
final java.net.URI value; private Uri(String s) {value=java.net.URI.create(s);}
public static Uri parse(String s) {return new Uri(s);} public String getScheme(){return value.getScheme();}
public String getHost(){return value.getHost();} public String toString(){return value.toString();} }''',
            'android/content/Intent.java': '''package android.content; public class Intent {
public static final String ACTION_VIEW="view"; public final android.net.Uri uri;
public Intent(String a,android.net.Uri u) {uri=u;} }''',
            'android/app/Activity.java': '''package android.app;
public class Activity extends android.content.Context {
public boolean finishing,destroyed; public int mode,attempts; public android.content.Intent opened;
public boolean isFinishing(){return finishing;} public boolean isDestroyed(){return destroyed;}
public void startActivity(android.content.Intent i) {attempts++;
if(mode==1)throw new android.content.ActivityNotFoundException();
if(mode==2)throw new SecurityException(); opened=i;} }''',
            'android/app/AlertDialog.java': '''package android.app; public class AlertDialog {
public static Builder last; public static class Builder {
public String message; public android.content.DialogInterface.OnClickListener copy;
public Builder(Activity a){} public Builder setTitle(int t){return this;}
public Builder setMessage(String m){message=m;return this;}
public Builder setPositiveButton(int t,android.content.DialogInterface.OnClickListener l){copy=l;return this;}
public Builder setNegativeButton(int t,android.content.DialogInterface.OnClickListener l){return this;}
public void show(){last=this;} } }''',
            'app/lsx4/android/R.java': '''package app.lsx4.android; public class R {
public static class string {public static final int web_link_unavailable=3;} }''',
            'app/lsx4/android/WebLinkHarness.java': '''package app.lsx4.android;
import android.app.*; import android.net.Uri;
public class WebLinkHarness {
static void check(boolean v){if(!v)throw new AssertionError();}
public static void main(String[] args) {
String url="https://github.com/lpfoj/lsx4#playable-games";
Activity normal=new Activity(); WebLink.open(normal,Uri.parse(url));
check(normal.opened.uri.toString().equals(url)); check(AlertDialog.last==null);
for(int mode:new int[]{1,2}) {
Activity absent=new Activity(); absent.mode=mode; AlertDialog.last=null;
WebLink.open(absent,Uri.parse(url)); check(absent.attempts==1); check(absent.opened==null);
check(AlertDialog.last.message.equals(url)); check(absent.clipboard.clip==null);
AlertDialog.last.copy.onClick(null,0); check(absent.clipboard.clip.text.equals(url));
}
for(String url2:new String[]{"file:///private/data","javascript:alert(1)","https:relative"}) {
Activity invalid=new Activity(); AlertDialog.last=null; WebLink.open(invalid,Uri.parse(url2));
check(invalid.attempts==0); check(AlertDialog.last==null);
}
Activity finished=new Activity();finished.finishing=true;WebLink.open(finished,Uri.parse(url));check(finished.attempts==0);
Activity destroyed=new Activity();destroyed.destroyed=true;WebLink.open(destroyed,Uri.parse(url));check(destroyed.attempts==0);
Activity empty=new Activity();WebLink.open(empty,null);check(empty.attempts==0);
System.out.println("WebLink normal/missing/blocked/copy/lifecycle/URI execution PASS");
} }''',
        }
        with tempfile.TemporaryDirectory(prefix='lsx4-web-link-') as temp:
            folder = Path(temp)
            for name, text in files.items():
                path = folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8')
            (folder / 'app/lsx4/android/WebLink.java').write_bytes((APP / 'WebLink.java').read_bytes())
            sources = [str(p) for p in folder.rglob('*.java')]
            subprocess.run([str(JAVA / 'javac.exe'), '-encoding', 'UTF-8', '-d', str(folder), *sources], check=True)
            subprocess.run([str(JAVA / 'java.exe'), '-cp', str(folder),
                            'app.lsx4.android.WebLinkHarness'], check=True)

    def test_both_catalog_links_and_report_use_the_same_handler(self):
        menu = (APP / 'MenuSectionActivity.java').read_text(encoding='utf-8')
        self.assertEqual(menu.count('WebLink.open(this,'), 2)
        self.assertNotIn('new Intent(Intent.ACTION_VIEW', menu)
        self.assertIn('WebLink.open(activity, Uri.parse(url))',
                      (APP / 'PublicGameReport.java').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

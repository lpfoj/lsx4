package app.lsx4.android;

import java.io.*;


final class NativeErrorCollector {
    private static java.lang.Process process;
    private static boolean running;
    static synchronized void configure(boolean enabled){
        if(!enabled){running=false;if(process!=null){process.destroy();process=null;}return;}
        if(running)return;
        running=true;
        Thread reader=new Thread(()->{
            android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_BACKGROUND);
            java.lang.Process child=null;
            try{

                child=new ProcessBuilder("logcat","--uid="+android.os.Process.myUid(),"-T","1","-v","brief",
                        "LSX4Native:W","LSX4:E","LSX4-PS5:W","LSX4-PS5-GFX:W","*:S").redirectErrorStream(true).start();
                synchronized(NativeErrorCollector.class){if(!running){child.destroy();return;}process=child;}
                try(BufferedReader input=new BufferedReader(new InputStreamReader(child.getInputStream()))){
                    StringBuilder line=new StringBuilder();boolean overLimit=false;
                    for(int value;(value=input.read())!=-1;){
                        if(value=='\n'){if(!overLimit)Telemetry.nativeLine(line.toString());line.setLength(0);overLimit=false;}
                        else if(line.length()<8192)line.append((char)value);else overLimit=true;
                    }
                }
            }catch(Exception ignored){}finally{if(child!=null)child.destroy();synchronized(NativeErrorCollector.class){if(process==child){process=null;running=false;}}}
        },"lsx4-native-errors");reader.setDaemon(true);reader.start();
    }
    private NativeErrorCollector(){}
}

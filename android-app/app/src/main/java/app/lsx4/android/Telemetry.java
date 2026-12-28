package app.lsx4.android;

import android.app.Activity;
import android.app.ActivityManager;
import android.app.Application;
import android.app.ApplicationExitInfo;
import android.app.AlertDialog;
import android.content.*;
import android.os.*;
import android.os.Process;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import com.google.firebase.FirebaseApp;
import com.google.firebase.crashlytics.CustomKeysAndValues;
import com.google.firebase.crashlytics.FirebaseCrashlytics;
import org.json.JSONObject;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;




final class Telemetry {
    static final String DIAGNOSTICS="diagnostics", ANALYTICS="analytics", CHOICE="choice_v1";
    static final int REGISTER=1, STATE=2, ERROR=3, CONSENT=4;
    private static Context app;
    private static boolean main;
    private static volatile boolean diagnostics, analytics;
    private static final Map<String,String> context=new LinkedHashMap<>();
    private static final Handler ui=new Handler(Looper.getMainLooper());
    private static final ExecutorService worker=Executors.newSingleThreadExecutor(r->{
        Thread t=new Thread(r,"lsx4-telemetry");t.setDaemon(true);return t;});
    private static final ArrayDeque<Bundle> queue=new ArrayDeque<>();
    private static final Set<String> sent=new HashSet<>();
    private static Messenger server;
    private static boolean binding, fatalWrapped;
    private static FirebaseCrashlytics crash;
    private static final Messenger reply=new Messenger(new Handler(Looper.getMainLooper(),msg->{
        if(msg.what==CONSENT){Bundle b=msg.getData();diagnostics=b.getBoolean(DIAGNOSTICS);
            analytics=false;if(!diagnostics){synchronized(queue){queue.clear();}}}
        return true;
    }));
    private static final ServiceConnection connection=new ServiceConnection(){
        public void onServiceConnected(ComponentName name,IBinder binder){
            binding=false;server=new Messenger(binder);
            try{Message hello=Message.obtain(null,REGISTER,Process.myPid(),0);hello.replyTo=reply;server.send(hello);
                synchronized(queue){while(!queue.isEmpty())sendNow(queue.removeFirst());}}
            catch(RemoteException ignored){disconnected();}
        }
        public void onServiceDisconnected(ComponentName name){disconnected();}
        public void onBindingDied(ComponentName name){try{app.unbindService(this);}catch(Exception ignored){}disconnected();}
    };
    private static void disconnected(){server=null;binding=false;if(diagnostics||analytics)ui.postDelayed(Telemetry::connect,1000);}

    static void initialize(Context source){
        if(!BuildConfig.LSX4_FIREBASE_ENABLED)return;
        app=source.getApplicationContext();String process=processName();main=app.getPackageName().equals(process);
        synchronized(context){context.put("source_process",process.endsWith(":game")?"game":main?"main":"probe");
            context.put("stage","application");context.put("diagnostic_test",process.endsWith(":diagnosticprobe")?"true":"false");}
        if(main){diagnostics=preferences(app).getBoolean(DIAGNOSTICS,true);
            analytics=false;configure();}
        else{
            JSONObject choice=read(new File(app.getNoBackupFilesDir(),"firebase-choice.json"));
            diagnostics=choice.optBoolean(DIAGNOSTICS,true);analytics=false;

            if((process.endsWith(":game")||(BuildConfig.LSX4_LOCAL_DIAGNOSTICS&&process.endsWith(":diagnosticprobe")))
                    &&(diagnostics||analytics)){wrapFatal();connect();}
        }
    }
    static android.content.SharedPreferences preferences(Context c){return c.getSharedPreferences("firebase_privacy",Context.MODE_PRIVATE);}
    static boolean enabled(Context c,String key){return BuildConfig.LSX4_FIREBASE_ENABLED&&DIAGNOSTICS.equals(key)&&preferences(c).getBoolean(key,true);}
    static void choose(Context c,boolean diagnostic,boolean usage){
        usage=false;
        preferences(c).edit().putBoolean(CHOICE,true).putBoolean(DIAGNOSTICS,diagnostic).putBoolean(ANALYTICS,usage).commit();
        JSONObject values=new JSONObject();try{values.put(DIAGNOSTICS,diagnostic).put(ANALYTICS,usage);}catch(Exception ignored){}
        write(new File(c.getNoBackupFilesDir(),"firebase-choice.json"),values);
        diagnostics=diagnostic;analytics=usage;
        if(!diagnostic)deleteJournals(c);
        configure();TelemetryService.notifyConsent(diagnostic,usage);
    }
    private static void configure(){
        if(!main||app==null)return;
        worker.execute(()->{
            try{
                if(!diagnostics&&crash==null)return;




                if(crash==null&&!TelemetryStorage.prepare(app.getFilesDir()))return;
                if(FirebaseApp.getApps(app).isEmpty()&&FirebaseApp.initializeApp(app)==null)return;
                crash=FirebaseCrashlytics.getInstance();
                wrapFatal();
                crash.setCrashlyticsCollectionEnabled(diagnostics);
                if(!diagnostics)crash.deleteUnsentReports();
                if(diagnostics)collectExits();
                NativeErrorCollector.configure(diagnostics);
            }catch(Throwable ignored){                                                              }
        });
    }
    static void prompt(Activity activity){
        if(!BuildConfig.LSX4_FIREBASE_ENABLED||preferences(activity).getBoolean(CHOICE,false))return;
        LinearLayout box=new LinearLayout(activity);box.setOrientation(LinearLayout.VERTICAL);
        int pad=(int)(24*activity.getResources().getDisplayMetrics().density);box.setPadding(pad,pad/2,pad,pad/2);
        CheckBox d=new CheckBox(activity);d.setText(R.string.firebase_diagnostics);
        d.setChecked(enabled(activity,DIAGNOSTICS));box.addView(d);
        new AlertDialog.Builder(activity).setTitle(R.string.firebase_title).setMessage(R.string.firebase_consent)
            .setView(box).setPositiveButton(R.string.firebase_save,(dialog,which)->choose(activity,d.isChecked(),false))
            .setNegativeButton(R.string.firebase_not_now,(dialog,which)->choose(activity,false,false))
            .setNeutralButton(R.string.firebase_privacy,(dialog,which)->WebLink.open(activity,android.net.Uri.parse("https://lsx4.app/privacy/")))
            .setCancelable(false).show();
    }
    static void stage(String value){state(Collections.singletonMap("stage",DiagnosticEvent.stage(value)));}
    static void game(String title,String platform,int source,int output,boolean auto){
        if(!diagnostics&&!analytics)return;
        synchronized(context){context.put("title_id",DiagnosticEvent.title(title));context.put("platform",platform);
            context.put("source_resolution",SettingsActivity.resolutionWidth(source)+"x"+SettingsActivity.resolutionHeight(source));
            context.put("output_resolution",SettingsActivity.resolutionWidth(output)+"x"+SettingsActivity.resolutionHeight(output));
            context.put("auto_graphics",Boolean.toString(auto));context.put("stage","game_activity");}
        state(Collections.emptyMap());
    }
    static void state(Map<String,String> values){
        if(!diagnostics&&!analytics)return;
        Bundle data=new Bundle();data.putInt("kind",STATE);
        synchronized(context){context.putAll(DiagnosticEvent.safeContext(values));
            context.put("java_heap_mb",Long.toString((Runtime.getRuntime().totalMemory()-Runtime.getRuntime().freeMemory())/1048576));
            context.put("native_heap_mb",Long.toString(Debug.getNativeHeapAllocatedSize()/1048576));
            for(Map.Entry<String,String> entry:DiagnosticEvent.safeContext(context).entrySet())data.putString(entry.getKey(),entry.getValue());}
        if(diagnostics)journal(data);dispatch(data);
    }
    static void error(String category,String code){error(new DiagnosticEvent(category,code,"explicit_control_result"),null);}
    static void error(Throwable error){if(error!=null)error(DiagnosticEvent.exception(error),error);}
    static void nativeLine(String line){if(diagnostics){DiagnosticEvent event=DiagnosticEvent.nativeLine(line);if(event!=null)error(event,null);}}
    private static void error(DiagnosticEvent event,Throwable original){
        if(!diagnostics)return;
        Bundle data=new Bundle();data.putInt("kind",ERROR);
        synchronized(context){for(Map.Entry<String,String> item:DiagnosticEvent.safeContext(context).entrySet())data.putString(item.getKey(),item.getValue());}
        data.putString("category",event.category);data.putString("error_code",event.code);data.putString("evidence",event.evidence);
        if(original!=null){data.putString("exception_class",DiagnosticEvent.token(original.getClass().getName(),160));
            StackTraceElement[] frames=event.report(original).getStackTrace();String[] stack=new String[frames.length*4];
            for(int i=0;i<frames.length;i++){stack[i*4]=frames[i].getClassName();stack[i*4+1]=frames[i].getMethodName();
                stack[i*4+2]=frames[i].getFileName();stack[i*4+3]=Integer.toString(frames[i].getLineNumber());}data.putStringArray("frames",stack);}
        journal(data);dispatch(data);
    }
    private static void wrapFatal(){
        synchronized(Telemetry.class){if(fatalWrapped)return;fatalWrapped=true;}
        Thread.UncaughtExceptionHandler previous=Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((thread,error)->{
            try{
                if(main&&crash!=null){

                    Throwable safe=DiagnosticEvent.exception(error).report(error);
                    if(previous!=null){previous.uncaughtException(thread,safe);return;}
                }else if(diagnostics)error(error);
            }catch(Throwable ignored){}
            if(previous!=null)previous.uncaughtException(thread,error);
            else{Process.killProcess(Process.myPid());System.exit(10);}
        });
    }
    private static void connect(){
        if(app==null||main||binding||server!=null||(!diagnostics&&!analytics))return;
        binding=true;try{if(!app.bindService(new Intent(app,TelemetryService.class),connection,Context.BIND_AUTO_CREATE))binding=false;}
        catch(Exception ignored){binding=false;}
    }
    private static void dispatch(Bundle data){
        if(main){worker.execute(()->receive(data));return;}
        ui.post(()->{if(server!=null){try{sendNow(data);return;}catch(RemoteException ignored){disconnected();}}
            synchronized(queue){if(queue.size()==16)queue.removeFirst();queue.addLast(data);}connect();});
    }
    private static void sendNow(Bundle data)throws RemoteException{Message msg=Message.obtain(null,data.getInt("kind"),Process.myPid(),0);msg.setData(data);server.send(msg);}
    static void receive(Bundle data){
        if(!main||(!diagnostics&&!analytics))return;
        Map<String,String> values=map(data);values.putAll(device());
        if("game".equals(values.get("source_process")))synchronized(context){context.putAll(values);}
        if(data.getInt("kind")==STATE){
            String stage=values.getOrDefault("stage","application");
            if(crash!=null&&diagnostics)for(Map.Entry<String,String> item:values.entrySet())crash.setCustomKey(item.getKey(),item.getValue());
        }else if(diagnostics&&crash!=null){
            DiagnosticEvent event=new DiagnosticEvent(values.get("category"),values.get("error_code"),values.get("evidence"));
            RuntimeException report=event.report(null);String[] frames=data.getStringArray("frames");
            if(frames!=null&&frames.length<=192&&frames.length%4==0){
                StackTraceElement[] stack=new StackTraceElement[frames.length/4];
                for(int i=0;i<stack.length;i++){int line=-1;try{line=Integer.parseInt(frames[i*4+3]);}catch(Exception ignored){}
                    stack[i]=new StackTraceElement(DiagnosticEvent.token(frames[i*4],180),DiagnosticEvent.token(frames[i*4+1],100),
                        frames[i*4+2]==null?null:DiagnosticEvent.token(frames[i*4+2],140),line);}report.setStackTrace(stack);}
            record(event,values,report,data.getInt("pid",0));
        }
    }
    static void accept(Bundle data,int pid){data.putInt("pid",pid);worker.execute(()->receive(data));}
    private static void record(DiagnosticEvent event,Map<String,String> values,Throwable report,int pid){
        if(!diagnostics||crash==null)return;
        String key=pid+":"+event.category+":"+event.code;
        if(sent.contains(key)||sent.size()>=8)return;sent.add(key);
        values.put("category",event.category);values.put("error_code",event.code);values.put("evidence",event.evidence);
        CustomKeysAndValues.Builder keys=new CustomKeysAndValues.Builder();
        for(Map.Entry<String,String> entry:DiagnosticEvent.safeContext(values).entrySet())keys.putString(entry.getKey(),entry.getValue());
        crash.recordException(report,keys.build());
    }
    static void exitsLater(int pid){
        if(Build.VERSION.SDK_INT<30){worker.execute(()->legacyExit(pid));return;}
        worker.execute(Telemetry::collectExits);ui.postDelayed(()->worker.execute(Telemetry::collectExits),5000);
    }
    private static void legacyExit(int pid){
        if(!diagnostics||crash==null)return;
        File file=journalFile(pid);JSONObject saved=read(file);
        if(!BuildConfig.VERSION_NAME.equals(saved.optString("version"))||"exit".equals(saved.optString("stage"))){file.delete();return;}
        Map<String,String> values=jsonMap(saved);values.putAll(device());
        boolean javaFailure=saved.has("exception_class");
        DiagnosticEvent event=new DiagnosticEvent(javaFailure?"game_java_crash":"game_process_exit",
                javaFailure?"uncaught_java":"cause_unavailable_before_android_11","binder_death_and_private_journal");
        RuntimeException report=event.report(null);org.json.JSONArray frames=saved.optJSONArray("frames");
        if(javaFailure&&frames!=null&&frames.length()<=192&&frames.length()%4==0){
            StackTraceElement[] stack=new StackTraceElement[frames.length()/4];
            for(int i=0;i<stack.length;i++)stack[i]=new StackTraceElement(DiagnosticEvent.token(frames.optString(i*4),180),
                DiagnosticEvent.token(frames.optString(i*4+1),100),DiagnosticEvent.token(frames.optString(i*4+2),140),frames.optInt(i*4+3,-1));
            report.setStackTrace(stack);
        }
        record(event,values,report,pid);file.delete();
    }
    private static void collectExits(){
        if(Build.VERSION.SDK_INT<30||!diagnostics||crash==null)return;
        try{
            ActivityManager am=(ActivityManager)app.getSystemService(Context.ACTIVITY_SERVICE);
            long since=preferences(app).getLong("exit_since",System.currentTimeMillis());long newest=since;
            List<ApplicationExitInfo> exits=am.getHistoricalProcessExitReasons(app.getPackageName(),0,32);
            for(ApplicationExitInfo exit:exits){newest=Math.max(newest,exit.getTimestamp());
                if(exit.getTimestamp()<=since||exit.getPackageUid()!=Process.myUid())continue;
                File journal=journalFile(exit.getPid());JSONObject saved=read(journal);

                if(!BuildConfig.VERSION_NAME.equals(saved.optString("version"))){journal.delete();continue;}
                DiagnosticEvent event=DiagnosticEvent.exit(exit.getReason(),exit.getStatus(),saved.optString("stage"));if(event==null){journal.delete();continue;}
                Map<String,String> values=jsonMap(saved);values.putAll(device());
                values.put("exit_reason",Integer.toString(exit.getReason()));values.put("exit_status",Integer.toString(exit.getStatus()));
                values.put("pss_kb",Long.toString(exit.getPss()));values.put("rss_kb",Long.toString(exit.getRss()));
                values.put("trace_available","false");RuntimeException report=event.report(null);
                org.json.JSONArray javaFrames=saved.optJSONArray("frames");
                if(exit.getReason()==ApplicationExitInfo.REASON_CRASH&&javaFrames!=null
                        &&javaFrames.length()<=192&&javaFrames.length()%4==0){
                    StackTraceElement[] stack=new StackTraceElement[javaFrames.length()/4];
                    for(int i=0;i<stack.length;i++)stack[i]=new StackTraceElement(
                        DiagnosticEvent.token(javaFrames.optString(i*4),180),DiagnosticEvent.token(javaFrames.optString(i*4+1),100),
                        DiagnosticEvent.token(javaFrames.optString(i*4+2),140),javaFrames.optInt(i*4+3,-1));
                    report.setStackTrace(stack);values.put("trace_available","true");
                }
                if(exit.getReason()==ApplicationExitInfo.REASON_CRASH_NATIVE&&Build.VERSION.SDK_INT>=31){
                    try(InputStream trace=exit.getTraceInputStream()){
                        if(trace!=null){List<NativeExitTrace.Frame> frames=NativeExitTrace.read(new BufferedInputStream(trace));
                            if(!frames.isEmpty()){StackTraceElement[] stack=new StackTraceElement[frames.size()];
                                for(int i=0;i<stack.length;i++)stack[i]=frames.get(i).stack();report.setStackTrace(stack);
                                values.put("native_module",frames.get(0).module);values.put("native_build_id",frames.get(0).buildId);
                                values.put("native_relative_pc",Long.toUnsignedString(frames.get(0).relativePc,16));values.put("trace_available","true");}}
                    }catch(IOException ignored){}
                }
                record(event,values,report,exit.getPid());journal.delete();
            }
            preferences(app).edit().putLong("exit_since",newest).apply();
            File[] journals=app.getNoBackupFilesDir().listFiles((dir,name)->name.matches("firebase-game-[0-9]+\\.json"));
            if(journals!=null){Arrays.sort(journals,Comparator.comparingLong(File::lastModified).reversed());
                for(int i=0;i<journals.length;i++)if(i>=32||journals[i].lastModified()<System.currentTimeMillis()-7L*86400000)journals[i].delete();}
        }catch(Throwable ignored){}
    }
    private static Map<String,String> device(){
        Map<String,String> values=new LinkedHashMap<>();values.put("api_level",Integer.toString(Build.VERSION.SDK_INT));
        values.put("manufacturer",Build.MANUFACTURER);values.put("model",Build.MODEL);
        values.put("abi",Build.SUPPORTED_ABIS.length==0?"unknown":Build.SUPPORTED_ABIS[0]);
        if(Build.VERSION.SDK_INT>=31)values.put("soc",Build.SOC_MODEL);
        try{ActivityManager.MemoryInfo mem=new ActivityManager.MemoryInfo();((ActivityManager)app.getSystemService(Context.ACTIVITY_SERVICE)).getMemoryInfo(mem);
            values.put("ram_total_mb",Long.toString(mem.totalMem/1048576));values.put("ram_available_mb",Long.toString(mem.availMem/1048576));
            values.put("low_memory",Boolean.toString(mem.lowMemory));
            values.put("device_tier",AutomaticGraphicsSettings.deviceTier(app).name().toLowerCase(Locale.ROOT));}catch(Exception ignored){}
        JSONObject driver=read(new File(app.getFilesDir(),"vulkan-driver-status.json"));
        JSONObject cpu=read(new File(app.getFilesDir(),"guest-cpu-backend-status.json"));
        values.put("driver_context_source","last_persisted_runtime_status");
        values.put("cpu_context_source","last_persisted_runtime_status");
        values.put("memory_context_source","ram_at_collection_heap_at_last_stage");
        if(cpu.has("effective"))values.put("cpu_backend",cpu.optString("effective"));
        String[][] fields={{"deviceName","gpu"},{"apiVersion","vulkan_api"},{"requested","driver_requested"},
            {"effective","driver_effective"},{"driverVersion","driver_version"},{"loaderRoute","driver_route"}};
        for(String[] field:fields)if(driver.has(field[0]))values.put(field[1],driver.optString(field[0]));
        if(!values.containsKey("gpu"))values.put("gpu",VulkanDriverManager.systemGpuName(app));
        return DiagnosticEvent.safeContext(values);
    }
    private static Map<String,String> map(Bundle data){Map<String,String> values=new LinkedHashMap<>();
        for(String key:DiagnosticEvent.KEYS)if(data.containsKey(key))values.put(key,data.getString(key));return DiagnosticEvent.safeContext(values);}
    private static Map<String,String> jsonMap(JSONObject data){Map<String,String> values=new LinkedHashMap<>();
        for(String key:DiagnosticEvent.KEYS)if(data.has(key))values.put(key,data.optString(key));return DiagnosticEvent.safeContext(values);}
    private static void journal(Bundle data){
        if(app==null||main||!diagnostics)return;JSONObject saved=new JSONObject(map(data));
        try{saved.put("version",BuildConfig.VERSION_NAME);
            String[] stack=data.getStringArray("frames");if(stack!=null&&stack.length<=192)saved.put("frames",new org.json.JSONArray(Arrays.asList(stack)));
        }catch(Exception ignored){}write(journalFile(Process.myPid()),saved);
    }
    private static File journalFile(int pid){return new File(app.getNoBackupFilesDir(),"firebase-game-"+pid+".json");}
    private static JSONObject read(File file){
        if(!file.isFile()||file.length()>32768)return new JSONObject();
        try(FileInputStream in=new FileInputStream(file)){byte[] bytes=new byte[(int)file.length()];int read=0,n;
            while(read<bytes.length&&(n=in.read(bytes,read,bytes.length-read))>0)read+=n;
            return new JSONObject(new String(bytes,0,read,StandardCharsets.UTF_8));}catch(Exception ignored){return new JSONObject();}
    }
    private static void write(File file,JSONObject data){
        try{File tmp=new File(file.getParentFile(),file.getName()+".tmp");
            try(FileOutputStream out=new FileOutputStream(tmp)){out.write(data.toString().getBytes(StandardCharsets.UTF_8));}
            if(!tmp.renameTo(file))tmp.delete();}catch(Exception ignored){}
    }
    private static void deleteJournals(Context c){File[] files=c.getNoBackupFilesDir().listFiles((dir,name)->name.startsWith("firebase-game-")&&name.endsWith(".json"));
        if(files!=null)for(File file:files)file.delete();}
    private static String processName(){if(Build.VERSION.SDK_INT>=28)return Application.getProcessName();
        try(FileInputStream in=new FileInputStream("/proc/self/cmdline")){byte[] bytes=new byte[256];int n=in.read(bytes),i=0;
            while(i<n&&bytes[i]!=0)i++;return new String(bytes,0,i,StandardCharsets.UTF_8);}catch(Exception ignored){return "unknown";}}
    private Telemetry(){}
}

package app.lsx4.android;

import android.app.Service;
import android.content.Intent;
import android.os.*;
import android.os.Process;
import java.util.*;


public final class TelemetryService extends Service {
    private static final Set<Messenger> clients=new HashSet<>();
    private final Messenger incoming=new Messenger(new Handler(Looper.getMainLooper(),msg->{
        if(msg.sendingUid!=Process.myUid())return true;
        if(msg.what==Telemetry.REGISTER&&msg.replyTo!=null){
            Messenger client=msg.replyTo;clients.add(client);
            int clientPid=msg.arg1;
            try{client.getBinder().linkToDeath(()->new Handler(Looper.getMainLooper()).post(()->{
                clients.remove(client);Telemetry.exitsLater(clientPid);}),0);}catch(RemoteException ignored){clients.remove(client);}
            notifyConsent(Telemetry.enabled(this,Telemetry.DIAGNOSTICS),Telemetry.enabled(this,Telemetry.ANALYTICS));
        }else if(msg.what==Telemetry.STATE||msg.what==Telemetry.ERROR){Telemetry.accept(msg.getData(),msg.arg1);}
        return true;
    }));
    @Override public IBinder onBind(Intent intent){return incoming.getBinder();}
    static void notifyConsent(boolean diagnostics,boolean analytics){
        for(Iterator<Messenger> it=clients.iterator();it.hasNext();){Message message=Message.obtain(null,Telemetry.CONSENT);
            Bundle data=new Bundle();data.putBoolean(Telemetry.DIAGNOSTICS,diagnostics);data.putBoolean(Telemetry.ANALYTICS,analytics);message.setData(data);
            try{it.next().send(message);}catch(RemoteException ignored){it.remove();}}
    }
}

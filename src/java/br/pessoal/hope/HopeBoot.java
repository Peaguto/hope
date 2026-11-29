package br.pessoal.hope;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Quando o celular liga (ou a Hope é atualizada), refaz os alarmes dos lembretes. */
public class HopeBoot extends BroadcastReceiver {
    @Override
    public void onReceive(Context ctx, Intent intent) {
        String a = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(a) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)
                || Intent.ACTION_LOCKED_BOOT_COMPLETED.equals(a)) {
            HopeLembretes.sincronizar(ctx);
        }
    }
}

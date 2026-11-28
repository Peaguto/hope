package br.pessoal.hope;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/**
 * Porta de entrada do "assistente padrão" do Android (segurar o botão home/ligar)
 * e dos atalhos: abre a Hope já com o assistente rápido ouvindo e some.
 */
public class AssistActivity extends Activity {
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        if (HopeWakeService.podeSobrepor(this)) {
            // pop-up por cima do app atual, sem abrir a Hope inteira
            HopeWakeService.abrirPopup(this);
            finish();
            overridePendingTransition(0, 0);
            return;
        }
        Intent i = new Intent(this, org.kivy.android.PythonActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP
                | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        i.putExtra("hope_ouvir", true);
        i.putExtra("hope_origem", "assistente");
        startActivity(i);
        finish();
        overridePendingTransition(0, 0);
    }
}

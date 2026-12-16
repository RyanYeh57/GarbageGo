package com.garbagego.app.feature.settings

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.layout.Arrangement
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.garbagego.app.R
import com.garbagego.app.core.Nav
import com.garbagego.app.ui.components.Badge
import com.garbagego.app.ui.components.CollectEffects
import com.garbagego.app.ui.components.GoIcon
import com.garbagego.app.ui.components.Heading
import com.garbagego.app.ui.components.Line
import com.garbagego.app.ui.components.Notice
import com.garbagego.app.ui.components.PrimaryButton
import com.garbagego.app.ui.components.Screen
import com.garbagego.app.ui.components.ScreenHeader
import com.garbagego.app.ui.components.ScrollContent
import com.garbagego.app.ui.components.SecondaryButton
import com.garbagego.app.ui.components.SmallText
import com.garbagego.app.ui.components.TitleBlock
import com.garbagego.app.ui.components.Tone
import com.garbagego.app.ui.components.body
import com.garbagego.app.ui.components.title
import com.garbagego.app.ui.theme.GoColor
import com.garbagego.app.ui.theme.GoType

@Composable
fun SettingsRoute(viewModel: SettingsViewModel, navigate: (Nav) -> Unit) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    CollectEffects(viewModel.effects, navigate)
    BackHandler(enabled = state.applied != null) { viewModel.onIntent(SettingsIntent.Back) }
    SettingsScreen(state, viewModel::onIntent)
}

@Composable
fun SettingsScreen(state: SettingsState, onIntent: (SettingsIntent) -> Unit) = Screen {
    ScreenHeader("連線設定", { onIntent(SettingsIntent.Back) })
    if (state.applied == null) EditContent(state, onIntent) else AppliedContent(state.applied, onIntent)
}

@Composable
private fun EditContent(state: SettingsState, onIntent: (SettingsIntent) -> Unit) {
    ScrollContent(top = 19.dp, gap = 15.dp, modifier = Modifier.imePadding()) {
        TitleBlock("開發設定", "測試連線")
        Text("填入後端網址，套用後會馬上測試能不能連線。", style = GoType.Body)
        Line()
        Field("後端網址", state.url, R.drawable.ic_edit, KeyboardType.Uri, "https://…", state.error != null, {
            onIntent(SettingsIntent.UrlChanged(it))
        }) { onIntent(SettingsIntent.Apply) }
        if (state.isDebug) {
            Notice("Android 模擬器連本機後端用 http://10.0.2.2:8000。公開網址要用 https://。", Tone.Pale)
            Field(
                "模擬時間（選填，只有開發版有）",
                state.simulatedAt,
                R.drawable.ic_schedule,
                KeyboardType.Text,
                "2026-11-23 18:49",
                false,
                { onIntent(SettingsIntent.SimulatedAtChanged(it)) },
            ) { onIntent(SettingsIntent.Apply) }
        }
        state.error?.let { Notice(it) }
        PrimaryButton(
            if (state.applying) "正在測試連線…" else "套用並測試",
            R.drawable.ic_check,
            { onIntent(SettingsIntent.Apply) },
            loading = state.applying,
        )
    }
}

@Composable
private fun Field(
    label: String,
    value: String,
    icon: Int,
    keyboardType: KeyboardType,
    placeholder: String,
    isError: Boolean,
    onChange: (String) -> Unit,
    onDone: () -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(label, style = GoType.Bold)
        OutlinedTextField(
            value,
            onChange,
            Modifier.fillMaxWidth().semantics { contentDescription = label },
            textStyle = GoType.Medium,
            placeholder = { Text(placeholder, style = GoType.Medium, color = GoColor.Muted) },
            leadingIcon = { GoIcon(icon, 18.dp, GoColor.Ink) },
            isError = isError,
            singleLine = true,
            keyboardOptions = KeyboardOptions(
                autoCorrectEnabled = false,
                keyboardType = keyboardType,
                imeAction = ImeAction.Done,
            ),
            keyboardActions = KeyboardActions { onDone() },
            shape = RoundedCornerShape(12.dp),
            colors = OutlinedTextFieldDefaults.colors(
                focusedContainerColor = GoColor.White,
                unfocusedContainerColor = GoColor.White,
                errorContainerColor = GoColor.White,
                focusedBorderColor = GoColor.Teal,
                unfocusedBorderColor = GoColor.Line,
                errorBorderColor = GoColor.Amber,
            ),
        )
    }
}

@Composable
private fun AppliedContent(applied: Applied, onIntent: (SettingsIntent) -> Unit) {
    ScrollContent(top = 33.dp, gap = 14.dp) {
        val check = applied.check
        if (check is ConnectionCheck.Connected) {
            Badge("已套用", Tone.Mint, icon = R.drawable.ic_check)
            Heading("連線正常", style = GoType.Title)
        } else {
            Badge("已套用，但有問題", Tone.Gold, icon = R.drawable.ic_warning)
            Heading(if (check is ConnectionCheck.Failed) check.error.title() else "資料庫沒有連上", style = GoType.Title)
        }
        Text(applied.url, style = GoType.Medium)
        SmallText(
            when (check) {
                is ConnectionCheck.Connected ->
                    check.latestGps?.let { "資料庫最新一筆車輛 GPS 是 $it。" } ?: "資料庫還沒有車輛 GPS。"

                ConnectionCheck.DatabaseDown -> "後端有回應，但資料庫連不上，暫時查不到站點。"
                is ConnectionCheck.Failed -> check.error.body()
            },
        )
        PrimaryButton("返回推薦", R.drawable.ic_dashboard, { onIntent(SettingsIntent.BackToHome) })
        if (check !is ConnectionCheck.Connected) {
            SecondaryButton("修改設定", R.drawable.ic_edit, { onIntent(SettingsIntent.EditAgain) })
        }
    }
}

package com.garbagego.app.feature.settings

import androidx.lifecycle.viewModelScope
import com.garbagego.app.core.MviViewModel
import com.garbagego.app.core.Nav
import com.garbagego.app.data.ApiError
import com.garbagego.app.data.ApiResult
import com.garbagego.app.data.GarbageGoRepository
import com.garbagego.app.data.SettingsStore
import com.garbagego.app.data.normalizeBaseUrl
import com.garbagego.app.domain.dateTimeText
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch

data class SettingsState(
    val url: String = "",
    /** 「2026-11-23 18:49」，空白就是用現在時間。 */
    val simulatedAt: String = "",
    val isDebug: Boolean,
    val applying: Boolean = false,
    val error: String? = null,
    val applied: Applied? = null,
)

data class Applied(val url: String, val check: ConnectionCheck)

sealed interface ConnectionCheck {
    /** [latestGps]：資料庫裡最新一筆 GPS 的日期時間。 */
    data class Connected(val latestGps: String?) : ConnectionCheck
    data object DatabaseDown : ConnectionCheck
    data class Failed(val error: ApiError) : ConnectionCheck
}

sealed interface SettingsIntent {
    data class UrlChanged(val url: String) : SettingsIntent
    data class SimulatedAtChanged(val text: String) : SettingsIntent
    data object Apply : SettingsIntent
    data object EditAgain : SettingsIntent
    data object BackToHome : SettingsIntent
    data object Back : SettingsIntent
}

val SIMULATED_AT_FORMAT: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm")

class SettingsViewModel(
    private val repository: GarbageGoRepository,
    private val settings: SettingsStore,
    private val isDebug: Boolean,
) : MviViewModel<SettingsState, SettingsIntent, Nav>(SettingsState(isDebug = isDebug)) {

    init {
        viewModelScope.launch {
            val saved = settings.settings.first()
            reduce {
                copy(
                    url = saved.baseUrl.trimEnd('/'),
                    simulatedAt = saved.simulatedAt?.format(SIMULATED_AT_FORMAT).orEmpty(),
                )
            }
        }
    }

    override fun onIntent(intent: SettingsIntent) {
        when (intent) {
            is SettingsIntent.UrlChanged -> reduce { copy(url = intent.url, error = null) }
            is SettingsIntent.SimulatedAtChanged -> reduce { copy(simulatedAt = intent.text, error = null) }
            SettingsIntent.Apply -> apply()
            SettingsIntent.EditAgain -> reduce { copy(applied = null) }
            SettingsIntent.BackToHome -> emit(Nav.Home)
            SettingsIntent.Back -> if (state.value.applied != null) reduce { copy(applied = null) } else emit(Nav.Back)
        }
    }

    private fun apply() {
        val url = normalizeBaseUrl(state.value.url, allowHttp = isDebug)
        if (url == null) {
            val hint = if (isDebug) "網址要以 https:// 開頭；http:// 只能連本機（10.0.2.2、127.0.0.1）。" else "網址要以 https:// 開頭。"
            reduce { copy(error = hint) }
            return
        }
        val text = state.value.simulatedAt.trim()
        val simulatedAt = try {
            if (text.isEmpty()) null else LocalDateTime.parse(text, SIMULATED_AT_FORMAT)
        } catch (_: DateTimeParseException) {
            reduce { copy(error = "模擬時間的格式是 2026-11-23 18:49，留空就用現在時間。") }
            return
        }
        reduce { copy(applying = true, error = null) }
        viewModelScope.launch {
            settings.save(url, simulatedAt)
            val check = when (val result = repository.health()) {
                is ApiResult.Failed -> ConnectionCheck.Failed(result.error)
                is ApiResult.Ok ->
                    if (result.value.isDatabaseOk) {
                        ConnectionCheck.Connected(result.value.latestGpsAt?.let(::dateTimeText))
                    } else {
                        ConnectionCheck.DatabaseDown
                    }
            }
            reduce { copy(applying = false, applied = Applied(url.trimEnd('/'), check)) }
        }
    }
}

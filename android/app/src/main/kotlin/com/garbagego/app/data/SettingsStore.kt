package com.garbagego.app.data

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import java.time.LocalDateTime
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

/** [simulatedAt]：API 的 `at`，開發與 Demo 用；null 就是現在。 */
data class Settings(val baseUrl: String, val simulatedAt: LocalDateTime?)

interface SettingsStore {
    val settings: Flow<Settings>
    suspend fun save(baseUrl: String, simulatedAt: LocalDateTime?)
}

class DataStoreSettingsStore(
    private val store: DataStore<Preferences>,
    private val defaultBaseUrl: String,
) : SettingsStore {

    override val settings: Flow<Settings> = store.data.map { preferences ->
        Settings(
            baseUrl = preferences[BASE_URL] ?: defaultBaseUrl,
            simulatedAt = preferences[SIMULATED_AT]?.let(LocalDateTime::parse),
        )
    }

    override suspend fun save(baseUrl: String, simulatedAt: LocalDateTime?) {
        store.edit { preferences ->
            preferences[BASE_URL] = baseUrl
            if (simulatedAt == null) preferences.remove(SIMULATED_AT) else preferences[SIMULATED_AT] = simulatedAt.toString()
        }
    }

    private companion object {
        val BASE_URL = stringPreferencesKey("base_url")
        val SIMULATED_AT = stringPreferencesKey("simulated_at")
    }
}

/** 可用的網址回傳結尾有 `/` 的寫法，不能用就回 null。`http` 只准連本機，而且只有 [allowHttp] 時。 */
fun normalizeBaseUrl(input: String, allowHttp: Boolean): String? {
    val url = input.trim().toHttpUrlOrNull() ?: return null
    if (!url.isHttps && !(allowHttp && url.host in LOCAL_HOSTS)) return null
    return url.toString().trimEnd('/') + "/"
}

/** 和 src/debug/res/xml/network_security_config.xml 一致。 */
private val LOCAL_HOSTS = setOf("10.0.2.2", "127.0.0.1", "localhost")
